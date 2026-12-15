"""Course-wide content that is not part of a single lab (the glossary)."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

GLOSSARY_PATH = Path(__file__).parent / "glossary.yaml"


class Term(BaseModel):
    """One glossary entry: plain definition first, optional detail for practitioners."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    term: str = Field(min_length=2)
    definition: str = Field(min_length=20)
    more: str = ""
    labs: list[str] = Field(default_factory=list)


class Glossary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    terms: list[Term]


def load_glossary(path: Path = GLOSSARY_PATH) -> Glossary:
    """Load and validate the glossary, sorted alphabetically (case-insensitive)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    glossary = Glossary.model_validate(raw)
    ordered = sorted(glossary.terms, key=lambda term: term.term.lower())
    return Glossary(terms=ordered)
