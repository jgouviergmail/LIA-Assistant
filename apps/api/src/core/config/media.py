"""Media section configuration: TV guide and cinema (owner request 2026-11-26).

The deployment ceiling of the section (``MEDIA_ENABLED``; the operator's switch
acts inside it, ``PlatformCapability.MEDIA``), how often the leader looks for a
guide to refresh and how often a guide is asked again, and the operator's
overrides of the declared guide addresses.

The guides are third-party services with their own terms, so the section is
offered only where the deployment opts in. Defaults are imported from
``src.core.constants`` (the config layer never imports a domain): which
countries a guide may be overridden for is checked against the declared
registry at boot (``domains/media/tv_sources.assert_tv_sources_complete``).
"""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    MEDIA_AIRING_ALERT_END_HOUR_DEFAULT,
    MEDIA_AIRING_ALERT_LEAD_HOURS_DEFAULT,
    MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
    MEDIA_AIRING_ALERT_LEAD_HOURS_MIN,
    MEDIA_AIRING_ALERT_START_HOUR_DEFAULT,
    MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MAX,
    MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MIN,
    MEDIA_MAKER_WORKS_MAX_DEFAULT,
    MEDIA_MAKER_WORKS_MAX_MAX,
    MEDIA_MAKER_WORKS_MAX_MIN,
    MEDIA_STREAM_BUILD_MAX_SECONDS_DEFAULT,
    MEDIA_STREAM_BUILDERS_DEFAULT,
    MEDIA_STREAM_CANDIDATES_DEFAULT,
    MEDIA_STREAM_CANDIDATES_MAX,
    MEDIA_STREAM_CLOSE_GRACE_SECONDS_DEFAULT,
    MEDIA_STREAM_HTTP_ADMISSIONS_DEFAULT,
    MEDIA_STREAM_HTTP_INFLIGHT_DEFAULT,
    MEDIA_STREAM_MIN_VOTES_DEFAULT,
    MEDIA_STREAM_OWNER_LEASE_SECONDS_DEFAULT,
    MEDIA_STREAM_POLL_MAX_SECONDS_DEFAULT,
    MEDIA_STREAM_QUEUE_MAX_DEFAULT,
    MEDIA_STREAM_QUEUE_TTL_SECONDS_DEFAULT,
    MEDIA_STREAM_RECENT_MONTHS_DEFAULT,
    MEDIA_STREAM_RECENT_MONTHS_MAX,
    MEDIA_STREAM_REFRESH_MIN_SECONDS_DEFAULT,
    MEDIA_STREAM_RETENTION_SECONDS_DEFAULT,
    MEDIA_TMDB_LIST_TTL_SECONDS,
    MEDIA_TV_REFRESH_INTERVAL_MINUTES_DEFAULT,
    MEDIA_TV_REFRESH_INTERVAL_MINUTES_MAX,
    MEDIA_TV_REFRESH_INTERVAL_MINUTES_MIN,
    MEDIA_TV_SWEEP_INTERVAL_MINUTES_DEFAULT,
    MEDIA_TV_SWEEP_INTERVAL_MINUTES_MAX,
    MEDIA_TV_SWEEP_INTERVAL_MINUTES_MIN,
    TMDB_TIMEOUT_SECONDS,
)


def parse_tv_source_overrides(raw: str) -> dict[str, str]:
    """Read ``MEDIA_TV_SOURCE_URLS``: ``FR=https://…;GB=https://…``.

    Args:
        raw: The variable's value; empty means no override.

    Returns:
        Country code (upper case) → https address.

    Raises:
        ValueError: An entry is not ``CC=https://host/path``, or a country appears twice.
    """
    overrides: dict[str, str] = {}
    for entry in (part.strip() for part in raw.split(";")):
        if not entry:
            continue
        country, separator, url = entry.partition("=")
        country, url = country.strip().upper(), url.strip()
        if not separator or len(country) != 2 or not country.isalpha():
            raise ValueError(f"MEDIA_TV_SOURCE_URLS entry needs CC=https://…: {entry[:40]!r}")
        if not url.startswith("https://") or len(url) <= len("https://"):
            raise ValueError(f"MEDIA_TV_SOURCE_URLS address for {country} must be https")
        if country in overrides:
            raise ValueError(f"MEDIA_TV_SOURCE_URLS names {country} twice")
        overrides[country] = url
    return overrides


class MediaSettings(BaseSettings):
    """Env-overridable settings of the Media section."""

    media_stream_candidates: int = Field(
        default=MEDIA_STREAM_CANDIDATES_DEFAULT,
        ge=1,
        le=MEDIA_STREAM_CANDIDATES_MAX,
        description="Candidates read per Stream cohort before regional offer verification.",
    )
    media_stream_recent_months: int = Field(
        default=MEDIA_STREAM_RECENT_MONTHS_DEFAULT,
        ge=1,
        le=MEDIA_STREAM_RECENT_MONTHS_MAX,
        description="Calendar months of first release/first air date admitted as recent.",
    )
    media_stream_min_votes: int = Field(
        default=MEDIA_STREAM_MIN_VOTES_DEFAULT,
        ge=1,
        description="Minimum votes for Stream's best-rated cohort and view.",
    )
    media_stream_builders_max: int = Field(
        default=MEDIA_STREAM_BUILDERS_DEFAULT,
        ge=1,
        description="Instance-wide active Stream jobs, across all API workers.",
    )
    media_stream_http_inflight_max: int = Field(
        default=MEDIA_STREAM_HTTP_INFLIGHT_DEFAULT,
        ge=1,
        description="Instance-wide HTTP permits for every Stream background job.",
    )
    media_stream_http_admissions_per_second: int = Field(
        default=MEDIA_STREAM_HTTP_ADMISSIONS_DEFAULT,
        ge=1,
        description="Paced Stream background admissions per second, with no accumulated burst.",
    )
    media_stream_queue_max: int = Field(
        default=MEDIA_STREAM_QUEUE_MAX_DEFAULT,
        ge=1,
        description="Maximum distinct background work keys waiting for Stream admission.",
    )
    media_stream_queue_ttl_seconds: int = Field(
        default=MEDIA_STREAM_QUEUE_TTL_SECONDS_DEFAULT,
        gt=0,
        description="Maximum queue age; joining an existing job does not renew it.",
    )
    media_stream_build_max_seconds: int = Field(
        default=MEDIA_STREAM_BUILD_MAX_SECONDS_DEFAULT,
        gt=0,
        description="Maximum active lifetime of one Stream job, excluding queue wait.",
    )
    media_stream_owner_lease_seconds: int = Field(
        default=MEDIA_STREAM_OWNER_LEASE_SECONDS_DEFAULT,
        gt=0,
        description="Renewable owner lease, bounded by the job's active deadline.",
    )
    media_stream_close_grace_seconds: float = Field(
        default=MEDIA_STREAM_CLOSE_GRACE_SECONDS_DEFAULT,
        gt=0,
        allow_inf_nan=False,
        description="Closing grace added to the TMDB attempt bound for permits and recovery quarantine.",
    )
    media_stream_poll_max_seconds: int = Field(
        default=MEDIA_STREAM_POLL_MAX_SECONDS_DEFAULT,
        gt=0,
        description="Visible polling budget per explicit gesture, published to the browser.",
    )
    media_stream_refresh_min_seconds: int = Field(
        default=MEDIA_STREAM_REFRESH_MIN_SECONDS_DEFAULT,
        gt=0,
        description="Minimum interval between explicit refreshes of one Stream catalogue.",
    )
    media_stream_retention_seconds: int = Field(
        default=MEDIA_STREAM_RETENTION_SECONDS_DEFAULT,
        ge=MEDIA_TMDB_LIST_TTL_SECONDS,
        le=MEDIA_STREAM_RETENTION_SECONDS_DEFAULT,
        description="Retention of Stream facts and private searches, at most one day; never freshness.",
    )

    @model_validator(mode="after")
    def _stream_admission_bounds(self) -> MediaSettings:
        """Validate the authority's capacity and lifetime matrix at configuration load."""
        if self.media_stream_builders_max > self.media_stream_http_inflight_max:
            raise ValueError("Stream builders cannot exceed its global HTTP places")
        if self.media_stream_owner_lease_seconds >= self.media_stream_build_max_seconds:
            raise ValueError("Stream owner lease must be shorter than its active lifetime")
        if (
            self.media_stream_owner_lease_seconds
            <= TMDB_TIMEOUT_SECONDS + self.media_stream_close_grace_seconds
        ):
            raise ValueError("Stream owner lease must exceed the bounded attempt and closing grace")
        return self

    media_enabled: bool = Field(
        default=False,
        description=(
            "Deployment ceiling of the Media section (TV guide and cinema, their settings, "
            "the assistant's tools). Off by default: the guides are third-party services "
            "with their own terms of use."
        ),
    )
    media_ai_enabled: bool = Field(
        default=False,
        description=(
            "Deployment ceiling of the Media section's AI (tonight for me, a search in plain "
            "words, why watch it, a translation): each a click that asks the instance's models, "
            "billed to the person. Off by default, as the section is."
        ),
    )
    media_tv_sweep_interval_minutes: int = Field(
        default=MEDIA_TV_SWEEP_INTERVAL_MINUTES_DEFAULT,
        ge=MEDIA_TV_SWEEP_INTERVAL_MINUTES_MIN,
        le=MEDIA_TV_SWEEP_INTERVAL_MINUTES_MAX,
        description="How often the scheduler leader looks for a TV guide to refresh.",
    )
    media_tv_refresh_interval_minutes: int = Field(
        default=MEDIA_TV_REFRESH_INTERVAL_MINUTES_DEFAULT,
        ge=MEDIA_TV_REFRESH_INTERVAL_MINUTES_MIN,
        le=MEDIA_TV_REFRESH_INTERVAL_MINUTES_MAX,
        description="How often a TV guide is asked again (conditionally, ETag / Last-Modified).",
    )
    media_airing_alerts_sweep_interval_minutes: int = Field(
        default=MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
        ge=MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MIN,
        le=MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MAX,
        description="How often the scheduler leader looks for a kept film airing soon.",
    )
    media_maker_works_max: int = Field(
        default=MEDIA_MAKER_WORKS_MAX_DEFAULT,
        ge=MEDIA_MAKER_WORKS_MAX_MIN,
        le=MEDIA_MAKER_WORKS_MAX_MAX,
        description=(
            "How many of one maker's works « Films of the director » lists, the latest first; "
            "the exact total stands beside, a cut is said."
        ),
    )
    media_airing_alert_lead_hours: int = Field(
        default=MEDIA_AIRING_ALERT_LEAD_HOURS_DEFAULT,
        ge=MEDIA_AIRING_ALERT_LEAD_HOURS_MIN,
        le=MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
        description="How far ahead an airing of a kept film is told (published to the page).",
    )
    media_airing_alert_start_hour: int = Field(
        default=MEDIA_AIRING_ALERT_START_HOUR_DEFAULT,
        ge=0,
        le=23,
        description="From this hour of the person's own day an airing may be told (inclusive).",
    )
    media_airing_alert_end_hour: int = Field(
        default=MEDIA_AIRING_ALERT_END_HOUR_DEFAULT,
        ge=0,
        le=23,
        description=(
            "Until this hour of the person's own day (exclusive); a window may wrap midnight."
        ),
    )
    media_tv_source_urls: str = Field(
        default="",
        description=(
            "Operator overrides of the declared TV guide addresses, 'CC=https://…;CC=https://…'. "
            "Only declared countries; the source keeps its declared timestamp policy."
        ),
    )

    tmdb_api_key: str = Field(
        default="",
        description=(
            "The instance's TMDB API key (v3), for the cinema half of the Media section. "
            "Empty: the cinema says it is not configured. Free for non-commercial use, "
            "with TMDB's logo and notice shown."
        ),
    )

    @field_validator("media_tv_source_urls")
    @classmethod
    def _overrides_are_well_formed(cls, value: str) -> str:
        """Refuse a malformed override at load: a typo must not silently keep the default."""
        parse_tv_source_overrides(value)
        return value

    @model_validator(mode="after")
    def _airing_alert_can_be_told(self) -> MediaSettings:
        """Refuse an airing alert configured never to be told, or to miss airings.

        The settings are checked as a matrix: an empty window (start and end on the same
        hour) holds no hour at all, so every person would stay outside it while the page
        describes a window; a lead shorter than the interval lets an airing enter and leave
        the lead between two looks.

        Returns:
            The settings, unchanged.

        Raises:
            ValueError: The window is empty, or the lead is shorter than the interval.
        """
        if self.media_airing_alert_start_hour == self.media_airing_alert_end_hour:
            raise ValueError(
                "MEDIA_AIRING_ALERT_START_HOUR and MEDIA_AIRING_ALERT_END_HOUR must differ: "
                "an empty window tells nothing"
            )
        if (
            self.media_airing_alert_lead_hours * 60
            < self.media_airing_alerts_sweep_interval_minutes
        ):
            raise ValueError(
                "MEDIA_AIRING_ALERT_LEAD_HOURS must cover at least one "
                "MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES"
            )
        return self
