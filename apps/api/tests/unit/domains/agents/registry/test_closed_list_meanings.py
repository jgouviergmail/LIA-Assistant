"""A closed list a model fills is published with what each value means (ADR-184 amendment 2026-12-13).

Production 2026-12-13: the planner received the cinema tool's ``view`` as an enum
without its description (an optional parameter's words were dropped), wrote the
tool's prose (``now_showing``) and the tool refused it. Replayed on the real
router and planner nodes: 19 plans in 20 refused without the meaning, none with it.

Three facts, held on the WHOLE native catalogue:
- a closed list's description names each of its values: a value it never names
  has no meaning a model can read;
- the planner reads every parameter's description;
- the initiative reads each closed list, and its meaning.
"""

from __future__ import annotations

import re

import pytest

from src.domains.agents.nodes.initiative_prompt_parts import format_tools_for_prompt
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.closed_lists import NAMEABLE_LIST_MAX, closed_values
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

pytestmark = pytest.mark.unit


def _names(description: str, value: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(value)}(?!\w)", description, re.IGNORECASE) is not None


def _closed_parameters(
    manifests: dict[str, ToolManifest],
) -> list[tuple[str, str, tuple[str, ...]]]:
    return [
        (manifest.name, parameter.name, values)
        for manifest in manifests.values()
        for parameter in manifest.parameters
        if (values := closed_values(parameter))
    ]


def test_the_catalogue_has_closed_lists_to_hold(manifests: dict[str, ToolManifest]) -> None:
    # A guard that runs for no case guards nothing.
    assert len(_closed_parameters(manifests)) > 30


def test_every_closed_list_names_each_of_its_values(manifests: dict[str, ToolManifest]) -> None:
    unnamed: list[str] = []
    for manifest in manifests.values():
        for parameter in manifest.parameters:
            values = closed_values(parameter)
            if not values:
                continue
            description = " ".join((parameter.description or "").split())
            if len(values) > NAMEABLE_LIST_MAX:
                # A vocabulary of identifiers (countries, languages): what kind, not each.
                if not description:
                    unnamed.append(f"{manifest.name}.{parameter.name}: no description")
                continue
            missing = [value for value in values if not _names(description, value)]
            if missing:
                unnamed.append(f"{manifest.name}.{parameter.name}: {missing}")
    assert not unnamed, "closed-list values with no stated meaning:\n" + "\n".join(unnamed)


def test_the_planner_reads_every_parameter_description(
    manifests: dict[str, ToolManifest],
) -> None:
    service = SmartCatalogueService(AgentRegistry())
    dropped = [
        f"{manifest.name}.{parameter.name}"
        for manifest in manifests.values()
        for parameter, rendered in zip(
            manifest.parameters, service._manifest_to_dict(manifest)["parameters"], strict=True
        )
        if parameter.description and rendered.get("description") != parameter.description
    ]
    assert not dropped, f"descriptions the planner never reads: {dropped}"


def test_the_initiative_reads_each_closed_list_and_its_meaning(
    manifests: dict[str, ToolManifest],
) -> None:
    missing: list[str] = []
    for manifest in manifests.values():
        line = format_tools_for_prompt([manifest])
        for parameter in manifest.parameters:
            values = closed_values(parameter)
            if not values or len(values) > NAMEABLE_LIST_MAX:
                continue
            if "{" + "|".join(values) + "}" not in line:
                missing.append(f"{manifest.name}.{parameter.name}: values")
            if " ".join((parameter.description or "").split()) not in line:
                missing.append(f"{manifest.name}.{parameter.name}: meaning")
    assert not missing, f"closed lists the initiative cannot read: {missing}"
