"""The assistant names a contact's groups when it creates or changes it (owner request 2026-11-26).

What the « Tools » form gained reaches the assistant in the same lot (owner directive 2026-10-30):
``create_contact_tool`` takes ``add_to_groups``, ``update_contact_tool`` takes ``add_to_groups`` and
``remove_from_groups``. The card shows them before anything is written; once confirmed, they are
applied by the one door the form shares, and a group the provider refused is named in a result
that stays a success: the contact exists.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool

from src.core.constants import CONTACT_GROUPS_PER_SAVE_MAX
from src.core.exceptions import ConnectorAPIError
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.google_contacts.catalogue_manifests import (
    create_contact_catalogue_manifest,
    update_contact_catalogue_manifest,
)
from src.domains.agents.google_contacts.extras import read_extras
from src.domains.agents.tools.contact_extras import refusal_of
from src.domains.agents.tools.contacts_draft_executors import (
    execute_contact_draft,
    execute_contact_update_draft,
)
from src.domains.agents.tools.google_contacts_tools import (
    create_contact_tool,
    update_contact_tool,
)
from src.domains.connectors.clients.contact_groups import group_entry
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.native_draft_sources import source_fields

pytestmark = pytest.mark.unit

_RESOLVE = "src.domains.connectors.provider_resolver.resolve_client_for_category"


class _Provider:
    """A contacts provider: it writes the contact, holds one group, refuses another if asked."""

    def __init__(self, *, refuse: str | None = None) -> None:
        self.connector_type = ConnectorType.GOOGLE_CONTACTS
        self.credentials = ConnectorCredentials(
            access_token="unit", account_binding="groups-account"
        )
        self.groups = [group_entry("contactGroups/fam", "Famille", 2)]
        self.refuse = refuse
        self.changes: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []

    async def close(self) -> None:
        """The fixture owns no transport."""

    async def create_contact(self, **_: Any) -> dict[str, Any]:
        return {"resourceName": "people/c9"}

    async def update_contact(self, **_: Any) -> dict[str, Any]:
        return {"resourceName": "people/c9", "names": [{"displayName": "Ana Lima"}]}

    async def list_contact_groups(self) -> dict[str, Any]:
        return {"contactGroups": list(self.groups)}

    async def create_contact_group(self, name: str) -> dict[str, Any]:
        made = group_entry(f"contactGroups/{name.lower()}", name, 0)
        self.groups.append(made)
        return made

    async def change_group_members(
        self, group: str, *, add: Sequence[str], remove: Sequence[str]
    ) -> None:
        if group == self.refuse:
            raise ConnectorAPIError("google_contacts", 403, "refused")
        self.changes.append((group, tuple(add), tuple(remove)))


async def _no_preferences() -> tuple[str, str]:
    return "Europe/Paris", "fr"


class TestWhatTheModelAsks:
    def test_names_are_read_as_written_each_once_and_one_alone_is_a_list(self) -> None:
        extras = read_extras({"add_to_groups": [" Famille ", "", "Famille", "Voisins"]})
        assert extras.add_to_groups == ("Famille", "Voisins")
        assert read_extras({"remove_from_groups": "Travail"}).remove_from_groups == ("Travail",)
        assert read_extras({}).add_to_groups == ()

    async def test_a_group_both_added_and_removed_is_refused(self) -> None:
        refused = await refusal_of(
            read_extras({"add_to_groups": ["Famille"], "remove_from_groups": ["famille"]}),
            _no_preferences,
        )
        assert refused is not None and refused["error_code"] == "INVALID_INPUT"

    async def test_more_groups_than_one_write_takes_is_refused_with_its_bound(self) -> None:
        names = [f"g{index}" for index in range(CONTACT_GROUPS_PER_SAVE_MAX + 1)]
        refused = await refusal_of(read_extras({"add_to_groups": names}), _no_preferences)
        assert refused is not None and str(CONTACT_GROUPS_PER_SAVE_MAX) in refused["message"]

    async def test_groups_within_the_bound_are_taken(self) -> None:
        extras = read_extras({"add_to_groups": ["Famille"], "remove_from_groups": ["Travail"]})
        assert await refusal_of(extras, _no_preferences) is None

    def test_both_readers_publish_the_parameters_and_their_bound(self) -> None:
        def bound(manifest: Any, name: str) -> int:
            (parameter,) = [p for p in manifest.parameters if p.name == name]
            assert parameter.type == "array"
            (constraint,) = parameter.constraints
            return int(constraint.value)

        assert bound(create_contact_catalogue_manifest, "add_to_groups") == (
            CONTACT_GROUPS_PER_SAVE_MAX
        )
        assert bound(update_contact_catalogue_manifest, "remove_from_groups") == (
            CONTACT_GROUPS_PER_SAVE_MAX
        )
        # The ReAct loop binds the tool's own schema, never the manifest (ADR-310).
        assert isinstance(create_contact_tool, BaseTool)
        assert isinstance(update_contact_tool, BaseTool)
        assert "add_to_groups" in create_contact_tool.args
        assert {"add_to_groups", "remove_from_groups"} <= set(update_contact_tool.args)


class TestTheCard:
    def test_a_new_contact_shows_its_groups(self) -> None:
        draft = Draft(
            type=DraftType.CONTACT,
            content={"name": "Ana Lima", "add_to_groups": ["Famille", "Voisins"]},
        )
        assert "Famille, Voisins" in draft.get_detailed_preview("fr")
        assert "Groupes" in draft.get_detailed_preview("fr")

    def test_a_change_shows_the_groups_joined_and_left(self) -> None:
        draft = Draft(
            type=DraftType.CONTACT_UPDATE,
            content={
                "resource_name": "people/c9",
                "current_contact": {"names": [{"displayName": "Ana Lima"}]},
                "add_to_groups": ["Voisins"],
                "remove_from_groups": ["Travail"],
            },
        )
        preview = draft.get_detailed_preview("fr")
        assert "Ajouter aux groupes" in preview and "Voisins" in preview
        assert "Retirer des groupes" in preview and "Travail" in preview

    def test_a_contact_without_groups_shows_no_group_row(self) -> None:
        draft = Draft(type=DraftType.CONTACT, content={"name": "Ana Lima"})
        assert "Groupes" not in draft.get_detailed_preview("fr")


class TestOnceConfirmed:
    async def test_the_contact_is_made_then_put_in_its_groups(self) -> None:
        provider = _Provider()
        with patch(_RESOLVE, AsyncMock(return_value=(provider, MagicMock()))):
            result = await execute_contact_draft(
                {
                    **source_fields(provider, provider.connector_type),
                    "name": "Ana Lima",
                    "add_to_groups": ["famille", "Voisins"],
                },
                uuid4(),
                MagicMock(),
            )

        assert result["success"] is True
        assert result["groups_not_applied"] == []
        assert provider.changes == [
            ("contactGroups/fam", ("people/c9",), ()),
            ("contactGroups/voisins", ("people/c9",), ()),
        ]

    async def test_a_refused_group_is_named_and_the_creation_stays_a_success(self) -> None:
        provider = _Provider(refuse="contactGroups/fam")
        with patch(_RESOLVE, AsyncMock(return_value=(provider, MagicMock()))):
            result = await execute_contact_draft(
                {
                    **source_fields(provider, provider.connector_type),
                    "name": "Ana Lima",
                    "add_to_groups": ["Famille"],
                },
                uuid4(),
                MagicMock(),
            )

        assert result["success"] is True
        assert result["groups_not_applied"] == ["Famille"]
        assert "Famille" in result["message"]

    async def test_a_change_moves_the_contact_between_groups(self) -> None:
        provider = _Provider()
        provider.groups.append(group_entry("contactGroups/work", "Travail", 1))
        with patch(_RESOLVE, AsyncMock(return_value=(provider, MagicMock()))):
            result = await execute_contact_update_draft(
                {
                    **source_fields(provider, provider.connector_type, item_id="people/c9"),
                    "resource_name": "people/c9",
                    "add_to_groups": ["Famille"],
                    "remove_from_groups": ["Travail"],
                },
                uuid4(),
                MagicMock(),
            )

        assert result["success"] is True
        assert provider.changes == [
            ("contactGroups/fam", ("people/c9",), ()),
            ("contactGroups/work", (), ("people/c9",)),
        ]

    async def test_a_draft_naming_no_group_changes_none(self) -> None:
        provider = _Provider()
        with patch(_RESOLVE, AsyncMock(return_value=(provider, MagicMock()))):
            result = await execute_contact_draft(
                {**source_fields(provider, provider.connector_type), "name": "Ana Lima"},
                uuid4(),
                MagicMock(),
            )

        assert result["groups_not_applied"] == []
        assert provider.changes == []
