"""Local review and verified analysis API; no authentication or public deployment."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .errors import ClarificationRequired, Conflict, EngineError
from .ingestion import ImportOptions, Limits
from .analysis import AnalysisEngine as Engine
from .analysis.routes import register_analysis_routes
from .analysis.investigation_routes import register_investigation_routes
from .checks import CheckConfig
from .presentation.routes import register_presentation_routes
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


def create_app(directory="data", verifier=None):
    """`verifier` checks /api/v1 session tokens; by default it is read from ANALYST_AUTH_ISSUER."""
    verifier = verifier if verifier is not None else verifier_from_env()
    origins = configured_origins()

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = Engine(directory)
        app.state.projects = ProjectStore(directory)
        saved = app.state.engine.db.execute(
            "SELECT payload FROM analysis_records WHERE id=? AND kind=?",
            ["pilot-settings", "settings"],
        ).fetchone()
        if saved:
            import json
            from .analysis.contracts import AnalysisConfig

            app.state.engine.analysis_config = AnalysisConfig.model_validate(
                json.loads(saved[0])["config"]
            )
        yield
        app.state.engine.close()

    app = FastAPI(
        title="Review-first analyst · Modules 1–8", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver", "[::1]"]
    )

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
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    if origins:
        # Added last so it is the outermost layer: preflights are answered before the guards.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Review-Intent"],
            max_age=600,
        )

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
        limit = Limits().max_bytes
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise EngineError("File exceeds the 25 MB upload limit.")
        try:
            return request.app.state.engine.ingest(
                data, file.filename or "upload", ImportOptions(**parsed.model_dump())
            )
        finally:
            await file.close()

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

    register_analysis_routes(app)
    register_investigation_routes(app)
    register_presentation_routes(app)
    register_product_routes(app, verifier)
    return app
