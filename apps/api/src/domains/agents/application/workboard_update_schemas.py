"""Full source update shape plus explicit move/run controls and private source proof."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import BEHAVIOUR_SWITCH
from src.domains.workboard.answers import Answer
from src.domains.workboard.schemas import MoveRequest, TicketUpdate

#: The ticket an update acts on: its UUID, the identity a listing or a read returns.
_TICKET_ID = Field(json_schema_extra={"x-semantic-type": "ticket_id"})
_DROP = SemanticDisposition("control", "A drag-and-drop move: column, place and lane")


class WorkboardMoveInput(MoveRequest):
    model_config = ConfigDict(extra="forbid", frozen=True)
    position: StrictInt = Field(
        ge=0,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "control",
                "reason": "Where the ticket lands within its column",
            }
        },
    )
    clear_category: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False


class WorkboardUpdateInput(TicketUpdate):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ticket_id: Annotated[UUID, _TICKET_ID]
    clear_start_at: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False
    clear_due_at: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False
    clear_category: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False
    follow: Annotated[StrictBool | None, BEHAVIOUR_SWITCH] = None
    close_when_met: Annotated[StrictBool | None, BEHAVIOUR_SWITCH] = None
    move: Annotated[WorkboardMoveInput | None, _DROP] = None
    run_now: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False

    @field_validator("start_at", "due_at")
    @classmethod
    def explicit_instants(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("Native dates require a timezone; legacy local dates are normalized")
        return value

    @model_validator(mode="after")
    def coherent_controls(self) -> WorkboardUpdateInput:
        if self.move is not None and self.status is not None:
            raise ValueError("Use move or status, never two destinations")
        if self.run_now and (self.move is not None or self.status not in {None, "todo"}):
            raise ValueError("Run-now requires the todo column")
        return self

    def source_changes(self) -> TicketUpdate:
        return TicketUpdate.model_validate(
            self.model_dump(exclude={"ticket_id", "move", "run_now"}, exclude_none=True)
        )


class WorkboardUpdateSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request: WorkboardUpdateInput
    before: dict[str, JsonValue]
    after: dict[str, JsonValue]
    pending_preview: list[str]
    answer_note: str | None
    answer: Answer | None
    pending_before: bool
    pending_after: bool
    pending_approved: bool
    holder_name: str | None
    #: The NAME of the category the update files the ticket under; None when
    #: it names none. The rows before and after only hold an id.
    category_name: str | None = None
    #: The TITLES of the tickets it came after and of those it will come after;
    #: both None when the update leaves the order alone. A ticket row holds no
    #: order, and the request holds ids — a person confirms names.
    order_before: list[str] | None = None
    order_after: list[str] | None = None
    owner_id: UUID
    requires_peers: bool
    statuses: tuple[str, ...]
    events_before: int = Field(ge=0)
    expected_events: list[dict[str, JsonValue]]
    state_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    def public_scope(self, *, after: bool = False) -> dict[str, JsonValue]:
        order = self.order_after if after else self.order_before
        return {
            "ticket_id": str(self.request.ticket_id),
            "configuration": self.request.model_dump(mode="json"),
            "ticket": self.after if after else self.before,
            "pending_preview": list(self.pending_preview),
            "answer_note": self.answer_note,
            "answer": self.answer.value if self.answer else None,
            "pending_action_present": self.pending_after if after else self.pending_before,
            "pending_action_approved": after and self.pending_approved,
            "pending_action_discarded": after and self.pending_before and not self.pending_after,
            "lia_may_run_later": after and self.after.get("assignee_kind") == "lia",
            "holder_name": self.holder_name,
            "category_name": self.category_name,
            "comes_after": None if order is None else list(order),
            "run_requested": after and self.request.run_now,
            "update_requested": after,
        }


class WorkboardUpdatePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    workboard_update: WorkboardUpdateSelection


class WorkboardUpdateField(StrEnum):
    UPDATE = "workboard_update"


def canonical_workboard_update(draft: ApplicationActionDraftContent) -> bool:
    selected = WorkboardUpdatePatch.model_validate(draft.intent).workboard_update
    return draft.before == {"workboard_update": selected.public_scope()} and draft.after == {
        "workboard_update": selected.public_scope(after=True)
    }
