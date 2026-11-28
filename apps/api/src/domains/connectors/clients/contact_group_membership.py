"""Which of the person's groups a contact is in, set by name (owner request 2026-11-26).

The ONE door where a group's name becomes a membership, read by the « Tools » create and update
routes and by the assistant's confirmed contact drafts (ADR-369). A name matches as a person would
(``fold_name``): « famille » joins « Famille » rather than making a second one; a name nobody holds
makes the group, on every provider, with the contact in it (Graph holds no empty group, so an empty
one would exist on one provider and vanish on another). A provider's own groups (« starred ») are
never joined or left by name.

Each group is changed by its own request, and one a provider refuses, or whose answer was lost, is
named in ``not_applied`` while the others proceed: a contact already created must never read as a
failed creation, since a retry would make a second one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import structlog

from src.domains.connectors.clients.contact_groups import USER_CONTACT_GROUP
from src.domains.shared.text_normalization import fold_name

logger = structlog.get_logger(__name__)


class ContactGroupsClient(Protocol):
    """What this door asks of a contacts client: the three clients answer it alike."""

    async def list_contact_groups(self) -> dict[str, Any]: ...

    async def groups_of_contact(self, resource_name: str) -> list[dict[str, Any]]: ...

    async def create_contact_group(self, name: str) -> dict[str, Any]: ...

    async def change_group_members(
        self, group: str, *, add: Sequence[str], remove: Sequence[str]
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ContactGroupRef:
    """One of the person's own groups."""

    id: str
    name: str


@dataclass(frozen=True, slots=True)
class GroupsOutcome:
    """What a change of a contact's groups did, each group by the name it bears."""

    joined: tuple[str, ...] = ()
    left: tuple[str, ...] = ()
    #: Refused by the provider, or not confirmed: the person is told which.
    not_applied: tuple[str, ...] = ()


@dataclass(slots=True)
class _Tally:
    joined: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)
    not_applied: list[str] = field(default_factory=list)

    def outcome(self) -> GroupsOutcome:
        return GroupsOutcome(tuple(self.joined), tuple(self.left), tuple(self.not_applied))


def own_groups(listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The person's own groups of a listing: a provider's own are left out."""
    return [
        group
        for group in listed.get("contactGroups") or []
        if group.get("groupType") == USER_CONTACT_GROUP
    ]


def _ref(group: Mapping[str, Any]) -> ContactGroupRef:
    name = group.get("formattedName") or group.get("name") or ""
    return ContactGroupRef(id=str(group["resourceName"]), name=str(name))


async def groups_of(client: ContactGroupsClient, contact_id: str) -> list[ContactGroupRef]:
    """The person's own groups a contact is in.

    Args:
        client: The account's contacts client.
        contact_id: The contact.

    Returns:
        Its groups, a provider's own left out.
    """
    held = await client.groups_of_contact(contact_id)
    return [_ref(group) for group in own_groups({"contactGroups": held})]


def _distinct(names: Sequence[str]) -> list[str]:
    """Each name once, as first written; a blank name names no group."""
    seen: set[str] = set()
    kept: list[str] = []
    for name in names:
        folded = fold_name(name)
        if folded and folded not in seen:
            seen.add(folded)
            kept.append(name.strip())
    return kept


def group_changes(
    held: Sequence[ContactGroupRef], wanted: Sequence[str]
) -> tuple[list[str], list[str]]:
    """What to join and what to leave for a contact to end in ``wanted``, and nothing else.

    Args:
        held: The groups it is in.
        wanted: The names of every group it should end in.

    Returns:
        The names to join, then the names to leave.
    """
    held_names = {fold_name(group.name) for group in held}
    wanted_names = {fold_name(name) for name in wanted}
    join = [name for name in _distinct(wanted) if fold_name(name) not in held_names]
    leave = [group.name for group in held if fold_name(group.name) not in wanted_names]
    return join, leave


def _unconfirmed(step: str, failure: Exception) -> None:
    logger.warning(
        "contact_group_change_unconfirmed",
        step=step,
        error_type=type(failure).__name__,
        status_code=getattr(failure, "upstream_status_code", None),
    )


async def _join(
    client: ContactGroupsClient,
    contact_id: str,
    name: str,
    index: Mapping[str, ContactGroupRef],
    tally: _Tally,
) -> None:
    group = index.get(fold_name(name))
    try:
        if group is None:
            group = _ref(await client.create_contact_group(name))
        await client.change_group_members(group.id, add=[contact_id], remove=[])
    except Exception as failure:  # one group's refusal or lost answer is said, never fatal
        _unconfirmed("join", failure)
        tally.not_applied.append(group.name if group is not None else name)
        return
    tally.joined.append(group.name or name)


async def _leave(
    client: ContactGroupsClient,
    contact_id: str,
    name: str,
    index: Mapping[str, ContactGroupRef],
    tally: _Tally,
) -> None:
    group = index.get(fold_name(name))
    if group is None:
        # No group of the person bears that name: the contact is in none, as asked.
        tally.left.append(name)
        return
    try:
        await client.change_group_members(group.id, add=[], remove=[contact_id])
    except Exception as failure:  # one group's refusal or lost answer is said, never fatal
        _unconfirmed("leave", failure)
        tally.not_applied.append(group.name)
        return
    tally.left.append(group.name)


async def change_contact_groups(
    client: ContactGroupsClient,
    contact_id: str,
    *,
    join: Sequence[str],
    leave: Sequence[str],
) -> GroupsOutcome:
    """Put a contact in the groups ``join`` names and take it out of those ``leave`` names.

    Args:
        client: The account's contacts client.
        contact_id: The contact.
        join: The names of the groups it joins; a name nobody holds makes the group.
        leave: The names of the groups it leaves.

    Returns:
        What was done, and the names not applied.

    Raises:
        ValueError: One name is both joined and left.
    """
    joining, leaving = _distinct(join), _distinct(leave)
    if {fold_name(name) for name in joining} & {fold_name(name) for name in leaving}:
        raise ValueError("a group is either joined or left, never both in one change")
    if not joining and not leaving:
        return GroupsOutcome()
    try:
        listed = await client.list_contact_groups()
    except Exception as failure:  # without the groups, every name stays unapplied, said by name
        _unconfirmed("list", failure)
        return GroupsOutcome(not_applied=(*joining, *leaving))
    index = {fold_name(ref.name): ref for ref in map(_ref, own_groups(listed))}
    tally = _Tally()
    for name in joining:
        await _join(client, contact_id, name, index, tally)
    for name in leaving:
        await _leave(client, contact_id, name, index, tally)
    logger.info(
        "contact_groups_changed",
        joined=len(tally.joined),
        left=len(tally.left),
        not_applied=len(tally.not_applied),
    )
    return tally.outcome()


__all__ = [
    "ContactGroupRef",
    "ContactGroupsClient",
    "GroupsOutcome",
    "change_contact_groups",
    "group_changes",
    "groups_of",
    "own_groups",
]
