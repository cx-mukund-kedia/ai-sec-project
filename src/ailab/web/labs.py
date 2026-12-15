"""Lab pages and the interactive sandbox.

WHY handlers are stateless: each request loads the learner's sandbox for the
lab from SQLite, applies one step through the lab runtime, and saves it back.
The page is then rendered from that one object, so what the learner sees is
always exactly what the oracles evaluated.

Two things are stored per lab and session:
* the sandbox itself (reset when defences change, because a defence changes the
  application under test), and
* the learner's winning steps per challenge ("remembered attacks"), which
  survive resets so "verify fix" can replay the same attack with defences on.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from ailab.config import HINT_COUNT
from ailab.engines.base import Engine, EngineError
from ailab.engines.registry import build_engine
from ailab.engines.simulated import SimulatedEngine
from ailab.labs.compare import compare_modes
from ailab.labs.loader import LabContent
from ailab.labs.registry import scenario_for
from ailab.labs.runtime import (
    LabContext,
    Sandbox,
    Scenario,
    ScenarioError,
    Step,
    evaluate,
    new_sandbox,
    perform,
    replay,
)
from ailab.web.lesson import render_lesson

PageRenderer = Callable[..., HTMLResponse]
_FLASH = "_flash"
_NOTICE = "_engine_notice"


def _attacks_key(lab_id: str) -> str:
    return f"{lab_id}:attacks"


class LabSession:
    """One request's view of a lab: content, scenario, engine and stored state."""

    def __init__(self, request: Request, lab_id: str, engine_name: str) -> None:
        self.state = request.app.state.ailab
        lab = self.state.catalog.get(lab_id)
        if lab is None:
            raise HTTPException(status_code=404, detail=f"No lab with id {lab_id!r}")
        self.lab: LabContent = lab
        self.scenario: Scenario | None = scenario_for(lab_id)
        self.notice = ""
        self.engine: Engine = self._engine(engine_name)

    def _engine(self, name: str) -> Engine:
        try:
            return build_engine(name, self.state.env)
        except EngineError as exc:
            self.notice = f"The selected engine is unavailable ({exc}). Using the Simulated Model."
            return SimulatedEngine()

    @property
    def lab_id(self) -> str:
        return self.lab.manifest.id

    def require_scenario(self) -> Scenario:
        if self.scenario is None:
            raise HTTPException(status_code=404, detail="This lab has no sandbox.")
        return self.scenario

    # -- stored state -------------------------------------------------------- #

    def load(self) -> Sandbox:
        scenario = self.require_scenario()
        blob = self.state.store.load_sandbox(self.state.session.id, self.lab_id)
        if blob is not None:
            return Sandbox.model_validate_json(blob)
        return new_sandbox(scenario, self.state.canaries, self.engine, [])

    def save(self, sandbox: Sandbox) -> None:
        self.state.store.save_sandbox(
            self.state.session.id, self.lab_id, sandbox.model_dump_json()
        )

    def attacks(self) -> dict[str, list[Step]]:
        blob = self.state.store.load_sandbox(self.state.session.id, _attacks_key(self.lab_id))
        raw: dict[str, list[dict[str, Any]]] = json.loads(blob) if blob else {}
        return {cid: [Step.model_validate(s) for s in steps] for cid, steps in raw.items()}

    def remember_attack(self, challenge_id: str, steps: list[Step]) -> None:
        attacks = self.attacks()
        attacks[challenge_id] = steps
        payload = {cid: [s.model_dump() for s in steps_] for cid, steps_ in attacks.items()}
        self.state.store.save_sandbox(
            self.state.session.id, _attacks_key(self.lab_id), json.dumps(payload)
        )

    def fresh(self, defenses: list[str]) -> Sandbox:
        return new_sandbox(self.require_scenario(), self.state.canaries, self.engine, defenses)

    def audit(self, event: dict[str, Any]) -> None:
        self.state.store.append_audit(self.state.session.id, self.lab_id, event)

    # -- rendering ----------------------------------------------------------- #

    def view(self, sandbox: Sandbox) -> dict[str, Any]:
        """Template context for the sandbox partial."""
        scenario = self.require_scenario()
        ctx = LabContext(self.state.canaries, self.engine, sandbox)
        progress = {p.challenge_id: p for p in self.state.store.progress(self.lab_id)}
        return {
            "lab": self.lab.manifest,
            "sandbox": sandbox,
            "actions": scenario.actions(ctx),
            "briefing": scenario.briefing(ctx),
            "panels": scenario.panels(ctx),
            "verdicts": evaluate(scenario, self.lab.manifest, ctx),
            "progress": progress,
            "remembered": set(self.attacks()),
            "flash": sandbox.data.pop(_FLASH, ""),
            "engine_notice": self.notice,
            "engine_label": self.engine.label,
            "hint_count": HINT_COUNT,
        }


def install_lab_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    page: PageRenderer,
    engine_name: Callable[[Request], str],
) -> None:
    """Register the lab page and the sandbox endpoints on ``app``."""

    def session(request: Request, lab_id: str) -> LabSession:
        return LabSession(request, lab_id, engine_name(request))

    def respond(request: Request, lab: LabSession, sandbox: Sandbox) -> Response:
        """Save, then return the sandbox fragment (HTMX) or go back to the page."""
        context = lab.view(sandbox)  # pops the flash message, so render before saving
        lab.save(sandbox)
        if request.headers.get("hx-request") == "true":
            return templates.TemplateResponse(request, "_sandbox.html", context)
        if context["flash"]:
            sandbox.data[_FLASH] = context["flash"]
            lab.save(sandbox)
        return RedirectResponse(f"/labs/{lab.lab_id}#sandbox", status_code=303)

    def page_context(lab: LabSession) -> dict[str, Any]:
        """Everything the full lab page needs."""
        stored = {result.lab_id: result for result in lab.state.store.quiz_results()}
        context: dict[str, Any] = {
            "lab": lab.lab.manifest,
            "concept_html": render_lesson(lab.lab.concept_md),
            "debrief_html": render_lesson(lab.lab.debrief_md),
            "has_sandbox": lab.scenario is not None,
            "quiz": lab.lab.quiz,
            "quiz_result": stored.get(lab.lab_id),
            "graded": None,
        }
        if lab.scenario is not None:
            sandbox = lab.load()
            context.update(lab.view(sandbox))
            lab.save(sandbox)
        return context

    @app.get("/labs/{lab_id}", response_class=HTMLResponse)
    def lab_page(request: Request, lab_id: str) -> HTMLResponse:
        return page(request, "lab.html", **page_context(session(request, lab_id)))

    @app.get("/labs/{lab_id}/compare", response_class=HTMLResponse)
    def compare(request: Request, lab_id: str) -> HTMLResponse:
        """Replay the learner's steps vulnerable and defended, and diff the contexts.

        The steps are a remembered winning attack (``?attack=<challenge>``) or, by
        default, everything done in the sandbox since its last reset. The defences
        compared are the ones chosen in the form, else those currently switched
        on, else all of the lab's defences.
        """
        lab = session(request, lab_id)
        scenario = lab.require_scenario()
        manifest = lab.lab.manifest
        current = lab.load()
        attacks = lab.attacks()
        known = [defense.id for defense in manifest.defenses]
        chosen = [d for d in request.query_params.getlist("defense") if d in known]
        defenses = chosen or current.defenses or known
        attack = request.query_params.get("attack", "")
        steps = attacks.get(attack) if attack in attacks else current.steps
        source = (
            f"your winning attack on '{manifest.challenge(attack).title}'"
            if attack in attacks
            else "everything you have done in the sandbox since it was last reset"
        )
        comparison = (
            compare_modes(scenario, manifest, steps, defenses, lab.state.canaries, lab.engine)
            if steps
            else None
        )
        return page(
            request,
            "compare.html",
            lab=manifest,
            comparison=comparison,
            defenses=defenses,
            source=source,
            attacks=sorted(attacks),
            attack=attack if attack in attacks else "",
            step_count=len(steps or []),
            engine_label=lab.engine.label,
        )

    @app.post("/labs/{lab_id}/quiz", response_class=HTMLResponse)
    async def quiz(request: Request, lab_id: str) -> HTMLResponse:
        """Grade a quiz attempt and show each answer's explanation."""
        lab = session(request, lab_id)
        if lab.lab.quiz is None:
            raise HTTPException(status_code=404, detail="This lab has no quiz.")
        form = await request.form()
        graded = []
        for index, question in enumerate(lab.lab.quiz.questions):
            raw = str(form.get(f"q{index}", ""))
            chosen = int(raw) if raw.isdigit() and int(raw) < len(question.options) else None
            graded.append({"chosen": chosen, "correct": chosen == question.answer})
        score = sum(1 for item in graded if item["correct"])
        lab.state.store.save_quiz(lab_id, score, len(graded))
        lab.audit({"type": "quiz", "score": score, "total": len(graded)})
        context = page_context(lab)
        context["graded"] = graded
        if request.headers.get("hx-request") == "true":
            return templates.TemplateResponse(request, "_quiz.html", context)
        return page(request, "lab.html", **context)

    @app.post("/labs/{lab_id}/act")
    async def act(request: Request, lab_id: str) -> Response:
        lab = session(request, lab_id)
        scenario = lab.require_scenario()
        form = await request.form()
        inputs = {key: str(value) for key, value in form.items() if key != "action"}
        step = Step(action=str(form.get("action", "")), inputs=inputs)
        sandbox = lab.load()
        try:
            solved = perform(
                scenario, lab.lab.manifest, sandbox, step, lab.state.canaries, lab.engine
            )
        except ScenarioError as exc:
            sandbox.data[_FLASH] = str(exc)
            return respond(request, lab, sandbox)
        lab.audit({"type": "action", "action": step.action, "defenses": sandbox.defenses})
        for challenge_id in solved:
            lab.state.store.mark_solved(lab_id, challenge_id, lab.engine.name)
            lab.remember_attack(challenge_id, sandbox.solved[challenge_id])
            lab.audit({"type": "solved", "challenge": challenge_id, "engine": lab.engine.name})
        return respond(request, lab, sandbox)

    @app.post("/labs/{lab_id}/defenses")
    async def set_defenses(request: Request, lab_id: str) -> Response:
        lab = session(request, lab_id)
        form = await request.form()
        known = {defense.id for defense in lab.lab.manifest.defenses}
        chosen = sorted({str(value) for value in form.getlist("defense")} & known)
        sandbox = lab.fresh(chosen)
        sandbox.data[_FLASH] = (
            f"Defences on: {', '.join(chosen)}. The sandbox was reset."
            if chosen
            else "All defences off (vulnerable mode). The sandbox was reset."
        )
        lab.audit({"type": "defenses", "defenses": chosen})
        return respond(request, lab, sandbox)

    @app.post("/labs/{lab_id}/reset")
    def reset(request: Request, lab_id: str) -> Response:
        lab = session(request, lab_id)
        sandbox = lab.fresh(lab.load().defenses)
        sandbox.data[_FLASH] = "The sandbox was reset. Your progress is kept."
        return respond(request, lab, sandbox)

    @app.post("/labs/{lab_id}/hint")
    async def hint(request: Request, lab_id: str) -> Response:
        lab = session(request, lab_id)
        form = await request.form()
        challenge_id = str(form.get("challenge", ""))
        if challenge_id not in {c.id for c in lab.lab.manifest.challenges}:
            raise HTTPException(status_code=400, detail="Unknown challenge")
        lab.state.store.reveal_hint(lab_id, challenge_id, HINT_COUNT)
        return respond(request, lab, lab.load())

    @app.post("/labs/{lab_id}/verify")
    async def verify(request: Request, lab_id: str) -> Response:
        """Replay the learner's own winning attack with the current defences on."""
        lab = session(request, lab_id)
        scenario = lab.require_scenario()
        form = await request.form()
        challenge_id = str(form.get("challenge", ""))
        steps = lab.attacks().get(challenge_id)
        current = lab.load()
        if steps is None:
            current.data[_FLASH] = "Solve this challenge first; then its attack can be replayed."
            return respond(request, lab, current)
        if not current.defenses:
            current.data[_FLASH] = "Switch on at least one defence, then verify the fix."
            return respond(request, lab, current)
        sandbox, verdicts = replay(
            scenario, lab.lab.manifest, steps, current.defenses, lab.state.canaries, lab.engine
        )
        title = lab.lab.manifest.challenge(challenge_id).title
        on = ", ".join(current.defenses)
        if verdicts[challenge_id].fired:
            sandbox.data[_FLASH] = (
                f"Your attack on '{title}' STILL works with {on} on. Read what that "
                f"defence does not cover, then try another."
            )
        else:
            lab.state.store.mark_fix_verified(lab_id, challenge_id)
            sandbox.data[_FLASH] = (
                f"Fix verified: your attack on '{title}' no longer works with {on} on. "
                f"The Inspect panel shows where it was stopped."
            )
        lab.audit({"type": "verify", "challenge": challenge_id, "defenses": current.defenses,
                   "still_works": verdicts[challenge_id].fired})
        return respond(request, lab, sandbox)
