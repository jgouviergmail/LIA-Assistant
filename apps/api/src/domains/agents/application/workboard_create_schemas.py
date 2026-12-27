"""The creation payload inherits the UI source and pins its prerequisites privately."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, field_validator

from src.domains.agents.registry.value_dispositions import BEHAVIOUR_SWITCH
from src.domains.workboard.constants import RUN_ID_MAX_CHARS
from src.domains.workboard.schemas import TicketCreate


class WorkboardCreateInput(TicketCreate):
    model_config = ConfigDict(extra="forbid", frozen=True)
    follow: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False
    # A model's « true » string is no choice of the owner's: strict, like `follow`.
    close_when_met: Annotated[StrictBool, BEHAVIOUR_SWITCH] = False

    @field_validator("start_at", "due_at")
    @classmethod
    def dates_are_explicit_instants(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError(
                "Native dates require an ISO instant with timezone; legacy local dates are normalized"
            )
        return value


class WorkboardCreateSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request: WorkboardCreateInput
    assignee_kind: str
    holder_id: UUID | None
    holder_name: str | None
    parent_title: str | None
    #: The NAME of the lane the ticket will be filed under — the request holds
    #: an id, and a person confirms a name. None for a ticket filed under none.
    category_name: str | None = None
    #: The TITLES of the tickets it will come after, in the order asked — the
    #: request holds ids. Read again at execution: one renamed since, and the
    #: selection differs, so the person never confirms a ticket under a name
    #: it no longer has.
    comes_after: list[str] = Field(default_factory=list)
    owned_count: int = Field(ge=0)
    max_tickets: int = Field(ge=1)
    state_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: The chat turn that asked for the ticket, when one did: the registers'
    #: join key, stored on the row so the turn can be read again. Pinned here
    #: like the digest and out of the card's sight — a register key is no fact
    #: of the ticket, and nobody is asked to approve one.
    created_run_id: str | None = Field(default=None, min_length=1, max_length=RUN_ID_MAX_CHARS)

    def public_scope(self, *, after: bool = False) -> dict[str, JsonValue]:
        return {
            "configuration": self.request.model_dump(mode="json"),
            "assignee_kind": self.assignee_kind,
            "holder_id": str(self.holder_id) if self.holder_id else None,
            "holder_name": self.holder_name,
            "parent_title": self.parent_title,
            "category_name": self.category_name,
            "comes_after": list(self.comes_after),
            "owned_count": self.owned_count,
            "max_tickets": self.max_tickets,
            "creation_requested": after,
            "lia_may_run_later": self.assignee_kind == "lia",
        }


class WorkboardCreatePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    workboard_create: WorkboardCreateSelection


class WorkboardCreateField(StrEnum):
    CREATE = "workboard_create"
