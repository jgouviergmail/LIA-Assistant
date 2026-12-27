#!/usr/bin/env python3
"""The page of the architecture plan: what it shows, and how it becomes ONE file.

``build`` assembles the page's data from the hand-written plan and from what was
measured; ``render`` puts that data, the stylesheet and the script inside the
skeleton, so the result needs nothing beside itself. Text typed plainly in a plan
file, and the prose of the living maps, leave here in French typography.

Called by ``architecture_plan.py``, which checks the plan first: nothing here
decides whether the plan is true.

Standard library only.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypeVar

from architecture_claims import core_plan, covering, drawn_by, sub_architectures, zone_owner
from architecture_measure import Measured
from architecture_readers import Json, read_text
from doc_maps import IconNode, IconNotRead, icon_has_shape, read_lucide_icon

# Icon the page draws for a box that names none.
DEFAULT_NODE_ICON = "circle-dot"
# What the living maps hold as French prose, by section: the page writes it with the
# typography of its own text. Every other field there is an identifier and stays as read.
MAP_PROSE: dict[str, tuple[str, ...]] = {
    "layers": ("name", "summary"),
    "bricks": ("name", "role", "stack"),
    "flows": ("name", "summary"),
    "groups": ("name", "summary"),
    "fbricks": ("name", "role", "goal"),
    "fflows": ("name", "summary"),
    "themes": ("name",),
    "adrs": ("title", "sum"),
}
# The sections of the maps whose items carry an icon.
MAP_ICON_SECTIONS = ("layers", "bricks", "flows", "groups", "fbricks", "fflows", "themes")
BOX_FIELDS = ("icon", "kind", "brick", "bricks", "path", "adr", "lst")
ZONE_FIELDS = ("id", "outer", "plan")
ARROW_HINTS = ("k", "frm", "to", "arc", "fx", "tx", "lt")
DIAGRAM_HINTS = ("nw", "gx", "gy", "top", "journeys")
PLACEHOLDER_RE = re.compile(r"@@(TITLE|DESCRIPTION|CSS|JS|DATA)@@")
# The lines of the coverage view. Each is computed here (``coverage_values``) and
# said in a sentence of ``plan.json`` (``words.coverage``), which also orders them.
COVERAGE_LINES = (
    "tech_drawn",
    "tech_global",
    "func_drawn",
    "domains",
    "modules",
    "packages",
    "core",
    "zones",
    "web_folders",
    "slots",
    "key_families",
    "services",
    "tables",
    "jobs",
    "decisions",
)

Item = TypeVar("Item")


def french(text: str) -> str:
    """French typography for prose: apostrophes and non-breaking spaces."""
    if not text:
        return text
    out = text.replace("'", "\u2019")
    for mark in (":", ";", "?", "!"):
        out = out.replace(" " + mark, "\u00a0" + mark)
    return out.replace("\u00ab ", "\u00ab\u00a0").replace(" \u00bb", "\u00a0\u00bb")


def shown(value: int) -> str:
    """A count as the page writes it: thousands apart by a thin space."""
    return f"{value:,}".replace(",", "\u202f")


# -------------------------------------------------------------------- the icons


def icon_names(plan: Json, measured: Measured) -> set[str]:
    """Every icon the page draws: the maps', the views', the boxes', the page's own."""
    names = {DEFAULT_NODE_ICON, *plan.get("chromeIcons", []), plan["doctrine"]["icon"]}
    for section in MAP_ICON_SECTIONS:
        names |= {item["icon"] for item in measured.maps[section]}
    names |= {view["icon"] for view in plan["staticViews"]}
    for sub in plan["plans"]:
        names.add(sub["icon"])
        for diagram in sub["diagrams"]:
            names |= {node["icon"] for node in diagram["nodes"] if node.get("icon")}
    return names


def resolve_icons(
    names: set[str], vendored: dict[str, list[IconNode]], icons_dir: Path
) -> tuple[dict[str, list[IconNode]], list[str]]:
    """Give each icon its shape: the vendored one, else the installed package's.

    Args:
        names: The icons the page draws.
        vendored: The icons already held, by name.
        icons_dir: The icons directory of the installed lucide-react.

    Returns:
        The icons with their shape, and one sentence per icon that has none.
    """
    icons: dict[str, list[IconNode]] = {}
    failures: list[str] = []
    for name in sorted(names):
        held = vendored.get(name)
        if held is not None and icon_has_shape(held):
            icons[name] = held
            continue
        try:
            icons[name] = read_lucide_icon(icons_dir, name)
        except IconNotRead as failure:
            failures.append(str(failure))
    return icons, failures


# ---------------------------------------------------------------- the diagrams


def _box(node: Json) -> Json:
    box: Json = {
        "id": node["id"],
        "c": node["c"],
        "r": node["r"],
        "t": french(node["t"]),
        "s": french(node.get("s", "")),
    }
    box.update({key: node[key] for key in BOX_FIELDS if node.get(key)})
    if node.get("d"):
        box["d"] = french(node["d"])
    if node.get("out"):
        box["out"] = [french(text) for text in node["out"]]
    return box


def _zone(zone: Json) -> Json:
    drawn: Json = {"t": french(zone["t"]), "nodes": zone["nodes"]}
    drawn.update({key: zone[key] for key in ZONE_FIELDS if zone.get(key)})
    return drawn


def _arrow(edge: Json) -> Json:
    arrow: Json = {"a": edge["a"], "b": edge["b"]}
    if edge.get("l"):
        arrow["l"] = french(edge["l"])
    arrow.update({key: edge[key] for key in ARROW_HINTS if key in edge})
    return arrow


def _diagram(diagram: Json) -> Json:
    out: Json = {
        "caption": french(diagram.get("caption", "")),
        "nodes": [_box(node) for node in diagram["nodes"]],
        "edges": [_arrow(edge) for edge in diagram["edges"]],
        "zones": [_zone(zone) for zone in diagram.get("zones", [])],
        "scenarios": [
            {
                "id": scenario["id"],
                "t": french(scenario["t"]),
                "nodes": scenario["nodes"],
                "note": french(scenario.get("note", "")),
            }
            for scenario in diagram.get("scenarios", [])
        ],
    }
    if diagram.get("title"):
        out["title"] = french(diagram["title"])
    out.update({key: diagram[key] for key in DIAGRAM_HINTS if key in diagram})
    return out


def _table(spec: Json, measured: Measured, words: Json) -> Json:
    """A generated table as the page shows it: what was measured, under the plan's words."""
    generated = measured.tables_by_key[spec["key"]]
    out: Json = {"title": french(spec["title"]), "note": french(spec.get("note", ""))}
    if "chips" in generated:
        out["chips"] = generated["chips"]
        out["count"] = len(generated["chips"])
        return out
    core = generated.get("core")
    out["cols"] = [french(column) for column in words["tables"][spec["key"]]]
    # A service with no profile is one every start runs: the plan has the word for it.
    out["rows"] = [
        [words["coreService"] if at == core and not cell else cell for at, cell in enumerate(row)]
        for row in generated["rows"]
    ]
    out["mono"] = generated.get("mono", [])
    out["count"] = len(generated["rows"])
    return out


def _facts(pairs: list[list[str]], measured: Measured) -> list[Json]:
    return [
        {
            "v": shown(measured.counts[value]) if value in measured.counts else value,
            "l": french(label),
        }
        for value, label in pairs
    ]


def _sub_architecture(sub: Json, measured: Measured, words: Json) -> Json:
    return {
        "id": sub["id"],
        "nav": french(sub["nav"]),
        "icon": sub["icon"],
        "title": french(sub["title"]),
        "lede": french(sub["lede"]),
        "wide": bool(sub.get("wide")),
        "diagrams": [_diagram(diagram) for diagram in sub["diagrams"]],
        "rules": [
            {
                "t": french(rule["t"]),
                "d": french(rule["d"]),
                "door": rule.get("door"),
                "file": rule.get("file"),
                "adr": rule.get("adr", []),
            }
            for rule in sub.get("rules", [])
        ],
        "bricks": sub.get("bricks", []),
        "facts": _facts(sub.get("facts", []), measured),
        "tables": [
            _table(table, measured, words)
            for table in sub.get("tables", [])
            if table["key"] in measured.tables_by_key
        ],
    }


def _doctrine(doctrine: Json) -> Json:
    return {
        "id": doctrine["id"],
        "nav": french(doctrine["nav"]),
        "icon": doctrine["icon"],
        "title": french(doctrine["title"]),
        "lede": french(doctrine["lede"]),
        "principles": [
            {"t": french(p["t"]), "d": french(p["d"]), "adr": p.get("adr", [])}
            for p in doctrine.get("principles", [])
        ],
        "doors": [
            {
                "area": door["area"],
                "s": french(door["s"]),
                "door": door["door"],
                "file": door.get("file"),
                "adr": door.get("adr", []),
            }
            for door in doctrine.get("doors", [])
        ],
    }


def _drawn(plan: Json, measured: Measured) -> Json:
    """What was written by hand, as the page receives it."""
    return {
        "nav": [{"t": french(group["t"]), "items": group["items"]} for group in plan["nav"]],
        "master": plan["master"],
        "aliases": plan.get("aliases", {}),
        "layerPlan": plan.get("layerPlan", {}),
        "connectors": {key: french(text) for key, text in plan.get("connectors", {}).items()},
        "staticViews": [
            {
                "id": view["id"],
                "nav": french(view["nav"]),
                "icon": view["icon"],
                "title": french(view["title"]),
                "lede": french(view["lede"]),
            }
            for view in plan["staticViews"]
        ],
        "plans": [_sub_architecture(sub, measured, plan["words"]) for sub in plan["plans"]],
        "doctrine": _doctrine(plan["doctrine"]),
    }


# ----------------------------------------------------------- what was measured


def _map_prose(items: list[Json], prose: tuple[str, ...]) -> list[Json]:
    """The items of one section of the maps, their prose written as the page writes French."""
    written: list[Json] = []
    for item in items:
        shown_item = dict(item)
        for name in prose:
            value = item.get(name)
            if isinstance(value, str):
                shown_item[name] = french(value)
            elif isinstance(value, list):
                shown_item[name] = [french(text) for text in value]
        if "steps" in item:
            shown_item["steps"] = [{**step, "t": french(step["t"])} for step in item["steps"]]
        written.append(shown_item)
    return written


def _areas(plan: Json, measured: Measured) -> list[Json]:
    """Each zone of the repository with the sub-architecture that claims it, or why none does."""
    areas: list[Json] = []
    for zone, files in sorted(measured.zones.items()):
        owner = zone_owner(plan, zone)
        if owner is None:
            continue
        target = plan["claims"]["repoAreas"][owner]
        claim: Json = {"note": french(target[1:])} if target.startswith("=") else {"plan": target}
        areas.append({"p": zone, "files": files, **claim})
    return areas


def _share(items: Iterable[Item], holds: Callable[[Item], object]) -> tuple[int, int]:
    """How many items hold, out of how many."""
    listed = list(items)
    return sum(1 for item in listed if holds(item)), len(listed)


def _whole(count: int) -> tuple[int, int]:
    """A list shown entire: every item of it is on the page."""
    return count, count


def coverage_values(
    plan: Json, measured: Measured, areas: list[Json]
) -> dict[str, tuple[int, int]]:
    """What each line of the coverage view found: how many hold, out of how many.

    Args:
        plan: The hand-written plan.
        measured: The repository as measured.
        areas: The zones of the repository that an area claims.

    Returns:
        One pair per line of ``COVERAGE_LINES``, by its id.
    """
    focus = sub_architectures(plan)
    drawn = drawn_by(plan)
    by_domain, by_module = covering(plan, measured)
    maps, counts = measured.maps, measured.counts
    tech = [brick["id"] for brick in maps["bricks"]]
    func = [brick["id"] for brick in maps["fbricks"]]
    packages = plan["claims"]["agentsPackages"]
    return {
        "tech_drawn": _share(tech, lambda b: drawn.get(b, set()) & focus),
        "tech_global": _share(tech, lambda b: plan["master"] in drawn.get(b, set())),
        "func_drawn": _share(func, lambda b: drawn.get(b, set()) & focus),
        "domains": _share(by_domain.values(), bool),
        "modules": _share(by_module.values(), bool),
        "packages": _share(measured.packages, lambda p: p["n"] in packages),
        "core": _share(measured.core, lambda e: core_plan(plan, e["n"])),
        "zones": (len(areas), len(measured.zones)),
        "web_folders": _whole(counts.get("web_folders", 0)),
        "slots": _whole(counts.get("llm_slots", 0)),
        "key_families": _whole(counts.get("key_families", 0)),
        "services": _whole(len(measured.services)),
        "tables": _whole(len(measured.tables)),
        "jobs": _whole(len(measured.jobs)),
        "decisions": _whole(len(maps["adrs"])),
    }


def _coverage(plan: Json, measured: Measured, areas: list[Json]) -> list[Json]:
    """The lines of the coverage view, each said in the sentence the plan gives it.

    A sentence may name a measured count between braces: it is written as the
    page writes every count.
    """
    values = coverage_values(plan, measured, areas)
    numbers = {name: shown(value) for name, value in measured.counts.items()}
    return [
        {
            "l": french(line["l"].format_map(numbers)),
            "n": values[line["id"]][0],
            "of": values[line["id"]][1],
        }
        for line in plan["words"]["coverage"]
    ]


def _data(plan: Json, measured: Measured, icons: dict[str, list[IconNode]]) -> Json:
    """What was measured, each unit with the sub-architectures that answer for it."""
    maps = measured.maps
    by_domain, by_module = covering(plan, measured)
    packages = plan["claims"]["agentsPackages"]
    areas = _areas(plan, measured)
    return {
        "meta": {
            "version": maps["version"],
            "releaseDate": maps["releaseDate"],
            "repo": maps["repo"],
            "counts": {name: shown(value) for name, value in measured.counts.items()},
        },
        **{section: _map_prose(maps[section], prose) for section, prose in MAP_PROSE.items()},
        "domains": [{**d, "plans": by_domain[d["n"]]} for d in measured.domains],
        "infra": [{**m, "plans": by_module[m["n"]]} for m in measured.infra],
        "packages": [{**p, "plan": packages.get(p["n"], "")} for p in measured.packages],
        "core": [{**e, "plan": core_plan(plan, e["n"])} for e in measured.core],
        "tables": measured.tables,
        "services": measured.services,
        "jobs": measured.jobs,
        "areas": areas,
        "coverage": _coverage(plan, measured, areas),
        "icons": icons,
    }


# --------------------------------------------------------------------- the page


def build(plan: Json, measured: Measured, icons: dict[str, list[IconNode]]) -> Json:
    """Assemble everything the page shows.

    Args:
        plan: The hand-written plan, already checked.
        measured: The repository as measured.
        icons: The icons the page draws, with their shape.

    Returns:
        The page's data: the measured ``data``, the drawn ``plans``, the ``page`` title.
    """
    page = plan.get("page", {})
    return {
        "page": {
            "title": french(page.get("title", "")),
            "description": french(page.get("description", "")),
        },
        "data": _data(plan, measured, icons),
        "plans": _drawn(plan, measured),
    }


def render(payload: Json, templates: Path) -> str:
    """Render the page as ONE file: skeleton, style, script and data together.

    Args:
        payload: What ``build`` assembled.
        templates: The directory holding ``page.html``, ``plan.css`` and ``plan.js``.

    Returns:
        The page.

    Raises:
        ValueError: The style or the script would close the element that carries it.
    """
    style = read_text(templates / "plan.css").strip()
    script = read_text(templates / "plan.js").strip()
    if "</style" in style.lower() or "</script" in script.lower():
        raise ValueError("plan.css or plan.js closes the element that carries it")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    values = {
        "TITLE": html.escape(payload["page"]["title"]),
        "DESCRIPTION": html.escape(payload["page"]["description"]),
        "CSS": style,
        "JS": script,
        # JSON inside a script element: no `<` survives, so no text can close it.
        "DATA": data.replace("<", "\\u003c"),
    }
    skeleton = read_text(templates / "page.html")
    return PLACEHOLDER_RE.sub(lambda match: values[match.group(1)], skeleton)
