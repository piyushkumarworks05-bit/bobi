"""Investigation endpoints under the existing local review API protections."""

from pathlib import Path
from typing import Literal
from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import StrictBool
from .routes import Body, SpecBody, ReplayBody


class StepBody(Body):
    step: Literal[
        "define",
        "noise_pause",
        "decompose",
        "locate",
        "data_quality",
        "context",
        "hypotheses",
        "present",
    ]
    actor: str
    acknowledge: StrictBool = False
    override: StrictBool = False


def register_investigation_routes(app):
    @app.get("/module7.js")
    def module7_script():
        path = Path(__file__).parents[1] / "static" / "module7.js"
        return FileResponse(path, media_type="text/javascript")

    @app.post("/api/analysis/questions/{question}/investigations")
    def start(question: str, body: SpecBody, request: Request):
        return request.app.state.engine.start_investigation(question, body.spec, body.actor)

    @app.get("/api/analysis/investigations/{record}")
    def fetch(record: str, request: Request):
        return request.app.state.engine.investigation(record)

    @app.post("/api/analysis/investigations/{record}/annotations")
    def annotate(record: str, body: SpecBody, request: Request):
        return request.app.state.engine.investigation_annotation(record, body.spec, body.actor)

    @app.post("/api/analysis/investigations/{record}/steps")
    def run(record: str, body: StepBody, request: Request):
        factory = getattr(request.app.state, "analysis_provider_factory", None)
        return request.app.state.engine.run_investigation_step(
            record,
            body.step,
            body.actor,
            acknowledge=body.acknowledge,
            override=body.override,
            provider=factory() if factory else None,
        )

    @app.post("/api/analysis/investigations/{record}/replay")
    def replay(record: str, body: ReplayBody, request: Request):
        return request.app.state.engine.replay_investigation(record, body.actor)
