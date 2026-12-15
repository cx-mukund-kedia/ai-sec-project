"""Filesystem confinement: runtime file access stays inside the lab data directory.

WHY: principle 1 of the product brief says no component reads or writes files
outside ``labdata/``. Routing every runtime path through :func:`confine` turns
that sentence into a check that fails loudly, including for ``..`` tricks and
absolute paths, instead of a convention people have to remember.

(Reading the app's own packaged content, such as lab manifests and templates,
is not "runtime file access" in this sense: those are part of the program.)
"""

from __future__ import annotations

from pathlib import Path


class PathEscapeError(ValueError):
    """Raised when a path would resolve outside the lab data directory."""


def confine(data_dir: Path, relative: str | Path) -> Path:
    """Return ``data_dir / relative`` after proving it stays inside ``data_dir``."""
    root = data_dir.resolve()
    target = (root / relative).resolve()
    if target != root and root not in target.parents:
        raise PathEscapeError(f"{relative!s} resolves outside the lab data directory")
    return target


def ensure_data_dir(data_dir: Path) -> Path:
    """Create the data directory if needed and return its resolved path."""
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir.resolve()
