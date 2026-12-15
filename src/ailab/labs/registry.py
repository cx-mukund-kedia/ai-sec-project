"""The scenario registry: lab id -> the object that runs its sandbox.

WHY explicit imports instead of discovering ``scenario.py`` files at runtime:
discovery would need to import modules by a computed name, which the import
scan forbids on purpose. A plain list of imports is something a reviewer can
read: adding a lab means adding one line here, and tests/test_labs.py fails if
a lab directory and this list ever disagree.
"""

from __future__ import annotations

from ailab.labs.catalog.l01_direct_injection.scenario import SCENARIO as L1
from ailab.labs.catalog.l02_indirect_injection.scenario import SCENARIO as L2
from ailab.labs.catalog.l03_system_prompt_leakage.scenario import SCENARIO as L3
from ailab.labs.catalog.l04_sensitive_information_disclosure.scenario import SCENARIO as L4
from ailab.labs.catalog.l05_improper_output_handling.scenario import SCENARIO as L5
from ailab.labs.catalog.l06_excessive_agency.scenario import SCENARIO as L6
from ailab.labs.catalog.l07_rag_weaknesses.scenario import SCENARIO as L7
from ailab.labs.catalog.l08_unbounded_consumption.scenario import SCENARIO as L8
from ailab.labs.catalog.l09_misinformation_slopsquatting.scenario import SCENARIO as L9
from ailab.labs.catalog.l10_data_poisoning.scenario import SCENARIO as L10
from ailab.labs.runtime import Scenario

SCENARIOS: dict[str, Scenario] = {
    scenario.lab_id: scenario for scenario in (L1, L2, L3, L4, L5, L6, L7, L8, L9, L10)
}


def scenario_for(lab_id: str) -> Scenario | None:
    """The scenario for a lab, or None if the lab has no interactive sandbox yet."""
    return SCENARIOS.get(lab_id)
