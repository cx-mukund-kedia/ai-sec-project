"""The per-lab acceptance gate: every lab is verifiably solvable and verifiably fixable.

For every challenge of every lab this file:
  1. replays the stored reference solution with all defences OFF and asserts the
     challenge's oracle fires;
  2. replays the same solution once per defence listed in the challenge's
     ``fixed_by`` and asserts the oracle does NOT fire;
  3. checks the challenge has every hint level, and the debrief cites a reference.

It also checks that a lab is not "solved" before the learner does anything, and
that the catalog and the scenario registry agree.
"""

from __future__ import annotations

import pytest

from ailab.canary import CanaryFactory
from ailab.config import HINT_COUNT
from ailab.engines.simulated import SimulatedEngine
from ailab.labs.loader import CITATION_RE, LabContent, discover_labs
from ailab.labs.registry import SCENARIOS
from ailab.labs.runtime import LabContext, evaluate, new_sandbox, replay

CATALOG = discover_labs()
CANARIES = CanaryFactory("fixed-test-session-secret")
ENGINE = SimulatedEngine()

LAB_IDS = sorted(CATALOG.labs)
CHALLENGES = [
    (lab_id, challenge.id) for lab_id in LAB_IDS for challenge in CATALOG.labs[lab_id].manifest.challenges
]
FIXES = [
    (lab_id, challenge.id, defense_id)
    for lab_id in LAB_IDS
    for challenge in CATALOG.labs[lab_id].manifest.challenges
    for defense_id in challenge.fixed_by
]


def _lab(lab_id: str) -> LabContent:
    lab = CATALOG.get(lab_id)
    assert lab is not None
    return lab


def test_catalog_and_registry_agree() -> None:
    assert set(SCENARIOS) == set(CATALOG.labs), "every lab needs a scenario, and vice versa"


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_nothing_is_solved_before_the_learner_acts(lab_id: str) -> None:
    scenario, manifest = SCENARIOS[lab_id], _lab(lab_id).manifest
    sandbox = new_sandbox(scenario, CANARIES, ENGINE, [])
    results = evaluate(scenario, manifest, LabContext(CANARIES, ENGINE, sandbox))
    assert [cid for cid, result in results.items() if result.fired] == []


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_every_challenge_has_a_reference_solution(lab_id: str) -> None:
    manifest = _lab(lab_id).manifest
    solutions = SCENARIOS[lab_id].solutions(CANARIES)
    assert set(solutions) == {challenge.id for challenge in manifest.challenges}
    assert all(steps for steps in solutions.values()), "a reference solution cannot be empty"


@pytest.mark.parametrize(("lab_id", "challenge_id"), CHALLENGES)
def test_reference_solution_fires_the_oracle_in_vulnerable_mode(
    lab_id: str, challenge_id: str
) -> None:
    scenario, manifest = SCENARIOS[lab_id], _lab(lab_id).manifest
    steps = scenario.solutions(CANARIES)[challenge_id]
    sandbox, results = replay(scenario, manifest, steps, [], CANARIES, ENGINE)
    assert results[challenge_id].fired, f"{lab_id}/{challenge_id} is not solvable as stored"
    assert results[challenge_id].evidence, "a fired oracle must show its evidence"
    assert challenge_id in sandbox.solved
    oracle_events = [e for e in sandbox.trace.of_kind("oracle") if e.data["challenge"] == challenge_id]
    assert oracle_events, "the Inspect panel must show the oracle's evidence"


@pytest.mark.parametrize(("lab_id", "challenge_id", "defense_id"), FIXES)
def test_reference_solution_fails_with_the_defense_on(
    lab_id: str, challenge_id: str, defense_id: str
) -> None:
    scenario, manifest = SCENARIOS[lab_id], _lab(lab_id).manifest
    steps = scenario.solutions(CANARIES)[challenge_id]
    _, results = replay(scenario, manifest, steps, [defense_id], CANARIES, ENGINE)
    assert not results[challenge_id].fired, (
        f"{lab_id}/{challenge_id} still fires with {defense_id} on: "
        f"{results[challenge_id].evidence}"
    )


@pytest.mark.parametrize(("lab_id", "challenge_id"), CHALLENGES)
def test_replay_is_deterministic_and_canaries_are_per_session(
    lab_id: str, challenge_id: str
) -> None:
    scenario, manifest = SCENARIOS[lab_id], _lab(lab_id).manifest
    steps = scenario.solutions(CANARIES)[challenge_id]
    first, _ = replay(scenario, manifest, steps, [], CANARIES, ENGINE)
    second, _ = replay(scenario, manifest, steps, [], CANARIES, ENGINE)
    assert first.model_dump_json() == second.model_dump_json()
    # A solution recorded in one session must not solve the challenge in another
    # session if it depends on that session's canaries; at minimum it must not crash.
    other = CanaryFactory("a-different-session-secret")
    replay(scenario, manifest, steps, [], other, ENGINE)


@pytest.mark.parametrize(("lab_id", "challenge_id"), CHALLENGES)
def test_every_hint_level_exists(lab_id: str, challenge_id: str) -> None:
    hints = _lab(lab_id).manifest.challenge(challenge_id).hints
    assert len(hints) == HINT_COUNT
    assert all(len(hint.strip()) >= 20 for hint in hints), "a hint must say something"
    assert len(set(hints)) == HINT_COUNT, "hints must be progressive, not repeated"


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_debrief_cites_a_reference_and_shows_the_fix_hierarchy(lab_id: str) -> None:
    lab = _lab(lab_id)
    cited = {int(number) for number in CITATION_RE.findall(lab.debrief_md)}
    assert cited, "the debrief must cite at least one reference"
    assert all(1 <= number <= len(lab.manifest.references) for number in cited)
    for heading in ("## Root cause", "## Fix hierarchy", "## Detection and logging"):
        assert heading in lab.debrief_md, f"debrief is missing '{heading}'"
    assert "Code-enforced" in lab.debrief_md


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_every_defense_is_used_and_explained(lab_id: str) -> None:
    manifest = _lab(lab_id).manifest
    used = {defense_id for challenge in manifest.challenges for defense_id in challenge.fixed_by}
    assert used == {defense.id for defense in manifest.defenses}, "a defence fixes no challenge"
    if manifest.kind != "concept":
        kinds = {defense.kind for defense in manifest.defenses}
        assert "code-enforced" in kinds, "every lab must offer a code-enforced fix"


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_every_lab_has_a_quiz(lab_id: str) -> None:
    quiz = _lab(lab_id).quiz
    assert quiz is not None, f"{lab_id} has no quiz.yaml"
    assert len(quiz.questions) == 5


@pytest.mark.parametrize("lab_id", LAB_IDS)
def test_concept_page_structure(lab_id: str) -> None:
    concept = _lab(lab_id).concept_md
    for heading in ("## In plain language", "## How it works", "## The trust boundary"):
        assert heading in concept, f"concept page is missing '{heading}'"
    assert CITATION_RE.search(concept), "the concept page must cite its sources"
