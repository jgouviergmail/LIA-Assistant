"""What a device is told about its request: a status, the discussion, and plain text.

Internal: the REST door renders it as text and headers; a later MCP door would render the same
view as structured content. Built from a settled ``RunResult`` (``turns.view_from_result``) or
from recorded facts (``observation.derive_turn_status``), never from a copy of either.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.conversation_target import ConversationKind


class TurnStatus(StrEnum):
    """Where a device's request stands."""

    ANSWERED = "answered"
    QUESTION = "question"
    RUNNING = "running"
    BUSY = "busy"
    QUESTION_PENDING = "question_pending"
    FAILED = "failed"
    #: A ceiling refused the turn before it ran.
    REFUSED = "refused"
    #: Nothing recorded can say; never read as a success.
    UNKNOWN = "unknown"


class DiscussionView(BaseModel):
    """A discussion as a device is told about it."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(description="The discussion's id.")
    kind: ConversationKind = Field(description="main or secondary.")
    title: str | None = Field(description="The annex's title; None for Main or an untitled one.")


class TurnView(BaseModel):
    """One request's state, as a device reads it."""

    model_config = ConfigDict(frozen=True)

    status: TurnStatus = Field(description="Where the request stands.")
    request: str | None = Field(description="The sealed handle to ask again with.")
    discussion: DiscussionView = Field(description="The discussion the request runs in.")
    text: str = Field(description="The answer, the question or a status sentence; plain text.")
    confirm_url: str | None = Field(
        default=None, description="Where a confirmation waits in the app."
    )
    retry_after_seconds: int | None = Field(
        default=None, description="When to ask again, for a busy account."
    )
    error_code: str | None = Field(default=None, description="Why a request failed or is unknown.")
