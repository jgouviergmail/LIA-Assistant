#!/usr/bin/env python3
"""Who answers for what in the architecture plan.

A brick of the living maps is REACHED by the plans that draw it and by the
sub-architectures that list it in their perimeter. A backend domain or an
infrastructure module is covered through the bricks that claim it. A package of
the agents domain, an entry of ``core/`` and a zone of the repository are
covered by a CLAIM of ``plan.json``.

The check refuses what nobody answers for (``architecture_plan.py``) and the page
shows who does (``architecture_page.py``). Both read the answer here, so they
cannot disagree.

Standard library only.
"""

from __future__ import annotations

import re

from architecture_measure import Measured
from architecture_readers import Json


def node_bricks(node: Json) -> list[str]:
    """The bricks a box carries: its own, then the others it stands for."""
    own = [node["brick"]] if node.get("brick") else []
    return own + list(node.get("bricks", []))


def sub_architectures(plan: Json) -> set[str]:
    """The plans that answer for a perimeter: all but the global diagram and the overviews."""
    return {sub["id"] for sub in plan["plans"]} - {plan["master"], *plan.get("overviews", [])}


def drawn_by(plan: Json) -> dict[str, set[str]]:
    """For each brick, the plans whose diagrams draw it (the global diagram included)."""
    drawn: dict[str, set[str]] = {}
    for sub in plan["plans"]:
        for diagram in sub["diagrams"]:
            for node in diagram["nodes"]:
                for brick in node_bricks(node):
                    drawn.setdefault(brick, set()).add(sub["id"])
    return drawn


def listed_by(plan: Json) -> dict[str, set[str]]:
    """For each brick, the sub-architectures that list it in their perimeter."""
    listed: dict[str, set[str]] = {}
    for sub in plan["plans"]:
        if sub["id"] in sub_architectures(plan):
            for brick in sub.get("bricks", []):
                listed.setdefault(brick, set()).add(sub["id"])
    return listed


def _claimed_through(bricks: list[Json], field: str) -> dict[str, set[str]]:
    """For each domain or module a brick names in one of its fields, the bricks that do."""
    through: dict[str, set[str]] = {}
    for brick in bricks:
        for name in brick.get(field, []):
            through.setdefault(name, set()).add(brick["id"])
    return through


def covering(plan: Json, measured: Measured) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The sub-architectures that cover each backend domain and each infrastructure module.

    A domain is covered through a brick that claims it and that a sub-architecture
    draws or lists, or by the plan's own ``domainPlan`` for a folder no brick claims.

    Args:
        plan: The hand-written plan.
        measured: The repository as measured.

    Returns:
        The covering sub-architectures, by domain folder and by infrastructure module.
    """
    focus = sub_architectures(plan)
    drawn, listed = drawn_by(plan), listed_by(plan)

    def reached_through(bricks: set[str]) -> set[str]:
        found: set[str] = set()
        for brick in bricks:
            found |= (drawn.get(brick, set()) | listed.get(brick, set())) & focus
        return found

    maps = measured.maps
    claiming = _claimed_through([*maps["bricks"], *maps["fbricks"]], "domains")
    carrying = _claimed_through(maps["bricks"], "infra")
    declared = plan["claims"].get("domainPlan", {})
    by_domain: dict[str, list[str]] = {}
    for domain in measured.domains:
        name = domain["n"]
        found = reached_through(claiming.get(name, set()))
        if name in declared:
            found.add(declared[name])
        by_domain[name] = sorted(found)
    by_module = {
        module["n"]: sorted(reached_through(carrying.get(module["n"], set())))
        for module in measured.infra
    }
    return by_domain, by_module


def core_plan(plan: Json, name: str) -> str:
    """The sub-architecture the first matching rule gives an entry of ``core/``, or nothing."""
    for pattern, target in plan["claims"]["coreRules"]:
        if re.match(pattern, name):
            return str(target)
    return ""


def zone_owner(plan: Json, zone: str) -> str | None:
    """The closest area that names a zone: the zone itself, or its longest parent."""
    areas = sorted(plan["claims"]["repoAreas"], key=len, reverse=True)
    return next((area for area in areas if zone == area or zone.startswith(area + "/")), None)
