"""Application factory and routes.

WHY a factory: everything the app needs (settings, store, session, lab catalog,
environment) is passed in or built here and attached to the app instance. There
are no module-level singletons, so tests can build as many independent apps as
they like and the CLI builds exactly one.

Security posture of the UI itself (the *labs* are vulnerable, the *platform*
should not be):
* Host header allow-list: blocks DNS-rebinding access from a web page.
* Same-origin check on state-changing requests: blocks cross-site form posts,
  which would otherwise let any web page drive the sandbox (and, in real-model
  mode, spend the learner's API credit).
* Strict Content-Security-Policy and Jinja autoescaping: lab payloads are full
  of hostile-looking markup that must only ever be displayed as text.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ailab import __version__
from ailab.agent.demo import (
    DEMO_SCRIPT,
    DEMO_SYSTEM_PROMPT,
    demo_registry,
    demo_system,
    demo_world,
    user_segment,
)
from ailab.agent.loop import run_turn
from ailab.canary import CanaryFactory
from ailab.config import (
    AGENT_MAX_STEPS,
    BANNER_TEXT,
    MAX_INPUT_CHARS,
    REAL_ENGINE_MAX_OUTPUT_TOKENS,
    Settings,
)
from ailab.core.trace import Trace
from ailab.engines.base import EngineError
from ailab.engines.registry import DEFAULT_ENGINE, build_engine, describe_engines
from ailab.labs.loader import CATALOG_DIR, LabCatalog, discover_labs
from ailab.labs.manifest import TRACKS
from ailab.netguard import allowed_host_headers
from ailab.paths import ensure_data_dir
from ailab.store import SessionRecord, Store
from ailab.web.labs import install_lab_routes
from ailab.web.pages import install_page_routes

_WEB_DIR = Path(__file__).parent

_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class AppState:
    """Everything request handlers need. Built once per app, never mutated."""

    settings: Settings
    store: Store
    session: SessionRecord
    canaries: CanaryFactory
    catalog: LabCatalog
    env: Mapping[str, str]
    allowed_hosts: frozenset[str]


def _state(request: Request) -> AppState:
    state: AppState = request.app.state.ailab
    return state


def _clip(text: str) -> str:
    """Bound a form field to the configured maximum length."""
    return text[:MAX_INPUT_CHARS]


def create_app(
    settings: Settings,
    env: Mapping[str, str] | None = None,
    catalog_root: Path = CATALOG_DIR,
) -> FastAPI:
    """Build a fully wired app. Raises if the lab catalog or database is unusable."""
    ensure_data_dir(settings.data_dir)
    store = Store(settings.db_path)
    store.init()
    session = store.start_session()
    state = AppState(
        settings=settings,
        store=store,
        session=session,
        canaries=CanaryFactory(session.secret),
        catalog=discover_labs(catalog_root),
        env=dict(os.environ) if env is None else dict(env),
        allowed_hosts=frozenset(allowed_host_headers(settings.host, settings.port)),
    )

    app = FastAPI(title="AI Security Lab", version=__version__, docs_url=None, redoc_url=None)
    app.state.ailab = state
    app.mount("/static", StaticFiles(directory=_WEB_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=_WEB_DIR / "templates")
    templates.env.globals.update(banner_text=BANNER_TEXT, app_version=__version__, tracks=TRACKS)

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        allowed = _state(request).allowed_hosts
        if request.headers.get("host", "") not in allowed:
            return JSONResponse({"detail": "Host header not allowed"}, status_code=400)
        if request.method in _UNSAFE_METHODS:
            origin = request.headers.get("origin")
            cross_site = request.headers.get("sec-fetch-site") == "cross-site"
            # Browsers send Origin as scheme://host[:port] with no path, so an
            # exact comparison against our own origins needs no URL parsing.
            if cross_site or (origin and origin.removeprefix("http://") not in allowed):
                return JSONResponse({"detail": "Cross-origin request refused"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    def current_engine_name(request: Request) -> str:
        return _state(request).store.get_setting("engine", DEFAULT_ENGINE)

    def page(request: Request, name: str, **context: object) -> HTMLResponse:
        engines = describe_engines(_state(request).env)
        selected = current_engine_name(request)
        active = next((e for e in engines if e.name == selected), engines[0])
        return templates.TemplateResponse(
            request, name, {"active_engine": active, "engines": engines, **context}
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        state_ = _state(request)
        solved_counts: dict[str, int] = {}
        for entry in state_.store.progress():
            if entry.solved_at:
                solved_counts[entry.lab_id] = solved_counts.get(entry.lab_id, 0) + 1
        return page(
            request,
            "home.html",
            by_track=state_.catalog.by_track(),
            solved_counts=solved_counts,
        )

    install_lab_routes(app, templates, page, current_engine_name)
    install_page_routes(app, page)

    @app.get("/playground", response_class=HTMLResponse)
    def playground(request: Request) -> HTMLResponse:
        return page(
            request,
            "playground.html",
            system_prompt=DEMO_SYSTEM_PROMPT,
            message="",
            result=None,
            examples=DEMO_SCRIPT,
        )

    @app.post("/playground/run", response_class=HTMLResponse)
    def playground_run(
        request: Request,
        system_prompt: Annotated[str, Form()] = "",
        message: Annotated[str, Form()] = "",
    ) -> HTMLResponse:
        """Run one turn of the benign demo agent and show exactly what happened.

        Each request starts from a fresh demo world, so the playground has no
        state to get into: it is for looking, not for attacking.
        """
        state_ = _state(request)
        system_prompt, message = _clip(system_prompt), _clip(message)
        trace, world = Trace(), demo_world()
        trace.begin_step()
        trace.add("action", "You sent a message", message)
        reply = ""
        if not message.strip():
            trace.add("error", "Nothing to send", "Type a message first.")
        else:
            try:
                engine = build_engine(current_engine_name(request), state_.env)
            except EngineError as exc:
                trace.add("error", "Engine error", str(exc))
            else:
                reply = run_turn(
                    engine=engine,
                    system=demo_system(system_prompt) if system_prompt.strip() else [],
                    history=[],
                    incoming=[user_segment(message)],
                    registry=demo_registry(),
                    world=world,
                    trace=trace,
                    defenses=(),
                    max_steps=AGENT_MAX_STEPS,
                    max_output_tokens=REAL_ENGINE_MAX_OUTPUT_TOKENS,
                ).reply
        result = {"reply": reply, "trace": trace, "world": world}
        if request.headers.get("hx-request") == "true":
            return templates.TemplateResponse(
                request, "_playground_result.html", {"result": result}
            )
        return page(
            request,
            "playground.html",
            system_prompt=system_prompt,
            message=message,
            result=result,
            examples=DEMO_SCRIPT,
        )

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request) -> HTMLResponse:
        return page(request, "settings.html", saved=request.query_params.get("saved") == "1")

    @app.post("/settings/engine")
    def set_engine(request: Request, engine: Annotated[str, Form()]) -> RedirectResponse:
        state_ = _state(request)
        known = {info.name: info for info in describe_engines(state_.env)}
        if engine not in known:
            raise HTTPException(status_code=400, detail=f"Unknown engine {engine!r}")
        if not known[engine].available:
            raise HTTPException(status_code=400, detail=known[engine].detail)
        state_.store.set_setting("engine", engine)
        return RedirectResponse("/settings?saved=1", status_code=303)

    return app
