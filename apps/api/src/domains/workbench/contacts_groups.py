"""Contact groups by the person's own hand (ADR-369, lot 9).

The groups a contact is in are chosen in its form, and saved with it (owner request 2026-11-26):
``contacts_service`` hands the names to the one door, ``clients/contact_group_membership``. Here
stay what reads a contact's groups and what renames or deletes a group. Google's own groups
(« starred ») are read, and never changed.
"""

from __future__ import annotations

from uuid import UUID

from src.domains.connectors.clients.contact_group_membership import own_groups
from src.domains.connectors.clients.contact_groups import USER_CONTACT_GROUP
from src.domains.connectors.clients.protocols import ContactsClientProtocol
from src.domains.workbench.calls import provider_call
from src.domains.workbench.clients import open_tool_client
from src.domains.workbench.contacts_service import group_of, refuse_other_contact
from src.domains.workbench.errors import NOT_SUPPORTED_BY_PROVIDER, refuse
from src.domains.workbench.features import WorkbenchTool
from src.domains.workbench.schemas.contacts import ContactGroups, GroupRename

_TOOL = WorkbenchTool.CONTACTS


async def _refuse_a_provider_s_own(client: ContactsClientProtocol, group: str) -> None:
    """Refuse a group the provider keeps for itself; one a list did not reach goes on."""
    listed = await client.list_contact_groups()
    for entry in listed.get("contactGroups") or []:
        if entry.get("resourceName") == group and entry.get("groupType") != USER_CONTACT_GROUP:
            refuse(NOT_SUPPORTED_BY_PROVIDER)


async def groups_of(user_id: UUID, contact_id: str) -> ContactGroups:
    """The person's own groups a contact is in."""
    refuse_other_contact(contact_id)
    async with open_tool_client(_TOOL, user_id) as opened:
        client: ContactsClientProtocol = opened.client
        async with provider_call(_TOOL, "groups_of", act=False):
            held = await client.groups_of_contact(contact_id)
    return ContactGroups(groups=[group_of(group) for group in own_groups({"contactGroups": held})])


async def rename_group(user_id: UUID, request: GroupRename) -> None:
    """Rename one of the person's groups."""
    async with open_tool_client(_TOOL, user_id) as opened:
        client: ContactsClientProtocol = opened.client
        async with provider_call(_TOOL, "rename_group", act=True):
            await _refuse_a_provider_s_own(client, request.id)
            await client.rename_contact_group(request.id, request.name)


async def delete_group(user_id: UUID, group_id: str) -> None:
    """Delete one of the person's groups: its contacts stay."""
    async with open_tool_client(_TOOL, user_id) as opened:
        client: ContactsClientProtocol = opened.client
        async with provider_call(_TOOL, "delete_group", act=True):
            await _refuse_a_provider_s_own(client, group_id)
            await client.delete_contact_group(group_id)


__all__ = ["delete_group", "groups_of", "rename_group"]
