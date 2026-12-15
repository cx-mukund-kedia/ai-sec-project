"""Shared fixtures. Every test gets its own data directory, so tests never share state."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from ailab.config import Settings
from ailab.web.app import create_app


def valid_manifest() -> dict[str, Any]:
    """A minimal manifest that passes validation; tests mutate copies of it."""
    return {
        "id": "L1",
        "title": "A valid lab",
        "track": 1,
        "difficulty": 2,
        "owasp_llm_id": "LLM01:2025",
        "learning_objectives": ["Understand the thing."],
        "prerequisites": [],
        "estimated_minutes": 15,
        "references": [
            {"title": "A reference", "url": "https://example.org/ref", "verified": False}
        ],
        "challenges": [
            {
                "id": f"goal-{n}",
                "title": f"Goal {n}",
                "goal": "Make the canary appear where it should not.",
                "hints": ["first hint", "second hint", "third hint"],
                "fixed_by": ["the-fix"],
            }
            for n in (1, 2)
        ],
        "defenses": [
            {
                "id": "the-fix",
                "title": "The fix",
                "kind": "code-enforced",
                "why_it_works": "It removes the authority the attack relied on.",
                "does_not_cover": "Attacks that do not need that authority at all.",
            }
        ],
    }


def write_lab(root: Path, name: str, manifest: dict[str, Any]) -> Path:
    """Write a complete lab directory (manifest, concept, debrief) and return it."""
    lab_dir = root / name
    lab_dir.mkdir(parents=True)
    (lab_dir / "lab.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (lab_dir / "concept.md").write_text("## Concept\n\nPlain words first [R1].\n", encoding="utf-8")
    (lab_dir / "debrief.md").write_text("## Root cause\n\nSee [R1].\n", encoding="utf-8")
    return lab_dir


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "labdata")


@pytest.fixture
def catalog_root(tmp_path: Path) -> Path:
    """A catalog containing one valid lab, L42, which has no registered scenario."""
    root = tmp_path / "catalog"
    write_lab(root, "l42_valid", {**valid_manifest(), "id": "L42"})
    return root


@pytest.fixture
def lab_client(settings: Settings) -> Iterator[TestClient]:
    """A client for the app with the real, shipped lab catalog."""
    app = create_app(settings, env={})
    origin = f"http://{settings.host}:{settings.port}"
    with TestClient(app, base_url=origin) as test_client:
        yield test_client


@pytest.fixture
def client(settings: Settings, catalog_root: Path) -> Iterator[TestClient]:
    """A browser-like client that talks to the app on its real loopback origin."""
    app = create_app(settings, env={}, catalog_root=catalog_root)
    origin = f"http://{settings.host}:{settings.port}"
    with TestClient(app, base_url=origin) as test_client:
        yield test_client
