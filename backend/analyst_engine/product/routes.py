"""/api/v1: the product API the BOBI frontend calls. Errors are always {"error": "..."}."""

import json

from fastapi import FastAPI, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..ingestion import Limits
from .auth import LOCAL_OWNER, Unauthorized
from .service import ApiFailure, ProductService

PREFIX = "/api/v1"


async def _body(request, fields):
    """Parse a JSON body by hand so every validation failure reads as one plain sentence."""
    try:
        raw = await request.body()
        data = json.loads(raw or b"{}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiFailure(422, "The request body must be JSON.") from exc
    if not isinstance(data, dict):
        raise ApiFailure(422, "The request body must be a JSON object.")
    unknown = set(data) - set(fields)
    if unknown:
        raise ApiFailure(422, f"Unexpected field: {sorted(unknown)[0]}.")
    out = {}
    for name, (kind, required) in fields.items():
        if name not in data:
            if required:
                raise ApiFailure(422, f"Missing field: {name}.")
            continue
        value = data[name]
        if kind == "text":
            if not isinstance(value, str):
                raise ApiFailure(422, f"{name} must be text.")
            value = value.strip()
            if required and not value:
                raise ApiFailure(422, f"Please fill in {name.replace('_', ' ')}.")
            if len(value) > 2000:
                raise ApiFailure(422, f"{name} is too long.")
        elif kind == "option":
            if value is not None and not isinstance(value, str):
                raise ApiFailure(422, "option_id must be text or null.")
        elif kind == "bool":
            if not isinstance(value, bool):
                raise ApiFailure(422, f"{name} must be true or false.")
        out[name] = value
    return out


def register_product_routes(app: FastAPI, verifier):
    def service(request) -> ProductService:
        return ProductService(request.app.state.engine, request.app.state.projects)

    def owner(request) -> str:
        if verifier is None:
            return LOCAL_OWNER
        return verifier.owner(request.headers.get("authorization"))

    @app.exception_handler(ApiFailure)
    async def api_failure(request, exc):
        return JSONResponse({"error": exc.message}, status_code=exc.status)

    @app.exception_handler(Unauthorized)
    async def unauthorized(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=401, headers={"WWW-Authenticate": "Bearer"})

    async def call(request, fn, *args):
        """Run fn(*args, owner) off the event loop: the engine and the token check both block."""
        who = await run_in_threadpool(owner, request)
        return await run_in_threadpool(fn, *args, who)

    @app.get(PREFIX + "/health")
    def health():
        return {"status": "ok"}

    @app.get(PREFIX + "/projects")
    async def list_projects(request: Request):
        return await call(request, service(request).list)

    @app.post(PREFIX + "/projects")
    async def create_project(request: Request):
        who = await run_in_threadpool(owner, request)
        body = await _body(request, {"name": ("text", True), "business_type": ("text", False),
                                     "goal": ("text", False)})
        return await run_in_threadpool(
            service(request).create, who, body["name"], body.get("business_type", ""), body.get("goal", ""))

    @app.post(PREFIX + "/projects/{project_id}/files")
    async def upload(project_id: str, request: Request):
        who = await run_in_threadpool(owner, request)
        try:
            form = await request.form()
        except Exception as exc:  # malformed multipart
            raise ApiFailure(422, "Send the file as multipart form data in a field named file.") from exc
        file = form.get("file")
        if not isinstance(file, UploadFile) and not hasattr(file, "read"):
            raise ApiFailure(422, "Choose a file to upload.")
        limit = Limits().max_bytes
        try:
            data = await file.read(limit + 1)
        finally:
            await file.close()
        if len(data) > limit:
            raise ApiFailure(413, "This file is larger than 25 MB. Upload a smaller file.")
        if not data:
            raise ApiFailure(422, "This file is empty.")
        name = (getattr(file, "filename", None) or "upload").replace("\\", "/").rsplit("/", 1)[-1][:200]
        return await run_in_threadpool(service(request).upload, project_id, who, data, name)

    @app.get(PREFIX + "/projects/{project_id}/status")
    async def status(project_id: str, request: Request):
        return await call(request, service(request).status, project_id)

    @app.get(PREFIX + "/projects/{project_id}/questions")
    async def questions(project_id: str, request: Request):
        return await call(request, service(request).questions, project_id)

    @app.post(PREFIX + "/projects/{project_id}/questions/{qid}/answer")
    async def answer(project_id: str, qid: str, request: Request):
        who = await run_in_threadpool(owner, request)
        body = await _body(request, {"option_id": ("option", True), "apply_to_similar": ("bool", False)})
        return await run_in_threadpool(
            service(request).answer, project_id, who, qid, body["option_id"], body.get("apply_to_similar", False))

    @app.post(PREFIX + "/projects/{project_id}/confirm")
    async def confirm(project_id: str, request: Request):
        return await call(request, service(request).confirm, project_id)

    @app.get(PREFIX + "/projects/{project_id}/changes")
    async def changes(project_id: str, request: Request):
        return await call(request, service(request).changes, project_id)

    @app.post(PREFIX + "/projects/{project_id}/changes/{change_id}/undo")
    async def undo(project_id: str, change_id: str, request: Request):
        who = await run_in_threadpool(owner, request)
        return await run_in_threadpool(service(request).undo, project_id, who, change_id)

    @app.get(PREFIX + "/projects/{project_id}/insights")
    async def insights(project_id: str, request: Request):
        return await call(request, service(request).insights, project_id)

    @app.get(PREFIX + "/projects/{project_id}/dashboard")
    async def dashboard(project_id: str, request: Request):
        return await call(request, service(request).dashboard, project_id)

    @app.get(PREFIX + "/projects/{project_id}/evidence/{item}")
    async def evidence(project_id: str, item: str, request: Request):
        who = await run_in_threadpool(owner, request)
        return await run_in_threadpool(service(request).evidence, project_id, who, item)

    @app.post(PREFIX + "/projects/{project_id}/chat")
    async def chat(project_id: str, request: Request):
        who = await run_in_threadpool(owner, request)
        body = await _body(request, {"message": ("text", True)})
        return await run_in_threadpool(service(request).chat, project_id, who, body["message"])
