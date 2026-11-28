"""LIA's tool sets in a vendor workspace, whichever the vendor.

The algorithm is one — created whole or not at all, a lost tool re-created in
its position, a drifted one rewritten in place — and it reads the vendor
through a declaration: what fails there, and which part of a body the workspace
serves back. Exercised here on a vendor whose body is FLAT and whose failure is
its own class, so nothing of the first vendor's shape (an envelope, its error
class) can hide in the core.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from src.core.constants import TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY
from src.domains.voice_sessions.tool_sets import (
    ToolSetVendor,
    bounded_all,
    create_tools,
    holds,
    repair_set,
)

pytestmark = pytest.mark.unit


class _Refused(Exception):
    """The fake vendor's own refusal."""


VENDOR = ToolSetVendor(failures=(_Refused,), sent_config=lambda body: body)


def _body(name: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "tool_type": "client", "timeout_seconds": 20, **extra}


class _Workspace:
    """A flat-bodied workspace: tools by id, every call recorded."""

    def __init__(self, *, refuse_create_at: int | None = None, refuse_update: bool = False) -> None:
        self.tools: dict[str, dict[str, Any]] = {}
        self.deleted: list[str] = []
        self.updated: list[str] = []
        self._created = 0
        self._refuse_create_at = refuse_create_at
        self._refuse_update = refuse_update

    async def create_tool(self, body: dict[str, Any]) -> str:
        self._created += 1
        number = self._created
        if number == self._refuse_create_at:
            raise _Refused("no")
        # A real vendor answers later: siblings run meanwhile.
        await asyncio.sleep(0)
        tool_id = f"t{number}"
        self.tools[tool_id] = {**body, "added_by_vendor": True}
        return tool_id

    async def update_tool(self, tool_id: str, body: dict[str, Any]) -> None:
        if self._refuse_update:
            raise _Refused("no")
        self.updated.append(tool_id)
        self.tools[tool_id] = {**self.tools[tool_id], **body}

    async def delete_tool(self, tool_id: str) -> None:
        self.deleted.append(tool_id)
        self.tools.pop(tool_id, None)


def test_a_served_tool_holds_what_was_sent_whatever_the_vendor_added() -> None:
    assert holds({**_body("a"), "added_by_vendor": True}, _body("a"))
    assert not holds({**_body("a"), "timeout_seconds": 30}, _body("a"))


async def test_a_set_is_created_in_the_bodies_order() -> None:
    workspace = _Workspace()

    ids = await create_tools(workspace, [_body("a"), _body("b")], vendor=VENDOR)

    assert [workspace.tools[tool_id]["name"] for tool_id in ids] == ["a", "b"]


async def test_a_refused_creation_removes_what_was_created_and_raises_the_vendors_own_failure() -> (
    None
):
    workspace = _Workspace(refuse_create_at=2)

    with pytest.raises(_Refused):
        await create_tools(workspace, [_body("a"), _body("b"), _body("c")], vendor=VENDOR)

    assert workspace.tools == {}
    assert sorted(workspace.deleted) == sorted(set(workspace.deleted))


async def test_a_flat_body_is_compared_as_it_is_served() -> None:
    workspace = _Workspace()
    ids = await create_tools(workspace, [_body("a"), _body("b")], vendor=VENDOR)
    # The portal changed the second tool; the first one holds.
    workspace.tools[ids[1]]["timeout_seconds"] = 5

    repair = await repair_set(
        workspace, ids, [_body("a"), _body("b")], dict(workspace.tools), vendor=VENDOR
    )

    assert repair.ids == tuple(ids)
    assert repair.rewritten == (ids[1],)
    assert repair.recreated == ()
    assert workspace.tools[ids[1]]["timeout_seconds"] == 20


async def test_a_lost_tool_is_re_created_in_its_position() -> None:
    workspace = _Workspace()
    ids = await create_tools(workspace, [_body("a"), _body("b")], vendor=VENDOR)
    del workspace.tools[ids[0]]

    repair = await repair_set(
        workspace, ids, [_body("a"), _body("b")], dict(workspace.tools), vendor=VENDOR
    )

    assert repair.ids[1] == ids[1]
    assert repair.recreated == (repair.ids[0],)
    assert workspace.tools[repair.ids[0]]["name"] == "a"


async def test_a_refused_rewrite_removes_what_the_repair_created() -> None:
    workspace = _Workspace()
    ids = await create_tools(workspace, [_body("a"), _body("b")], vendor=VENDOR)
    del workspace.tools[ids[0]]
    workspace.tools[ids[1]]["timeout_seconds"] = 5
    workspace._refuse_update = True

    with pytest.raises(_Refused):
        await repair_set(
            workspace, ids, [_body("a"), _body("b")], dict(workspace.tools), vendor=VENDOR
        )

    assert set(workspace.tools) == {ids[1]}


async def _peak(limit: int | None) -> int:
    """The most calls that ran at once, out of many more than any bound."""
    running = 0
    peak = 0

    async def _call() -> None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1

    calls = [_call] * (TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY * 6)
    if limit is None:
        await bounded_all(calls, failures=(_Refused,))
    else:
        await bounded_all(calls, failures=(_Refused,), limit=limit)
    return peak


async def test_vendor_calls_run_under_the_provisioning_bound_unless_given_their_own() -> None:
    # Writes keep the provisioning bound; a read of many tools is given a wider
    # one — measured 2026-11-18, what a session start waits on is how many of
    # its reads run at once.
    wider = TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY * 4

    assert await _peak(None) == TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY
    assert await _peak(wider) == wider


async def test_misaligned_ids_and_bodies_are_refused_before_any_call() -> None:
    workspace = _Workspace()

    with pytest.raises(ValueError, match="aligned"):
        await repair_set(workspace, ["t1"], [], {}, vendor=VENDOR)
