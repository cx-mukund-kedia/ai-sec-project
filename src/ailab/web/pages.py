"""Course-wide pages: progress map, progress summary (HTML and JSON), glossary.

WHY the summary is generated, never typed: a certificate-style record is only
worth something if every line on it is derived from stored progress. The page,
the JSON download and ``ailab export-progress`` all come from one function,
:func:`ailab.progress.build_progress_summary`.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from ailab.content import load_glossary
from ailab.progress import ProgressSummary, build_progress_summary

PageRenderer = Callable[..., HTMLResponse]


def install_page_routes(app: FastAPI, page: PageRenderer) -> None:
    """Register the progress and glossary pages on ``app``."""
    glossary = load_glossary()

    def summary(request: Request) -> ProgressSummary:
        state = request.app.state.ailab
        return build_progress_summary(state.store, state.catalog)

    @app.get("/progress", response_class=HTMLResponse)
    def progress_map(request: Request) -> HTMLResponse:
        state = request.app.state.ailab
        return page(
            request,
            "progress.html",
            summary=summary(request),
            by_track=state.catalog.by_track(),
        )

    @app.get("/progress/summary", response_class=HTMLResponse)
    def progress_summary(request: Request) -> HTMLResponse:
        return page(request, "summary.html", summary=summary(request))

    @app.get("/progress/export.json")
    def progress_export(request: Request) -> Response:
        return Response(
            content=summary(request).model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="ai-security-lab-progress.json"'},
        )

    @app.get("/glossary", response_class=HTMLResponse)
    def glossary_page(request: Request) -> HTMLResponse:
        known = set(request.app.state.ailab.catalog.labs)
        return page(request, "glossary.html", terms=glossary.terms, known_labs=known)
