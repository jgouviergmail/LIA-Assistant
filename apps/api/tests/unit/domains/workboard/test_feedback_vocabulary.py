"""The feedback lanes' vocabulary, and the two columns that carry it (ADR-276, 2026-12-23).

A built-in lane is a MARK on the ticket (``feedback_lane``), never a category of
each account, and a ticket filed there is held by a third kind of holder, the
administration. What is asserted here is what a member added to an enum alone
would break in production rather than in a review:

- a value longer than the column it is written in fails at INSERT — and
  ``admin`` is written in FOUR columns, three of which no test measured;
- a column comment is the vocabulary a DBA reads at the prompt, and a
  hand-written copy of it goes stale the day a member is added;
- an actor kind nobody can name raises in the chat's ticket card;
- a turn reference narrower than the registers' own would refuse a run id the
  registers accepted.
"""

from __future__ import annotations

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.domains.agents.display.ticket_run_labels import ticket_author_label
from src.domains.agents.effects.models import AgentDecision
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    WorkboardError,
)
from src.domains.workboard.models import WorkboardComment, WorkboardTicket, WorkboardTicketEvent

pytestmark = pytest.mark.unit

TICKETS = WorkboardTicket.__table__.c


class TestTheLanes:
    def test_there_are_two_and_ideas_come_first(self) -> None:
        """The order IS the board's: the lanes are drawn as the enum lists them."""
        assert [lane.value for lane in FeedbackLane] == ["ideas", "bugs"]

    def test_a_lane_fits_its_column(self) -> None:
        assert max(len(lane.value) for lane in FeedbackLane) <= TICKETS.feedback_lane.type.length

    def test_the_column_says_its_vocabulary(self) -> None:
        """Derived from the enum, like the status column's: a third lane cannot
        leave a stale sentence at the psql prompt."""
        assert TICKETS.feedback_lane.comment.startswith(
            " | ".join(lane.value for lane in FeedbackLane)
        )

    def test_a_ticket_filed_in_no_lane_stores_nothing(self) -> None:
        assert TICKETS.feedback_lane.nullable is True
        assert TICKETS.feedback_lane.default is None


class TestTheAdministrationIsAHolderAndAnActor:
    def test_the_third_holder_and_the_fourth_actor(self) -> None:
        assert AssigneeKind.ADMIN.value == "admin"
        assert ActorKind.ADMIN.value == "admin"

    def test_the_kind_fits_every_column_it_is_written_in(self) -> None:
        """Four columns take it: who holds the ticket, who created it, who wrote
        a comment, who made a history entry."""
        assert len(AssigneeKind.ADMIN.value) <= TICKETS.assignee_kind.type.length
        written_as_actor = (
            TICKETS.created_by,
            WorkboardComment.__table__.c.author_kind,
            WorkboardTicketEvent.__table__.c.actor_kind,
        )
        for column in written_as_actor:
            assert max(len(kind.value) for kind in ActorKind) <= column.type.length, column

    def test_the_stored_columns_document_the_current_kinds(self) -> None:
        holders = " | ".join(kind.value for kind in AssigneeKind)
        actors = " | ".join(kind.value for kind in ActorKind)
        assert TICKETS.assignee_kind.comment.startswith(holders)
        assert TICKETS.created_by.comment.startswith(actors)
        assert WorkboardComment.__table__.c.author_kind.comment == actors
        assert WorkboardTicketEvent.__table__.c.actor_kind.comment == actors

    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    @pytest.mark.parametrize("kind", list(ActorKind), ids=lambda kind: kind.value)
    def test_every_actor_has_a_name_in_every_language(self, kind: ActorKind, language: str) -> None:
        """The chat's ticket card names who wrote a comment: a kind with no name
        raises there, for whoever reads the ticket."""
        assert ticket_author_label(kind.value, language).strip()


class TestAdministrationTicketsAreReadThroughAnIndex:
    def test_the_partial_index_leads_with_the_lane(self) -> None:
        """An administrator reads the lanes of EVERY account: that arm of the
        board's predicate names no owner, so it needs an index of its own."""
        indexes = {index.name: index for index in WorkboardTicket.__table__.indexes}
        index = indexes["ix_workboard_tickets_admin_held"]
        assert [column.name for column in index.columns] == ["feedback_lane", "status"]
        where = str(index.dialect_options["postgresql"]["where"])
        assert where == f"assignee_kind = '{AssigneeKind.ADMIN.value}'"


class TestTheTurnReference:
    def test_it_is_optional(self) -> None:
        """A ticket created on the board names no turn."""
        assert TICKETS.created_run_id.nullable is True

    def test_it_is_never_narrower_than_the_register_it_joins(self) -> None:
        assert TICKETS.created_run_id.type.length >= AgentDecision.__table__.c.run_id.type.length


class TestTheRefusal:
    def test_its_code_is_a_stable_translation_key(self) -> None:
        assert WorkboardError.LANE_HOLDER_FIXED.value == "workboard_lane_holder_fixed"
