"""A ticket's identity reaches the request fields that name tickets, and nothing else does.

Review 2026-11-25 §17 and plan lot 5c: the UI-shaped requests carry ticket UUIDs
(``request.after[]``, ``request.parent_id``, ``request.ticket_id``), so a ticket listed or read
in the turn feeds them; the legacy fields designate a ticket by id OR exact title, so they keep
the tool's own resolver and no type forces an id on them. The contract, its verdict and the
order are a ticket's own facts, never an identity nor a dependency between plan steps. Owner,
loop and concurrency refusals are the link service's, proven on PostgreSQL
(``tests/integration/domains/workboard/test_links_db.py``).
"""

import pytest

from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.tasks.catalogue_manifests import get_tasks_catalogue_manifest
from src.domains.agents.workboard.catalogue_manifests import (
    get_ticket_catalogue_manifest,
    list_tickets_catalogue_manifest,
    update_ticket_catalogue_manifest,
)
from src.domains.agents.workboard.creation_manifest import create_ticket_catalogue_manifest
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit

LISTED = "$steps.source.tickets[0].id"


def _parameter(manifest: ToolManifest, name: str) -> ParameterSchema:
    return next(parameter for parameter in manifest.parameters if parameter.name == name)


@pytest.mark.parametrize(
    ("consumer", "leaf"),
    [
        (create_ticket_catalogue_manifest, "request.after[]"),
        (create_ticket_catalogue_manifest, "request.parent_id"),
        (update_ticket_catalogue_manifest, "request.after[]"),
        (update_ticket_catalogue_manifest, "request.ticket_id"),
    ],
)
def test_a_listed_ticket_feeds_the_request_fields_that_name_tickets(
    consumer: ToolManifest, leaf: str
) -> None:
    assert suggested(list_tickets_catalogue_manifest, consumer, leaf)[:1] == [LISTED]


def test_a_ticket_read_whole_names_itself_for_the_order_too() -> None:
    assert "$steps.source.ticket.id" in suggested(
        get_ticket_catalogue_manifest, create_ticket_catalogue_manifest, "request.after[]"
    )


def test_a_google_task_is_never_offered_as_a_ticket() -> None:
    assert (
        suggested(get_tasks_catalogue_manifest, create_ticket_catalogue_manifest, "request.after[]")
        == []
    )


@pytest.mark.parametrize(
    ("manifest", "name"),
    [
        (create_ticket_catalogue_manifest, "after"),
        (create_ticket_catalogue_manifest, "parent_ticket"),
        (update_ticket_catalogue_manifest, "after"),
        (update_ticket_catalogue_manifest, "ticket"),
    ],
)
def test_a_designation_by_id_or_title_keeps_the_tool_s_resolver(
    manifest: ToolManifest, name: str
) -> None:
    parameter = _parameter(manifest, name)
    assert parameter.semantic_type is None
    leaves = [parameter.schema or {}]
    if (parameter.schema or {}).get("type") == "array":
        leaves.append((parameter.schema or {}).get("items", {}))
    assert parameter.semantic_disposition is not None or all(
        "x-semantic-disposition" in leaf for leaf in leaves
    )


@pytest.mark.parametrize("path", ["contract", "order"])
def test_a_verdict_and_an_order_are_facts_of_the_ticket_not_identities(path: str) -> None:
    output = next(o for o in get_ticket_catalogue_manifest.outputs if o.path == path)
    assert output.semantic_type is None
    assert output.semantic_disposition is not None
    assert "plan" in output.semantic_disposition.reason
