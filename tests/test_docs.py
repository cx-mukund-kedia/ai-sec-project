"""Documentation that states numbers must agree with the code that owns them."""

from __future__ import annotations

import re
from pathlib import Path

from ailab import config

DOCS = Path(__file__).parent.parent / "docs"


def test_simulated_model_doc_matches_config() -> None:
    text = (DOCS / "simulated_model.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `([A-Z_]+)` \| ([0-9.]+) \|", text, flags=re.MULTILINE))
    documented_sim = {name for name in rows if name.startswith("SIM_")}
    defined_sim = {name for name in vars(config) if name.startswith("SIM_")}
    assert documented_sim == defined_sim, "the doc's table and config.py list different constants"
    for name, shown in rows.items():
        assert float(shown) == float(getattr(config, name)), f"{name} is {shown} in the doc"


def test_simulated_model_doc_carries_the_disclaimer() -> None:
    text = (DOCS / "simulated_model.md").read_text(encoding="utf-8")
    assert "is not a language model" in text
    assert "not a measurement of any real model" in text
    for rule in range(1, 9):
        assert f"### Rule {rule}:" in text
