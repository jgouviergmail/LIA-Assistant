"""Inbox analysis configuration (« Tools › Mail », 2026-11-24).

The deployment's ceiling (``MAIL_ANALYSIS_ENABLED``; the operator's switch acts inside it,
``PlatformCapability.MAIL_ANALYSIS``), how often the sweep looks for work and how old a read of
a mailbox may grow, how much of the inbox the analysis covers and how many new mails one read
takes in, whether a document's text may be read with its mail, and how many mails the
assistant's read of the analysis lists. Defaults are imported from ``src.core.constants`` (the
config layer never imports a domain).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    MAIL_ANALYSIS_NEW_PER_SYNC_DEFAULT,
    MAIL_ANALYSIS_NEW_PER_SYNC_MAX,
    MAIL_ANALYSIS_PANEL_PAGE_MAX,
    MAIL_ANALYSIS_POLL_MINUTES_DEFAULT,
    MAIL_ANALYSIS_POLL_MINUTES_MAX,
    MAIL_ANALYSIS_POLL_MINUTES_MIN,
    MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_MAX,
    MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_MIN,
    MAIL_ANALYSIS_TOOL_MAX_ROWS_DEFAULT,
    MAIL_ANALYSIS_TRACKED_MAX_DEFAULT,
    MAIL_ANALYSIS_TRACKED_MAX_MAX,
)


class MailAnalysisSettings(BaseSettings):
    """Env-overridable settings of the inbox analysis."""

    mail_analysis_enabled: bool = Field(
        default=True,
        description=(
            "The deployment's ceiling of the inbox analysis (PlatformCapability.MAIL_ANALYSIS): "
            "off, no sweep is scheduled and no mail is read or sent to a model; the operator's "
            "switch acts inside it at runtime."
        ),
    )
    mail_analysis_sweep_interval_minutes: int = Field(
        default=MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_DEFAULT,
        ge=MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_MIN,
        le=MAIL_ANALYSIS_SWEEP_INTERVAL_MINUTES_MAX,
        description=(
            "How often the sweep looks for people with something to do: a read of the mailbox "
            "due, or mails due for their analysis."
        ),
    )
    mail_analysis_poll_minutes: int = Field(
        default=MAIL_ANALYSIS_POLL_MINUTES_DEFAULT,
        ge=MAIL_ANALYSIS_POLL_MINUTES_MIN,
        le=MAIL_ANALYSIS_POLL_MINUTES_MAX,
        description=(
            "How old a read of a mailbox may grow before it is made again unasked; a Gmail push "
            "or the panel opened asks sooner."
        ),
    )
    mail_analysis_tracked_max: int = Field(
        default=MAIL_ANALYSIS_TRACKED_MAX_DEFAULT,
        ge=1,
        le=MAIL_ANALYSIS_TRACKED_MAX_MAX,
        description=(
            "The newest mails of the inbox the analysis covers: a mail past them has no row, "
            "and the cut is said on the panel."
        ),
    )
    mail_analysis_new_per_sync: int = Field(
        default=MAIL_ANALYSIS_NEW_PER_SYNC_DEFAULT,
        ge=1,
        le=MAIL_ANALYSIS_NEW_PER_SYNC_MAX,
        description=(
            "How many mails the rows do not know yet one read of the mailbox takes in, the "
            "newest first; the others wait for the next read, due at once."
        ),
    )
    mail_analysis_tool_max_rows: int = Field(
        default=MAIL_ANALYSIS_TOOL_MAX_ROWS_DEFAULT,
        ge=1,
        le=MAIL_ANALYSIS_PANEL_PAGE_MAX,
        description=(
            "How many mails the assistant's read of the analysis lists at most, the most "
            "pressing first (get_inbox_analysis_tool); every count stays exact and the cut is "
            "said. Published to the model as the tool's bound."
        ),
    )
    mail_analysis_attachment_text_enabled: bool = Field(
        default=True,
        description=(
            "Whether the beginning of the text of the first document a mail carries may be read "
            "with it (text only, bounded); each person also chooses for their own mails."
        ),
    )
