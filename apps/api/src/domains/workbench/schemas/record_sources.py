"""What the « Source » badge of a record speaks (``workbench.record_sources``, 2026-11-25).

A record is named as its tool names it — its kind, its calendar or task list (empty for a
reminder), its id —, a mail by its id in the mailbox the person reads now. The way back answers
where the mail is: ``here``, ``trash`` (opened all the same), ``gone`` (deleted, or no longer
in that mailbox), ``elsewhere`` (another account or provider reads mail now), ``unread`` (the
mailbox could not tell now — never read as « gone »).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.core.constants import WORKBENCH_RECORD_SOURCES_LOOKUP_MAX
from src.domains.workbench.ids import PROVIDER_ID_MAX_CHARS, ProviderId
from src.domains.workbench.source_models import RecordSourceAct, RecordSourceKind

#: A calendar or a task list as a provider names it; empty for a reminder.
RecordContainer = Annotated[
    str, StringConstraints(max_length=PROVIDER_ID_MAX_CHARS, pattern=r"^[\x21-\x7e]*$")
]
#: Where the way back found the mail.
WayBackStatus = Literal["here", "trash", "gone", "elsewhere", "unread"]
WAY_BACK_STATUSES: Final[tuple[WayBackStatus, ...]] = (
    "here",
    "trash",
    "gone",
    "elsewhere",
    "unread",
)


class RecordRef(BaseModel):
    """A record of the Tools, as its tool names it."""

    model_config = ConfigDict(extra="forbid")

    kind: RecordSourceKind = Field(description="An event, a task or a reminder.")
    container: RecordContainer = Field(
        default="", description="Its calendar or its task list; empty for a reminder."
    )
    id: ProviderId = Field(description="Its id at its provider (a reminder's own id).")


class RecordSourceRequest(BaseModel):
    """A record the person just saved, from the mail its form opened on."""

    model_config = ConfigDict(extra="forbid")

    record: RecordRef = Field(description="The record saved.")
    act: RecordSourceAct = Field(description="Created from the mail, or changed from it.")
    message_id: ProviderId = Field(description="The mail's id in the mailbox read now.")


class RecordSourcesQuery(BaseModel):
    """The records of one screen whose sources are read."""

    model_config = ConfigDict(extra="forbid")

    kind: RecordSourceKind = Field(description="The records' kind.")
    container: RecordContainer = Field(
        default="", description="Their calendar or task list; empty for reminders."
    )
    ids: list[ProviderId] = Field(
        min_length=1,
        max_length=WORKBENCH_RECORD_SOURCES_LOOKUP_MAX,
        description="Their ids, as the screen shows them.",
    )


class RecordSourceOut(BaseModel):
    """One mail a record came from, as its badge says it."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="The source, the way back's handle.")
    record_id: str = Field(description="The record it belongs to.")
    act: RecordSourceAct = Field(description="Created from the mail, or changed from it.")
    sender: str = Field(description="Who wrote the mail: a name, else an address; may be empty.")
    subject: str = Field(description="The mail's subject; may be empty.")
    received_at: datetime | None = Field(description="When the mail arrived, when known.")
    recorded_at: datetime = Field(description="When the record was last saved from it.")


class RecordSources(BaseModel):
    """The sources of the records a screen shows; a record with none is absent."""

    items: list[RecordSourceOut] = Field(description="Each record's sources, oldest first.")


class MailWayBack(BaseModel):
    """Where a record's mail is now."""

    status: WayBackStatus = Field(description="Where the mail was found, or why it was not.")
    message_id: str | None = Field(
        default=None, description="Its id now, to open it; only when it was found."
    )


__all__ = [
    "WAY_BACK_STATUSES",
    "MailWayBack",
    "RecordContainer",
    "RecordRef",
    "RecordSourceOut",
    "RecordSourceRequest",
    "RecordSources",
    "RecordSourcesQuery",
    "WayBackStatus",
]
