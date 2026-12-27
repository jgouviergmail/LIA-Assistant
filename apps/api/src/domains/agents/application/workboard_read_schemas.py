"""Source board filters and separately paged detail sections keep large histories bounded."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.workboard.board_queries import AssigneeFilter, SortKey
from src.domains.workboard.constants import FeedbackLane, TicketPriority, TicketStatus
from src.domains.workboard.schemas import (
    BoardSummary,
    CommentRow,
    EventRow,
    FeedbackLaneRef,
    LaneRow,
    TicketLinks,
    TicketRow,
)

# Why each new value names no object (the semantic census,
# ``scripts/audit/semantic_contracts.py``): a model never reads these.
_LANE_FILTER = SemanticDisposition(
    "control", "Keeps only the tickets filed in the built-in lanes named"
)
_BUILT_IN_LANE = SemanticDisposition(
    "control", "One of the board's two built-in lanes, by the board's own value"
)
# The map and its keys are ONE path to the census: they carry one meaning.
_AUTHORS = SemanticDisposition(
    "description",
    "Display name of each other account, by account, told to an administrator reading its tickets",
)
_AUTHOR_NAME = SemanticDisposition(
    "description", "An account's display name, shown beside its tickets; never a reference"
)

WorkboardReadSection = Literal[
    "board", "summary", "needs_me", "ticket", "children", "comments", "events"
]
DETAIL_SECTIONS = frozenset({"ticket", "children", "comments", "events"})


class WorkboardUIQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    section: WorkboardReadSection = "summary"
    ticket_id: UUID | None = None
    limit: StrictInt = Field(default=25, ge=1, le=50)
    offset: StrictInt = Field(default=0, ge=0)
    statuses: tuple[TicketStatus, ...] | None = Field(
        default=None, min_length=1, max_length=len(TicketStatus)
    )
    priorities: tuple[TicketPriority, ...] | None = Field(
        default=None, min_length=1, max_length=len(TicketPriority)
    )
    assignee: AssigneeFilter = "all"
    overdue: StrictBool = False
    due_before: datetime | None = None
    query: str | None = Field(default=None, max_length=200)
    closed_days: StrictInt | None = Field(default=None, ge=0, le=3650)
    sort: SortKey = "position"
    # The lane filter of the board: category ids as the board's own `lanes`
    # publish them, what is filed under none, and the built-in lanes by the
    # board's own values. The three widen each other.
    categories: tuple[UUID, ...] | None = Field(default=None, min_length=1, max_length=50)
    uncategorized: StrictBool = False
    feedback_lanes: Annotated[
        Annotated[tuple[Annotated[FeedbackLaneRef, _BUILT_IN_LANE], ...], _LANE_FILTER] | None,
        _LANE_FILTER,
    ] = Field(default=None, min_length=1, max_length=len(FeedbackLane))

    @model_validator(mode="after")
    def sections_accept_only_their_parameters(self) -> WorkboardUIQuery:
        if (self.section in DETAIL_SECTIONS) != (self.ticket_id is not None):
            raise ValueError(
                "A detail section requires its exact ticket ID; other sections take none"
            )
        board_fields = {
            "statuses",
            "priorities",
            "assignee",
            "overdue",
            "due_before",
            "query",
            "closed_days",
            "sort",
            "categories",
            "uncategorized",
            "feedback_lanes",
        }
        if self.section != "board" and self.model_fields_set & board_fields:
            raise ValueError("Board filters apply only to the board section")
        if self.due_before is not None and self.due_before.utcoffset() is None:
            raise ValueError("due_before requires an ISO instant with an explicit timezone")
        return self


class WorkboardUIProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: WorkboardReadSection
    tickets: list[TicketRow] = Field(default_factory=list, max_length=50)
    ticket: TicketRow | None = None
    comments: list[CommentRow] = Field(default_factory=list, max_length=50)
    events: list[EventRow] = Field(default_factory=list, max_length=50)
    summary: BoardSummary | None = None
    total: int | None = Field(default=None, ge=0)
    counts_by_status: dict[str, int] = Field(default_factory=dict)
    # The board's lanes — one per category in sight, named, with exact counts
    # over the page's own filter. A ticket row only holds a category id.
    lanes: list[LaneRow] = Field(default_factory=list)
    # Whose ticket an administrator is reading: account id to display name,
    # for the tickets read that the administration holds and for whoever
    # acted on the one read. Empty for every other reader: a row only holds ids.
    authors: Annotated[dict[Annotated[UUID, _AUTHORS], Annotated[str, _AUTHOR_NAME]], _AUTHORS] = (
        Field(default_factory=dict)
    )
    # The board's order (lot 29): how many OPEN tickets each ticket of the page
    # comes after — exact, absent meaning none — and, for one ticket read, the
    # tickets around it with the bound the write enforces.
    waiting_on: dict[UUID, int] = Field(default_factory=dict)
    links: TicketLinks | None = None
    next_offset: int | None = None
    observed_at: datetime
