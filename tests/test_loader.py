"""Lab loader and manifest validation, including the 'clear error' gate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from ailab.labs.loader import ManifestError, discover_labs, load_lab, load_manifest
from ailab.labs.manifest import LabManifest
from tests.conftest import valid_manifest, write_lab


def _write_manifest(tmp_path: Path, manifest: Any) -> Path:
    path = tmp_path / "lab.yaml"
    text = manifest if isinstance(manifest, str) else yaml.safe_dump(manifest)
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_manifest_loads(tmp_path: Path) -> None:
    manifest = load_manifest(_write_manifest(tmp_path, valid_manifest()))
    assert isinstance(manifest, LabManifest)
    assert manifest.id == "L1"
    assert len(manifest.challenges[0].hints) == 3


def test_malformed_manifest_error_names_file_and_every_bad_field(tmp_path: Path) -> None:
    """The Phase 1 gate: rejection with an error a contributor can act on."""
    broken = valid_manifest()
    broken["difficulty"] = 7
    broken["references"] = []
    broken["challenges"] = []
    path = _write_manifest(tmp_path, broken)
    with pytest.raises(ManifestError) as excinfo:
        load_manifest(path)
    message = str(excinfo.value)
    assert str(path) in message
    assert "difficulty" in message and "less than or equal to 3" in message
    assert "references" in message
    assert "challenges" in message
    assert len(excinfo.value.problems) == 3


def _mutations() -> list[tuple[str, dict[str, Any], str]]:
    """(label, manifest, text expected in the error)."""
    cases: list[tuple[str, dict[str, Any], str]] = []

    def case(label: str, expected: str, **changes: Any) -> None:
        manifest = valid_manifest()
        manifest.update(changes)
        cases.append((label, manifest, expected))

    case("unknown key", "surprise", surprise=True)
    case("too many objectives", "learning_objectives", learning_objectives=["a", "b", "c", "d"])
    case("bad owasp id", "owasp_llm_id", owasp_llm_id="LLM11:2025")
    case("bad atlas id", "atlas_id", atlas_id="T1059")
    case("id does not match track", "must start with 'M'", track=2, mcp_spec_revision="2025-06-18")
    case("mcp lab without spec revision", "mcp_spec_revision", id="M1", track=2)
    case("http reference", "references.0.url", references=[
        {"title": "Plain http", "url": "http://example.org", "verified": False}
    ])
    case("zero minutes", "estimated_minutes", estimated_minutes=0)

    two_hints = valid_manifest()
    two_hints["challenges"][0]["hints"] = ["one", "two"]
    cases.append(("two hints", two_hints, "challenges.0.hints"))

    four_hints = valid_manifest()
    four_hints["challenges"][0]["hints"] = ["1", "2", "3", "4"]
    cases.append(("four hints", four_hints, "challenges.0.hints"))

    five_challenges = valid_manifest()
    five_challenges["challenges"] = [
        {**five_challenges["challenges"][0], "id": f"goal-{n}"} for n in range(5)
    ]
    cases.append(("five challenges", five_challenges, "between 2 and 4 challenges"))

    duplicate_ids = valid_manifest()
    duplicate_ids["challenges"][1]["id"] = duplicate_ids["challenges"][0]["id"]
    cases.append(("duplicate challenge ids", duplicate_ids, "unique"))

    unknown_fix = valid_manifest()
    unknown_fix["challenges"][0]["fixed_by"] = ["no-such-defense"]
    cases.append(("unknown defense", unknown_fix, "no-such-defense"))

    unfixable = valid_manifest()
    unfixable["challenges"][0]["fixed_by"] = []
    cases.append(("challenge with no fix", unfixable, "must name at least one defense"))

    return cases


_CASES = _mutations()


@pytest.mark.parametrize(
    ("label", "manifest", "expected"), _CASES, ids=[label for label, _, _ in _CASES]
)
def test_rule_violations_are_rejected(
    tmp_path: Path, label: str, manifest: dict[str, Any], expected: str
) -> None:
    with pytest.raises(ManifestError) as excinfo:
        load_manifest(_write_manifest(tmp_path, manifest))
    assert expected in str(excinfo.value), label


def test_concept_lab_may_have_challenges_without_fixes(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest["kind"] = "concept"
    for challenge in manifest["challenges"]:
        challenge["fixed_by"] = []
    assert load_manifest(_write_manifest(tmp_path, manifest)).kind == "concept"


def test_capstone_needs_exactly_five_challenges(tmp_path: Path) -> None:
    manifest = valid_manifest()
    manifest.update(id="C1", track=4, kind="capstone")
    with pytest.raises(ManifestError, match="between 5 and 5"):
        load_manifest(_write_manifest(tmp_path, manifest))
    manifest["challenges"] = [{**manifest["challenges"][0], "id": f"vuln-{n}"} for n in range(5)]
    assert len(load_manifest(_write_manifest(tmp_path, manifest)).challenges) == 5


def test_not_yaml_and_not_a_mapping_are_reported(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match="not valid YAML"):
        load_manifest(_write_manifest(tmp_path, "id: [unclosed"))
    with pytest.raises(ManifestError, match="must be a mapping"):
        load_manifest(_write_manifest(tmp_path, "- just\n- a list\n"))
    with pytest.raises(ManifestError, match="lab.yaml is missing"):
        load_manifest(tmp_path / "nowhere" / "lab.yaml")


def test_lab_needs_concept_and_debrief_with_valid_citations(tmp_path: Path) -> None:
    lab_dir = write_lab(tmp_path, "l01", valid_manifest())
    assert load_lab(lab_dir).manifest.id == "L1"

    (lab_dir / "debrief.md").write_text("No citation here.\n", encoding="utf-8")
    with pytest.raises(ManifestError, match="must cite at least one reference"):
        load_lab(lab_dir)

    (lab_dir / "debrief.md").write_text("Cites [R9].\n", encoding="utf-8")
    with pytest.raises(ManifestError, match=r"cites \[R9\]"):
        load_lab(lab_dir)

    (lab_dir / "debrief.md").unlink()
    with pytest.raises(ManifestError, match="debrief.md is missing"):
        load_lab(lab_dir)


def test_discover_orders_labs_and_hides_templates(tmp_path: Path) -> None:
    second = valid_manifest()
    second.update(id="L2", prerequisites=["L1"])
    hidden = valid_manifest()
    hidden.update(id="L99")
    write_lab(tmp_path, "zz_first", valid_manifest())
    write_lab(tmp_path, "aa_second", second)
    write_lab(tmp_path, "_template", hidden)
    assert list(discover_labs(tmp_path).labs) == ["L1", "L2"]
    assert list(discover_labs(tmp_path, include_hidden=True).labs) == ["L1", "L2", "L99"]


def test_discover_rejects_duplicates_and_missing_prerequisites(tmp_path: Path) -> None:
    write_lab(tmp_path / "dup", "a", valid_manifest())
    write_lab(tmp_path / "dup", "b", valid_manifest())
    with pytest.raises(ManifestError, match="duplicate lab id 'L1'"):
        discover_labs(tmp_path / "dup")

    needs_missing = valid_manifest()
    needs_missing["prerequisites"] = ["L7"]
    write_lab(tmp_path / "prereq", "a", needs_missing)
    with pytest.raises(ManifestError, match=r"prerequisites \['L7'\]"):
        discover_labs(tmp_path / "prereq")


def _quiz(answers: list[int]) -> dict[str, Any]:
    return {
        "questions": [
            {
                "prompt": f"Question number {n} about the lab?",
                "options": ["first option", "second option", "third option"],
                "answer": answer,
                "explanation": "Because the lesson explains exactly this point.",
            }
            for n, answer in enumerate(answers)
        ]
    }


def test_quiz_is_optional_and_validated_when_present(tmp_path: Path) -> None:
    lab_dir = write_lab(tmp_path, "l01", valid_manifest())
    assert load_lab(lab_dir).quiz is None

    quiz_path = lab_dir / "quiz.yaml"
    quiz_path.write_text(yaml.safe_dump(_quiz([0, 1, 2, 0, 1])), encoding="utf-8")
    loaded = load_lab(lab_dir).quiz
    assert loaded is not None and len(loaded.questions) == 5

    def rejected(quiz: dict[str, Any], expected: str) -> None:
        quiz_path.write_text(yaml.safe_dump(quiz), encoding="utf-8")
        with pytest.raises(ManifestError) as excinfo:
            load_lab(lab_dir)
        assert expected in str(excinfo.value) and "quiz.yaml" in str(excinfo.value)

    rejected(_quiz([0, 1, 2, 0]), "at least 5 items")
    rejected(_quiz([0, 1, 2, 0, 1, 2]), "at most 5 items")
    rejected(_quiz([0, 0, 0, 0, 0]), "must not all be in the same position")
    rejected(_quiz([0, 1, 2, 0, 3]), "not an index into the options")
    duplicate_options = _quiz([0, 1, 2, 0, 1])
    duplicate_options["questions"][0]["options"] = ["same", "same", "other"]
    rejected(duplicate_options, "options must be distinct")
    two_options = _quiz([0, 1, 1, 0, 1])
    two_options["questions"][0]["options"] = ["yes", "no"]
    rejected(two_options, "at least 3 items")


def test_shipped_catalog_including_template_is_valid() -> None:
    catalog = discover_labs(include_hidden=True)
    assert "L99" in catalog.labs, "the contributor template should validate"
    assert "L99" not in discover_labs().labs, "the template must not be shown to learners"
