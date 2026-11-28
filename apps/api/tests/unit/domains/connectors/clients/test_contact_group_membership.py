"""The one door that sets a contact's groups by name (owner request 2026-11-26).

The « Tools » form and the assistant's confirmed drafts both name groups; this door is the
only place a name becomes a membership. Each group is changed on its own: one a provider
refuses is said, and never costs the others.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients.contact_group_membership import (
    ContactGroupRef,
    GroupsOutcome,
    change_contact_groups,
    group_changes,
    groups_of,
)
from src.domains.connectors.clients.contact_groups import group_entry

pytestmark = pytest.mark.unit

_CONTACT = "people/c1"


class _Groups:
    """A provider's contact groups, as the three clients answer them."""

    def __init__(self, *, refuse: frozenset[str] = frozenset()) -> None:
        self.groups: list[dict[str, Any]] = [
            group_entry("contactGroups/fam", "Famille", 3),
            group_entry("contactGroups/work", "Travail", 1),
            {
                "resourceName": "contactGroups/starred",
                "formattedName": "Famille",
                "groupType": "SYSTEM_CONTACT_GROUP",
                "memberCount": 2,
            },
        ]
        self.members: dict[str, set[str]] = {"contactGroups/work": {_CONTACT}}
        self.refuse = refuse
        self.lists = 0
        self.calls: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
        self.made: list[str] = []

    async def list_contact_groups(self) -> dict[str, Any]:
        self.lists += 1
        return {"contactGroups": list(self.groups)}

    async def groups_of_contact(self, resource_name: str) -> list[dict[str, Any]]:
        return [g for g in self.groups if resource_name in self.members.get(g["resourceName"], ())]

    async def create_contact_group(self, name: str) -> dict[str, Any]:
        made = group_entry(f"contactGroups/{name.lower()}", name, 0)
        self.groups.append(made)
        self.made.append(name)
        return made

    async def change_group_members(
        self, group: str, *, add: Sequence[str], remove: Sequence[str]
    ) -> None:
        self.calls.append((group, tuple(add), tuple(remove)))
        if group in self.refuse:
            raise ConnectorAPIError("google_contacts", 403, "refused")
        held = self.members.setdefault(group, set())
        held.update(add)
        held.difference_update(remove)


async def test_a_name_joins_the_group_a_person_means() -> None:
    client = _Groups()
    outcome = await change_contact_groups(client, _CONTACT, join=["famille"], leave=[])
    assert outcome == GroupsOutcome(joined=("Famille",))
    assert client.calls == [("contactGroups/fam", (_CONTACT,), ())]
    assert client.made == []


async def test_a_name_nobody_holds_makes_the_group_with_the_contact_in_it() -> None:
    client = _Groups()
    outcome = await change_contact_groups(client, _CONTACT, join=["Voisins"], leave=[])
    assert outcome.joined == ("Voisins",)
    assert client.made == ["Voisins"]
    assert client.calls == [("contactGroups/voisins", (_CONTACT,), ())]


async def test_a_group_is_left_by_its_name_and_a_provider_s_own_is_never_touched() -> None:
    client = _Groups()
    outcome = await change_contact_groups(client, _CONTACT, join=[], leave=["TRAVAIL"])
    assert outcome == GroupsOutcome(left=("Travail",))
    assert client.calls == [("contactGroups/work", (), (_CONTACT,))]
    assert all(call[0] != "contactGroups/starred" for call in client.calls)


async def test_one_refused_group_is_said_and_costs_the_others_nothing() -> None:
    client = _Groups(refuse=frozenset({"contactGroups/fam"}))
    outcome = await change_contact_groups(client, _CONTACT, join=["Famille", "Voisins"], leave=[])
    assert outcome.not_applied == ("Famille",)
    assert outcome.joined == ("Voisins",)


async def test_a_list_that_fails_applies_nothing_and_says_every_name() -> None:
    class _Unlisted(_Groups):
        async def list_contact_groups(self) -> dict[str, Any]:
            raise ConnectorAPIError("google_contacts", 503, "down")

    client = _Unlisted()
    outcome = await change_contact_groups(client, _CONTACT, join=["Famille"], leave=["Travail"])
    assert outcome == GroupsOutcome(not_applied=("Famille", "Travail"))
    assert client.calls == []


async def test_nothing_asked_calls_no_provider() -> None:
    client = _Groups()
    assert await change_contact_groups(client, _CONTACT, join=[], leave=[]) == GroupsOutcome()
    assert client.lists == 0


async def test_a_name_asked_twice_is_one_change() -> None:
    client = _Groups()
    outcome = await change_contact_groups(client, _CONTACT, join=["Famille", " famille "], leave=[])
    assert outcome.joined == ("Famille",)
    assert len(client.calls) == 1


async def test_joining_and_leaving_one_name_at_once_is_refused() -> None:
    with pytest.raises(ValueError, match="both"):
        await change_contact_groups(_Groups(), _CONTACT, join=["Famille"], leave=["famille"])


async def test_the_groups_a_contact_is_in_are_the_person_s_own() -> None:
    client = _Groups()
    client.members["contactGroups/starred"] = {_CONTACT}
    assert await groups_of(client, _CONTACT) == [
        ContactGroupRef(id="contactGroups/work", name="Travail")
    ]


def test_a_wanted_set_becomes_what_to_join_and_what_to_leave() -> None:
    held = [ContactGroupRef("contactGroups/work", "Travail"), ContactGroupRef("g/x", "Amis")]
    join, leave = group_changes(held, ["travail", "Famille"])
    assert join == ["Famille"]
    assert leave == ["Amis"]
    assert group_changes(held, ["Amis", "Travail"]) == ([], [])
