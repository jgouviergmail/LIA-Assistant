"""Which tools of a toolkit a Composio server exposes, and the identity of that choice.

By default every tool when they fit under the per-server cap; past it, the vendor's
« important » ones first, then its order, cut at the cap — no schema is ever trimmed.
A person's choice is validated against the toolkit (known tools, no duplicate, the cap).
The choice's digest is part of the server's configuration: changing it is the person's
own change, never « the server changed its contract ».
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet

import pytest

from src.core.config import settings
from src.domains.connectors.clients.composio_models import ComposioTool
from src.domains.user_mcp.composio.identity import composio_user_id
from src.domains.user_mcp.composio.selection import (
    SelectionRefused,
    default_tools,
    validated_selection,
)
from src.domains.user_mcp.platforms import selection_digest

pytestmark = pytest.mark.unit


def _tools(count: int, important: AbstractSet[int] = frozenset()) -> tuple[ComposioTool, ...]:
    return tuple(
        ComposioTool(
            slug=f"T_{index:03}",
            name=f"Tool {index}",
            tags=("important",) if index in important else (),
        )
        for index in range(count)
    )


def test_a_composio_user_is_the_account_never_a_personal_datum() -> None:
    from uuid import UUID

    account = UUID("12345678-1234-5678-1234-567812345678")

    assert composio_user_id(account) == "lia-12345678-1234-5678-1234-567812345678"


def test_every_tool_when_they_fit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mcp_max_tools_per_server", 10)

    assert default_tools(_tools(4)) == ["T_000", "T_001", "T_002", "T_003"]


def test_past_the_cap_the_important_ones_first_then_the_vendor_s_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "mcp_max_tools_per_server", 3)

    assert default_tools(_tools(6, important={4, 5})) == ["T_004", "T_005", "T_000"]


def test_past_the_cap_reads_come_before_acts_at_equal_importance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The vendor's « important » tag is unreliable (most toolkits carry none): where it says
    nothing, what a cut leaves out acts — never what it keeps. The vendor's order holds
    within each group."""
    monkeypatch.setattr(settings, "mcp_max_tools_per_server", 4)
    tools = (
        ComposioTool(slug="SEND", name="Send"),
        ComposioTool(slug="LIST", name="List", tags=("readOnlyHint",)),
        ComposioTool(slug="DELETE", name="Delete"),
        ComposioTool(slug="GET", name="Get", tags=("readOnlyHint",)),
        ComposioTool(slug="STAR", name="Star", tags=("important",)),
        ComposioTool(slug="PEEK", name="Peek", tags=("important", "readOnlyHint")),
    )

    assert default_tools(tools) == ["PEEK", "STAR", "LIST", "GET"]


def test_a_choice_is_held_to_the_toolkit_and_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mcp_max_tools_per_server", 2)
    tools = _tools(4)

    assert validated_selection(["T_002", "T_000"], tools) == ["T_002", "T_000"]
    for refused in (["T_999"], ["T_000", "T_000"], ["T_000", "T_001", "T_002"], []):
        with pytest.raises(SelectionRefused):
            validated_selection(refused, tools)


def test_the_digest_names_the_set_whatever_its_order() -> None:
    assert selection_digest(["B", "A"]) == selection_digest(["A", "B"])
    assert selection_digest(["A"]) != selection_digest(["A", "B"])
    assert selection_digest([]) == ""
