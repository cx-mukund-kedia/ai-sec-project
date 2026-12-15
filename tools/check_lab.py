"""Run the lab acceptance gate for ONE lab directory, before it is registered.

Usage (from the repository root, with the project installed):

    python tools/check_lab.py l03_system_prompt_leakage

The argument is the directory name under src/ailab/labs/catalog/. The script
validates lab.yaml, concept.md and debrief.md, imports the directory's
``scenario.py`` (which must define ``SCENARIO``), and checks that every
challenge's reference solution fires its oracle with defences off and does not
fire with each defence in ``fixed_by`` on.

Exit code 0 means the lab passes the gate. Then add one import line to
src/ailab/labs/registry.py and run the full test-suite.
"""

from __future__ import annotations

import importlib
import sys

from ailab.canary import CanaryFactory
from ailab.engines.simulated import SimulatedEngine
from ailab.labs.gate import check_lab, failures
from ailab.labs.loader import CATALOG_DIR, ManifestError, load_lab
from ailab.labs.runtime import Scenario


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    directory = CATALOG_DIR / argv[1]
    try:
        lab = load_lab(directory)
    except ManifestError as exc:
        print(f"FAIL  manifest and lesson files\n{exc}")
        return 1
    print(f"ok    manifest and lesson files ({lab.manifest.id}: {lab.manifest.title})")

    module = importlib.import_module(f"ailab.labs.catalog.{argv[1]}.scenario")
    scenario = getattr(module, "SCENARIO", None)
    if not isinstance(scenario, Scenario):
        print("FAIL  scenario.py must define SCENARIO, an instance of a Scenario subclass")
        return 1
    if scenario.lab_id != lab.manifest.id:
        print(f"FAIL  SCENARIO.lab_id is {scenario.lab_id!r} but lab.yaml says {lab.manifest.id!r}")
        return 1

    findings = check_lab(lab, scenario, CanaryFactory("check-lab-session"), SimulatedEngine())
    for finding in findings:
        print(f"{'ok  ' if finding.passed else 'FAIL'}  {finding.check}")
        if finding.detail:
            print(f"        {finding.detail}")
    failed = failures(findings)
    print(f"\n{len(findings) - len(failed)} of {len(findings)} gate checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
