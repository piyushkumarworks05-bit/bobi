"""HTTP endpoints for the briefing."""

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from pathlib import Path

from . import report, service


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfirmBody(Body):
    actor: str = Field(min_length=1, max_length=80)
    confirmed: StrictBool = False
    context: dict
    mapping: dict
    approve_versions: StrictBool = False


class RunBody(Body):
    actor: str = Field(min_length=1, max_length=80)


def register_consult_routes(app):
    def engine(request):
        return request.app.state.engine

    @app.get("/briefing.js")
    def briefing_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "briefing.js", media_type="text/javascript"
        )

    @app.get("/sources.js")
    def sources_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "sources.js", media_type="text/javascript"
        )

    @app.get("/api/analysis/projects/{project}/briefing/setup")
    def setup(project: str, request: Request):
        return service.suggest_setup(engine(request), project)

    @app.post("/api/analysis/projects/{project}/briefing/confirm")
    def confirm(project: str, body: ConfirmBody, request: Request):
        return service.confirm_setup(
            engine(request),
            project,
            body.actor,
            body.confirmed,
            body.context,
            body.mapping,
            body.approve_versions,
        )

    @app.post("/api/analysis/projects/{project}/briefing/run")
    def run(project: str, body: RunBody, request: Request):
        return service.run_briefing(engine(request), project, body.actor)

    @app.post("/api/analysis/projects/{project}/briefing/narrative")
    def narrative(project: str, body: RunBody, request: Request):
        factory = getattr(request.app.state, "analysis_provider_factory", None)
        if factory is None:
            from ..analysis.providers import default_provider

            provider = default_provider()
        else:
            provider = factory()
        return service.write_narrative(engine(request), project, body.actor, provider)

    @app.get("/api/analysis/projects/{project}/briefing")
    def latest(project: str, request: Request):
        return service.latest_briefing(engine(request), project, required=False)

    @app.get("/api/analysis/projects/{project}/briefing/report.html", response_class=HTMLResponse)
    def report_html(project: str, request: Request):
        return HTMLResponse(report.html_report(service.latest_briefing(engine(request), project)))

    @app.get("/api/analysis/projects/{project}/briefing/report.pdf")
    def report_pdf(project: str, request: Request):
        data = report.pdf_report(service.latest_briefing(engine(request), project))
        return Response(
            data,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="business-briefing.pdf"'},
        )
