"""Resident settings (spec 2026-12-22): an ordinary account lived in by a model.

Contains settings for:
- The deployment ceiling of the capability (``PlatformCapability.RESIDENT``)
- The sweep that wakes the accounts that are due, and how many sessions run at once
- What one session may do: its steps, and the bound of a turn it starts
- The rest between two sessions, held between a minimum and a maximum
- What the resident is handed: its notebook's bound, the cut of a result, the arrivals shown

The charter publishes these bounds to the model that lives there, read from here (ADR-284).

Reference: docs/superpowers/specs/2026-12-22-resident-account-design.md
"""

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    RESIDENT_ARRIVALS_SHOWN_DEFAULT,
    RESIDENT_ENABLED_DEFAULT,
    RESIDENT_MAX_CONCURRENT_SESSIONS_DEFAULT,
    RESIDENT_MAX_REST_SECONDS_DEFAULT,
    RESIDENT_MAX_STEPS_PER_SESSION_DEFAULT,
    RESIDENT_MIN_REST_SECONDS_DEFAULT,
    RESIDENT_NOTEBOOK_MAX_CHARS_DEFAULT,
    RESIDENT_RESULT_MAX_CHARS_DEFAULT,
    RESIDENT_SWEEP_INTERVAL_SECONDS_DEFAULT,
    RESIDENT_TURN_TIMEOUT_SECONDS_DEFAULT,
)


class ResidentSettings(BaseSettings):
    """The deployment ceiling and the bounds of an account lived in by a model."""

    resident_enabled: bool = Field(
        default=RESIDENT_ENABLED_DEFAULT,
        description=(
            "Deployment ceiling of lived-in accounts (PlatformCapability.RESIDENT): the "
            "administration routes and the sweep that wakes them. An administrator still "
            "declares each account, and what a session spends is the account's."
        ),
    )
    resident_sweep_interval_seconds: int = Field(
        default=RESIDENT_SWEEP_INTERVAL_SECONDS_DEFAULT,
        ge=5,
        le=900,
        description=(
            "How often the scheduler leader looks for the lived-in accounts that are due "
            "(seconds). A wake is late by at most one interval."
        ),
    )
    resident_max_concurrent_sessions: int = Field(
        default=RESIDENT_MAX_CONCURRENT_SESSIONS_DEFAULT,
        ge=1,
        le=8,
        description=(
            "Sessions that may run at once on the instance, every account together. One "
            "account never runs two."
        ),
    )
    # The floor is the shortest session that both acts and ends by itself: say, answer the
    # card that came back, keep a note, rest.
    resident_max_steps_per_session: int = Field(
        default=RESIDENT_MAX_STEPS_PER_SESSION_DEFAULT,
        ge=4,
        le=60,
        description=(
            "Replies one session may ask of the model that lives in the account, each with "
            "the gestures it makes; answering a card takes one."
        ),
    )
    resident_min_rest_seconds: int = Field(
        default=RESIDENT_MIN_REST_SECONDS_DEFAULT,
        ge=5,
        le=604_800,
        description=(
            "Shortest rest between two sessions of one account (seconds). A shorter one "
            "asked is held to it, and nothing that arrives wakes the account sooner. A "
            "few seconds only for a trial."
        ),
    )
    resident_max_rest_seconds: int = Field(
        default=RESIDENT_MAX_REST_SECONDS_DEFAULT,
        ge=5,
        le=2_592_000,
        description=(
            "Longest rest between two sessions of one account (seconds). A longer one "
            "asked is held to it; failures in a row lengthen the rest up to it."
        ),
    )
    resident_notebook_max_chars: int = Field(
        default=RESIDENT_NOTEBOOK_MAX_CHARS_DEFAULT,
        ge=500,
        le=50_000,
        description=(
            "Bound of the resident's notebook, every note together (characters). It is "
            "read whole at every wake; a write that would pass it is refused."
        ),
    )
    resident_result_max_chars: int = Field(
        default=RESIDENT_RESULT_MAX_CHARS_DEFAULT,
        ge=500,
        le=50_000,
        description=(
            "Length a result handed to the resident is cut at, the cut stated (characters)."
        ),
    )
    resident_arrivals_shown: int = Field(
        default=RESIDENT_ARRIVALS_SHOWN_DEFAULT,
        ge=1,
        le=50,
        description="Arrivals a wake shows whole; their exact total stands beside them.",
    )
    resident_turn_timeout_seconds: int = Field(
        default=RESIDENT_TURN_TIMEOUT_SECONDS_DEFAULT,
        ge=30,
        le=3_600,
        description=(
            "Bound of the one attempt of a turn the resident starts (seconds). Lifted to "
            "what the turn's model slots are allowed, never shortened by them."
        ),
    )

    @model_validator(mode="after")
    def _minimal_rest_within_maximal(self) -> ResidentSettings:
        """Refuse a minimal rest no maximal rest could hold."""
        if self.resident_min_rest_seconds > self.resident_max_rest_seconds:
            raise ValueError("RESIDENT_MIN_REST_SECONDS must not exceed RESIDENT_MAX_REST_SECONDS")
        return self
