#!/usr/bin/env python3
"""The living maps, as the architecture plan needs them (``architecture_measure.py``).

The plan draws the bricks, the journeys and the decisions of the living maps: it
keeps no copy of them. This module reads the maps' own data files — the structure
and the French words (``apps/web/src/data/maps``, kept true by ``doc_maps.py``) —
and joins them into the rows the page shows.

Standard library only.
"""

from __future__ import annotations

from architecture_readers import Json, Tree

MAPS_DATA = "apps/web/src/data/maps"
MAPS = ("technical", "functional", "history")


def _journeys(structure: Json, said: Json) -> list[Json]:
    out: list[Json] = []
    for flow in structure["flows"]:
        words = said["flows"][flow["id"]]
        steps = [{"b": b, "t": t} for b, t in zip(flow["steps"], words["steps"], strict=True)]
        out.append(
            {
                "id": flow["id"],
                "icon": flow["icon"],
                "name": words["name"],
                "summary": words["summary"],
                "steps": steps,
            }
        )
    return out


def _technical_bricks(tree: Tree, tech: Json, said: Json) -> list[Json]:
    bricks: list[Json] = []
    for brick in tech["bricks"]:
        words = said["bricks"][brick["id"]]
        paths = brick.get("paths", [])
        bricks.append(
            {
                "id": brick["id"],
                "layer": brick["layer"],
                "icon": brick["icon"],
                "name": words["name"],
                "role": words["role"],
                "stack": words.get("stack", []),
                # A path the map still names but the repository no longer holds is
                # said, never shown as live.
                "paths": [p for p in paths if tree.has(p)],
                "gone": [p for p in paths if not tree.has(p)],
                "domains": brick.get("domains", []),
                "infra": brick.get("infra", []),
                "deps": brick.get("deps", []),
            }
        )
    return bricks


def _functional_bricks(func: Json, said: Json) -> list[Json]:
    return [
        {
            "id": brick["id"],
            "group": brick["group"],
            "icon": brick["icon"],
            "name": said["bricks"][brick["id"]]["name"],
            "role": said["bricks"][brick["id"]]["role"],
            "goal": said["bricks"][brick["id"]].get("goal", ""),
            "domains": brick.get("domains", []),
            "surfaces": brick.get("surfaces", []),
            "deps": brick.get("deps", []),
        }
        for brick in func["bricks"]
    ]


def _decisions(hist: Json, said: Json, files: Json) -> list[Json]:
    decisions: list[Json] = []
    for entry in hist["entries"]:
        key = str(entry["adr"])
        words = said["entries"].get(key, {})
        decisions.append(
            {
                "n": entry["adr"],
                "date": entry.get("date", ""),
                "theme": entry.get("theme", ""),
                "title": words.get("title", ""),
                "sum": words.get("summary", ""),
                "t": entry.get("technical", []),
                "f": entry.get("functional", []),
                "file": files.get(key, ""),
            }
        )
    return decisions


def _bands(items: list[Json], said: Json) -> list[Json]:
    """Layers or families: what the structure says, then every word said of each."""
    return [{"id": x["id"], "icon": x["icon"], "tone": x["tone"], **said[x["id"]]} for x in items]


def read_maps(tree: Tree) -> Json:
    """The living maps in French.

    Args:
        tree: The files of the repository.

    Returns:
        The layers, bricks, journeys, families, themes and decisions, the release
        (``version``, ``releaseDate``), the counts the maps declare and the
        repository address.
    """
    tech, func, hist = (tree.json(f"{MAPS_DATA}/{name}.json") for name in MAPS)
    said_tech, said_func, said_hist = (
        tree.json(f"{MAPS_DATA}/text/{name}.fr.json") for name in MAPS
    )
    facts = tree.json(f"{MAPS_DATA}/facts.json")
    return {
        "layers": _bands(tech["layers"], said_tech["layers"]),
        "bricks": _technical_bricks(tree, tech, said_tech),
        "flows": _journeys(tech, said_tech),
        "groups": _bands(func["groups"], said_func["groups"]),
        "fbricks": _functional_bricks(func, said_func),
        "fflows": _journeys(func, said_func),
        "themes": [
            {
                "id": x["id"],
                "icon": x["icon"],
                "tone": x["tone"],
                "name": said_hist["themes"][x["id"]]["name"],
            }
            for x in hist["themes"]
        ],
        "adrs": _decisions(hist, said_hist, facts["adrFiles"]),
        "version": facts["version"],
        "releaseDate": facts["releaseDate"],
        "adrFiles": len(facts["adrFiles"]),
        "declaredDomains": facts["domains"],
        "declaredInfra": facts["infra"],
        "repo": tech["repo"],
    }
