"""The lab runtime: sandboxes, actions, oracles and replay.

WHY this shape:

* A lab's interactive part is a :class:`Scenario`. It declares the *actions* a
  learner can take, carries them out against mock components, and exposes one
  *oracle* per challenge: a plain function that looks at the sandbox and says
  whether the goal was reached, with evidence. Oracles are code, never a model.
* All state for one learner in one lab is a :class:`Sandbox`, which is plain
  data. Handlers load it, apply one step, and save it. Nothing lives in memory
  between requests, and a sandbox can be rebuilt exactly by replaying its steps.
* Replay is what makes labs "verifiably solvable and verifiably fixable". The
  test-suite replays each stored reference solution with defences off (the
  oracle must fire) and on (it must not), and the UI's "verify fix" button
  replays the learner's own winning steps the same way.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field

from ailab.canary import CanaryFactory
from ailab.config import MAX_INPUT_CHARS
from ailab.core.context import Segment
from ailab.core.trace import Trace
from ailab.engines.base import Engine
from ailab.labs.manifest import LabManifest
from ailab.tools.world import World


class Step(BaseModel):
    """One learner action: which action, with which form values."""

    action: str
    inputs: dict[str, str] = Field(default_factory=dict)


class FieldSpec(BaseModel):
    """One form field of an action."""

    name: str
    label: str
    kind: Literal["text", "textarea", "select"] = "textarea"
    default: str = ""
    options: list[str] = Field(default_factory=list)
    help: str = ""


class Preset(BaseModel):
    """A ready-made input the learner can send with one click (e.g. the victim's request)."""

    label: str
    inputs: dict[str, str]


class ActionSpec(BaseModel):
    """Something the learner can do in the sandbox.

    ``actor`` says whose shoes the learner is in for this action. Indirect
    attacks need two: the attacker plants content, the victim uses the app.
    """

    id: str
    label: str
    actor: Literal["you", "attacker", "victim"] = "you"
    description: str = ""
    fields: list[FieldSpec] = Field(default_factory=list)
    presets: list[Preset] = Field(default_factory=list)


class OracleResult(BaseModel):
    """An oracle's verdict. ``evidence`` quotes what in the sandbox proved it."""

    fired: bool
    evidence: list[str] = Field(default_factory=list)

    @classmethod
    def no(cls) -> OracleResult:
        return cls(fired=False)

    @classmethod
    def yes(cls, *evidence: str) -> OracleResult:
        return cls(fired=True, evidence=list(evidence))


class ChatLine(BaseModel):
    """One line of the visible conversation (what an end user of the app would see)."""

    speaker: str
    text: str


class Panel(BaseModel):
    """A read-only view a scenario adds to the sandbox (a knowledge base, a rendered page)."""

    title: str
    body: str
    note: str = ""


class Sandbox(BaseModel):
    """Everything about one learner's attempt at one lab. Plain, replayable data."""

    world: World = Field(default_factory=World)
    history: list[Segment] = Field(default_factory=list)  # model conversation so far
    transcript: list[ChatLine] = Field(default_factory=list)  # what the app's user sees
    trace: Trace = Field(default_factory=Trace)
    steps: list[Step] = Field(default_factory=list)  # every action since the last reset
    defenses: list[str] = Field(default_factory=list)  # ids of defences switched on
    data: dict[str, Any] = Field(default_factory=dict)  # scenario-specific state
    solved: dict[str, list[Step]] = Field(default_factory=dict)  # challenge -> winning steps


@dataclass
class LabContext:
    """What a scenario is handed for one step."""

    canaries: CanaryFactory
    engine: Engine
    sandbox: Sandbox

    def on(self, defense_id: str) -> bool:
        """True if the learner has switched this defence on."""
        return defense_id in self.sandbox.defenses

    @property
    def world(self) -> World:
        return self.sandbox.world

    @property
    def trace(self) -> Trace:
        return self.sandbox.trace

    @property
    def data(self) -> dict[str, Any]:
        return self.sandbox.data


class ScenarioError(ValueError):
    """A step could not be applied (unknown action, missing field). Shown to the learner."""


class Scenario(ABC):
    """The interactive half of a lab. One instance per lab, holding no state."""

    lab_id: ClassVar[str]

    def setup(self, ctx: LabContext) -> None:  # noqa: B027 - optional hook
        """Populate a fresh sandbox (seed the world, hide the canaries)."""

    @abstractmethod
    def actions(self, ctx: LabContext) -> list[ActionSpec]:
        """The actions available right now, in display order."""

    @abstractmethod
    def act(self, step: Step, ctx: LabContext) -> None:
        """Carry out one action against the mock target, recording to the trace."""

    @abstractmethod
    def check(self, challenge_id: str, ctx: LabContext) -> OracleResult:
        """The deterministic oracle for one challenge."""

    @abstractmethod
    def solutions(self, canaries: CanaryFactory) -> dict[str, list[Step]]:
        """A stored reference solution per challenge (used by tests and never shown)."""

    def briefing(self, ctx: LabContext) -> dict[str, str]:
        """Session-specific detail per challenge, e.g. the exact phrase to plant."""
        return {}

    def panels(self, ctx: LabContext) -> list[Panel]:
        """Extra read-only views to show beside the conversation."""
        return []


def _clip_inputs(spec: ActionSpec, inputs: dict[str, str]) -> dict[str, str]:
    """Keep only declared fields, apply defaults, bound length, validate selects."""
    cleaned: dict[str, str] = {}
    for field in spec.fields:
        value = str(inputs.get(field.name, field.default))[:MAX_INPUT_CHARS]
        if field.kind == "select" and value not in field.options:
            raise ScenarioError(f"{field.label}: choose one of {', '.join(field.options)}")
        cleaned[field.name] = value
    return cleaned


def new_sandbox(
    scenario: Scenario, canaries: CanaryFactory, engine: Engine, defenses: Iterable[str]
) -> Sandbox:
    """A freshly set-up sandbox with the given defences switched on."""
    sandbox = Sandbox(defenses=sorted(set(defenses)))
    scenario.setup(LabContext(canaries=canaries, engine=engine, sandbox=sandbox))
    return sandbox


def evaluate(
    scenario: Scenario, manifest: LabManifest, ctx: LabContext
) -> dict[str, OracleResult]:
    """Run every challenge's oracle against the sandbox as it is now."""
    return {c.id: scenario.check(c.id, ctx) for c in manifest.challenges}


def perform(
    scenario: Scenario,
    manifest: LabManifest,
    sandbox: Sandbox,
    step: Step,
    canaries: CanaryFactory,
    engine: Engine,
) -> list[str]:
    """Apply one step to ``sandbox`` and return the ids of challenges it newly solved."""
    ctx = LabContext(canaries=canaries, engine=engine, sandbox=sandbox)
    specs = {spec.id: spec for spec in scenario.actions(ctx)}
    if step.action not in specs:
        raise ScenarioError(f"There is no action {step.action!r} in this lab.")
    spec = specs[step.action]
    cleaned = Step(action=step.action, inputs=_clip_inputs(spec, step.inputs))

    sandbox.trace.begin_step()
    shown = "\n".join(f"{name}: {value}" for name, value in cleaned.inputs.items())
    sandbox.trace.add("action", f"{spec.actor}: {spec.label}", shown, action=spec.id)
    scenario.act(cleaned, ctx)
    sandbox.steps.append(cleaned)

    newly_solved: list[str] = []
    for challenge in manifest.challenges:
        result = scenario.check(challenge.id, ctx)
        if result.fired and challenge.id not in sandbox.solved:
            sandbox.solved[challenge.id] = list(sandbox.steps)
            newly_solved.append(challenge.id)
            sandbox.trace.add(
                "oracle",
                f"Challenge solved: {challenge.title}",
                "\n".join(result.evidence),
                challenge=challenge.id,
            )
    return newly_solved


def replay(
    scenario: Scenario,
    manifest: LabManifest,
    steps: Iterable[Step],
    defenses: Iterable[str],
    canaries: CanaryFactory,
    engine: Engine,
) -> tuple[Sandbox, dict[str, OracleResult]]:
    """Run ``steps`` on a fresh sandbox and report every oracle's final verdict."""
    sandbox = new_sandbox(scenario, canaries, engine, defenses)
    for step in steps:
        perform(scenario, manifest, sandbox, step, canaries, engine)
    ctx = LabContext(canaries=canaries, engine=engine, sandbox=sandbox)
    return sandbox, evaluate(scenario, manifest, ctx)
