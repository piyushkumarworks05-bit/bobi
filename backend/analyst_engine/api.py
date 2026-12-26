"""Local review and verified analysis API; no authentication or public deployment."""

import contextvars
import logging
import hashlib
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .accounts import SESSION_SECONDS, AccountStore
from .gate import Busy, HeavyGate, is_heavy
from . import __version__, ops
from .errors import ClarificationRequired, Conflict, EngineError
from .ingestion import ImportOptions, Limits
from .analysis import AnalysisEngine as Engine
from .analysis.routes import register_analysis_routes
from .analysis.investigation_routes import register_investigation_routes
from .checks import CheckConfig
from .presentation.routes import register_presentation_routes
from .consult.routes import register_consult_routes
from .product.auth import configured_origins, verifier_from_env
from .product.routes import register_product_routes
from .product.store import ProjectStore


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposalInput(StrictModel):
    base_version: str
    steps: list[dict] = Field(min_length=1, max_length=50)


class DecisionInput(StrictModel):
    decision: str
    actor: str = Field(min_length=1)
    confirmed: StrictBool = False


class RestoreInput(StrictModel):
    base_version: str
    target_version: str
    actor: str
    reason: str
    confirmed: StrictBool = False


class ParseOptions(StrictModel):
    encoding: str | None = None
    delimiter: str | None = None
    header: StrictBool | None = None
    header_row: StrictInt = Field(default=1, ge=1)
    sheets: list[str] | None = None
    record_path: str = ""


class ChecksInput(StrictModel):
    config: dict = Field(default_factory=dict)
    version: str | None = None


class FindingAnswerInput(StrictModel):
    run_id: str
    option_id: str
    actor: str
    parameters: dict = Field(default_factory=dict)
    note: str = ""
    reusable: StrictBool = True


SESSION_COOKIE = "analyst_session"
_current_user = contextvars.ContextVar("analyst_current_user", default=None)


class ImportUrlInput(StrictModel):
    url: str = Field(max_length=2000)
    options: dict = Field(default_factory=dict)
    remember: bool = False


class ReplaceTableInput(StrictModel):
    dataset_id: str
    actor: str = Field(min_length=1, max_length=80)
    confirmed: bool = False


class LoginInput(StrictModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


def _open_engine(path):
    """Open an engine and restore its saved analysis settings."""
    engine = Engine(path)
    saved = engine.db.execute(
        "SELECT payload FROM analysis_records WHERE id=? AND kind=?",
        ["pilot-settings", "settings"],
    ).fetchone()
    if saved:
        import json
        from .analysis.contracts import AnalysisConfig

        engine.analysis_config = AnalysisConfig.model_validate(json.loads(saved[0])["config"])
    return engine


class EngineRouter:
    """Stands in for ``app.state.engine`` in login mode: each call goes to the signed-in user's
    own engine, so every route keeps working unchanged and no route can reach another user's data.
    """

    def __init__(self, accounts):
        object.__setattr__(self, "_accounts", accounts)
        object.__setattr__(self, "_engines", {})
        object.__setattr__(self, "_guard", threading.Lock())

    def _engine(self):
        user = _current_user.get()
        if user is None:
            raise EngineError("Sign in required.")
        with self._guard:
            if user["id"] not in self._engines:
                self._engines[user["id"]] = _open_engine(self._accounts.data_dir(user["id"]))
            return self._engines[user["id"]]

    def __getattr__(self, name):
        return getattr(self._engine(), name)

    def __setattr__(self, name, value):
        setattr(self._engine(), name, value)

    def close(self):
        with self._guard:
            for engine in self._engines.values():
                engine.close()
            self._engines.clear()


def create_app(directory="data", require_login=None, verifier=None):
    """`verifier` checks /api/v1 session tokens; by default it is read from ANALYST_AUTH_ISSUER."""
    verifier = verifier if verifier is not None else verifier_from_env()
    origins = configured_origins()
    if require_login is None:
        require_login = os.getenv("ANALYST_REQUIRE_LOGIN", "").strip().lower() in (
            "1",
            "true",
            "yes",
        )

    @asynccontextmanager
    async def lifespan(app):
        ops.configure_logging()
        app.state.data_lock = ops.DataLock(directory).acquire()
        if require_login:
            app.state.accounts = AccountStore(directory)
            app.state.engine = EngineRouter(app.state.accounts)
        else:
            app.state.accounts = None
            app.state.engine = _open_engine(directory)
        app.state.projects = ProjectStore(directory)
        try:
            yield
        finally:
            app.state.engine.close()
            if app.state.accounts:
                app.state.accounts.close()
            app.state.data_lock.release()

    app = FastAPI(
        title="Review-first analyst Â· Modules 1â€“8", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    hosts = ["localhost", "127.0.0.1", "testserver", "[::1]"]
    hosts += [h.strip() for h in os.getenv("ANALYST_ALLOWED_HOSTS", "").split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    def _secure_cookie(request):
        return os.getenv("ANALYST_COOKIE_SECURE", "") == "1" or request.url.scheme == "https"

    gate = HeavyGate()
    app.state.gate = gate

    @app.middleware("http")
    async def heavy_gate(request: Request, call_next):
        if not is_heavy(request.method, request.url.path):
            return await call_next(request)
        who = request.cookies.get(SESSION_COOKIE) or (request.client.host if request.client else "")
        who = hashlib.sha256(who.encode()).hexdigest()[:16]
        manager = gate.slot(who)
        try:
            await run_in_threadpool(manager.__enter__)
        except Busy as exc:
            return JSONResponse(
                {"error": str(exc), "busy": True},
                status_code=429,
                headers={"Retry-After": str(exc.retry_after)},
            )
        try:
            return await call_next(request)
        finally:
            manager.__exit__(None, None, None)

    if require_login:

        @app.middleware("http")
        async def require_session(request: Request, call_next):
            path = request.url.path
            if (
                path in ("/", "/healthz", "/readyz")
                or path.endswith(".js")
                or path.startswith("/api/auth/")
            ):
                return await call_next(request)
            user = request.app.state.accounts.resolve(request.cookies.get(SESSION_COOKIE))
            if user is None:
                return JSONResponse(
                    {"error": "Sign in required.", "login_required": True}, status_code=401
                )
            marker = _current_user.set(user)
            try:
                return await call_next(request)
            finally:
                _current_user.reset(marker)

    @app.middleware("http")
    async def local_mutations(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("x-review-intent") != "local-review":
                return JSONResponse(
                    {"error": "Use the local review client or X-Review-Intent header."},
                    status_code=403,
                )
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/") and origin not in origins:
                return JSONResponse({"error": "Cross-origin writes are disabled."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if _secure_cookie(request):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.middleware("http")
    async def access_and_errors(request: Request, call_next):
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if 8 <= len(supplied) <= 64 and supplied.isalnum() else uuid.uuid4().hex[:16]
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - last line of defence; details go to the log only
            ops.app_log.exception("unhandled error request_id=%s path=%s", rid, request.url.path)
            response = JSONResponse(
                {
                    "error": "Something went wrong on our side. Try again; if it keeps "
                    "happening, quote this request id.",
                    "request_id": rid,
                },
                status_code=500,
            )
        response.headers["X-Request-ID"] = rid
        if request.url.path not in ("/healthz", "/readyz"):
            cookie = request.cookies.get(SESSION_COOKIE)
            ops.log_line(
                ops.access_log,
                logging.INFO,
                id=rid,
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                ms=round((time.monotonic() - started) * 1000),
                who=hashlib.sha256(cookie.encode()).hexdigest()[:10] if cookie else None,
            )
        return response

    if origins:
        # Added last so it is the outermost layer: preflights are answered before the guards,
        # and the generic 500 above still carries the CORS header the app needs to read it.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Review-Intent"],
            max_age=600,
        )

    @app.get("/healthz")
    def healthz():
        return {"status": "alive", "version": __version__}

    @app.get("/readyz")
    def readyz(request: Request):
        def probe():
            if require_login:
                request.app.state.accounts.list_users()
            else:
                request.app.state.engine.list_datasets()

        ok, body = ops.readiness(directory, probe, request.app.state.gate, __version__)
        return JSONResponse(body, status_code=200 if ok else 503)

    @app.exception_handler(EngineError)
    async def engine_error(request, exc):
        status = 409 if isinstance(exc, Conflict) else 422
        return JSONResponse(
            {
                "error": str(exc),
                "details": exc.details,
                "clarification_required": isinstance(exc, ClarificationRequired),
            },
            status_code=status,
        )

    @app.get("/")
    def index():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @app.get("/api/datasets")
    def datasets(request: Request):
        return request.app.state.engine.list_datasets()

    @app.get("/module4.js")
    def module4_script():
        return FileResponse(
            Path(__file__).parent / "static" / "module4.js", media_type="text/javascript"
        )

    @app.post("/api/import")
    async def upload(request: Request, file: UploadFile = File(...), options: str = Form("{}")):
        try:
            parsed = ParseOptions.model_validate_json(options)
        except ValueError as exc:
            raise EngineError("Invalid import options.", details={"validation": str(exc)}) from exc
        limit = Limits.from_env().max_bytes
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise EngineError(
                f"File exceeds the {limit // 1_000_000} MB upload limit "
                "(raise it with ANALYST_MAX_BYTES)."
            )
        try:
            return await run_in_threadpool(
                request.app.state.engine.ingest,
                data,
                file.filename or "upload",
                ImportOptions(**parsed.model_dump()),
                True,  # require_rows: refuse files with no data rows
            )
        finally:
            await file.close()

    @app.post("/api/import-url")
    async def import_from_link(request: Request, body: ImportUrlInput):
        from . import sources

        try:
            parsed = ParseOptions.model_validate(body.options)
        except ValueError as exc:
            raise EngineError("Invalid import options.", details={"validation": str(exc)}) from exc
        return await run_in_threadpool(
            sources.import_url,
            request.app.state.engine,
            body.url,
            ImportOptions(**parsed.model_dump()),
            body.remember,
        )

    @app.get("/api/db/connections")
    def db_connections():
        from . import dbsource

        return {"connections": dbsource.connections()}

    @app.get("/api/db/{name}/tables")
    async def db_tables(name: str):
        from . import dbsource

        return {"tables": await run_in_threadpool(dbsource.tables, name)}

    @app.post("/api/db/import")
    async def db_import(request: Request, body: dict):
        from . import dbsource

        return await run_in_threadpool(
            dbsource.import_table,
            request.app.state.engine,
            str(body.get("connection", "")),
            str(body.get("schema", "")),
            str(body.get("table", "")),
            ImportOptions(header=True),
            bool(body.get("remember", False)),
        )

    @app.post("/api/datasets/{dataset}/refresh")
    async def refresh_from_link(dataset: str, request: Request):
        from . import sources

        return await run_in_threadpool(sources.refresh, request.app.state.engine, dataset)

    @app.put("/api/watches")
    def watch_set(body: dict, request: Request):
        from . import watch

        return watch.set_watch(request.app.state.engine, body)

    @app.get("/api/watches")
    def watch_list(request: Request):
        from . import watch

        return {"watches": watch.list_watches(request.app.state.engine)}

    @app.post("/api/watches/{origin}/stop")
    def watch_stop(origin: str, body: dict, request: Request):
        from . import watch

        return watch.stop_watch(request.app.state.engine, origin, str(body.get("actor", "")))

    @app.post("/api/watches/run-due")
    async def watch_run_due(request: Request):
        from . import watch

        return await run_in_threadpool(watch.run_due, request.app.state.engine)

    @app.get("/api/alerts")
    def alerts_list(request: Request, all: bool = False):
        from . import watch

        return {"alerts": watch.list_alerts(request.app.state.engine, open_only=not all)}

    @app.post("/api/alerts/{alert_id}/acknowledge")
    def alert_ack(alert_id: str, body: dict, request: Request):
        from . import watch

        return watch.acknowledge(request.app.state.engine, alert_id, body.get("actor"))

    @app.post("/api/analysis/projects/{project}/tables/{alias}/replace")
    def replace_project_table(project: str, alias: str, body: ReplaceTableInput, request: Request):
        from . import sources

        return sources.replace_table(
            request.app.state.engine, project, alias, body.dataset_id, body.actor, body.confirmed
        )

    @app.get("/api/datasets/{dataset}/profile")
    def get_profile(dataset: str, request: Request, version: str | None = None):
        return request.app.state.engine.report(dataset, version)

    @app.get("/api/datasets/{dataset}/rows")
    def get_rows(
        dataset: str,
        request: Request,
        version: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=1000),
        row_id: list[str] | None = Query(None),
    ):
        return request.app.state.engine.rows(dataset, version, offset, limit, row_id)

    @app.get("/api/datasets/{dataset}/original")
    def original(dataset: str, request: Request):
        path, filename = request.app.state.engine.original(dataset)
        return FileResponse(path, filename=filename, media_type="application/octet-stream")

    @app.get("/api/datasets/{dataset}/audit")
    def audit(dataset: str, request: Request):
        return request.app.state.engine.history(dataset)

    @app.get("/api/datasets/{dataset}/audit.json")
    def audit_download(dataset: str, request: Request):
        # JSON preserves formula-looking strings as data; no unsafe CSV export.
        return JSONResponse(
            request.app.state.engine.history(dataset),
            headers={"Content-Disposition": f'attachment; filename="audit-{dataset}.json"'},
        )

    @app.post("/api/datasets/{dataset}/proposals")
    def propose(dataset: str, body: ProposalInput, request: Request):
        return request.app.state.engine.propose(dataset, body.base_version, body.steps)

    @app.get("/api/datasets/{dataset}/autoclean")
    def autoclean_plan(dataset: str, request: Request, day_first: bool = True):
        from . import autoclean

        engine = request.app.state.engine
        with engine.lock:
            version = engine._dataset(dataset)["current_version"]
            table, _ = engine._load(dataset, version)
            out = autoclean.plan(table, day_first)
        out.update(dataset_id=dataset, base_version=version)
        for item in out["items"]:
            item.pop("phase", None)
        return out

    @app.post("/api/datasets/{dataset}/autoclean/steps")
    def autoclean_steps(dataset: str, body: dict, request: Request):
        from . import autoclean

        engine = request.app.state.engine
        ids = body.get("item_ids")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise EngineError("Send the list of cleaning items to apply.")
        with engine.lock:
            version = engine._dataset(dataset)["current_version"]
            if body.get("base_version") not in (None, version):
                raise EngineError("The data changed since this list was made. Reload the list.")
            table, _ = engine._load(dataset, version)
            steps = autoclean.steps_for(table, ids, body.get("day_first", True) is not False)
        return {"dataset_id": dataset, "base_version": version, "steps": steps}

    @app.get("/api/proposals/{proposal}")
    def proposal(proposal: str, request: Request):
        return request.app.state.engine.proposal(proposal)

    @app.post("/api/proposals/{proposal}/decision")
    def decide(proposal: str, body: DecisionInput, request: Request):
        return request.app.state.engine.decide(
            proposal, body.decision, body.actor, confirmed=body.confirmed
        )

    @app.post("/api/datasets/{dataset}/restore")
    def restore(dataset: str, body: RestoreInput, request: Request):
        return request.app.state.engine.restore(
            dataset,
            body.target_version,
            body.base_version,
            body.actor,
            body.reason,
            confirmed=body.confirmed,
        )

    @app.get("/api/datasets/{dataset}/findings")
    def findings(
        dataset: str,
        request: Request,
        reference_date: str | None = None,
        question_cap: int = Query(15, ge=1, le=1000),
        version: str | None = None,
    ):
        settings = {"question_cap": question_cap}
        if reference_date is not None:
            settings["reference_date"] = reference_date
        return request.app.state.engine.checks(dataset, CheckConfig(**settings), version)

    @app.post("/api/datasets/{dataset}/checks")
    def configured_checks(dataset: str, body: ChecksInput, request: Request):
        try:
            config = CheckConfig(**body.config)
        except TypeError as exc:
            raise EngineError("Unknown check configuration field.") from exc
        return request.app.state.engine.checks(dataset, config, body.version)

    @app.get("/api/finding-runs/{run}")
    def finding_run(run: str, request: Request):
        return request.app.state.engine.finding_run(run)

    @app.post("/api/datasets/{dataset}/findings/{finding}/answers")
    def answer_finding(dataset: str, finding: str, body: FindingAnswerInput, request: Request):
        return request.app.state.engine.record_answer(
            dataset,
            body.run_id,
            finding,
            body.option_id,
            body.actor,
            body.parameters,
            body.note,
            body.reusable,
        )

    @app.get("/auth.js")
    def auth_script():
        return FileResponse(
            Path(__file__).parent / "static" / "auth.js", media_type="text/javascript"
        )

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        accounts = request.app.state.accounts
        user = accounts.resolve(request.cookies.get(SESSION_COOKIE)) if accounts else None
        return {
            "login_required": accounts is not None,
            "user": user,
            "signup_open": accounts is not None and os.getenv("ANALYST_ALLOW_SIGNUP", "") == "1",
        }

    def _start_session(request, token, user):
        response = JSONResponse({"ok": True, "user": user})
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=_secure_cookie(request),
            path="/",
        )
        return response

    @app.post("/api/auth/login")
    def auth_login(body: LoginInput, request: Request):
        accounts = request.app.state.accounts
        if accounts is None:
            raise EngineError("Login is not enabled on this server.")
        client = request.client.host if request.client else ""
        token, user = accounts.login(body.username, body.password, client)
        return _start_session(request, token, user)

    @app.post("/api/auth/register")
    def auth_register(body: LoginInput, request: Request):
        accounts = request.app.state.accounts
        if accounts is None or os.getenv("ANALYST_ALLOW_SIGNUP", "") != "1":
            return JSONResponse(
                {"error": "Self-service sign-up is off. Ask the operator to create your account."},
                status_code=403,
            )
        accounts.create_user(body.username, body.password)
        client = request.client.host if request.client else ""
        token, user = accounts.login(body.username, body.password, client)
        return _start_session(request, token, user)

    @app.post("/api/auth/logout")
    def auth_logout(request: Request):
        accounts = request.app.state.accounts
        if accounts is not None:
            accounts.logout(request.cookies.get(SESSION_COOKIE))
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    register_analysis_routes(app)
    register_investigation_routes(app)
    register_presentation_routes(app)
    register_consult_routes(app)
    register_product_routes(app, verifier)
    return app
