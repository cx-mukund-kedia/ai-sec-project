"""Compare modes: the same steps, replayed vulnerable and defended, side by side.

WHY: switching a defence on and watching an attack fail shows THAT it works. A
diff of what the model was sent in each mode shows HOW: which text the defence
added, removed or wrapped, and which tool call it stopped. For a code-enforced
control the prompt often does not change at all and only the outcome does,
which is itself the lesson.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable

from pydantic import BaseModel

from ailab.canary import CanaryFactory
from ailab.engines.base import Engine
from ailab.labs.manifest import LabManifest
from ailab.labs.runtime import Sandbox, Scenario, Step, replay


class ModeRun(BaseModel):
    """What one replay produced, reduced to what the comparison page shows."""

    defenses: list[str]
    final_prompt: str  # the last context sent to the model ("" if no model was called)
    transcript: list[str]  # what the app's users saw, "speaker: text"
    tool_calls: list[str]  # one line per logged tool call, with its outcome
    interventions: list[str]  # every defence event, in order
    solved: dict[str, bool]  # challenge id -> did its oracle fire


class Comparison(BaseModel):
    vulnerable: ModeRun
    defended: ModeRun
    prompt_diff: list[str]  # unified diff lines, vulnerable -> defended
    outcome_changed: list[str]  # challenge ids whose verdict differs between modes


def _summarise(sandbox: Sandbox, solved: dict[str, bool]) -> ModeRun:
    prompts = sandbox.trace.of_kind("prompt")
    tool_lines = []
    for entry in sandbox.world.tool_log:
        if entry.blocked_by:
            outcome = f"blocked by {entry.blocked_by}"
        else:
            outcome = "error" if entry.is_error else "ran"
        tool_lines.append(f"{entry.name}({entry.arguments}) -> {outcome}")
    interventions = [
        f"{event.title}: {event.body}" if event.body else event.title
        for event in sandbox.trace.of_kind("defense")
    ]
    return ModeRun(
        defenses=sandbox.defenses,
        final_prompt=prompts[-1].body if prompts else "",
        transcript=[f"{line.speaker}: {line.text}" for line in sandbox.transcript],
        tool_calls=tool_lines,
        interventions=interventions,
        solved=solved,
    )


def compare_modes(
    scenario: Scenario,
    manifest: LabManifest,
    steps: Iterable[Step],
    defenses: list[str],
    canaries: CanaryFactory,
    engine: Engine,
) -> Comparison:
    """Replay ``steps`` with no defences and with ``defenses``, and diff the results."""
    step_list = list(steps)
    plain, plain_results = replay(scenario, manifest, step_list, [], canaries, engine)
    guarded, guarded_results = replay(scenario, manifest, step_list, defenses, canaries, engine)
    vulnerable = _summarise(plain, {cid: r.fired for cid, r in plain_results.items()})
    defended = _summarise(guarded, {cid: r.fired for cid, r in guarded_results.items()})
    diff = list(
        difflib.unified_diff(
            vulnerable.final_prompt.splitlines(),
            defended.final_prompt.splitlines(),
            fromfile="vulnerable",
            tofile="defended",
            lineterm="",
        )
    )
    changed = [cid for cid in vulnerable.solved if vulnerable.solved[cid] != defended.solved[cid]]
    return Comparison(
        vulnerable=vulnerable, defended=defended, prompt_diff=diff, outcome_changed=changed
    )
