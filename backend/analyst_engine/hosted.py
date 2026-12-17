"""Single-worker, small-file Render deployment. No pilot endpoints are registered."""
import asyncio
import base64
import hashlib
import io
import os
import tempfile
import time
import uuid
import zipfile
from collections import deque
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .analysis import AnalysisEngine
from .gate import HeavyGate
from .product.routes import register_product_routes
from .product.service import ProductService
from .product.store import ProjectStore


def pack(root, cipher, owner):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as archive:
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                archive.write(path, path.relative_to(root))
    nonce = os.urandom(12)
    return base64.b64encode(nonce + cipher.encrypt(nonce, buf.getvalue(), owner.encode())).decode()


def unpack(root, cipher, owner, payload):
    raw = base64.b64decode(payload, validate=True)
    data = cipher.decrypt(raw[:12], raw[12:], owner.encode())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for item in archive.infolist():
            if not (root / item.filename).resolve().is_relative_to(root.resolve()):
                raise ValueError("Invalid workspace")
        archive.extractall(root)


class DenyAnonymous:
    def owner(self, authorization):
        from .product.auth import Unauthorized
        raise Unauthorized("Sign in first.")


def error(status, message):
    return JSONResponse({"error": message}, status_code=status)


def create_hosted_app():
    url = os.environ["SUPABASE_URL"].rstrip("/")
    public = os.environ["SUPABASE_PUBLISHABLE_KEY"]
    secret = os.environ["WORKSPACE_SECRET"]
    if not url.startswith("https://") or not public.startswith("sb_publishable_") or len(secret) < 32:
        raise RuntimeError("Invalid hosted configuration")
    cipher = AESGCM(hashlib.sha256(secret.encode()).digest())
    for name, limit in dict(BYTES=2000000, EXPANDED_BYTES=12000000, ROWS=15000,
                            COLUMNS=150, CELLS=100000).items():
        os.environ["ANALYST_MAX_" + name] = str(limit)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.gate = HeavyGate()
    register_product_routes(app, DenyAnonymous())
    lock = asyncio.Lock()
    questions = deque(maxlen=100)
    table = url + "/rest/v1/bobi_workspaces"

    async def process(request, call_next, client, owner):
        query = {"owner": "eq." + owner}
        result = await client.get(table, params=query)
        result.raise_for_status()
        rows = result.json()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if rows:
                await run_in_threadpool(unpack, root, cipher, owner, rows[0]["payload"])
            engine = await run_in_threadpool(AnalysisEngine, root)
            try:
                engine.db.execute("SET threads=1")
                engine.db.execute("SET memory_limit='96MB'")
                request.state.verified_owner = owner
                request.state.workspace = ProductService(engine, ProjectStore(root))
                response = await call_next(request)
            finally:
                await run_in_threadpool(engine.close)
            if request.method in ("POST", "DELETE") and response.status_code < 400:
                data = await run_in_threadpool(pack, root, cipher, owner)
                if len(data) > 12000000:
                    return error(413, "Workspace full. Delete an older project or use a smaller file.")
                body = {"payload": data, "revision": str(uuid.uuid4())}
                if rows:
                    query["revision"] = "eq." + rows[0]["revision"]
                    saved = await client.patch(table, params=query, json=body,
                                               headers={"Prefer": "return=representation"})
                    if saved.is_success and not saved.json():
                        return error(409, "Project changed. Reload and retry.")
                else:
                    saved = await client.post(table, json={**body, "owner": owner})
                saved.raise_for_status()
            return response

    @app.middleware("http")
    async def accounts(request, call_next):
        path = request.url.path
        if path == "/api/v1/health":
            return await call_next(request)
        if not path.startswith("/api/v1/projects"):
            return error(404, "Not found.")
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer ") or len(auth) > 8192:
            return error(401, "Sign in first.")
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 8 or int(length) > 2100000:
                return error(413, "Please upload a file under 2 MB.")
        try:
            async with httpx.AsyncClient(headers={"apikey": public, "Authorization": auth},
                                         timeout=30) as client:
                user = await client.get(url + "/auth/v1/user")
                if user.status_code in (400, 401, 403):
                    return error(401, "Sign in again.")
                user.raise_for_status()
                profile = user.json()
                if not profile.get("email_confirmed_at") or profile.get("is_anonymous"):
                    return error(403, "Confirm your email before using BOBI.")
                owner = str(uuid.UUID(profile["id"]))
                if path.endswith("/chat") and request.method == "POST":
                    now = time.monotonic()
                    while questions and now - questions[0][0] > 3600:
                        questions.popleft()
                    if len(questions) >= 100 or sum(who == owner for _, who in questions) >= 10:
                        return error(429, "Hourly question limit reached. Try again later.")
                    questions.append((now, owner))
                try:
                    await asyncio.wait_for(lock.acquire(), timeout=20)
                except asyncio.TimeoutError:
                    return error(429, "The server is busy. Please retry shortly.")
                try:
                    return await process(request, call_next, client, owner)
                finally:
                    lock.release()
        except httpx.HTTPError:
            return error(503, "Workspace service unavailable. Please retry shortly.")

    app.add_middleware(CORSMiddleware, allow_origins=[os.environ["ANALYST_CORS_ORIGINS"]],
                       allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-Review-Intent"])
    return app
