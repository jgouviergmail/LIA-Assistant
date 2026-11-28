"""LIA's tool sets in a vendor's workspace: created whole, verified, repaired in place.

The algorithm every voice vendor shares (ADR-290, ADR-300, ADR-373). Before a
conversation opens on an agent, what the workspace serves is held against what
LIA would send today: a tool someone edited on the portal is rewritten in
place, a tool the workspace lost is re-created in its position, and a set that
cannot be made exact refuses the conversation (owner decision 2026-11-11: never
an agent with tools out of date or incomplete).

Nothing here knows a vendor. A vendor is read through two things: its
workspace (:class:`ToolWorkspace`, the three calls a set needs) and its
declaration (:class:`ToolSetVendor`: what an operation may fail with, and which
part of a body the workspace serves back). ``telephony/workspace_tools`` binds
ElevenLabs, ``voice_sessions/fishaudio_workspace`` binds Fish Audio; each counts
and logs its own repairs.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

from src.core.constants import TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

#: Which voice surface a repair served, as the metric labels it.
RepairSurface = Literal["live", "phone"]
#: What a workspace tool became once released without force (ADR-373): deleted,
#: kept because another agent still uses it, or kept on any other answer.
ToolRelease = Literal["freed", "in_use", "refused"]


class ToolWorkspace(Protocol):
    """The three calls a tool set needs of a vendor's workspace."""

    async def create_tool(self, body: dict[str, Any]) -> str:
        """Create one tool from LIA's body; returns the vendor's id."""
        ...

    async def update_tool(self, tool_id: str, body: dict[str, Any]) -> None:
        """Write LIA's body over the tool, under its id."""
        ...

    async def delete_tool(self, tool_id: str) -> None:
        """Remove a tool LIA created, best effort: never raises."""
        ...


@dataclass(frozen=True, slots=True)
class ToolSetVendor:
    """How one vendor's tool sets read.

    Attributes:
        failures: What a vendor operation may fail with — a refusal, or a
            request that never got an answer.
        sent_config: The part of a body LIA sends that the workspace serves
            back for the tool (an envelope's content, or the body itself).
    """

    failures: tuple[type[Exception], ...]
    sent_config: Callable[[dict[str, Any]], object]


@dataclass(frozen=True, slots=True)
class SetRepair:
    """What a set became once held against the workspace.

    Attributes:
        ids: The set's tool ids, in the bodies' order, after the repair.
        recreated: The ids created to stand where a lost tool stood.
        rewritten: The ids rewritten in place because they had drifted.
    """

    ids: tuple[str, ...]
    recreated: tuple[str, ...]
    rewritten: tuple[str, ...]


def holds(served: object, sent: object) -> bool:
    """Whether the workspace serves everything LIA sent, as LIA sent it.

    A mapping holds when every key LIA sent is served, holding what was sent —
    the keys the vendor adds are its own defaults, never LIA's to compare. A
    list holds item by item (an enum's order, a required list). A boolean is
    never read as a number, and the same number is the same value.

    Args:
        served: What the workspace serves for a tool, or a part of it.
        sent: What LIA sends for it.

    Returns:
        True when nothing LIA sent was changed or lost.
    """
    if isinstance(sent, dict):
        return isinstance(served, dict) and all(
            key in served and holds(served[key], value) for key, value in sent.items()
        )
    if isinstance(sent, list):
        return (
            isinstance(served, list)
            and len(served) == len(sent)
            and all(holds(item, expected) for item, expected in zip(served, sent, strict=True))
        )
    if isinstance(sent, bool) or isinstance(served, bool):
        return served is sent
    return served == sent


def carries(
    attached: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    served: Mapping[str, dict[str, Any]],
    *,
    vendor: ToolSetVendor,
) -> bool:
    """Whether the tools an agent already carries ARE the set LIA would send today.

    Two connectors on one workspace — two accounts sharing one agent — each
    recorded a copy of the same set: every opening then replaced the agent's
    tools with its own copy and released the other's, which re-created it at
    its next opening (measured in production 2026-11-18: twenty-seven versions
    of one agent). A carried set that is complete, in the bodies' order, every
    tool holding what LIA sends, is the set itself: it is adopted, never copied.

    Args:
        attached: The tool ids the agent carries, in its order.
        bodies: What LIA sends for each tool today, in the set's order.
        served: What the workspace serves for those tools, by id.
        vendor: How the vendor's tool sets read.

    Returns:
        True when adopting ``attached`` gives exactly the set LIA would create.
    """
    return (
        len(attached) == len(bodies)
        and len(set(attached)) == len(attached)
        and all(
            tool_id in served and holds(served[tool_id], vendor.sent_config(body))
            for tool_id, body in zip(attached, bodies, strict=True)
        )
    )


def superseded(recorded: Sequence[str] | None, kept: Sequence[str]) -> list[str]:
    """The ids a connector recorded for a set that the set no longer names.

    A copy replaced by an adopted set, or by one created under another shape:
    released like a retired set's once the agent no longer names it. A tool the
    workspace had lost is named here too, and releasing it is a no-op.

    Args:
        recorded: The ids the connector remembered for the set, or None.
        kept: The ids the set holds now.
    """
    current = set(kept)
    return [tool_id for tool_id in recorded or () if tool_id not in current]


def _first_failure(
    group: BaseExceptionGroup[BaseException], failures: tuple[type[Exception], ...]
) -> Exception:
    """The first refusal or lost request a ``TaskGroup`` gathered, nested groups walked."""
    for member in group.exceptions:
        if isinstance(member, failures):
            return member
        if isinstance(member, BaseExceptionGroup):
            return _first_failure(member, failures)
    raise AssertionError("no vendor failure in the group")  # pragma: no cover


async def bounded_all(
    calls: Sequence[Callable[[], Awaitable[None]]],
    *,
    failures: tuple[type[Exception], ...],
    limit: int = TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY,
) -> None:
    """Run every vendor call concurrently under a bound, all or none.

    On the first failure the siblings are cancelled and awaited, and the failure
    is raised as itself (never wrapped in a group).

    A ``TaskGroup``, never ``gather``: measured 2026-09-19 on dev, ``gather``
    raised on a refusal while fifty creations went on, and every tool created
    after the rollback was an orphan nobody recorded.

    Args:
        calls: The vendor calls, each a factory of its awaitable.
        failures: What the vendor's operations may fail with.
        limit: How many run at once — the provisioning bound, which the writes
            keep; a caller that only reads may widen it.
    """
    gate = asyncio.Semaphore(limit)

    async def _run(call: Callable[[], Awaitable[None]]) -> None:
        async with gate:
            await call()

    try:
        async with asyncio.TaskGroup() as group:
            for call in calls:
                group.create_task(_run(call))
    except* failures as gathered:
        raise _first_failure(gathered, failures) from None


async def create_tools(
    workspace: ToolWorkspace, bodies: Sequence[dict[str, Any]], *, vendor: ToolSetVendor
) -> list[str]:
    """Create every tool, concurrently under the bound, all or nothing.

    Never leaves half a set behind: on a failure, what was created is removed
    before the failure is raised — a tool the caller never recorded would be
    orphaned in the person's workspace.

    Args:
        workspace: The vendor workspace on the person's key.
        bodies: The creation bodies, in the set's order.
        vendor: How the vendor's tool sets read.

    Returns:
        The vendor ids, in the bodies' order.

    Raises:
        Exception: The vendor's first failure (one of ``vendor.failures``),
            once everything created was removed.
    """
    created: dict[int, str] = {}

    def _create(index: int, body: dict[str, Any]) -> Callable[[], Awaitable[None]]:
        async def _call() -> None:
            created[index] = await workspace.create_tool(body)

        return _call

    try:
        await bounded_all(
            [_create(index, body) for index, body in enumerate(bodies)], failures=vendor.failures
        )
    except vendor.failures:
        # Every sibling is finished or cancelled here: the snapshot is complete.
        for tool_id in list(created.values()):
            await workspace.delete_tool(tool_id)
        raise
    return [created[index] for index in range(len(bodies))]


def _triage(
    ids: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    served: Mapping[str, dict[str, Any]],
    vendor: ToolSetVendor,
) -> tuple[list[int], list[int]]:
    """The positions of a set the workspace lost, then those that no longer hold LIA's body."""
    lost = [index for index, tool_id in enumerate(ids) if tool_id not in served]
    drifted = [
        index
        for index, tool_id in enumerate(ids)
        if tool_id in served and not holds(served[tool_id], vendor.sent_config(bodies[index]))
    ]
    return lost, drifted


async def repair_set(
    workspace: ToolWorkspace,
    ids: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    served: Mapping[str, dict[str, Any]],
    *,
    vendor: ToolSetVendor,
) -> SetRepair:
    """Make every tool of a set hold exactly LIA's body, before an agent is handed it.

    A tool the workspace no longer serves is re-created in its position; a tool
    that no longer holds what LIA sends (edited on the portal, or a body LIA
    changed without a new set) is rewritten in place, under its id. Nothing is
    written for a tool that holds. All or nothing: on a failure the tools this
    repair created are removed before the failure is raised — the caller records
    the repaired ids only once this returned.

    Args:
        workspace: The vendor workspace on the person's key.
        ids: The set's recorded tool ids, aligned with ``bodies``.
        bodies: What LIA sends for each tool today.
        served: What the workspace serves for the set's tools, by id.
        vendor: How the vendor's tool sets read.

    Returns:
        The repaired set.

    Raises:
        ValueError: When ``ids`` and ``bodies`` are not aligned.
        Exception: The vendor's first failure (one of ``vendor.failures``),
            once the re-created tools were removed.
    """
    if len(ids) != len(bodies):
        raise ValueError("a set's ids and bodies must be aligned")
    lost, drifted = _triage(ids, bodies, served, vendor)
    created = (
        await create_tools(workspace, [bodies[index] for index in lost], vendor=vendor)
        if lost
        else []
    )
    repaired = list(ids)
    for index, tool_id in zip(lost, created, strict=True):
        repaired[index] = tool_id

    def _rewrite(index: int) -> Callable[[], Awaitable[None]]:
        async def _call() -> None:
            await workspace.update_tool(ids[index], bodies[index])

        return _call

    try:
        await bounded_all([_rewrite(index) for index in drifted], failures=vendor.failures)
    except vendor.failures:
        for tool_id in created:
            await workspace.delete_tool(tool_id)
        raise
    return SetRepair(
        ids=tuple(repaired),
        recreated=tuple(created),
        rewritten=tuple(ids[index] for index in drifted),
    )


__all__ = [
    "RepairSurface",
    "SetRepair",
    "ToolRelease",
    "ToolSetVendor",
    "ToolWorkspace",
    "bounded_all",
    "carries",
    "create_tools",
    "holds",
    "repair_set",
    "superseded",
]
