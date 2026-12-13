"""What the exchange history's routes send and accept (ADR-416)."""

from __future__ import annotations

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from src.core.constants import (
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
    EXCHANGE_HISTORY_RETENTION_DAYS_MAX,
    EXCHANGE_HISTORY_RETENTION_DAYS_MIN,
)
from src.domains.conversations.exchange_history_models import ExchangeAuthor


class ExchangeHistorySettingsResponse(BaseModel):
    """What the memory screen says of the exchange history, with every bound it enforces.

    The bounds are published because they are enforced (ADR-184): the count of days a
    change is held to, and the length the list's search is held to. The total is the
    exact size of the history, never a page's (ADR-185).
    """

    enabled: bool = Field(description="Whether what is said in the person's discussions is kept")
    retention_days: int = Field(
        description="Days the history keeps what was said, counted from when it was said"
    )
    retention_days_min: int = Field(
        default=EXCHANGE_HISTORY_RETENTION_DAYS_MIN, description="Smallest accepted count"
    )
    retention_days_max: int = Field(
        default=EXCHANGE_HISTORY_RETENTION_DAYS_MAX, description="Largest accepted count"
    )
    search_min_chars: int = Field(
        default=CONVERSATION_SEARCH_MIN_LENGTH,
        description="Fewest characters the list's search accepts",
    )
    search_max_chars: int = Field(
        default=CONVERSATION_SEARCH_MAX_LENGTH,
        description="Most characters the list's search accepts",
    )
    total: int = Field(description="The exact number of exchanges the history holds")


class ExchangeListItem(BaseModel):
    """One exchange as the memory screen lists it: who said it, when, the words."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The exchange: what a page resumes after, and what is read whole")
    author: ExchangeAuthor = Field(description="Who said it: the person or LIA")
    written_at: datetime = Field(description="When it was said")
    words: str = Field(
        description="What was said: the whole of it, or a piece of it when it is long"
    )
    cut_before: bool = Field(description="Whether text was left out before the piece")
    cut_after: bool = Field(description="Whether text was left out after the piece")
    automated: bool = Field(
        description="A routine's instruction replayed by the scheduler, not words typed then"
    )


class ExchangeListResponse(BaseModel):
    """A page of the history, newest first, and where the next one resumes.

    No total travels with a page: the settings state the exact size of the history, and
    a search says whether more follow, never a count it did not take (ADR-185).
    """

    items: list[ExchangeListItem] = Field(description="The exchanges of this page")
    has_more: bool = Field(description="Whether older exchanges follow")
    next_cursor: str | None = Field(
        default=None, description="Opaque position of the next page; null on the last one"
    )


class ExchangeHistorySettingsUpdate(BaseModel):
    """The person's switch, their own count of days, or both."""

    enabled: StrictBool | None = Field(
        default=None, description="Keep what is said (true) or stop keeping anything new (false)"
    )
    retention_days: StrictInt | None = Field(
        default=None,
        ge=EXCHANGE_HISTORY_RETENTION_DAYS_MIN,
        le=EXCHANGE_HISTORY_RETENTION_DAYS_MAX,
        description="Days the history keeps what was said",
    )

    @model_validator(mode="after")
    def _names_a_change(self) -> Self:
        """Refuse a request that changes nothing: it would be answered as if it had."""
        if self.enabled is None and self.retention_days is None:
            raise ValueError("name the switch, the count of days, or both")
        return self
