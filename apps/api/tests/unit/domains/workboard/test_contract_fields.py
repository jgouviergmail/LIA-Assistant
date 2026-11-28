"""The contract « Terminé quand… » as the write path takes it (lot 29b).

The owner writes it, bounded by two published settings; a holder cannot touch it;
rewriting it drops the verdict that judged the old words; and a person putting
the ticket back to work opens a fresh cycle, with every automatic pass available.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.users.models import User
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    TicketStatus,
    WorkboardError,
)
from src.domains.workboard.field_rules import clean_done_when
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import TicketCreate, TicketRow, TicketUpdate
from src.domains.workboard.service import WorkboardService

pytestmark = pytest.mark.unit

OWNER = uuid.uuid4()
PEER = uuid.uuid4()
VERDICT = {
    "outcome": "retry",
    "criteria": [{"text": "Booked", "status": "missing", "evidence": "No booking"}],
    "question": "",
    "reason": None,
    "passes": 1,
    "run_id": "run-1",
}


@pytest.fixture(autouse=True)
def _no_withdrawal() -> Iterator[None]:
    with patch("src.domains.workboard.service.withdraw_source", new_callable=AsyncMock):
        yield


def _user(user_id: uuid.UUID) -> User:
    return User(id=user_id, email=f"unit-{user_id}@example.test", is_active=True)


def _ticket(**overrides: Any) -> WorkboardTicket:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "owner_user_id": OWNER,
        "parent_id": None,
        "title": "Book the venue",
        "description": None,
        "done_when": "- The venue is booked",
        "close_when_met": False,
        "contract_verdict": dict(VERDICT),
        "status": TicketStatus.VALIDATING.value,
        "priority": "medium",
        "start_at": None,
        "due_at": None,
        "assignee_kind": AssigneeKind.LIA.value,
        "assignee_user_id": None,
        "position": 0,
        "follow_owner": False,
        "follow_assignee": False,
        "created_by": ActorKind.USER.value,
        "status_changed_at": datetime.now(UTC),
        "run_count": 1,
        "run_attempts": 0,
        "run_claimed_at": None,
        "run_not_before": None,
        "last_run_outcome": None,
        "execution_mode": "react",
        "pending_action": None,
        # What the database fills on insert, so the row reads as the API returns it.
        "total_tokens_in": 0,
        "total_tokens_out": 0,
        "total_tokens_cache": 0,
        "total_google_requests": 0,
        "total_cost_eur": Decimal("0"),
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    values.update(overrides)
    return WorkboardTicket(**values)


def _service(ticket: WorkboardTicket | None = None) -> WorkboardService:
    service = WorkboardService(db=AsyncMock())
    service.repo = AsyncMock()
    service.repo.get_visible.return_value = ticket
    service.repo.add_event.return_value = SimpleNamespace(id=uuid.uuid4())
    service.repo.count_owned.return_value = 0
    service.repo.next_position.return_value = 0
    service.categories = AsyncMock()
    service.categories.creation_category.return_value = None
    return service


def _code(exc: BaseAPIException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


class TestTheContractsBounds:
    def test_its_criteria_are_its_lines(self) -> None:
        assert clean_done_when("  - Booked\n- Sent  ") == "- Booked\n- Sent"

    @pytest.mark.parametrize("text", ["", "   ", "- \n*\n"])
    def test_a_contract_naming_no_criterion_is_no_contract(self, text: str) -> None:
        assert clean_done_when(text) is None

    def test_absent_stays_absent(self) -> None:
        assert clean_done_when(None) is None

    def test_one_character_past_the_bound_is_refused(self) -> None:
        with pytest.raises(BaseAPIException) as exc:
            clean_done_when("x" * (settings.workboard_done_when_max_chars + 1))
        assert _code(exc.value) == WorkboardError.DONE_WHEN_TOO_LONG.value

    def test_exactly_the_bound_is_accepted(self) -> None:
        text = "x" * settings.workboard_done_when_max_chars
        assert clean_done_when(text) == text

    def test_one_criterion_past_the_cap_is_refused(self) -> None:
        lines = "\n".join(f"- c{n}" for n in range(settings.workboard_contract_max_criteria + 1))
        with pytest.raises(BaseAPIException) as exc:
            clean_done_when(lines)
        assert _code(exc.value) == WorkboardError.TOO_MANY_CRITERIA.value

    def test_exactly_the_cap_is_accepted(self) -> None:
        lines = "\n".join(f"- c{n}" for n in range(settings.workboard_contract_max_criteria))
        assert clean_done_when(lines) == lines


class TestCreatingWithAContract:
    async def test_the_owners_contract_and_choice_are_stored(self) -> None:
        service = _service()
        service.repo.create = AsyncMock(return_value=_ticket())
        await service.create(
            _user(OWNER),
            TicketCreate(title="Book", done_when=" - Booked \n", close_when_met=True),
        )
        values = service.repo.create.await_args.args[0]
        assert values["done_when"] == "- Booked"
        assert values["close_when_met"] is True

    async def test_no_contract_by_default(self) -> None:
        service = _service()
        service.repo.create = AsyncMock(return_value=_ticket())
        await service.create(_user(OWNER), TicketCreate(title="Book"))
        values = service.repo.create.await_args.args[0]
        assert values["done_when"] is None
        assert values["close_when_met"] is False

    async def test_a_contract_past_its_bound_creates_nothing(self) -> None:
        service = _service()
        service.repo.create = AsyncMock()
        with pytest.raises(BaseAPIException):
            await service.create(
                _user(OWNER),
                TicketCreate(
                    title="t", done_when="x" * (settings.workboard_done_when_max_chars + 1)
                ),
            )
        service.repo.create.assert_not_awaited()


class TestEditingTheContract:
    async def test_a_rewritten_contract_drops_the_verdict_on_the_old_words(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(
            _user(OWNER), ticket.id, TicketUpdate(done_when="- The venue is booked\n- Paid")
        )
        assert ticket.done_when == "- The venue is booked\n- Paid"
        assert ticket.contract_verdict is None

    async def test_the_same_words_keep_the_verdict(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(
            _user(OWNER), ticket.id, TicketUpdate(done_when="  - The venue is booked ")
        )
        assert ticket.contract_verdict == VERDICT

    async def test_an_empty_contract_removes_it(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(_user(OWNER), ticket.id, TicketUpdate(done_when=""))
        assert ticket.done_when is None
        assert ticket.contract_verdict is None

    async def test_absent_leaves_it(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(_user(OWNER), ticket.id, TicketUpdate(title="Book it"))
        assert ticket.done_when == "- The venue is booked"
        assert ticket.contract_verdict == VERDICT

    async def test_a_holder_cannot_rewrite_the_owners_contract(self) -> None:
        ticket = _ticket(assignee_kind=AssigneeKind.HUMAN.value, assignee_user_id=PEER)
        with pytest.raises(BaseAPIException) as exc:
            await _service(ticket).update(_user(PEER), ticket.id, TicketUpdate(done_when="- Mine"))
        assert _code(exc.value) == WorkboardError.PEER_CANNOT_EDIT_FIELD.value
        assert ticket.done_when == "- The venue is booked"

    async def test_closing_when_kept_is_the_owners_choice(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(_user(OWNER), ticket.id, TicketUpdate(close_when_met=True))
        assert ticket.close_when_met is True

    async def test_a_holder_choosing_it_changes_nothing(self) -> None:
        ticket = _ticket(assignee_kind=AssigneeKind.HUMAN.value, assignee_user_id=PEER)
        await _service(ticket).update(_user(PEER), ticket.id, TicketUpdate(close_when_met=True))
        assert ticket.close_when_met is False


class TestAPersonPuttingItBackToWorkOpensACycle:
    async def test_moving_it_to_todo(self) -> None:
        ticket = _ticket()
        await _service(ticket).update(
            _user(OWNER), ticket.id, TicketUpdate(status=TicketStatus.TODO.value)
        )
        assert ticket.contract_verdict is None

    async def test_running_it_now(self) -> None:
        ticket = _ticket(status=TicketStatus.TODO.value)
        await _service(ticket).run_now(_user(OWNER), ticket.id)
        assert ticket.contract_verdict is None

    async def test_closing_it_keeps_the_last_verdict(self) -> None:
        """The check that let the person close it stays readable on the closed card."""
        ticket = _ticket()
        await _service(ticket).update(
            _user(OWNER), ticket.id, TicketUpdate(status=TicketStatus.DONE.value)
        )
        assert ticket.contract_verdict == VERDICT


class TestTheRowSaysTheVerdict:
    def test_a_stored_verdict_is_read_through_its_one_reader(self) -> None:
        row = TicketRow.model_validate(_ticket(), from_attributes=True)
        assert row.contract_verdict is not None
        assert row.contract_verdict.outcome == "retry"
        assert [c.status for c in row.contract_verdict.criteria] == ["missing"]

    @pytest.mark.parametrize("stored", [None, {"outcome": "nonsense"}, "garbage"])
    def test_an_unreadable_verdict_is_no_verdict(self, stored: object) -> None:
        ticket = _ticket()
        ticket.contract_verdict = stored  # type: ignore[assignment]
        assert TicketRow.model_validate(ticket, from_attributes=True).contract_verdict is None
