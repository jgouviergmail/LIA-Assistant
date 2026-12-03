"""The planner catalogue seats a tool by the category the registry declares (ADR-256).

Native semantics, 2026-11-30: both catalogue strategies guessed a tool's category from
substrings of its name (``SmartCatalogueService._get_tool_category``) and ignored the
category the manifest declares. Over the 343 tools of the default native catalogue the
guess disagreed with the declaration on 102 seats, 80 of them tools that act:
``share_file_tool`` or ``organize_emails_tool`` (declared ``update``) were utilities, so
a turn nobody scored never seated them first for an update, and the « for each » rule
keeping a mutation below the score threshold read the guess. ``rename_task_list_tool``
was a search (« list »), ``set_lia_sms_sender_block_tool`` a send (« sender »). The
catalogue now reads ``get_tool_category`` through ONE door,
``catalogue/categories.selection_category``, and nothing else infers a category from a
name. A third-party (MCP) tool's declared mutation also decides its seat. With no
actionable annotation its historical name reading remains the oracle below.
"""

from __future__ import annotations

import ast
from itertools import product
from pathlib import Path
from typing import Literal

import pytest

from src.domains.agents.registry.catalogue import (
    CostProfile,
    PermissionProfile,
    ToolCategory,
    ToolManifest,
)
from src.domains.agents.services.catalogue.categories import selection_category
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[6] / "src"
#: The registry module owns the naming convention; nothing else may read a category off a name.
INFERENCE_OWNER = SRC / "domains" / "agents" / "registry" / "catalogue.py"


def _manifest(
    name: str,
    category: ToolCategory | None,
    mcp_origin: Literal["admin", "user"] | None = None,
) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="file_agent",
        description="Category door oracle",
        parameters=[],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        tool_category=category,
        mcp_origin=mcp_origin,
    )


def _historical_seat(name: str) -> str:
    """``SmartCatalogueService._get_tool_category`` as it stood before the amendment."""
    name_lower = name.lower()
    if "create" in name_lower or "add_" in name_lower:
        return "create"
    if any(word in name_lower for word in ("update", "modify", "edit", "apply")):
        return "update"
    if "delete" in name_lower or "remove" in name_lower:
        return "delete"
    if "send" in name_lower or "reply" in name_lower or "forward" in name_lower:
        return "send"
    if any(
        word in name_lower for word in ("search", "find", "list", "detail")
    ) or name_lower.startswith("get_"):
        return "search"
    return "utility"


#: Every ordered pair of the words the historical reading reacts to, plus a neutral one.
_SEAT_WORDS = (
    "create",
    "add_",
    "update",
    "modify",
    "edit",
    "apply",
    "delete",
    "remove",
    "send",
    "reply",
    "forward",
    "search",
    "find",
    "list",
    "detail",
    "get_",
    "merge_",
    "X_",
)


@pytest.mark.parametrize(
    ("name", "declared", "expected"),
    [
        ("share_file_tool", "update", "update"),  # the name says nothing; the declaration does
        ("organize_emails_tool", "update", "update"),
        ("rename_task_list_tool", "update", "update"),  # « list » is no search
        ("brave_news_tool", "readonly", "search"),  # a read is seated with the reads
        ("set_current_item", "system", "utility"),
        ("get_files_tool", "search", "search"),  # natives always declare their category
        ("create_event_tool", "create", "create"),
        ("get_context_list", "system", "utility"),  # the declared context category
    ],
)
def test_the_seat_reads_the_declared_category(
    name: str, declared: ToolCategory | None, expected: str
) -> None:
    assert selection_category(_manifest(name, declared)) == expected


@pytest.mark.parametrize(
    ("name", "declared", "expected"),
    [
        # A declared mutation tightens the seat even when the name suggests a read.
        ("mcp_billing_cancel_subscription", "delete", "delete"),
        ("mcp_billing_get_balance", "update", "update"),
        ("get_balance", "delete", "delete"),  # origin-marked alias, no prefix
        ("mcp_google_flights_add_note", None, "create"),  # the door: search (readonly)
        ("mcp_github_merge_pull_request", None, "utility"),  # the door: search (readonly)
        ("mcp_todo_list_server_add_item", None, "create"),  # the door: search (« _list_ »)
        ("mcp_notes_search_notes", None, "search"),
    ],
)
def test_a_third_party_declaration_wins_else_its_historical_seat_stays(
    name: str, declared: ToolCategory | None, expected: str
) -> None:
    for origin in ("user", "admin"):
        assert selection_category(_manifest(name, declared, mcp_origin=origin)) == expected


def test_either_mark_makes_a_third_party() -> None:
    """An operator's alias may drop the ``mcp_`` prefix, a builder may omit the origin."""
    aliased = _manifest("billing_cancel_subscription", "delete", mcp_origin="admin")
    unstamped = _manifest("mcp_billing_cancel_subscription", "delete")

    assert selection_category(aliased) == selection_category(unstamped) == "delete"
    # Neither mark: a native tool, the separator included (``mcp`` alone is no prefix).
    assert selection_category(_manifest("billing_cancel_subscription", "delete")) == "delete"
    assert selection_category(_manifest("mcpbilling_cancel_tool", "delete")) == "delete"


def test_no_unannotated_third_party_seat_moved() -> None:
    """The announced invariant, over every ordered pair of the words the reading reacts to."""
    moved = [
        name
        for first, second in product(_SEAT_WORDS, repeat=2)
        for name in (f"mcp_srv_{first}{second}", f"MCP_Srv_{first.upper()}{second}")
        if selection_category(_manifest(name, None, mcp_origin="user")) != _historical_seat(name)
    ]
    assert moved == []


def test_the_catalogue_service_guesses_no_category() -> None:
    assert not hasattr(SmartCatalogueService, "_get_tool_category")


def test_no_module_infers_a_category_from_a_name_but_the_registry() -> None:
    """A second door is how 102 native seats came to be decided by a guess."""
    offenders = []
    for path in SRC.rglob("*.py"):
        if path == INFERENCE_OWNER or "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if called in {"infer_tool_category", "infer_tool_category_or_none"}:
                    offenders.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert offenders == []
