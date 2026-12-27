"""What the routes of the lived-in accounts take and answer (spec 2026-12-22).

The administration's carry facts only: an account's state and rhythm, the journal of its
sessions, what it cost. Nothing of the notebook and nothing of what was said crosses them.
The notebook's own shapes, at the end, are read by the account that keeps it and by no
administration route.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import RESIDENT_PAUSE_NOTE_MAX_CHARS
from src.domains.resident.vocabulary import ResidentState, SessionEnd, WakeTrigger


class ResidentSwitchRequest(BaseModel):
    """The administrator's switch on one account."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(description="Whether the account is lived in by a model.")


class ResidentPauseRequest(BaseModel):
    """A pause, with the reason an administrator may give for it."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(
        default=None,
        max_length=RESIDENT_PAUSE_NOTE_MAX_CHARS,
        description=(
            "Why, in the administrator's own words; read by administrators, and by the "
            "account in the archive of its own data."
        ),
    )


class ResidentAdminRow(BaseModel):
    """One declared account, as an administrator reads it."""

    user_id: UUID = Field(description="The account.")
    email: str = Field(description="The account's address.")
    full_name: str | None = Field(description="The account's name.")
    enabled: bool = Field(description="The administrator's switch on the account.")
    state: ResidentState = Field(description="Where the account stands now.")
    paused_at: datetime | None = Field(description="When it was paused; None while it runs.")
    pause_note: str | None = Field(
        description="Why it was paused, in the administrator's own words."
    )
    next_wake_at: datetime | None = Field(description="When its next session is due.")
    wake_trigger: WakeTrigger | None = Field(
        description="Why that wake is due, when something other than its own rest set it."
    )
    sessions_today: int = Field(
        description="Sessions started since the account's own midnight: an exact count."
    )
    last_ending: SessionEnd | None = Field(description="How its last session ended.")
    last_ended_at: datetime | None = Field(description="When its last session ended.")
    cycle_cost_eur: Decimal = Field(
        description="What the account cost in its current cycle (EUR), every spend together."
    )
    own_model_cost_eur: Decimal = Field(
        description="The share of that cost spent by the model that lives there (EUR)."
    )


class ResidentAdminList(BaseModel):
    """Every account declared lived in."""

    items: list[ResidentAdminRow] = Field(description="The accounts, in the order declared.")
    total: int = Field(description="Their exact number.")


class ResidentSessionRow(BaseModel):
    """One session of the journal: facts only."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The session.")
    trigger: WakeTrigger = Field(description="Why it started.")
    started_at: datetime = Field(description="When it started.")
    ended_at: datetime | None = Field(description="When it ended; None while it runs.")
    ending: SessionEnd | None = Field(description="How it ended; None while it runs.")
    steps: int = Field(
        description="Replies its model was asked for: the unit of the session's bound."
    )
    turns: int = Field(description="Turns it started with LIA.")
    cards: int = Field(description="Cards it answered.")


class ResidentSessionPage(BaseModel):
    """One page of an account's journal, newest first."""

    items: list[ResidentSessionRow] = Field(description="The sessions of the page.")
    total: int = Field(description="The exact number of sessions the account ever ran.")
    page: int = Field(description="The page served, from 1.")
    page_size: int = Field(description="Its size.")


class ResidentSelf(BaseModel):
    """What an account is told of itself."""

    lived_in: bool = Field(description="Whether a model lives in the account right now.")


class NotebookNote(BaseModel):
    """One note of the notebook, as the model that keeps it reads it."""

    number: int = Field(description="Its rank, from 1: what its author names it by.")
    text: str = Field(description="Its words.")


class NotebookPage(BaseModel):
    """The whole notebook of the signed-in account, read-only."""

    notes: list[NotebookNote] = Field(description="The notes, in the order of their numbers.")
    size: int = Field(description="The characters they hold together.")
    limit: int = Field(description="The characters the notebook may hold.")
