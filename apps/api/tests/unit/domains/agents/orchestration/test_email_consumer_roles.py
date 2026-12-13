"""Every consumer of an e-mail address judges a chained address by its meaning (ADR-335).

Owner decision (2026-12-06): every typed consumer parameter declares its role, family by
family. The census counted 22 e-mail address parameters, every one in a tool that acts
— a mail sent, forwarded or drafted, an invitation, a shared file, a contact written.
A chained value now means an address the ontology relates to the entity read: a
contact's, a mail's sender, a meeting's attendee, a file's owner. A chained name is
refused before execution with the address of the same person named; a name the plan
writes itself stays the request's (the mail tools resolve a contact's name).
"""

from collections.abc import Iterator
from typing import Any

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import (
    create_event_catalogue_manifest,
    get_events_catalogue_manifest,
    update_event_catalogue_manifest,
)
from src.domains.agents.drive.share_manifest import share_file_catalogue_manifest
from src.domains.agents.emails.catalogue_manifests import (
    forward_email_catalogue_manifest,
    send_email_catalogue_manifest,
)
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.emails.mailbox_drafts_manifests import (
    create_mailbox_draft_catalogue_manifest,
    create_mailbox_forward_draft_catalogue_manifest,
    create_mailbox_reply_draft_catalogue_manifest,
    update_mailbox_draft_catalogue_manifest,
)
from src.domains.agents.google_contacts.catalogue_manifests import (
    create_contact_catalogue_manifest,
    get_contacts_catalogue_manifest,
    update_contact_catalogue_manifest,
)
from src.domains.agents.orchestration.plan_link_check import unadmitted_links
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.value_contracts import semantic_role_dict

pytestmark = pytest.mark.unit

SOURCES = [
    get_contacts_catalogue_manifest,
    get_emails_catalogue_manifest,
    get_events_catalogue_manifest,
]
# Each consumer leaf taking ONE address (a text, possibly comma-joined), and what it needs.
SCALAR_ADDRESSES = [
    (send_email_catalogue_manifest, "to", {}),
    (send_email_catalogue_manifest, "cc", {"to": "a@example.test"}),
    (send_email_catalogue_manifest, "bcc", {"to": "a@example.test"}),
    (forward_email_catalogue_manifest, "to", {"message_id": "m1"}),
    (forward_email_catalogue_manifest, "cc", {"message_id": "m1", "to": "a@example.test"}),
    (create_mailbox_draft_catalogue_manifest, "to", {}),
    (create_mailbox_draft_catalogue_manifest, "cc", {}),
    (create_mailbox_draft_catalogue_manifest, "bcc", {}),
    (create_mailbox_reply_draft_catalogue_manifest, "to", {}),
    (create_mailbox_reply_draft_catalogue_manifest, "cc", {}),
    (create_mailbox_forward_draft_catalogue_manifest, "to", {}),
    (create_mailbox_forward_draft_catalogue_manifest, "cc", {}),
    (update_mailbox_draft_catalogue_manifest, "to", {}),
    (update_mailbox_draft_catalogue_manifest, "cc", {}),
    (update_mailbox_draft_catalogue_manifest, "bcc", {}),
    (share_file_catalogue_manifest, "email", {"file_id": "f1"}),
    (create_contact_catalogue_manifest, "email", {"name": "Paul"}),
    (update_contact_catalogue_manifest, "email", {"resource_name": "people/c1"}),
]
CONTACT_NAME = "$steps.step_1.contacts[0].names[0].displayName"
CONTACT_EMAIL = "$steps.step_1.contacts[0].emailAddresses[0].value"


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    offered = [*SOURCES, *{consumer.name: consumer for consumer, _, _ in SCALAR_ADDRESSES}.values()]
    token = request_tool_manifests_ctx.set(
        [*offered, create_event_catalogue_manifest, update_event_catalogue_manifest]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _links(
    source: ToolManifest, consumer: ToolManifest, parameters: dict[str, Any]
) -> list[tuple[str, str, tuple[str, ...]]]:
    plan = ExecutionPlan(
        plan_id="addresses",
        user_id="u",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=source.agent,
                tool_name=source.name,
                parameters={},
            ),
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=consumer.agent,
                tool_name=consumer.name,
                parameters=parameters,
                depends_on=["step_1"],
            ),
        ],
    )
    return [
        (link.parameter_path, link.reference, link.alternatives) for link in unadmitted_links(plan)
    ]


@pytest.mark.parametrize(
    ("consumer", "leaf", "beside"),
    SCALAR_ADDRESSES,
    ids=lambda value: getattr(value, "name", value),
)
def test_a_contact_s_name_is_refused_with_their_address_named(
    consumer: ToolManifest, leaf: str, beside: dict[str, Any]
) -> None:
    refused = _links(get_contacts_catalogue_manifest, consumer, {**beside, leaf: CONTACT_NAME})
    assert [(path, reference) for path, reference, _ in refused] == [(leaf, CONTACT_NAME)]
    assert CONTACT_EMAIL in refused[0][2]
    assert _links(get_contacts_catalogue_manifest, consumer, {**beside, leaf: CONTACT_EMAIL}) == []


@pytest.mark.parametrize(
    ("consumer", "leaf", "beside"),
    SCALAR_ADDRESSES,
    ids=lambda value: getattr(value, "name", value),
)
def test_a_mail_s_sender_is_an_address_its_subject_is_not(
    consumer: ToolManifest, leaf: str, beside: dict[str, Any]
) -> None:
    sender = "$steps.step_1.emails[0].from_email"
    subject = "$steps.step_1.emails[0].subject"
    assert _links(get_emails_catalogue_manifest, consumer, {**beside, leaf: sender}) == []
    refused = _links(get_emails_catalogue_manifest, consumer, {**beside, leaf: subject})
    assert [(path, reference) for path, reference, _ in refused] == [(leaf, subject)]


@pytest.mark.parametrize(
    "consumer", [create_event_catalogue_manifest, update_event_catalogue_manifest]
)
def test_a_meeting_s_attendees_read_whole_are_addresses_their_names_are_not(
    consumer: ToolManifest,
) -> None:
    beside: dict[str, Any] = (
        {"summary": "Sync"} if consumer is create_event_catalogue_manifest else {"event_id": "e1"}
    )
    every_address = {**beside, "attendees": "$steps.step_1.contacts[*].emailAddresses[0].value"}
    assert _links(get_contacts_catalogue_manifest, consumer, every_address) == []
    every_name = {**beside, "attendees": "$steps.step_1.contacts[*].names[0].displayName"}
    assert [ref for _, ref, _ in _links(get_contacts_catalogue_manifest, consumer, every_name)] == [
        "$steps.step_1.contacts[*].names[0].displayName"
    ]
    from_meeting = {**beside, "attendees": "$steps.step_1.events[0].attendees[*].email"}
    assert _links(get_events_catalogue_manifest, consumer, from_meeting) == []


def test_every_address_consumer_publishes_the_e_mail_role() -> None:
    consumers = [*{consumer.name: consumer for consumer, _, _ in SCALAR_ADDRESSES}.values()]
    consumers += [create_event_catalogue_manifest, update_event_catalogue_manifest]
    published = {
        f"{consumer.name}.{parameter.name}": semantic_role_dict(parameter.semantic_role)
        for consumer in consumers
        for parameter in consumer.parameters
        if parameter.semantic_type == "email_address" and parameter.semantic_role is not None
    }
    expected = {f"{c.name}.{leaf}" for c, leaf, _ in SCALAR_ADDRESSES}
    expected |= {"create_event_tool.attendees", "update_event_tool.attendees"}
    assert set(published) == expected
    assert {str(role) for role in published.values()} == {
        str({"role": "email", "accepted_types": ["email_address"]})
    }


def test_a_written_address_or_name_is_the_request_s_own() -> None:
    """« Envoie-le à Julie » or a typed address: written by the plan, never judged."""
    for written in ("Julie", "julie.bernard@example.test"):
        assert (
            _links(get_contacts_catalogue_manifest, send_email_catalogue_manifest, {"to": written})
            == []
        )
