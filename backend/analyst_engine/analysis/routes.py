"""Local analysis endpoints; share the preparation API's origin and intent protections."""

from pathlib import Path
from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from .contracts import AnalysisConfig


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectBody(Body):
    name: str
    tables: dict[str, str]
    actor: str


class VersionBody(Body):
    table: str
    version: str
    actor: str
    confirmed: StrictBool = False


class SpecBody(Body):
    spec: dict
    actor: str


class ConfirmBody(Body):
    actor: str
    confirmed: StrictBool = False


class AskBody(Body):
    question: str = Field(min_length=1, max_length=8000)
    actor: str


class ExpandBody(Body):
    table: str
    column: str
    actor: str


class ExpandConfirm(ConfirmBody):
    alias: str


class ReplayBody(Body):
    actor: str


class QuickApplyBody(Body):
    actor: str
    confirmed: StrictBool = False
    item_ids: list[str] | None = Field(default=None, max_length=200)
    approve_versions: StrictBool = False


def register_analysis_routes(app):
    def engine(request):
        return request.app.state.engine

    def provider(request):
        factory = getattr(request.app.state, "analysis_provider_factory", None)
        return factory() if factory else None

    @app.get("/pilot.js")
    def pilot_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "pilot.js", media_type="text/javascript"
        )

    @app.get("/api/pilot/readiness")
    def readiness():
        import os
        import sys
        import ctypes.util

        chosen = os.environ.get("ANALYST_PROVIDER", "gemini").strip().lower() or "gemini"
        key_name = "OPENAI_API_KEY" if chosen.startswith("openai") else "GEMINI_API_KEY"
        return {
            "mode": "local_single_user",
            "provider": "openai-compatible" if chosen.startswith("openai") else "gemini",
            "key_configured": bool(os.environ.get(key_name)),
            "live_provider_verified": False,
            "sandbox_platform_available": sys.platform == "linux"
            and bool(ctypes.util.find_library("seccomp")),
            "public_release_ready": False,
        }

    @app.get("/api/analysis/projects/{project}/questions")
    def question_history(project: str, request: Request):
        e = engine(request)
        with e.lock:
            e._get(project, "project")
            records = sorted(
                e._list(project, "question"), key=lambda r: (r["created_at"], r["id"]), reverse=True
            )
            return [
                {k: r.get(k) for k in ("id", "question", "status", "created_at", "cache_used")}
                for r in records[:100]
            ]

    @app.get("/module6.js")
    def broader_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "module6.js", media_type="text/javascript"
        )

    @app.get("/module5.js")
    def script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "module5.js", media_type="text/javascript"
        )

    @app.get("/api/analysis/projects")
    def projects(request: Request):
        return engine(request).projects()

    @app.post("/api/analysis/projects")
    def create(body: ProjectBody, request: Request):
        return engine(request).create_project(body.name, body.tables, body.actor)

    @app.post("/api/analysis/projects/{project}/versions/approve")
    def approve(project: str, body: VersionBody, request: Request):
        return engine(request).approve_analysis_version(
            project, body.table, body.version, body.actor, body.confirmed
        )

    @app.get("/api/analysis/projects/{project}/definitions")
    def definitions(project: str, request: Request):
        return engine(request).definitions(project)

    @app.get("/quick.js")
    def quick_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "quick.js", media_type="text/javascript"
        )

    @app.get("/api/analysis/projects/{project}/quick-start")
    def quick_suggestions(project: str, request: Request):
        from .quick import suggest

        return suggest(engine(request), project)

    @app.post("/api/analysis/projects/{project}/quick-start/apply")
    def quick_apply(project: str, body: QuickApplyBody, request: Request):
        from .quick import apply

        return apply(
            engine(request),
            project,
            body.actor,
            body.confirmed,
            body.item_ids,
            body.approve_versions,
        )

    @app.get("/api/analysis/definitions/{record}")
    def definition(record: str, request: Request):
        value = engine(request)._get(record)
        if value["kind"] not in ("metric", "join", "broad_definition"):
            from ..errors import EngineError

            raise EngineError("Definition not found.")
        return value

    @app.post("/api/analysis/projects/{project}/metrics")
    def propose_metric(project: str, body: SpecBody, request: Request):
        return engine(request).propose_definition(project, body.spec, body.actor)

    @app.post("/api/analysis/projects/{project}/broader-definitions")
    def propose_broader(project: str, body: SpecBody, request: Request):
        return engine(request).propose_broad_definition(project, body.spec, body.actor)

    @app.post("/api/analysis/projects/{project}/joins")
    def propose_join(project: str, body: SpecBody, request: Request):
        return engine(request).propose_join(project, body.spec, body.actor)

    @app.post("/api/analysis/definitions/{record}/confirm")
    def confirm_definition(record: str, body: ConfirmBody, request: Request):
        return engine(request).confirm_definition(record, body.actor, body.confirmed)

    @app.post("/api/analysis/projects/{project}/ask")
    def ask(project: str, body: AskBody, request: Request):
        return engine(request).ask(project, body.question, body.actor, provider(request))

    @app.post("/api/analysis/questions/{question}/plan")
    def revise(question: str, body: SpecBody, request: Request):
        return engine(request).revise_plan(question, body.spec, body.actor, confirmed=True)

    @app.post("/api/analysis/questions/{question}/execute")
    def execute(question: str, body: ConfirmBody, request: Request):
        return engine(request).execute(question, body.actor, body.confirmed, provider(request))

    @app.post("/api/analysis/questions/{question}/rerun")
    def rerun(question: str, body: ReplayBody, request: Request):
        return engine(request).rerun(question, body.actor)

    @app.get("/api/analysis/questions/{question}")
    def audit(question: str, request: Request):
        return engine(request).analysis_audit(question)

    @app.post("/api/analysis/projects/{project}/expansions")
    def expansion(project: str, body: ExpandBody, request: Request):
        return engine(request).propose_expansion(project, body.table, body.column, body.actor)

    @app.post("/api/analysis/expansions/{expansion}/approve")
    def expand_approve(expansion: str, body: ExpandConfirm, request: Request):
        return engine(request).approve_expansion(expansion, body.alias, body.actor, body.confirmed)

    @app.get("/api/analysis/settings")
    def settings(request: Request):
        return engine(request).analysis_config.model_dump()

    @app.post("/api/analysis/settings")
    def update_settings(body: AnalysisConfig, request: Request):
        with engine(request).lock:
            engine(request)._put("settings", "", {"config": body.model_dump()}, "pilot-settings")
            engine(request).analysis_config = body
        return body.model_dump()
