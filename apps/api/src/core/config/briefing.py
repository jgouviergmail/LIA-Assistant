"""Today Briefing configuration module.

Per-widget content limits and scope windows for the Today briefing dashboard
(``domains/briefing``). Each is env-overridable so the briefing's richness can be
tuned in production without a code change (``BRIEFING_MAX_*``,
``BRIEFING_*_HOURS`` / ``BRIEFING_*_DAYS``).

Defaults are imported from ``src.core.constants`` (NOT from
``src.domains.briefing.constants``): importing the briefing domain here would
trigger its package ``__init__`` — which wires the router — and create a
config↔domain circular import.

Phase: evolution — Today Briefing tunability
Created: 2026-05-21
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    BRIEFING_ACT_TOKEN_TTL_SECONDS_DEFAULT,
    BRIEFING_AGENDA_LOOKAHEAD_HOURS_DEFAULT,
    BRIEFING_AUDIO_MAX_CHARS_DEFAULT,
    BRIEFING_AUDIO_MAX_SENTENCES_DEFAULT,
    BRIEFING_HEALTH_WINDOW_DAYS_DEFAULT,
    BRIEFING_LAST_GOOD_TTL_SECONDS_DEFAULT,
    BRIEFING_MAX_AGENDA_ITEMS_DEFAULT,
    BRIEFING_MAX_BIRTHDAYS_HORIZON_DAYS_DEFAULT,
    BRIEFING_MAX_BIRTHDAYS_ITEMS_DEFAULT,
    BRIEFING_MAX_DOCUMENTS_ITEMS_DEFAULT,
    BRIEFING_MAX_MAILS_ITEMS_DEFAULT,
    BRIEFING_MAX_NEWS_ITEMS_DEFAULT,
    BRIEFING_MAX_OPEN_LOOPS_ITEMS_DEFAULT,
    BRIEFING_MAX_REMINDERS_ITEMS_DEFAULT,
    BRIEFING_MAX_SMS_ITEMS_DEFAULT,
    BRIEFING_MAX_TASKS_ITEMS_DEFAULT,
    BRIEFING_MAX_WORKBOARD_ITEMS_DEFAULT,
    BRIEFING_SECTION_ATTEMPT_MARKER_SECONDS_DEFAULT,
    BRIEFING_SECTION_CONCURRENCY_DEFAULT,
    BRIEFING_SHARED_BUILD_MAX_WAIT_SECONDS_DEFAULT,
    BRIEFING_TASKS_HORIZON_DAYS_DEFAULT,
    BRIEFING_TEXT_CACHE_TTL_SECONDS_DEFAULT,
    BRIEFING_WEATHER_DAILY_FORECAST_DAYS_DEFAULT,
)


class BriefingSettings(BaseSettings):
    """Env-overridable content limits for the Today briefing widgets."""

    briefing_max_news_items: int = Field(
        default=BRIEFING_MAX_NEWS_ITEMS_DEFAULT,
        ge=1,
        le=10,
        description="Ready localized titles shown on News; counts still cover the whole local feed.",
    )

    briefing_max_agenda_items: int = Field(
        default=BRIEFING_MAX_AGENDA_ITEMS_DEFAULT,
        ge=1,
        le=50,
        description=(
            "Maximum calendar events shown on the agenda card, within the "
            "lookahead window. Default 10."
        ),
    )
    briefing_agenda_lookahead_hours: int = Field(
        default=BRIEFING_AGENDA_LOOKAHEAD_HOURS_DEFAULT,
        ge=1,
        le=168,
        description=(
            "Forward window (hours from now) scanned for agenda events. "
            "Default 24h (today + tomorrow morning). Up to 168h (7 days)."
        ),
    )
    briefing_max_mails_items: int = Field(
        default=BRIEFING_MAX_MAILS_ITEMS_DEFAULT,
        ge=1,
        le=50,
        description=f"Maximum emails shown on the mails card. Default {BRIEFING_MAX_MAILS_ITEMS_DEFAULT}.",
    )
    briefing_max_sms_items: int = Field(
        default=BRIEFING_MAX_SMS_ITEMS_DEFAULT,
        ge=1,
        le=50,
        description="Maximum recent SMS shown on the dashboard card.",
    )
    briefing_max_birthdays_items: int = Field(
        default=BRIEFING_MAX_BIRTHDAYS_ITEMS_DEFAULT,
        ge=1,
        le=50,
        description=f"Maximum upcoming birthdays shown on the birthdays card. Default {BRIEFING_MAX_BIRTHDAYS_ITEMS_DEFAULT}.",
    )
    briefing_max_birthdays_horizon_days: int = Field(
        default=BRIEFING_MAX_BIRTHDAYS_HORIZON_DAYS_DEFAULT,
        ge=1,
        le=365,
        description=f"Forward window (days) for upcoming birthdays. Default {BRIEFING_MAX_BIRTHDAYS_HORIZON_DAYS_DEFAULT}.",
    )
    briefing_max_reminders_items: int = Field(
        default=BRIEFING_MAX_REMINDERS_ITEMS_DEFAULT,
        ge=1,
        le=50,
        description=f"Maximum pending reminders shown on the reminders card. Default {BRIEFING_MAX_REMINDERS_ITEMS_DEFAULT}.",
    )
    briefing_health_window_days: int = Field(
        default=BRIEFING_HEALTH_WINDOW_DAYS_DEFAULT,
        ge=1,
        le=90,
        description=f"Rolling window (days) for the health card per-kind averages. Default {BRIEFING_HEALTH_WINDOW_DAYS_DEFAULT}.",
    )
    briefing_weather_daily_forecast_days: int = Field(
        default=BRIEFING_WEATHER_DAILY_FORECAST_DAYS_DEFAULT,
        ge=1,
        le=5,
        description=(
            "Number of forecast days shown on the weather card. Default 5 "
            "(capped at 5 — the card's daily strip has five columns)."
        ),
    )
    briefing_max_open_loops_items: int = Field(
        default=BRIEFING_MAX_OPEN_LOOPS_ITEMS_DEFAULT,
        ge=1,
        le=10,
        description="Max open loops surfaced on the For-you briefing card.",
    )
    briefing_max_tasks_items: int = Field(
        default=BRIEFING_MAX_TASKS_ITEMS_DEFAULT,
        ge=1,
        le=20,
        description=(
            "Max OVERDUE tasks on the tasks card; what is due today or within the horizon "
            "is never cut, the overdue left out are counted."
        ),
    )
    briefing_tasks_horizon_days: int = Field(
        default=BRIEFING_TASKS_HORIZON_DAYS_DEFAULT,
        ge=1,
        le=30,
        description="Tasks card look-ahead window (overdue + due within N days).",
    )
    briefing_max_documents_items: int = Field(
        default=BRIEFING_MAX_DOCUMENTS_ITEMS_DEFAULT,
        ge=1,
        le=20,
        description="Max recently-modified Drive files on the documents card.",
    )
    briefing_max_workboard_items: int = Field(
        default=BRIEFING_MAX_WORKBOARD_ITEMS_DEFAULT,
        ge=1,
        le=10,
        description=(
            "Max tickets waiting on the person listed on the workboard card, "
            "beside its exact counts."
        ),
    )
    briefing_audio_max_chars: int = Field(
        default=BRIEFING_AUDIO_MAX_CHARS_DEFAULT,
        ge=100,
        le=10000,
        description="Max characters accepted by POST /briefing/synthesis/audio (cost bound).",
    )
    briefing_audio_max_sentences: int = Field(
        default=BRIEFING_AUDIO_MAX_SENTENCES_DEFAULT,
        ge=1,
        le=50,
        description="Max sentences synthesized for the briefing listen button (cost bound).",
    )
    briefing_last_good_ttl_seconds: int = Field(
        default=BRIEFING_LAST_GOOD_TTL_SECONDS_DEFAULT,
        ge=0,
        le=604800,
        description=(
            "How long (seconds) the last known-good payload of a section is "
            "kept as a stale fallback shown alongside a connector error "
            "(D-04). 0 disables the stale-while-error net."
        ),
    )
    briefing_shared_build_max_wait_seconds: int = Field(
        default=BRIEFING_SHARED_BUILD_MAX_WAIT_SECONDS_DEFAULT,
        ge=5,
        le=300,
        description=(
            "Hard ceiling (seconds) on how long a request waits for another worker's "
            "bundle build while that worker's claim is alive; it stops earlier as soon "
            "as the bundle is published or the claim disappears."
        ),
    )
    briefing_section_attempt_marker_seconds: int = Field(
        default=BRIEFING_SECTION_ATTEMPT_MARKER_SECONDS_DEFAULT,
        ge=0,
        le=900,
        description=(
            "How long (seconds) a failed section read stays settled for the completeness "
            "readers (synthesis, waiting workers) so they do not reopen a failing source. "
            "The cards' own reads retry live. 0 disables the marker."
        ),
    )
    briefing_text_cache_ttl_seconds: int = Field(
        default=BRIEFING_TEXT_CACHE_TTL_SECONDS_DEFAULT,
        ge=0,
        le=3600,
        description=(
            "How long (seconds) a generated greeting + synthesis is reused when its inputs "
            "(sections, windows, slot, prompts, local hour, SMS) did not change. 0 disables."
        ),
    )
    briefing_act_token_ttl_seconds: int = Field(
        default=BRIEFING_ACT_TOKEN_TTL_SECONDS_DEFAULT,
        ge=30,
        le=3600,
        description=(
            "How long (seconds) one dashboard load's act is honoured for its section and text "
            "requests; past it the client starts a new load."
        ),
    )
    briefing_section_concurrency: int = Field(
        default=BRIEFING_SECTION_CONCURRENCY_DEFAULT,
        ge=1,
        le=5,
        description=(
            "Section requests the dashboard opens at once (published by the initial response); "
            "HTTP/1.1 allows 6 per host and the chat's stream holds one."
        ),
    )
