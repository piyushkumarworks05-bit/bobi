"""HTTP endpoints for the briefing."""

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from pathlib import Path

from ..errors import EngineError
from . import converse_service, experiment, experiment_service, investigate, patterns_service, relationships, relationships_service, report, review, service


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfirmBody(Body):
    actor: str = Field(min_length=1, max_length=80)
    confirmed: StrictBool = False
    context: dict
    mapping: dict
    approve_versions: StrictBool = False


class ExperimentBody(Body):
    actor: str = Field(min_length=1, max_length=80)
    confirmed: StrictBool = False
    approve_versions: StrictBool = False
    config: dict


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

    @app.get("/experiment.js")
    def experiment_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "experiment.js", media_type="text/javascript"
        )

    @app.post("/api/analysis/projects/{project}/chat")
    def chat_ask(project: str, body: dict, request: Request):
        return converse_service.chat(
            engine(request), project, str(body.get("actor", "")) or "reviewer", str(body.get("message", ""))
        )

    @app.get("/api/analysis/projects/{project}/chat")
    def chat_history(project: str, request: Request):
        return converse_service.history(engine(request), project)

    @app.post("/api/analysis/projects/{project}/chat/clear")
    def chat_clear(project: str, body: dict, request: Request):
        return converse_service.clear(
            engine(request), project, str(body.get("actor", "")) or "reviewer"
        )

    @app.get("/chat.js")
    def chat_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "chat.js", media_type="text/javascript"
        )

    @app.get("/patterns.js")
    def patterns_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "patterns.js", media_type="text/javascript"
        )

    @app.get("/clean.js")
    def clean_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "clean.js", media_type="text/javascript"
        )

    @app.get("/stats.js")
    def stats_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "stats.js", media_type="text/javascript"
        )

    @app.get("/tools.js")
    def tools_script():
        return FileResponse(
            Path(__file__).parents[1] / "static" / "tools.js", media_type="text/javascript"
        )

    @app.get("/api/analysis/projects/{project}/experiment/setup")
    def experiment_setup(project: str, request: Request):
        return experiment_service.suggest(engine(request), project)

    @app.post("/api/analysis/projects/{project}/experiment/run")
    def experiment_run(project: str, body: ExperimentBody, request: Request):
        return experiment_service.run(engine(request), project, body.actor, body.confirmed, body.config, body.approve_versions)

    @app.post("/api/analysis/projects/{project}/funnel/run")
    def funnel_run(project: str, body: ExperimentBody, request: Request):
        return investigate.run_funnel(engine(request), project, body.actor, body.confirmed, body.config, body.approve_versions)

    @app.get("/api/analysis/projects/{project}/funnel")
    def funnel_latest(project: str, request: Request):
        return investigate.latest_funnel(engine(request), project)

    @app.get("/api/analysis/projects/{project}/funnel/report.html", response_class=HTMLResponse)
    def funnel_report(project: str, request: Request):
        data = investigate.latest_funnel(engine(request), project)
        if data.get("exists") is False:
            raise EngineError("Run the funnel first.")
        return HTMLResponse(investigate.funnel_report(data))

    @app.put("/api/analysis/projects/{project}/events")
    def events_put(project: str, body: dict, request: Request):
        return investigate.save_events(engine(request), project, str(body.get("actor", "")) or "reviewer", {"events": body.get("events", [])})

    @app.get("/api/analysis/projects/{project}/events")
    def events_get(project: str, request: Request):
        return investigate.get_events(engine(request), project)

    @app.get("/api/analysis/projects/{project}/investigation")
    def investigation(project: str, request: Request):
        return investigate.investigate(engine(request), project)

    @app.post("/api/analysis/projects/{project}/briefing/patterns")
    def patterns_run(project: str, body: dict, request: Request):
        return patterns_service.run(engine(request), project, str(body.get("actor", "")) or "reviewer")

    @app.get("/api/analysis/projects/{project}/briefing/patterns")
    def patterns_get(project: str, request: Request):
        return patterns_service.latest(engine(request), project)

    @app.get("/api/analysis/projects/{project}/briefing/review")
    def review_status(project: str, request: Request):
        return review.status(engine(request), project)

    @app.post("/api/analysis/projects/{project}/briefing/review/request")
    def review_request(project: str, body: dict, request: Request):
        return review.request(engine(request), project, body.get("actor"), body.get("note", ""))

    @app.post("/api/analysis/projects/{project}/briefing/review/decision")
    def review_decision(project: str, body: dict, request: Request):
        return review.decide(engine(request), project, body.get("actor"), body.get("approve"), body.get("note", ""))

    @app.get("/api/analysis/projects/{project}/stats/setup")
    def stats_setup(project: str, request: Request):
        return relationships_service.suggest(engine(request), project)

    @app.post("/api/analysis/projects/{project}/stats/run")
    def stats_run(project: str, body: dict, request: Request):
        return relationships_service.run(
            engine(request), project, body.get("actor"), body.get("confirmed"), body.get("mode"),
            body.get("config") or {}, body.get("approve_versions") is True,
        )

    @app.get("/api/analysis/projects/{project}/stats/{mode}")
    def stats_latest(project: str, mode: str, request: Request):
        return relationships_service.latest(engine(request), project, mode, required=False)

    @app.get("/api/analysis/projects/{project}/stats/{mode}/report.html", response_class=HTMLResponse)
    def stats_report(project: str, mode: str, request: Request):
        return HTMLResponse(relationships.html_report(relationships_service.latest(engine(request), project, mode)))

    @app.get("/api/analysis/projects/{project}/experiment")
    def experiment_latest(project: str, request: Request):
        return experiment_service.latest(engine(request), project, required=False)

    @app.get("/api/analysis/projects/{project}/experiment/report.html", response_class=HTMLResponse)
    def experiment_report(project: str, request: Request):
        return HTMLResponse(experiment.html_report(experiment_service.latest(engine(request), project)))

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
