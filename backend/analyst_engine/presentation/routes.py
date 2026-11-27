"""Local dashboard and offline downloads for a stored investigation."""

from typing import Annotated, Literal

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, Response

from ..errors import Conflict
from .charts import LIMIT, build_charts
from .deck8b import powerpoint
from .pdf8b import pdf_report
from .render import dashboard
from .view import build_view

NUMBER_STYLE = Literal["international", "indian"]
ChartLimit = Annotated[int, Query(ge=4, le=12)]


def _presentation(engine, record, numbering, row_ids, chart_limit):
    view = build_view(engine, record, numbering, row_ids)
    view["chart_limit"] = chart_limit
    view["charts"] = build_charts(view, chart_limit)
    return view


def register_presentation_routes(app):
    @app.get("/investigations/{record}/dashboard", response_class=HTMLResponse)
    def dashboard_page(
        record: str, request: Request, numbering: NUMBER_STYLE = "international",
        row_ids: bool = False, chart_limit: ChartLimit = LIMIT,
    ):
        return dashboard(_presentation(request.app.state.engine, record, numbering, row_ids, chart_limit))

    @app.get("/api/analysis/investigations/{record}/presentation")
    def presentation_view(
        record: str, request: Request, numbering: NUMBER_STYLE = "international",
        row_ids: bool = False, chart_limit: ChartLimit = LIMIT,
    ):
        return _presentation(request.app.state.engine, record, numbering, row_ids, chart_limit)

    @app.get("/api/analysis/investigations/{record}/presentation/{kind}")
    def download(
        record: str, kind: Literal["pdf", "pptx", "gamma"], request: Request,
        numbering: NUMBER_STYLE = "international", row_ids: bool = False, draft: bool = False,
        chart_limit: ChartLimit = LIMIT,
    ):
        for_gamma = kind == "gamma"
        view = _presentation(request.app.state.engine, record, numbering, row_ids and not for_gamma, chart_limit)
        status = view["status"]
        draft_required = status in {"STALE", "BLOCKED"}
        if draft_required and not draft:
            raise Conflict(f"This investigation is {status.lower()}. Request a clearly marked draft to export it.")
        extension = "pdf" if kind == "pdf" else "pptx"
        if extension == "pdf":
            data, media_type = pdf_report(view), "application/pdf"
        else:
            data = powerpoint(view, import_layout=for_gamma)
            media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        stem = f"investigation-{status.lower()}-draft" if draft_required else "investigation-briefing"
        if for_gamma:
            stem += "-gamma"
        return Response(data, media_type=media_type, headers={
            "Content-Disposition": f'attachment; filename="{stem}.{extension}"',
            "X-Investigation-Status": view["status"],
        })
