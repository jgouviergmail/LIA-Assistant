"""A value some role judges is judged wherever a parameter takes it (ADR-335, 2026-12-06).

Owner request (2026-12-06): guard against an omission in a future enrichment. A role
judges what may be chained into a destination, an address book entry or a mail
recipient; a new tool taking the same kind of value without that role would take any
chained value, a person's name included, while its siblings refuse it. The boot now
refuses it. The rule reads the roles themselves: a type is judged once a role accepts
it, so a future family extends the obligation without a second list to keep.
"""

from dataclasses import replace

import pytest

from src.domains.agents.calendar.catalogue_manifests import create_event_catalogue_manifest
from src.domains.agents.emails.catalogue_manifests import (
    forward_email_catalogue_manifest,
    send_email_catalogue_manifest,
)
from src.domains.agents.google_contacts.catalogue_manifests import (
    create_contact_catalogue_manifest,
)
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest
from src.domains.agents.semantic.registry_integrity import (
    assert_loaded_semantic_contracts,
    role_coverage_errors,
)

pytestmark = pytest.mark.unit


def _without_role(manifest: ToolManifest, name: str) -> ToolManifest:
    parameters = [
        replace(parameter, semantic_role=None) if parameter.name == name else parameter
        for parameter in manifest.parameters
    ]
    return replace(manifest, parameters=parameters)


def test_the_whole_catalogue_declares_the_role_wherever_a_judged_value_is_taken() -> None:
    """Every gate open: the boot step reads the same manifests."""
    registry = AgentRegistry(checkpointer=None, store=None)
    initialize_catalogue(registry)
    assert role_coverage_errors(registry.list_tool_manifests()) == []


def test_a_recipient_without_its_role_refuses_the_boot() -> None:
    """The forward still judges its recipients, so a send that does not is an omission."""
    manifests = [
        _without_role(send_email_catalogue_manifest, "to"),
        forward_email_catalogue_manifest,
    ]
    assert role_coverage_errors(manifests) == [
        "send_email_tool.to: takes 'email_address' values a role judges elsewhere, "
        "without that role"
    ]
    with pytest.raises(AssertionError, match="send_email_tool.to: takes 'email_address'"):
        assert_loaded_semantic_contracts(manifests)


def test_an_item_of_a_list_is_judged_with_its_list() -> None:
    """An invitation's attendees: each address is judged by the role of the list."""
    attendees = next(
        parameter
        for parameter in create_event_catalogue_manifest.parameters
        if parameter.name == "attendees"
    )
    assert attendees.semantic_role is not None
    assert role_coverage_errors([create_event_catalogue_manifest]) == []


def test_a_list_without_its_role_refuses_the_boot_down_to_its_items() -> None:
    """A route's stops: the list and each stop it holds are places."""
    stops = _without_role(get_route_catalogue_manifest, "waypoints")
    assert role_coverage_errors([stops]) == [
        "get_route_tool.waypoints: takes 'physical_address' values a role judges elsewhere, "
        "without that role",
        "get_route_tool.waypoints[]: takes 'physical_address' values a role judges elsewhere, "
        "without that role",
    ]


def test_a_value_no_role_judges_asks_for_none() -> None:
    """A contact's name is written as given: no role judges a name, so none is due."""
    names = {
        parameter.name
        for parameter in create_contact_catalogue_manifest.parameters
        if parameter.semantic_type == "person_name"
    }
    assert names and all(
        parameter.semantic_role is None
        for parameter in create_contact_catalogue_manifest.parameters
        if parameter.name in names
    )
    assert role_coverage_errors([create_contact_catalogue_manifest]) == []
