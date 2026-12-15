"""Discover lab directories and load them, failing loudly on anything malformed.

WHY fail at load time: a broken lab discovered by a learner halfway through a
lesson is a wasted evening. The loader checks every manifest and its companion
files up front (at startup, in ``ailab self-test`` and in CI) and reports every
problem it can find in one message that names the file and the field.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from ailab.labs.manifest import TRACKS, LabManifest, Quiz

QUIZ_NAME = "quiz.yaml"
MANIFEST_NAME = "lab.yaml"
CONCEPT_NAME = "concept.md"
DEBRIEF_NAME = "debrief.md"

# Lesson text cites manifest references as [R1], [R2], ... (1-based).
CITATION_RE = re.compile(r"\[R([0-9]+)\]")

# Directories starting with "_" (such as the contributor template) are valid
# labs for tooling and tests but are not shown to learners.
HIDDEN_PREFIX = "_"

CATALOG_DIR = Path(__file__).parent / "catalog"


class ManifestError(ValueError):
    """A lab could not be loaded. ``problems`` lists every issue found."""

    def __init__(self, path: Path, problems: list[str]) -> None:
        self.path = path
        self.problems = problems
        bullet_list = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"Invalid lab at {path}:\n{bullet_list}")


class LabContent(BaseModel):
    """A validated lab: its manifest plus the lesson text that ships with it."""

    model_config = ConfigDict(frozen=True)

    manifest: LabManifest
    directory: Path
    concept_md: str
    debrief_md: str
    quiz: Quiz | None = None


class LabCatalog(BaseModel):
    """All loaded labs, keyed by id, in curriculum order."""

    model_config = ConfigDict(frozen=True)

    labs: dict[str, LabContent]

    def get(self, lab_id: str) -> LabContent | None:
        return self.labs.get(lab_id)

    def by_track(self) -> dict[int, list[LabContent]]:
        """Labs grouped by track number; every track is present, possibly empty."""
        grouped: dict[int, list[LabContent]] = {track: [] for track in TRACKS}
        for lab in self.labs.values():
            grouped[lab.manifest.track].append(lab)
        return grouped


def _describe(error: Any) -> str:
    """Turn one pydantic error into 'field.path: what is wrong (got ...)'."""
    location = ".".join(str(part) for part in error["loc"]) or "(manifest)"
    message = str(error["msg"]).removeprefix("Value error, ")
    shown = repr(error.get("input"))
    if len(shown) > 60:
        shown = shown[:57] + "..."
    return f"{location}: {message} (got {shown})"


def _load_yaml(path: Path) -> dict[str, Any]:
    """Read a YAML mapping, turning every way it can be wrong into a ManifestError."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(path, [f"{path.name} is missing"]) from exc
    except yaml.YAMLError as exc:
        raise ManifestError(path, [f"not valid YAML: {exc}"]) from exc
    if not isinstance(raw, dict):
        raise ManifestError(path, ["the top level must be a mapping of field names to values"])
    return raw


def load_manifest(path: Path) -> LabManifest:
    """Parse and validate one ``lab.yaml``; raise :class:`ManifestError` if invalid."""
    raw = _load_yaml(path)
    try:
        return LabManifest.model_validate(raw)
    except ValidationError as exc:
        raise ManifestError(path, [_describe(error) for error in exc.errors()]) from exc


def load_quiz(path: Path) -> Quiz:
    """Parse and validate one ``quiz.yaml``; raise :class:`ManifestError` if invalid."""
    raw = _load_yaml(path)
    try:
        return Quiz.model_validate(raw)
    except ValidationError as exc:
        raise ManifestError(path, [_describe(error) for error in exc.errors()]) from exc


def _check_citations(name: str, text: str, reference_count: int) -> list[str]:
    """Every [Rn] in lesson text must point at a reference that exists."""
    return [
        f"{name}: cites [R{number}] but the manifest has only {reference_count} reference(s)"
        for number in sorted({int(found) for found in CITATION_RE.findall(text)})
        if not 1 <= number <= reference_count
    ]


def load_lab(directory: Path) -> LabContent:
    """Load one lab directory: manifest, concept page and debrief."""
    manifest_path = directory / MANIFEST_NAME
    manifest = load_manifest(manifest_path)
    problems: list[str] = []
    texts: dict[str, str] = {}
    for name in (CONCEPT_NAME, DEBRIEF_NAME):
        file_path = directory / name
        if not file_path.is_file():
            problems.append(f"{name} is missing")
            continue
        texts[name] = file_path.read_text(encoding="utf-8")
        if not texts[name].strip():
            problems.append(f"{name} is empty")
        problems.extend(_check_citations(name, texts[name], len(manifest.references)))
    if DEBRIEF_NAME in texts and not CITATION_RE.search(texts[DEBRIEF_NAME]):
        problems.append(f"{DEBRIEF_NAME}: must cite at least one reference as [R1], [R2], ...")
    if problems:
        raise ManifestError(manifest_path, problems)
    quiz_path = directory / QUIZ_NAME
    return LabContent(
        manifest=manifest,
        directory=directory,
        concept_md=texts[CONCEPT_NAME],
        debrief_md=texts[DEBRIEF_NAME],
        # Optional at load time so a lab can be developed before its quiz is
        # written; tests/test_labs.py requires one for every lab shown to learners.
        quiz=load_quiz(quiz_path) if quiz_path.is_file() else None,
    )


def _sort_key(lab: LabContent) -> tuple[int, int]:
    return (lab.manifest.track, int(lab.manifest.id[1:]))


def discover_labs(root: Path = CATALOG_DIR, include_hidden: bool = False) -> LabCatalog:
    """Load every lab under ``root`` and check the catalog as a whole.

    Raises :class:`ManifestError` for the first invalid lab, or for catalog-level
    problems (duplicate ids, prerequisites that do not exist).
    """
    loaded: list[LabContent] = []
    if root.is_dir():
        for directory in sorted(p for p in root.iterdir() if p.is_dir()):
            if directory.name.startswith(("__", ".")):
                continue  # __pycache__ and dot-directories are never labs
            if directory.name.startswith(HIDDEN_PREFIX) and not include_hidden:
                continue
            if not (directory / MANIFEST_NAME).is_file():
                raise ManifestError(directory / MANIFEST_NAME, [f"{MANIFEST_NAME} is missing"])
            loaded.append(load_lab(directory))

    labs: dict[str, LabContent] = {}
    for lab in sorted(loaded, key=_sort_key):
        if lab.manifest.id in labs:
            other = labs[lab.manifest.id].directory
            raise ManifestError(
                lab.directory / MANIFEST_NAME,
                [f"duplicate lab id {lab.manifest.id!r} (also in {other})"],
            )
        labs[lab.manifest.id] = lab
    for lab in labs.values():
        missing = sorted(set(lab.manifest.prerequisites) - set(labs))
        if missing and not lab.directory.name.startswith(HIDDEN_PREFIX):
            raise ManifestError(
                lab.directory / MANIFEST_NAME,
                [f"prerequisites {missing} are not labs in this catalog"],
            )
    return LabCatalog(labs=labs)
