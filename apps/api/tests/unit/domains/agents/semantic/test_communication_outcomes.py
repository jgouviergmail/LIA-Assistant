"""An independently requested operation must match what the tool actually offers."""

from collections.abc import Iterator
from typing import Literal
from uuid import UUID

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.requested_outcomes import GoalFieldExpectation, GoalRequirement
from src.domains.agents.registry.semantic_inventory import collect_static_manifests
from src.domains.agents.services.outcome_evidence import (
    observe_requested_outcome,
    requested_outcome_coverage,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def offered_contracts() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(collect_static_manifests())
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _sender_receipt(
    name: str, route: Literal["mailbox", "account_email"] | None
) -> dict[str, object]:
    from src.domains.agents.tools.email_self_tools import _sent
    from src.domains.agents.tools.output import UnifiedToolOutput
    from src.domains.agents.tools.peers_tools import _receipt_data
    from src.domains.peers.message_command import PeerMessageReceipt

    if name == "send_email_to_me_tool":
        assert route is not None
        return _sent(route, message_id="mail-42").model_dump(mode="json")
    receipt = PeerMessageReceipt(UUID("00000000-0000-4000-8000-000000000042"), "Pat")
    return UnifiedToolOutput.data_success(
        message="Queued", structured_data=_receipt_data(receipt)
    ).model_dump(mode="json")


@pytest.mark.parametrize(
    "name,route,domain,field,value",
    [
        ("send_email_to_me_tool", "mailbox", "email", "sent_to", "mailbox"),
        ("send_email_to_me_tool", "account_email", "email", "sent_to", "account_email"),
        ("send_peer_message_tool", None, "peer", "recipient_name", "Pat"),
    ],
)
@pytest.mark.parametrize("success", [True, False, None])
def test_real_sender_contract_answers_send_never_create(
    name: str,
    route: Literal["mailbox", "account_email"] | None,
    domain: str,
    field: str,
    value: str,
    success: bool | None,
) -> None:
    raw = _sender_receipt(name, route)
    if success is None:
        raw.pop("success")
    else:
        raw["success"] = success
    evidence = observe_requested_outcome(name, {}, raw)
    assert evidence is not None
    goal = GoalRequirement(
        domain=domain,
        label="Submit the requested communication",
        source_quote="Send it",
        kind="action",
        operation="send",
        expected_fields=(
            GoalFieldExpectation(field=field, expected_value=value, source_quote="it"),
        ),
    )
    status = requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status
    assert status == (
        "satisfied" if success is True else "failed" if success is False else "unknown"
    )
    assert (
        requested_outcome_coverage(
            [goal.model_copy(update={"operation": "create"})], [evidence], timezone="UTC"
        )[0].status
        == "missing"
    )


def test_a_peer_queue_receipt_does_not_prove_delivery() -> None:
    evidence = observe_requested_outcome(
        "send_peer_message_tool", {}, _sender_receipt("send_peer_message_tool", None)
    )
    goal = GoalRequirement(
        domain="peer",
        label="Deliver the message",
        source_quote="Confirm delivery",
        kind="action",
        operation="send",
        expected_fields=(
            GoalFieldExpectation(
                field="status", expected_value="delivered", source_quote="delivery"
            ),
        ),
    )
    assert evidence is not None
    assert requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status == "missing"


@pytest.mark.parametrize(
    "name",
    [
        "send_email_tool",
        "reply_email_tool",
        "send_mailbox_draft_tool",
        "send_sms_tool",
        "reply_sms_tool",
    ],
)
def test_a_prepared_communication_never_proves_delivery(name: str) -> None:
    evidence = observe_requested_outcome(
        name, {}, {"success": True, "data": {"draft_id": "draft-42"}}
    )
    assert evidence is not None
    assert evidence["operation"] == "send"
    goal = GoalRequirement(
        domain=str(evidence["domain"]),
        label="Send",
        source_quote="Send",
        kind="action",
        operation="send",
    )
    assert (
        requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status
        == "pending_confirmation"
    )


def test_removing_labels_answers_a_message_update_not_label_deletion() -> None:
    evidence = observe_requested_outcome(
        "remove_labels_tool",
        {},
        {"success": True, "data": {"message_count": 2, "labels_removed": ["Inbox"]}},
    )
    assert evidence is not None
    goal = GoalRequirement(
        domain="email",
        label="Remove labels",
        source_quote="Remove labels",
        kind="action",
        operation="update",
        expected_fields=(
            GoalFieldExpectation(
                field="message_count", expected_value="2", source_quote="two messages"
            ),
        ),
    )
    assert requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status == "satisfied"
    assert (
        requested_outcome_coverage(
            [goal.model_copy(update={"operation": "delete"})], [evidence], timezone="UTC"
        )[0].status
        == "missing"
    )


def test_saving_a_mailbox_draft_satisfies_creation_but_never_sending() -> None:
    evidence = observe_requested_outcome(
        "create_mailbox_draft_tool",
        {},
        {
            "success": True,
            "data": {"emails": [{"mailbox_draft_id": "saved-42", "subject": "Note"}]},
        },
    )
    assert evidence is not None
    goal = GoalRequirement(
        domain="email",
        label="Save a draft",
        source_quote="Save a draft titled Note",
        kind="action",
        operation="create",
        collection_key="emails",
        expected_fields=(
            GoalFieldExpectation(field="subject", expected_value="Note", source_quote="Note"),
        ),
    )
    assert requested_outcome_coverage([goal], [evidence], timezone="UTC")[0].status == "satisfied"
    assert (
        requested_outcome_coverage(
            [goal.model_copy(update={"operation": "send"})], [evidence], timezone="UTC"
        )[0].status
        == "missing"
    )
