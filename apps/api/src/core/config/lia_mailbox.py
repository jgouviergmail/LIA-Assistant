"""LIA's own mailbox (spec 2026-12-23).

Contains settings for:
- The deployment ceiling of the capability (``PlatformCapability.LIA_MAILBOX``)
- The sweep that reads each connected mailbox, and what one pass may read
- The bound of a turn an e-mail started
- The two rate ceilings that keep a loop, or a flood, from spending: turns
  started by e-mail per hour, and e-mails sent per day
- The guard that asks before connecting a mailbox that is already in use

Created: 2026-12-23
Reference: docs/superpowers/specs/2026-12-23-lia-mailbox-design.md
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    LIA_MAILBOX_HISTORY_PAGES_MAX_DEFAULT,
    LIA_MAILBOX_MESSAGES_PER_SWEEP_DEFAULT,
    LIA_MAILBOX_NEW_MAILBOX_MAX_MESSAGES_DEFAULT,
    LIA_MAILBOX_RUN_TIMEOUT_SECONDS_DEFAULT,
    LIA_MAILBOX_SENT_PER_DAY_DEFAULT,
    LIA_MAILBOX_SWEEP_INTERVAL_SECONDS_DEFAULT,
    LIA_MAILBOX_TURNS_PER_HOUR_DEFAULT,
)


class LiaMailboxSettings(BaseSettings):
    """Settings for the mailbox a person connects for LIA to be written to and to write from."""

    lia_mailbox_enabled: bool = Field(
        default=False,
        description=(
            "Deployment ceiling for LIA's own mailbox (PlatformCapability.LIA_MAILBOX): the "
            "connector, the sweep that answers the person's e-mails, and the e-mail "
            "notification channel. Off, nothing is swept and nothing is sent."
        ),
    )

    # The ceiling is the stalled-sweep alert's: its window holds two of the slowest sweeps
    # this accepts (test_lia_mailbox_alerts.py), so a slower one would read as a stall.
    lia_mailbox_sweep_interval_seconds: int = Field(
        default=LIA_MAILBOX_SWEEP_INTERVAL_SECONDS_DEFAULT,
        ge=30,
        le=900,
        description=(
            "How often the scheduler leader reads the arrivals of each connected mailbox "
            "(seconds). An e-mail is answered within one interval plus the turn itself."
        ),
    )

    lia_mailbox_run_timeout_seconds: int = Field(
        default=LIA_MAILBOX_RUN_TIMEOUT_SECONDS_DEFAULT,
        ge=30,
        le=3_600,
        description=(
            "Bound of the one attempt of a turn an e-mail started (seconds). Lifted to what "
            "the turn's model slots are allowed, never shortened by them."
        ),
    )

    lia_mailbox_turns_per_hour: int = Field(
        default=LIA_MAILBOX_TURNS_PER_HOUR_DEFAULT,
        ge=1,
        le=1_000,
        description=(
            "Turns one account may start by e-mail per hour. Past it, its messages wait "
            "for the next hour and the person is told once."
        ),
    )

    lia_mailbox_sent_per_day: int = Field(
        default=LIA_MAILBOX_SENT_PER_DAY_DEFAULT,
        ge=1,
        le=2_000,
        description=(
            "E-mails LIA may send one account per day, every kind together (answers, "
            "questions, notifications, the self-send tool)."
        ),
    )

    lia_mailbox_messages_per_sweep: int = Field(
        default=LIA_MAILBOX_MESSAGES_PER_SWEEP_DEFAULT,
        ge=1,
        le=500,
        description=(
            "Arrivals judged per mailbox and per sweep. A flood is read at this pace; the "
            "rest waits for the next sweep."
        ),
    )

    lia_mailbox_history_pages_max: int = Field(
        default=LIA_MAILBOX_HISTORY_PAGES_MAX_DEFAULT,
        ge=1,
        le=50,
        description="History pages read per mailbox and per sweep; a cut read resumes.",
    )

    lia_mailbox_new_mailbox_max_messages: int = Field(
        default=LIA_MAILBOX_NEW_MAILBOX_MAX_MESSAGES_DEFAULT,
        ge=0,
        le=10_000,
        description=(
            "Past this many messages already in it, a mailbox does not look made for LIA: "
            "connecting it asks for an explicit confirmation."
        ),
    )
