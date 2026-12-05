"""Systemic guard: registry items meet through ONE door (ADR-022 amendment 2026-12-04).

Merging two registries with ``{**a, **b}`` or ``a.update(b)`` replaces an item
whole with whatever reading came last — the defect that left two production
place cards without their photo, decided by the order the model listed its
calls. Every merge of registry items goes through
``data_registry/merge.py`` (``merge_registry_items`` / ``merge_registry_items_into``).

The scan reads the AST of every ``src`` file and flags, outside the door:

- a dict display that spreads a mapping naming a registry beside any other
  entry (``{**ctr, **registry}``, ``{**registry, item_id: item}``);
- an ``.update(...)`` call on a receiver that names a registry.

It sees NAMES, so it is the tripwire, not the proof: the state reducer merges
mappings whose names say nothing (``current``, ``updates``) and is held by its
behaviour instead (``test_registry_merge.py::test_the_state_reducer_is_the_door``),
as are the ReAct batch and the pipeline funnel (``test_react_registry_merge.py``,
``test_read_epochs.py``).

A receiver or operand that names a registry yet holds no registry items (a set of
ids, the domain taxonomy) is listed in ``NOT_REGISTRY_ITEMS`` with its reason;
an entry that no longer matches anything fails the test, so the list only shrinks.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC_DIR = Path(__file__).parents[5] / "src"
DOOR = "domains/agents/data_registry/merge.py"

#: (file relative to src, fingerprint) → why it holds no registry items.
NOT_REGISTRY_ITEMS: dict[tuple[str, str], str] = {
    (
        "domains/agents/registry/domain_taxonomy.py",
        "DOMAIN_REGISTRY.update",
    ): "the domain taxonomy's configurations, not registry items",
    (
        "domains/agents/semantic/registry_value_bindings.py",
        "registry_source_observations",
    ): "semantic source observations keyed by reference, not registry items",
    (
        "domains/agents/services/streaming/service.py",
        "sent_registry_ids.update",
    ): "the set of item ids already streamed, not the items",
}

_MAPPING_OPERANDS = (ast.Name, ast.Attribute, ast.Call, ast.Subscript, ast.BoolOp, ast.IfExp)


def _names_a_registry(node: ast.AST) -> bool:
    return "registry" in ast.unparse(node).lower()


def _fingerprint(operand: ast.AST) -> str:
    if isinstance(operand, ast.Call):
        return ast.unparse(operand.func)
    return ast.unparse(operand)


def raw_registry_merges(source: str) -> list[tuple[int, str]]:
    """Every raw merge of registry mappings in ``source``: (line, fingerprint).

    Args:
        source: Python source code.

    Returns:
        The merges found, in source order.
    """
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            named = [
                value
                for key, value in zip(node.keys, node.values, strict=True)
                if key is None and isinstance(value, _MAPPING_OPERANDS) and _names_a_registry(value)
            ]
            if named and len(node.keys) >= 2:
                found.append((node.lineno, _fingerprint(named[0])))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "update"
            and _names_a_registry(node.func.value)
        ):
            found.append((node.lineno, f"{ast.unparse(node.func.value)}.update"))
    return sorted(found)


def _merges_in_src() -> dict[tuple[str, str], list[int]]:
    merges: dict[tuple[str, str], list[int]] = {}
    for path in sorted(SRC_DIR.rglob("*.py")):
        relative = path.relative_to(SRC_DIR).as_posix()
        if relative == DOOR:
            continue
        for line, fingerprint in raw_registry_merges(path.read_text(encoding="utf-8")):
            merges.setdefault((relative, fingerprint), []).append(line)
    return merges


def test_registry_items_are_merged_through_the_one_door_only() -> None:
    merges = _merges_in_src()

    offending = {key: lines for key, lines in merges.items() if key not in NOT_REGISTRY_ITEMS}

    assert not offending, (
        "Registry items merged outside data_registry/merge.py — use "
        f"merge_registry_items / merge_registry_items_into: {offending}"
    )


def test_every_exception_still_names_a_real_merge() -> None:
    merges = _merges_in_src()

    stale = [key for key in NOT_REGISTRY_ITEMS if key not in merges]

    assert not stale, f"Stale NOT_REGISTRY_ITEMS entries, remove them: {stale}"


@pytest.mark.parametrize(
    "source,expected",
    [
        ("ctr = {**(state.get('current_turn_registry') or {}), **registry}", 1),
        ("accumulated_registry.update(step_result.registry_updates)", 1),
        ("self._accumulated_registry.update(result.registry_updates)", 1),
        ("merged = {**self.registry_updates, **other.registry_updates}", 1),
        ("held = {**registry, item_id: item}", 1),
        ("merged = merge_registry_items(base, updates)", 0),
        ("rows = {**{t: 1 for t in REGISTRY_TABLES}, **{t: 2 for t in OTHER}}", 0),
        ("payload = {**payload, 'registry': True}", 0),
    ],
    ids=[
        "spread-into-turn-registry",
        "accumulator-update",
        "attribute-accumulator-update",
        "output-merge",
        "one-item-spread-over",
        "the-door",
        "comprehensions-over-a-table",
        "a-key-named-registry",
    ],
)
def test_the_scan_catches_a_raw_merge_and_spares_the_door(source: str, expected: int) -> None:
    assert len(raw_registry_merges(source)) == expected
