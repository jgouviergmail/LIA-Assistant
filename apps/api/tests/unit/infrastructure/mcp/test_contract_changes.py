"""What changed in a server's contract between two catalogues.

The contract is what a tool declares and accepts — its name, its input schema and its
annotations (``declaration_fingerprint``) — never its description, which servers reword
for cosmetic reasons (the same rule a « never ask » choice is bound by). The listing
order never matters.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.infrastructure.mcp.contract_changes import contract_change, contract_fingerprint

pytestmark = pytest.mark.unit


def _tool(name: str, *, schema: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {"name": name, "input_schema": schema or {"type": "object"}, **extra}


def test_added_removed_and_changed_tools_are_named() -> None:
    before = [_tool("read"), _tool("delete"), _tool("send")]
    after = [
        _tool("read"),
        _tool("send", schema={"type": "object", "required": ["to"]}),
        _tool("archive"),
    ]

    change = contract_change(before, after)

    assert (change.added, change.removed, change.changed) == (("archive",), ("delete",), ("send",))
    assert not change.empty


def test_an_annotation_change_is_a_contract_change() -> None:
    before = [_tool("delete", annotations={"destructive_hint": False})]
    after = [_tool("delete", annotations={"destructive_hint": True})]

    assert contract_change(before, after).changed == ("delete",)


def test_a_reworded_description_or_another_order_changes_nothing() -> None:
    before = [_tool("a", description="Reads."), _tool("b")]
    after = [_tool("b"), _tool("a", description="Reads a note.")]

    assert contract_change(before, after).empty
    assert contract_fingerprint(before) == contract_fingerprint(after)


def test_the_contract_fingerprint_follows_the_contract() -> None:
    before = [_tool("a")]

    assert contract_fingerprint(before) != contract_fingerprint([_tool("a"), _tool("b")])
    assert contract_fingerprint(before) != contract_fingerprint(
        [_tool("a", annotations={"read_only_hint": True})]
    )
