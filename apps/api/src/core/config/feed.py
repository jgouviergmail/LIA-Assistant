"""The feed's configuration (« Fil », ADR-422).

The deployment switch and the bounds of a read: how many cards one source may bring and one
answer may carry, how long a source may take, how often the person may force an update, the
windows of what is « coming », and how long the feed remembers when it added a card. The
interval and the depth offered to the person are not settings: they are the person's choice
among the owner's values (``FEED_REFRESH_MINUTES_CHOICES``, ``FEED_DEPTH_DAYS_CHOICES``).

Defaults are imported from ``src.core.constants`` (not from the feed domain: importing the
domain here would wire its router and close a config↔domain import cycle, the ``briefing.py``
doctrine).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    FEED_CINEMA_DAYS_DEFAULT,
    FEED_DEPTH_DAYS_CHOICES,
    FEED_ENTRIES_RETENTION_DAYS_DEFAULT,
    FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS_DEFAULT,
    FEED_KEPT_GRACE_SECONDS_DEFAULT,
    FEED_RESPONSE_CARDS_MAX_DEFAULT,
    FEED_SOURCE_CAP_DEFAULT,
    FEED_SOURCE_TIMEOUT_SECONDS_DEFAULT,
    FEED_UPCOMING_HOURS_DEFAULT,
)


class FeedSettings(BaseSettings):
    """Env-overridable settings of the feed."""

    feed_enabled: bool = Field(
        default=True,
        description=(
            "Deployment ceiling of the feed (router inclusion, header destination). The "
            "operator's switch acts inside it (PlatformCapability.FEED). A read-only window "
            "over other capabilities: no scheduler, no model."
        ),
    )
    feed_source_cap: int = Field(
        default=FEED_SOURCE_CAP_DEFAULT,
        ge=10,
        le=500,
        description=(
            "Cards one source may bring to the feed. The source's exact total is published "
            "beside them and a cut is said (ADR-185)."
        ),
    )
    feed_response_cards_max: int = Field(
        default=FEED_RESPONSE_CARDS_MAX_DEFAULT,
        ge=50,
        le=2000,
        description="Cards one feed answer may carry, the newest first; beyond, the answer says it was cut.",
    )
    feed_source_timeout_seconds: float = Field(
        default=FEED_SOURCE_TIMEOUT_SECONDS_DEFAULT,
        gt=0,
        le=60,
        description="How long one source may take before the feed reads it as unavailable.",
    )
    feed_forced_refresh_min_interval_seconds: int = Field(
        default=FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS_DEFAULT,
        ge=0,
        le=3600,
        description=(
            "Floor between two updates the person forces with the refresh button: providers "
            "are asked once per press, never in a burst."
        ),
    )
    feed_upcoming_hours: int = Field(
        default=FEED_UPCOMING_HOURS_DEFAULT,
        ge=1,
        le=72,
        description="How far ahead events, tasks, reminders, birthdays and routines are « coming ».",
    )
    feed_cinema_days: int = Field(
        default=FEED_CINEMA_DAYS_DEFAULT,
        ge=1,
        le=30,
        description="How far ahead a film coming to the cinema enters the feed.",
    )
    feed_entries_retention_days: int = Field(
        default=FEED_ENTRIES_RETENTION_DAYS_DEFAULT,
        gt=max(FEED_DEPTH_DAYS_CHOICES),
        le=365,
        description=(
            "How long the feed remembers when it added a card. Longer than the deepest history "
            "a person may choose, so a card still within it never comes back as new."
        ),
    )
    feed_kept_grace_seconds: int = Field(
        default=FEED_KEPT_GRACE_SECONDS_DEFAULT,
        ge=0,
        le=3600,
        description=(
            "How long a provider answer kept by an update outlives the person's interval, so a "
            "page reading just after it still finds it."
        ),
    )
