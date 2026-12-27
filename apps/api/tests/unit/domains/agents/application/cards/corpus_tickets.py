"""The Workboard drafts no test records, through the production schemas (ADR-410).

A ticket's change is written as ``workboard_update.prepare_workboard_update``
writes it — the whole row before, the row the service predicts after, the names
the request resolves, what becomes of an action the ticket waits on — and a
creation and a deletion the same way, sealed by the factory.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

from pydantic import JsonValue, TypeAdapter

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.workboard_create_schemas import (
    WorkboardCreateInput,
    WorkboardCreatePatch,
    WorkboardCreateSelection,
)
from src.domains.agents.application.workboard_create_spec import WORKBOARD_CREATE_OPERATION
from src.domains.agents.application.workboard_delete_schemas import (
    WorkboardDeleteInput,
    WorkboardDeletePatch,
    WorkboardDeleteSelection,
    WorkboardDeleteTarget,
)
from src.domains.agents.application.workboard_delete_spec import WORKBOARD_DELETE_OPERATION
from src.domains.agents.application.workboard_update_schemas import (
    WorkboardUpdateInput,
    WorkboardUpdatePatch,
    WorkboardUpdateSelection,
)
from src.domains.agents.application.workboard_update_spec import WORKBOARD_UPDATE_OPERATION
from src.domains.workboard.answers import Answer
from src.domains.workboard.schemas import ContractVerdictRow, CriterionRow, TicketRow
from tests.unit.domains.agents.application.cards.drafts import prepared

__all__ = [
    "CATEGORY",
    "DUE",
    "OWNER",
    "PEER",
    "PREVIEW",
    "START",
    "TITLE",
    "VERDICT",
    "PendingAction",
    "answered",
    "back_to_work",
    "built_ticket_drafts",
    "created_in_a_lane",
    "created_with_every_field",
    "filed",
    "filed_in_a_lane",
    "followed",
    "handed_back",
    "handed_to_lia",
    "handed_to_peer",
    "left_unanswered",
    "reworded",
    "run_now",
    "taken_out_of_a_lane",
    "ticket_created",
    "ticket_row",
    "ticket_update",
    "tickets_deleted",
]

#: The board's owner — the reader of most drafts — a connected peer, the ticket, a lane.
OWNER: Final = UUID("0b6f3c52-7a1e-4d2f-9c8b-5e4a3d2c1b0a")
PEER: Final = UUID("5d4c3b2a-1f0e-4a9b-8c7d-6e5f4a3b2c1d")
TICKET: Final = UUID("9a8b7c6d-5e4f-4a3b-9c2d-1e0f9a8b7c6d")
CATEGORY: Final = UUID("2c3d4e5f-6a7b-4c8d-9e0f-1a2b3c4d5e6f")
TITLE: Final = "Repeindre l’entrée"
#: A pending action as the ticket's card renders it: Markdown, a third party's words literal.
PREVIEW: Final = (
    "- **Destinataire** : artisan&#64;example.test\n"
    "- **Objet** : Devis peinture\n\n**Message**\n\nBonjour, pouvez-vous passer jeudi ?"
)
#: The last check of a contract, which a person putting the ticket back to work clears.
VERDICT: Final = ContractVerdictRow(
    outcome="unmet",
    criteria=[CriterionRow(text="Les murs sont repeints", status="missing", evidence="")],
    question="",
    reason=None,
    passes=1,
).model_dump(mode="json")
#: When a ticket may start and when it is due, far enough ahead to stay ahead.
START: Final = "2099-01-15T09:03:00Z"
DUE: Final = "2099-01-20T09:00:00Z"
#: Somebody the reader cannot name: a peer who held the ticket before.
SOMEBODY: Final = UUID("7e6d5c4b-3a29-4180-9f7e-6d5c4b3a2918")
#: What a new version of the ticket says, its contract, when, and how LIA runs it.
REWORDED: Final[dict[str, JsonValue]] = {
    "title": "Repeindre le couloir",
    "description": "Deux couches.",
    "done_when": "Les murs sont repeints",
    "close_when_met": True,
    "priority": "high",
    "start_at": START,
    "due_at": DUE,
    "execution_mode": "pipeline",
}
_PROOF: Final = "0" * 64
_SINCE: Final = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
#: The clocks a change moves, which the preparation leaves out of both sides.
_CLOCKS: Final = frozenset({"updated_at", "status_changed_at"})
_JSON_OBJECT: Final = TypeAdapter(dict[str, JsonValue])


@dataclass(frozen=True, slots=True)
class PendingAction:
    """An action the ticket waits on, and what the change does with it.

    Attributes:
        kept: Whether it still waits once the change is made.
        answer: How the owner's last note answers it, when the change answers it.
        note: That note.
    """

    kept: bool
    answer: Answer | None = None
    note: str | None = None


def ticket_row(**changes: JsonValue) -> dict[str, JsonValue]:
    """A ticket as the board reads it, without its change clocks; ``changes`` over a fresh one."""
    row = TicketRow(
        id=TICKET,
        owner_user_id=OWNER,
        parent_id=None,
        title=TITLE,
        description=None,
        done_when=None,
        close_when_met=False,
        contract_verdict=None,
        status="todo",
        priority="medium",
        start_at=None,
        due_at=None,
        assignee_kind="human",
        assignee_user_id=None,
        effective_assignee_id=OWNER,
        position=0,
        follow_owner=False,
        follow_assignee=False,
        created_by="human",
        execution_mode="react",
        status_changed_at=_SINCE,
        run_count=0,
        run_claimed_at=None,
        last_run_at=None,
        last_run_outcome=None,
        last_run_error=None,
        last_run_tokens_in=None,
        last_run_tokens_out=None,
        last_run_tokens_cache=None,
        last_run_google_requests=None,
        last_run_cost_eur=None,
        total_tokens_in=0,
        total_tokens_out=0,
        total_tokens_cache=0,
        total_google_requests=0,
        total_cost_eur=0.0,
        category_id=None,
        created_at=_SINCE,
        updated_at=_SINCE,
    )
    held = row.model_dump(mode="json", exclude=set(_CLOCKS))
    return _JSON_OBJECT.validate_python({**held, **changes})


def ticket_update(
    request: Mapping[str, object],
    changes: Mapping[str, JsonValue],
    *,
    was: Mapping[str, JsonValue] | None = None,
    actor: UUID = OWNER,
    holder_name: str | None = None,
    category_name: str | None = None,
    order: tuple[list[str], list[str]] | None = None,
    pending: PendingAction | None = None,
) -> dict[str, object]:
    """A change of the ticket: ``was`` over a fresh row before, ``changes`` over it after."""
    before = ticket_row(**(was or {}))
    selection = WorkboardUpdateSelection(
        request=WorkboardUpdateInput.model_validate({"ticket_id": str(TICKET), **request}),
        before=before,
        after={**before, **changes},
        pending_preview=[PREVIEW] if pending is not None else [],
        answer_note=pending.note if pending is not None else None,
        answer=pending.answer if pending is not None else None,
        pending_before=pending is not None,
        pending_after=pending is not None and pending.kept,
        pending_approved=pending is not None and pending.answer is Answer.APPROVE,
        holder_name=holder_name,
        category_name=category_name,
        order_before=order[0] if order is not None else None,
        order_after=order[1] if order is not None else None,
        owner_id=OWNER,
        requires_peers=holder_name is not None,
        statuses=(str(before["status"]),),
        events_before=1,
        expected_events=[],
        state_digest=_PROOF,
        result_digest=_PROOF,
    )
    return prepared(
        build_action_content(
            actor,
            WORKBOARD_UPDATE_OPERATION,
            WorkboardUpdatePatch(workboard_update=selection),
            {"workboard_update": selection.public_scope()},
            {"workboard_update": selection.public_scope(after=True)},
        )
    )


def ticket_created(
    configuration: Mapping[str, object],
    *,
    holder_name: str | None = None,
    category_name: str | None = None,
) -> dict[str, object]:
    """A ticket to create on the owner's board, as its configuration and the names it resolves."""
    request = WorkboardCreateInput.model_validate({"title": TITLE, **configuration})
    holder = request.assignee_user_id
    selection = WorkboardCreateSelection(
        request=request,
        # A built-in lane decides the holder, as the service does (``feedback_lanes``).
        assignee_kind=(
            "admin"
            if request.feedback_lane is not None
            else "lia" if request.assignee == "lia" else "human"
        ),
        holder_id=holder,
        holder_name=holder_name if holder is not None else None,
        parent_title=None,
        category_name=category_name,
        owned_count=3,
        max_tickets=200,
        state_digest=_PROOF,
    )
    return prepared(
        build_action_content(
            OWNER,
            WORKBOARD_CREATE_OPERATION,
            WorkboardCreatePatch(workboard_create=selection),
            {"workboard_create": selection.public_scope()},
            {"workboard_create": selection.public_scope(after=True)},
        )
    )


def tickets_deleted(*titles: str, running: int = 0) -> dict[str, object]:
    """A ticket and its steps deleted together; the first ``running`` of them in a run."""
    selection = WorkboardDeleteSelection(
        request=WorkboardDeleteInput(ticket_id=TICKET),
        items=[
            WorkboardDeleteTarget(
                ticket_id=uuid4(),
                title=title,
                status="in_progress" if index < running else "todo",
                running=index < running,
                has_pending_action=False,
            )
            for index, title in enumerate(titles)
        ],
        comments=4,
        events=9,
        owned_count=len(titles),
        state_digest=_PROOF,
    )
    return prepared(
        build_action_content(
            OWNER,
            WORKBOARD_DELETE_OPERATION,
            WorkboardDeletePatch(workboard_delete=selection),
            {"workboard_delete": selection.public_scope()},
            {"workboard_delete": selection.public_scope(after=True)},
        )
    )


def created_with_every_field() -> dict[str, object]:
    """A ticket given to LIA with every field of the form filled, filed under « Maison »."""
    return ticket_created(
        {
            "description": "Protéger le sol puis passer deux couches.",
            "done_when": "Les murs sont repeints\nLe sol est propre",
            "close_when_met": True,
            "priority": "high",
            "start_at": START,
            "due_at": DUE,
            "assignee": "lia",
            "execution_mode": "pipeline",
            "follow": True,
            "category_id": str(CATEGORY),
        },
        category_name="Maison",
    )


def created_in_a_lane() -> dict[str, object]:
    """A ticket filed in « Bugs »: the administration holds it, its author follows it."""
    return ticket_created({"feedback_lane": "bugs", "follow": True})


def reworded() -> dict[str, object]:
    """The ticket's words, contract, dates and mode all changed at once."""
    return ticket_update(REWORDED, REWORDED)


def handed_to_lia() -> dict[str, object]:
    """The owner hands their own ticket to LIA."""
    return ticket_update({"assignee": "lia"}, {"assignee_kind": "lia"})


def handed_to_peer(*, from_somebody: bool = False) -> dict[str, object]:
    """The owner hands the ticket to Alice — from their own hands, or from somebody else's.

    The handover ends the former holder's subscription, never the owner's.
    """
    held: dict[str, JsonValue] = {
        "assignee_user_id": str(PEER),
        "effective_assignee_id": str(PEER),
    }
    if not from_somebody:
        return ticket_update({"assignee_user_id": str(PEER)}, held, holder_name="Alice")
    return ticket_update(
        {"assignee_user_id": str(PEER)},
        {**held, "follow_assignee": False},
        was={
            "assignee_user_id": str(SOMEBODY),
            "effective_assignee_id": str(SOMEBODY),
            "follow_assignee": True,
        },
        holder_name="Alice",
    )


def handed_back() -> dict[str, object]:
    """The peer holding the ticket hands it back to its owner, read on the peer's side."""
    return ticket_update(
        {"assignee": "me"},
        {"assignee_user_id": None, "effective_assignee_id": str(OWNER), "follow_assignee": False},
        was={
            "assignee_user_id": str(PEER),
            "effective_assignee_id": str(PEER),
            "follow_assignee": True,
        },
        actor=PEER,
    )


def back_to_work() -> dict[str, object]:
    """A ticket under validation put back to « À faire »: its place and its last check move too."""
    return ticket_update(
        {"status": "todo"},
        {"status": "todo", "position": 5, "contract_verdict": None},
        was={"status": "validating", "position": 2, "contract_verdict": VERDICT},
    )


def run_now() -> dict[str, object]:
    """A waiting ticket LIA holds, run now: it leaves its start date behind."""
    return ticket_update(
        {"run_now": True},
        {"status": "todo", "start_at": None, "position": 1},
        was={"status": "waiting", "start_at": START, "assignee_kind": "lia"},
    )


def filed(*, taken_out: bool = False) -> dict[str, object]:
    """The ticket filed under « Maison », or taken out of it."""
    if taken_out:
        return ticket_update(
            {"clear_category": True}, {"category_id": None}, was={"category_id": str(CATEGORY)}
        )
    return ticket_update(
        {"category_id": str(CATEGORY)}, {"category_id": str(CATEGORY)}, category_name="Maison"
    )


def filed_in_a_lane() -> dict[str, object]:
    """The owner files their ticket in « Idées »: the administration takes it, both sides follow."""
    return ticket_update(
        {"feedback_lane": "ideas"},
        {
            "feedback_lane": "ideas",
            "assignee_kind": "admin",
            "follow_owner": True,
            "follow_assignee": True,
        },
    )


def taken_out_of_a_lane() -> dict[str, object]:
    """A ticket of « Bugs » taken back to the unfiled lane: its owner holds it again."""
    return ticket_update(
        {"clear_category": True},
        {"feedback_lane": None, "assignee_kind": "human", "follow_assignee": False},
        was={
            "feedback_lane": "bugs",
            "assignee_kind": "admin",
            "follow_owner": True,
            "follow_assignee": True,
        },
    )


def followed() -> dict[str, object]:
    """The owner asks to be told of the ticket's progress in the chat."""
    return ticket_update({"follow": True}, {"follow_owner": True})


def answered(answer: Answer) -> dict[str, object]:
    """A ticket waiting on a confirmation handed back to LIA: the owner's last note answers it.

    Approved, the action stays and runs; amended, it is dropped and LIA starts again.
    """
    return ticket_update(
        {"assignee": "lia"},
        {"assignee_kind": "lia", "status": "todo", "position": 3},
        was={"status": "confirming"},
        pending=PendingAction(kept=answer is Answer.APPROVE, answer=answer, note="Oui mais jeudi"),
    )


def left_unanswered() -> dict[str, object]:
    """A ticket waiting on a confirmation moved on without an answer: its action is dropped."""
    return ticket_update(
        {"status": "in_progress"},
        {"status": "in_progress"},
        was={"status": "confirming"},
        pending=PendingAction(kept=False),
    )


def built_ticket_drafts() -> dict[str, list[dict[str, object]]]:
    """Every ticket draft no test records: each field a card reads, each effect it states."""
    return {
        "workboard_ticket.create": [created_with_every_field(), created_in_a_lane()],
        "workboard_ticket.update": [
            reworded(),
            handed_to_lia(),
            handed_to_peer(),
            handed_to_peer(from_somebody=True),
            handed_back(),
            back_to_work(),
            run_now(),
            filed(),
            filed(taken_out=True),
            filed_in_a_lane(),
            taken_out_of_a_lane(),
            followed(),
            answered(Answer.APPROVE),
            answered(Answer.AMEND),
            left_unanswered(),
        ],
        "workboard_ticket.delete": [
            tickets_deleted(
                "Repeindre l’entrée", "Acheter la peinture", "Protéger le sol", running=1
            )
        ],
    }
