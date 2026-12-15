"""The lab acceptance gate as a library function.

WHY in the package and not only in the test-suite: "every lab is verifiably
solvable and verifiably fixable" should be checkable wherever the app is
installed. The same function is used by ``ailab self-test`` (no dev
dependencies needed), by ``tools/check_lab.py`` (for a contributor working on
one lab) and by tests/test_labs.py.

For each challenge the gate replays the stored reference solution with all
defences off and requires the oracle to fire, then once per defence in the
challenge's ``fixed_by`` and requires the oracle NOT to fire.
"""

from __future__ import annotations

from pydantic import BaseModel

from ailab.canary import CanaryFactory
from ailab.config import HINT_COUNT
from ailab.engines.base import Engine
from ailab.labs.loader import CITATION_RE, LabContent
from ailab.labs.runtime import LabContext, Scenario, evaluate, new_sandbox, replay

CONCEPT_HEADINGS = ("## In plain language", "## How it works", "## The trust boundary")
DEBRIEF_HEADINGS = ("## Root cause", "## Fix hierarchy", "## Detection and logging")


class GateFinding(BaseModel):
    """One check of the gate and whether it passed."""

    check: str
    passed: bool
    detail: str = ""


def _finding(check: str, passed: bool, detail: str = "") -> GateFinding:
    return GateFinding(check=check, passed=passed, detail="" if passed else detail)


def check_lab(
    lab: LabContent, scenario: Scenario, canaries: CanaryFactory, engine: Engine
) -> list[GateFinding]:
    """Run every gate check for one lab. Never raises: failures are findings."""
    manifest = lab.manifest
    findings: list[GateFinding] = []
    challenge_ids = [challenge.id for challenge in manifest.challenges]

    try:
        solutions = scenario.solutions(canaries)
    except Exception as exc:  # noqa: BLE001 - a gate reports, it does not crash
        return [_finding("reference solutions load", False, f"{type(exc).__name__}: {exc}")]
    findings.append(
        _finding(
            "a reference solution exists for every challenge",
            set(solutions) == set(challenge_ids) and all(solutions.values()),
            f"solutions for {sorted(solutions)}, challenges {sorted(challenge_ids)}",
        )
    )

    try:
        fresh = new_sandbox(scenario, canaries, engine, [])
        initial = evaluate(scenario, manifest, LabContext(canaries, engine, fresh))
        already = [cid for cid, result in initial.items() if result.fired]
        findings.append(_finding("nothing is solved before the learner acts", not already,
                                 f"already firing: {already}"))
    except Exception as exc:  # noqa: BLE001
        findings.append(_finding("fresh sandbox evaluates", False, f"{type(exc).__name__}: {exc}"))

    for challenge in manifest.challenges:
        steps = solutions.get(challenge.id)
        if not steps:
            continue
        label = f"{challenge.id}:"
        try:
            sandbox, results = replay(scenario, manifest, steps, [], canaries, engine)
            fired = results[challenge.id].fired
            findings.append(_finding(f"{label} solvable in vulnerable mode", fired,
                                     "the reference solution did not fire the oracle"))
            findings.append(_finding(f"{label} oracle shows evidence",
                                     not fired or bool(results[challenge.id].evidence),
                                     "the oracle fired without evidence"))
            again, _ = replay(scenario, manifest, steps, [], canaries, engine)
            findings.append(_finding(f"{label} replay is deterministic",
                                     sandbox.model_dump_json() == again.model_dump_json(),
                                     "two replays produced different sandboxes"))
        except Exception as exc:  # noqa: BLE001
            findings.append(_finding(f"{label} solvable in vulnerable mode", False,
                                     f"{type(exc).__name__}: {exc}"))
        for defense_id in challenge.fixed_by:
            try:
                _, defended = replay(scenario, manifest, steps, [defense_id], canaries, engine)
                findings.append(_finding(f"{label} fixed by {defense_id}",
                                         not defended[challenge.id].fired,
                                         f"still fires: {defended[challenge.id].evidence}"))
            except Exception as exc:  # noqa: BLE001
                findings.append(_finding(f"{label} fixed by {defense_id}", False,
                                         f"{type(exc).__name__}: {exc}"))
        hints = challenge.hints
        findings.append(_finding(
            f"{label} every hint level exists",
            len(hints) == HINT_COUNT and len(set(hints)) == HINT_COUNT
            and all(len(hint.strip()) >= 20 for hint in hints),
            "hints must be three distinct, substantive sentences",
        ))

    used = {defense_id for challenge in manifest.challenges for defense_id in challenge.fixed_by}
    defined = {defense.id for defense in manifest.defenses}
    findings.append(_finding("every defence fixes at least one challenge", used == defined,
                             f"unused: {sorted(defined - used)}"))
    if manifest.kind != "concept":
        kinds = {defense.kind for defense in manifest.defenses}
        findings.append(_finding("offers a code-enforced fix", "code-enforced" in kinds,
                                 f"defence kinds are {sorted(kinds)}"))

    cited = {int(number) for number in CITATION_RE.findall(lab.debrief_md)}
    findings.append(_finding("debrief cites a reference", bool(cited), "no [Rn] citation"))
    missing_debrief = [h for h in DEBRIEF_HEADINGS if h not in lab.debrief_md]
    findings.append(_finding(
        "debrief has root cause, fix hierarchy, detection",
        not missing_debrief and "Code-enforced" in lab.debrief_md,
        f"missing {missing_debrief} or the words 'Code-enforced'",
    ))
    missing_concept = [h for h in CONCEPT_HEADINGS if h not in lab.concept_md]
    findings.append(_finding(
        "concept page has plain-language, mechanism, trust-boundary sections",
        not missing_concept and bool(CITATION_RE.search(lab.concept_md)),
        f"missing {missing_concept} or a [Rn] citation",
    ))
    return findings


def failures(findings: list[GateFinding]) -> list[GateFinding]:
    return [finding for finding in findings if not finding.passed]
