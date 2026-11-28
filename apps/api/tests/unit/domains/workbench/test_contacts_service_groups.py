"""A contact's groups are saved with it (owner request 2026-11-26).

The « Tools » form names the groups a contact is in, and the create or the change carries them to
the one door (``clients/contact_group_membership``). A group the provider refuses never turns the
save into a failure: the contact is there, the answer names the group. A change reads the groups
the contact is in BEFORE it writes anything, so a read that fails has changed nothing.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Sequence
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.exceptions import BaseAPIException, ConnectorAPIError
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.contact_groups import group_entry
from src.domains.connectors.models import ConnectorType
from src.domains.workbench import contacts_service
from src.domains.workbench.errors import NOT_SUPPORTED_BY_PROVIDER, refusal_code_of
from src.domains.workbench.features import PROVIDER_FEATURES, WorkbenchFeature
from src.domains.workbench.schemas.contacts import ContactChange, NewContact

pytestmark = pytest.mark.unit

USER = uuid4()
GOOGLE = ConnectorType.GOOGLE_CONTACTS
KEY = "11111111-1111-4111-8111-111111111111"
PERSON = {"resourceName": "people/c1", "names": [{"displayName": "Ana Lima"}]}


class _Contacts:
    """A contacts provider: one contact, two groups of the person's, one refused if asked."""

    def __init__(self, *, refuse: str | None = None, unreadable: bool = False) -> None:
        self.groups = [
            group_entry("contactGroups/fam", "Famille", 0),
            group_entry("contactGroups/work", "Travail", 1),
        ]
        self.members = {"contactGroups/work": {"people/c1"}}
        self.refuse = refuse
        self.unreadable = unreadable
        self.acts: list[str] = []

    async def create_contact(self, name: str, **_: Any) -> dict[str, Any]:
        self.acts.append("create")
        return PERSON

    async def update_contact(self, resource_name: str, **_: Any) -> dict[str, Any]:
        self.acts.append("update")
        return PERSON

    async def get_person(self, resource_name: str, **_: Any) -> dict[str, Any]:
        self.acts.append("read")
        return PERSON

    async def groups_of_contact(self, resource_name: str) -> list[dict[str, Any]]:
        if self.unreadable:
            raise ConnectorAPIError("google_contacts", 503, "down")
        return [g for g in self.groups if resource_name in self.members.get(g["resourceName"], ())]

    async def list_contact_groups(self) -> dict[str, Any]:
        return {"contactGroups": list(self.groups)}

    async def create_contact_group(self, name: str) -> dict[str, Any]:
        made = group_entry(f"contactGroups/{name.lower()}", name, 0)
        self.groups.append(made)
        return made

    async def change_group_members(
        self, group: str, *, add: Sequence[str], remove: Sequence[str]
    ) -> None:
        self.acts.append(f"{group}+{list(add)}-{list(remove)}")
        if group == self.refuse:
            raise ConnectorAPIError("google_contacts", 403, "refused")


def _door(client: Any) -> Any:
    @contextlib.asynccontextmanager
    async def opened(tool: Any, user_id: Any) -> AsyncIterator[ActiveClient]:
        yield ActiveClient(client=client, connector_type=GOOGLE, preferred_name=None)

    return patch.object(contacts_service, "open_tool_client", opened)


async def _once(user_id: Any, key: Any, operation: Any, **kwargs: Any) -> Any:
    return await operation()


def _new(**fields: Any) -> NewContact:
    return NewContact.model_validate({"name": "Ana Lima", "idempotency_key": KEY, **fields})


class TestACreate:
    async def test_the_contact_is_made_then_put_in_its_groups(self) -> None:
        client = _Contacts()
        with _door(client), patch.object(contacts_service, "run_once", _once):
            saved = await contacts_service.create_contact(USER, _new(groups=["famille", "Voisins"]))

        assert client.acts == [
            "create",
            "contactGroups/fam+['people/c1']-[]",
            "contactGroups/voisins+['people/c1']-[]",
        ]
        assert saved.id == "people/c1"
        assert saved.groups_not_applied == []

    async def test_a_refused_group_is_named_beside_a_contact_that_exists(self) -> None:
        client = _Contacts(refuse="contactGroups/fam")
        with _door(client), patch.object(contacts_service, "run_once", _once):
            saved = await contacts_service.create_contact(USER, _new(groups=["Famille"]))

        assert client.acts[0] == "create"
        assert saved.groups_not_applied == ["Famille"]

    async def test_groups_where_the_provider_holds_none_are_refused_before_anything(self) -> None:
        client = _Contacts()
        without = {GOOGLE: PROVIDER_FEATURES[GOOGLE] - {WorkbenchFeature.CONTACT_GROUPS}}
        with (
            _door(client),
            patch.object(contacts_service, "run_once", _once),
            patch.dict(contacts_service.PROVIDER_FEATURES, without),
            pytest.raises(BaseAPIException) as refused,
        ):
            await contacts_service.create_contact(USER, _new(groups=["Famille"]))

        assert refusal_code_of(refused.value) == NOT_SUPPORTED_BY_PROVIDER
        assert client.acts == []


class TestAChange:
    async def test_only_groups_reads_the_contact_and_moves_it_between_them(self) -> None:
        client = _Contacts()
        change = ContactChange.model_validate({"id": "people/c1", "groups": ["Famille"]})
        with _door(client):
            saved = await contacts_service.update_contact(USER, change)

        assert client.acts == [
            "read",
            "contactGroups/fam+['people/c1']-[]",
            "contactGroups/work+[]-['people/c1']",
        ]
        assert saved.groups_not_applied == []

    async def test_an_unchanged_set_writes_no_group(self) -> None:
        client = _Contacts()
        change = ContactChange.model_validate(
            {"id": "people/c1", "notes": "Hello", "groups": ["travail"]}
        )
        with _door(client):
            await contacts_service.update_contact(USER, change)

        assert client.acts == ["update"]

    async def test_an_empty_set_takes_it_out_of_every_group(self) -> None:
        client = _Contacts()
        change = ContactChange.model_validate({"id": "people/c1", "groups": []})
        with _door(client):
            await contacts_service.update_contact(USER, change)

        assert client.acts == ["read", "contactGroups/work+[]-['people/c1']"]

    async def test_groups_unread_change_nothing_at_all(self) -> None:
        client = _Contacts(unreadable=True)
        change = ContactChange.model_validate(
            {"id": "people/c1", "notes": "Hello", "groups": ["Famille"]}
        )
        with _door(client), pytest.raises(BaseAPIException):
            await contacts_service.update_contact(USER, change)

        assert client.acts == []

    async def test_a_change_without_groups_leaves_them_alone(self) -> None:
        client = _Contacts()
        change = ContactChange.model_validate({"id": "people/c1", "notes": "Hello"})
        with _door(client):
            saved = await contacts_service.update_contact(USER, change)

        assert client.acts == ["update"]
        assert saved.groups_not_applied == []
