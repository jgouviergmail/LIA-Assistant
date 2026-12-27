"""The built-in lanes' rules that need no database (ADR-276, 2026-12-23).

Four of them, each with one place:

- **a ticket has ONE lane instruction.** A category, the unfiled lane and a
  built-in lane are three rows of the same board: a request naming two of them
  names two destinations, and the schemas refuse it before any service reads it;
- **a built-in lane fixes the holder.** Whether a write enters a lane, leaves it
  or stays where it was is decided once (``lane_move``), and naming a holder for
  a ticket that ends in a lane is refused there, with the board's stable code;
- **whoever acts on a ticket signs it one way.** The owner as themselves, an
  administrator of a ticket the administration holds as the administration,
  anybody else as a connection (``signed_as``);
- **the administration follows what it is handed.** A holder's follow flag
  starts off for a person and for LIA — nobody inherits a subscription — and on
  for the administration, which one of its administrators may then switch off
  (``new_holder_follows``).
"""

from __future__ import annotations

import uuid
from typing import get_args

import pytest
from pydantic import ValidationError as SchemaError

from src.core.exceptions import BaseAPIException
from src.domains.workboard.constants import (
    ActorKind,
    AssigneeKind,
    FeedbackLane,
    WorkboardError,
)
from src.domains.workboard.feedback_lanes import (
    Filing,
    LaneMove,
    lane_holder,
    lane_move,
    new_holder_follows,
    signed_as,
)
from src.domains.workboard.schemas import FeedbackLaneRef, MoveRequest, TicketCreate, TicketUpdate

pytestmark = pytest.mark.unit

CATEGORY = uuid.uuid4()
OWNER = uuid.uuid4()
PEER = uuid.uuid4()


def _code(exc: BaseAPIException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


class TestTheWireSpeaksTheEnum:
    def test_the_published_values_are_the_lanes_in_their_order(self) -> None:
        """The schema's closed list is written out so the tools' JSON schema
        stays inline; it is held to the enum here, order included."""
        assert list(get_args(FeedbackLaneRef)) == [lane.value for lane in FeedbackLane]

    @pytest.mark.parametrize("schema", [TicketCreate, TicketUpdate])
    def test_a_lane_nobody_declared_is_refused_by_the_shape(self, schema: type) -> None:
        with pytest.raises(SchemaError):
            schema(title="x", feedback_lane="bug")


class TestOneLaneInstruction:
    def test_a_creation_names_a_category_or_a_lane_never_both(self) -> None:
        with pytest.raises(SchemaError, match="category_id or feedback_lane"):
            TicketCreate(title="x", category_id=CATEGORY, feedback_lane="bugs")

    @pytest.mark.parametrize(
        "instructions",
        [
            {"category_id": CATEGORY, "feedback_lane": "ideas"},
            {"clear_category": True, "feedback_lane": "ideas"},
            {"category_id": CATEGORY, "clear_category": True},
        ],
        ids=["category+lane", "unfiled+lane", "category+unfiled"],
    )
    def test_an_update_names_one_destination(self, instructions: dict[str, object]) -> None:
        with pytest.raises(SchemaError):
            TicketUpdate(**instructions)

    @pytest.mark.parametrize(
        "instructions",
        [
            {"category_id": CATEGORY, "feedback_lane": "bugs"},
            {"clear_category": True, "feedback_lane": "bugs"},
        ],
        ids=["category+lane", "unfiled+lane"],
    )
    def test_a_drop_lands_in_one_lane(self, instructions: dict[str, object]) -> None:
        with pytest.raises(SchemaError):
            MoveRequest(status="todo", position=0, **instructions)

    def test_each_instruction_alone_is_a_request(self) -> None:
        assert TicketUpdate(feedback_lane="bugs").feedback_lane == "bugs"
        assert TicketUpdate(clear_category=True).feedback_lane is None
        assert MoveRequest(status="todo", position=0, feedback_lane="ideas").feedback_lane == (
            FeedbackLane.IDEAS
        )


class TestWhereAWriteLeavesTheTicket:
    @pytest.mark.parametrize(
        ("current", "filing", "expected"),
        [
            (None, Filing(), LaneMove.STAYS),
            (None, Filing(category_id=CATEGORY), LaneMove.STAYS),
            (None, Filing(clear=True), LaneMove.STAYS),
            (None, Filing(lane="bugs"), LaneMove.ENTERS),
            ("bugs", Filing(), LaneMove.STAYS),
            # From one built-in lane to the other: the administration held it
            # and still does.
            ("bugs", Filing(lane="ideas"), LaneMove.STAYS),
            ("bugs", Filing(lane="bugs"), LaneMove.STAYS),
            ("bugs", Filing(clear=True), LaneMove.LEAVES),
            ("ideas", Filing(category_id=CATEGORY), LaneMove.LEAVES),
        ],
    )
    def test_entering_leaving_or_staying(
        self, current: str | None, filing: Filing, expected: LaneMove
    ) -> None:
        assert lane_move(current, filing, holder_named=False) is expected

    @pytest.mark.parametrize(
        ("current", "filing"),
        [("bugs", Filing()), (None, Filing(lane="ideas")), ("bugs", Filing(lane="ideas"))],
        ids=["stays in", "enters", "changes lane"],
    )
    def test_naming_a_holder_for_a_ticket_that_ends_in_a_lane_is_refused(
        self, current: str | None, filing: Filing
    ) -> None:
        with pytest.raises(BaseAPIException) as refused:
            lane_move(current, filing, holder_named=True)
        assert _code(refused.value) == WorkboardError.LANE_HOLDER_FIXED.value

    @pytest.mark.parametrize("filing", [Filing(clear=True), Filing(category_id=CATEGORY)])
    def test_leaving_a_lane_frees_the_holder_in_the_same_request(self, filing: Filing) -> None:
        """« Take it out of Bugs and give it to LIA » is one decision."""
        assert lane_move("bugs", filing, holder_named=True) is LaneMove.LEAVES


class TestWhoHoldsATicketCreatedInALane:
    def test_the_administration_whoever_creates_it(self) -> None:
        assert lane_holder("me", None, OWNER) == (AssigneeKind.ADMIN.value, None)

    def test_naming_oneself_by_id_is_naming_nobody_else(self) -> None:
        assert lane_holder("me", OWNER, OWNER) == (AssigneeKind.ADMIN.value, None)

    @pytest.mark.parametrize(
        ("assignee", "assignee_user_id"), [("lia", None), ("me", PEER)], ids=["lia", "a peer"]
    )
    def test_lia_and_a_peer_are_refused(
        self, assignee: str, assignee_user_id: uuid.UUID | None
    ) -> None:
        with pytest.raises(BaseAPIException) as refused:
            lane_holder(assignee, assignee_user_id, OWNER)
        assert _code(refused.value) == WorkboardError.LANE_HOLDER_FIXED.value


class TestWhoSignsAnAct:
    """One rule for an event and a comment, read by the service and by the chat's check."""

    @pytest.mark.parametrize("held_by", [kind.value for kind in AssigneeKind])
    def test_the_owner_signs_as_themselves_whoever_holds_it(self, held_by: str) -> None:
        assert signed_as(OWNER, held_by, OWNER) == ActorKind.USER.value

    def test_somebody_else_on_an_administration_ticket_is_the_administration(self) -> None:
        """Only an administrator reaches it: the board shows it to nobody else."""
        assert signed_as(OWNER, AssigneeKind.ADMIN.value, PEER) == ActorKind.ADMIN.value

    @pytest.mark.parametrize("held_by", [AssigneeKind.HUMAN.value, AssigneeKind.LIA.value])
    def test_somebody_else_on_any_other_ticket_is_a_connection(self, held_by: str) -> None:
        assert signed_as(OWNER, held_by, PEER) == ActorKind.PEER.value


class TestWhetherANewHolderFollows:
    """What the holder's follow flag starts as, each time the holder changes."""

    def test_the_administration_follows_what_it_is_handed(self) -> None:
        """Its author alone can add to a report, and nothing else tells an administrator."""
        assert new_holder_follows(AssigneeKind.ADMIN.value) is True

    @pytest.mark.parametrize("held_by", [AssigneeKind.HUMAN.value, AssigneeKind.LIA.value])
    def test_nobody_else_inherits_a_subscription(self, held_by: str) -> None:
        assert new_holder_follows(held_by) is False
