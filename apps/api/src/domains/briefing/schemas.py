"""Pydantic schemas for the Today briefing API contract.

All payload models are immutable (`frozen=True`) — the briefing is a read-only
snapshot, mutations are nonsensical here.

Status semantics (CardStatus):
- OK              : data present, render normally
- EMPTY           : connector OK but no data (positive empty state, e.g. "Inbox propre")
- ERROR           : recoverable failure (token expired, network) — show CTA
- NOT_CONFIGURED  : no connector for this section — frontend hides the card entirely
"""

from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.content_classification import EmailClassification, EventClassification

# Re-exported: the shape moved to `core` when the relationship debrief
# needed the same one (a second holder for one concept is how two
# surfaces come to report a cost differently). Every caller here, and
# the OpenAPI schema name, are unchanged.
from src.core.llm_usage import LLMUsage
from src.core.mail_authorship import MailAuthorship
from src.core.mail_reply_state import ReplyState
from src.domains.briefing.constants import SECTION_NAMES

# The Media card's payload lives in a module of its own (this file's size); re-exported here,
# where the section union names it.
from src.domains.briefing.media_schemas import MediaData as MediaData
from src.domains.briefing.media_schemas import MediaTonightPick as MediaTonightPick

# BirthdayItem moved to the neutral connectors home (P7 — heartbeat consumes
# it too and briefing→heartbeat→briefing would cycle). Re-exported here to
# keep the historical briefing import surface stable.
from src.domains.connectors.birthdays import BirthdayItem as BirthdayItem
from src.domains.connectors.clients.google_weather_alerts import PublicAlertSeverity
from src.domains.connectors.official_alerts import OfficialAlertsState
from src.domains.news.overview import NewsOverview as NewsData
from src.domains.sms.summary import SmsCardData as SmsData

# =============================================================================
# Enums
# =============================================================================


class CardStatus(str, Enum):
    """Per-section status — drives the frontend rendering branch."""

    OK = "ok"
    EMPTY = "empty"
    ERROR = "error"
    NOT_CONFIGURED = "not_configured"
    # UXR Lot 5 (B4): user-hidden section — placeholder emitted WITHOUT any
    # fetch or cache IO; the frontend never renders it.
    HIDDEN = "hidden"
    # Spec 2026-10-21 §5.8: a cache-eligible section the progressive dashboard's
    # initial response does not hold yet — read next by its own request. Produced
    # by the initial route only, read by the card renderer only.
    PENDING = "pending"


# =============================================================================
# Per-section payloads (UI-formatted strings, no raw timestamps)
# =============================================================================


class DailyForecastItem(BaseModel):
    """One day of the card's daily strip (compact summary).

    Frontend derives the localized weekday label from ``date_iso`` via
    ``Intl.DateTimeFormat`` — the API does not pre-format it.
    """

    model_config = ConfigDict(frozen=True)

    date_iso: str = Field(..., description="Date 'YYYY-MM-DD' in user timezone")
    temp_min_c: float
    temp_max_c: float
    condition_code: str = Field(
        ..., description="Condition code, OWM 'main' vocabulary (most severe of the day)"
    )
    icon_emoji: str = Field(..., description="Single emoji representing the dominant condition")
    # Absent from a card cached before 2026-11-20: read defensively.
    precipitation_percent: int | None = Field(
        None, ge=0, le=100, description="Highest chance of rain of the day's two halves, %"
    )
    thunderstorm_percent: int | None = Field(
        None, ge=0, le=100, description="Highest chance of thunderstorm of the day, %"
    )


class HourlyForecastPoint(BaseModel):
    """One hour of the card's 24-hour chart, as the provider forecast it."""

    model_config = ConfigDict(frozen=True)

    starts_at: datetime = Field(..., description="Start instant of the hour (UTC)")
    time_local: str = Field(..., description="Start of the hour, 'HH:MM' on the person's clock")
    temperature_c: float = Field(..., description="Temperature in Celsius (one decimal)")
    precipitation_percent: int | None = Field(
        None, ge=0, le=100, description="Chance of rain within the hour, % (None: not given)"
    )
    condition_code: str = Field(..., description="Condition code, OWM 'main' vocabulary")


class OfficialAlertItem(BaseModel):
    """One official alert as the card states it: the authority's own words."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(..., description="The authority's title (its language, never translated)")
    severity: PublicAlertSeverity = Field(..., description="The provider's severity scale")
    event_type: str = Field("", description="The provider's event code ('WIND', '' when unset)")
    starts_at: datetime = Field(..., description="Start instant (UTC)")
    ends_at: datetime | None = Field(None, description="End instant (UTC); None: until lifted")
    # On the person's clock, like ``ForecastAlert.time``: the card reads no zone.
    starts_local: str = Field(..., description="Start, 'HH:MM' local")
    starts_date_iso: str = Field(..., description="Local date of the start, 'YYYY-MM-DD'")
    ends_local: str | None = Field(None, description="End, 'HH:MM' local")
    ends_date_iso: str | None = Field(None, description="Local date of the end, 'YYYY-MM-DD'")
    in_force: bool = Field(..., description="Started when the card was built (else announced)")
    source_name: str = Field("", description="Issuing authority ('Météo-France')")
    source_url: str = Field("", description="The authority's page, when the provider gives one")


class OfficialAlertsData(BaseModel):
    """The official alerts of the card's period, and what kind of nothing an empty list is."""

    model_config = ConfigDict(frozen=True)

    state: OfficialAlertsState = Field(
        ...,
        description=(
            "used (alerts listed), empty (the provider covers the place, none concerns "
            "the period), not_covered (no alert service there), unavailable (could not look)"
        ),
    )
    alerts: list[OfficialAlertItem] = Field(
        default_factory=list, description="Most severe first, then earliest"
    )
    truncated: bool = Field(False, description="The provider held more alerts than one page")


class ForecastAlertKind(str, Enum):
    """Notable upcoming-weather change kinds detected by the briefing.

    Mirrors the ``main`` condition codes (OWM vocabulary) that warrant a heads-up
    when the current weather is not already in that state.
    """

    RAIN = "rain"
    THUNDERSTORM = "thunderstorm"
    SNOW = "snow"
    DRIZZLE = "drizzle"


class ForecastAlert(BaseModel):
    """Structured one-liner alert for the next notable change within a horizon.

    The card looks 24 hours ahead; a weather routine its own, shorter horizon
    (``detect_forecast_alert``).

    Returned as a structured object (not a pre-formatted string) so the
    frontend renders it through ``react-i18next`` in the user's language —
    keeping the API contract locale-agnostic.
    """

    model_config = ConfigDict(frozen=True)

    kind: ForecastAlertKind = Field(..., description="Kind of upcoming weather change.")
    time: str = Field(
        ...,
        description="Local start time of the change in 'HH:MM' (24 h) format.",
    )
    # The instant `time` was formatted from. A weather routine keys its facts
    # on the change's DAY (ADR-322): 'HH:MM' alone made tomorrow's rain at the
    # same hour read as today's, and the watch stayed silent.
    starts_at: datetime | None = Field(
        default=None, description="Start instant of the forecast slot (UTC)."
    )
    precipitation_percent: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Precipitation probability of the slot, in percent, when the provider gave one.",
    )


class AirQuality(BaseModel):
    """Air-quality reading of ONE index (2026-08).

    Value and category always come from the same index: national indexes
    (e.g. ``fra_atmo``) routinely ship a localized category with NO numeric
    value, and pairing that label with the universal index's number would
    state a figure on the wrong scale.
    """

    model_config = ConfigDict(frozen=True)

    value: int | None = Field(None, description="Index value, when the chosen index provides one")
    category: str = Field(
        ...,
        description="Provider's own localized category (never re-derived from the value)",
    )
    index_label: str = Field(
        "", description="Display name of the index ('IQA (FR)', 'Universal AQI')"
    )


class PollenItem(BaseModel):
    """One in-season pollen type with its localized severity."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(..., description="Localized pollen type name")
    category: str = Field("", description="Localized severity category")
    index: int | None = Field(None, description="Index value (1-5 scale)")


class WeatherData(BaseModel):
    """Weather payload, fully UI-ready (description already localized).

    Includes:
    - Current conditions (temp, feels like, description, emoji, location)
    - Today's low and high (the provider's daily summary) and its sun
    - Wind (speed km/h + cardinal direction)
    - Next 3 h precipitation probability
    - The next 24 hours, hour by hour (temperature, chance of rain)
    - The daily strip (icon, low/high, chances of rain and thunderstorm)
    - Optional short-term change (rain start, etc.)
    - The official alerts of the next 24 hours
    """

    model_config = ConfigDict(frozen=True)

    temperature_c: float = Field(
        ..., description="Current temperature in Celsius (rounded one decimal)"
    )
    temperature_min_c: float | None = Field(
        None,
        description="Today's expected minimum temperature in Celsius (from forecast)",
    )
    temperature_max_c: float | None = Field(
        None,
        description="Today's expected maximum temperature in Celsius (from forecast)",
    )
    condition_code: str = Field(
        ...,
        description="Condition code, OWM 'main' vocabulary: 'Clear', 'Rain', 'Snow', etc.",
    )
    description: str = Field(..., description="Localized humanized description (e.g. 'sunny')")
    icon_emoji: str = Field(..., description="Single emoji representing the condition")
    location_city: str | None = Field(None, description="Resolved city name (reverse geocoded)")
    wind_speed_kmh: float | None = Field(
        None, description="Current wind speed in km/h (converted from m/s)"
    )
    wind_direction_cardinal: str | None = Field(
        None,
        description=(
            "Wind direction as an 8-point compass CODE (N, NE, E, SE, S, SW, W, NW) "
            "from core.geo_utils.WIND_CARDINAL_CODES. Not a display label: the "
            "abbreviations differ per language, so the client resolves it through "
            "`dashboard.weather.wind_cardinal.<CODE>`."
        ),
    )
    precipitation_probability: float | None = Field(
        None,
        description="Next 3 h precipitation probability (0.0 – 1.0), from forecast first slot",
    )
    forecast_alert: ForecastAlert | None = Field(
        None,
        description=(
            "Optional structured alert for an upcoming notable change in the "
            "next 24 h. The frontend localizes it via i18n."
        ),
    )
    daily_forecast: list[DailyForecastItem] = Field(
        default_factory=list,
        description="5-day daily forecast (today + next 4 days), ordered chronologically",
    )
    air_quality: AirQuality | None = Field(
        None,
        description=(
            "Air quality of the weather point (2026-08). Present only when the "
            "Google Environment connector is active and the fetch succeeded — "
            "the enrichment is fail-quiet by contract."
        ),
    )
    pollen: list[PollenItem] = Field(
        default_factory=list,
        description="In-season pollen types for today (empty when none or not enriched)",
    )
    # 2026-11-20 additions: absent from a card cached before them, read defensively.
    feels_like_c: float | None = Field(None, description="Feels-like temperature, Celsius")
    humidity_percent: float | None = Field(None, description="Relative humidity, percent")
    pressure_hpa: float | None = Field(None, description="Atmospheric pressure, hPa")
    uv_index: float | None = Field(None, description="Current UV index")
    sunrise_local: str | None = Field(None, description="Today's sunrise, 'HH:MM' local")
    sunset_local: str | None = Field(None, description="Today's sunset, 'HH:MM' local")
    hourly_forecast: list[HourlyForecastPoint] = Field(
        default_factory=list, description="The next hours, one point per hour (24 at most)"
    )
    official_alerts: OfficialAlertsData | None = Field(
        None, description="Official alerts in force or announced within the next 24 hours"
    )
    today_iso: str | None = Field(
        None, description="The person's local date when the card was built, 'YYYY-MM-DD'"
    )


class AgendaEventItem(BaseModel):
    """Single calendar event — pre-formatted for display."""

    model_config = ConfigDict(frozen=True)

    title: str
    classification: EventClassification | None = None
    start_local: str = Field(
        ...,
        description="Pre-formatted local start time, e.g. '14:00' or '2026-04-23 09:00'",
    )
    end_local: str | None = Field(
        None,
        description="Pre-formatted local end time, e.g. '15:30'. None for events without an end.",
    )
    time_range_local: str | None = Field(
        default=None,
        description="Date-first timed interval; None retains the legacy labels.",
    )
    location: str | None = None
    # Machine identity beside the display strings (ADR-322): a condition
    # routine must know WHICH event it has already announced, and `start_local`
    # rewrites itself at midnight ('09:00 tomorrow' becomes '09:00').
    id: str | None = Field(default=None, description="Provider event id, when it sent one.")
    start_at: datetime | None = Field(
        default=None,
        description="Start instant (UTC); local midnight for an all-day event.",
    )
    # Where the Tools open it (2026-11-07): the calendar read, as the card read it.
    calendar_id: str | None = Field(
        default=None, description="The calendar the event was read from ('primary' is an alias)."
    )
    conference_url: str | None = Field(
        default=None, description="The video call's web address, when the event holds one."
    )


class AgendaData(BaseModel):
    model_config = ConfigDict(frozen=True)

    events: list[AgendaEventItem]


class MailItem(BaseModel):
    """Single email summary — pre-formatted for display.

    `sender_email` is the parsed email address (may be None if the from header
    couldn't be parsed). `sender_name` is the display name part if present.
    """

    model_config = ConfigDict(frozen=True)

    sender_name: str | None = Field(
        None, description="Sender display name (parsed from the From header)"
    )
    sender_email: str | None = Field(
        None, description="Sender email address (parsed from the From header)"
    )
    subject: str
    classification: EmailClassification | None = None
    # Unread is not unanswered (ADR-379): a card shows what stays true (« answered »),
    # a model reads the rest through the projection, which lets a reading of a moment lapse.
    reply_state: ReplyState | None = Field(
        default=None,
        description="Where the mail stands in its conversation, when the mailbox could tell.",
    )
    # A mail the person wrote (a note to themself in their inbox) is never told as one
    # someone sent them (ADR-412).
    mail_authorship: MailAuthorship | None = Field(
        default=None, description="Whether the person wrote the mail; None when someone else did."
    )
    received_local: str = Field(..., description="Pre-formatted local received time")
    # The message's identity (ADR-322): `received_local` rewrites itself as the
    # days pass, so it cannot say whether a mail was already announced.
    id: str | None = Field(default=None, description="Provider message id, when it sent one.")


class MailsData(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[MailItem]
    total_unread_today: int | None = Field(
        default=None,
        description=(
            "The inbox's exact unread figure, as the mailbox counts it; None when it "
            "could not tell — a count is exact or absent, never a page's length (ADR-185)."
        ),
    )


class BirthdaysData(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[BirthdayItem]


class ReminderItem(BaseModel):
    """Active reminder — pre-formatted local trigger time."""

    model_config = ConfigDict(frozen=True)

    # Optional so a payload cached before this field still parses. The card
    # only offers "cancel" on rows that carry one: acting on a reminder we
    # cannot name exactly is how the wrong one gets cancelled.
    id: str | None = None
    content: str
    trigger_at_local: str = Field(
        ...,
        description="Pre-formatted local time, e.g. 'today 14:30' or 'tomorrow 09:00'",
    )
    repeats: bool = Field(
        default=False,
        description="True when cancelling removes a SERIES, not one occurrence.",
    )


class RemindersData(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[ReminderItem]


# Health kinds match HEALTH_KINDS registry (steps + heart_rate at v1.17.x).
HealthKind = Literal["steps", "heart_rate"]


class HealthSummaryItem(BaseModel):
    """One health metric kind summary — TODAY's value + rolling-window average.

    Semantics per kind:
    - steps: ``value_today`` = total steps today, ``value_avg_window`` = average
      daily steps over the last ``window_days`` days
    - heart_rate: ``value_today`` = average bpm of today's samples,
      ``value_avg_window`` = average bpm over the last ``window_days`` days
    """

    model_config = ConfigDict(frozen=True)

    kind: HealthKind
    value_today: float | None = Field(
        None,
        description="Today's value (kind-specific aggregation: SUM for steps, AVG for HR). None if no samples today.",
    )
    value_avg_window: float | None = Field(
        None,
        description="Per-day average over the rolling window. None if window is empty.",
    )
    unit: str
    window_days: int = Field(..., description="Length of the rolling window (typically 14)")
    days_with_data: int = Field(
        ..., description="Number of days in the window with at least one sample"
    )


class HealthData(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[HealthSummaryItem]


class TaskItem(BaseModel):
    """One pending or overdue task (date-only due semantics, user frame)."""

    model_config = ConfigDict(frozen=True)

    title: str
    due_date_iso: str | None = Field(
        default=None, description="ISO date 'YYYY-MM-DD' of the due day, if any"
    )
    days_until_due: int | None = Field(
        default=None,
        description="Days from the user's local today to the due day (negative = overdue)",
    )
    overdue: bool = Field(description="True when the due day is strictly before local today")
    # Two tasks may share a title; a condition routine must tell them apart
    # (ADR-322).
    id: str | None = Field(default=None, description="Provider task id, when it sent one.")
    # Where the Tools open it (2026-11-07): the list's REAL id, never an alias.
    list_id: str | None = Field(
        default=None, description="The task's list, by its real id; None when it was unreadable."
    )
    # The card gathers every list (2026-11-10): each task says which one it is in.
    list_name: str | None = Field(
        default=None, description="The name of the task's list; None when it has none."
    )


class TasksData(BaseModel):
    """Pending tasks of every list of the active provider: the late ones, today's and the
    coming days' (strictly open items)."""

    model_config = ConfigDict(frozen=True)

    items: list[TaskItem] = Field(
        description=(
            "The card's rows: every task due today or within the horizon, the late ones up "
            "to briefing_max_tasks_items."
        )
    )
    overdue_count: int = Field(
        ge=0,
        description="Every late task read, the rows may show fewer: the card states the rest.",
    )
    horizon_days: int | None = Field(
        default=None,
        ge=1,
        description=(
            "How many days after today the window holds, which the card states; None on a "
            "payload cached before it was said."
        ),
    )
    partial: bool = Field(
        default=False,
        description="A list could not be read, or was read in part: the card may hold more.",
    )


class DocumentItem(BaseModel):
    """One recently-modified file of the account's drive."""

    model_config = ConfigDict(frozen=True)

    name: str
    modified_local: str = Field(
        description="Pre-formatted local modification time (reminders doctrine)"
    )
    web_view_link: str | None = Field(default=None, description="Drive web link")
    mime_type: str | None = None
    path: str | None = Field(
        default=None,
        description="Its folders from the top of the drive, empty at the top; None when unknown.",
    )
    # The file's identity (ADR-322): a document routine announces a file once,
    # however often it is edited afterwards.
    id: str | None = Field(default=None, description="Drive file id, when it sent one.")


class DocumentsData(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[DocumentItem]
    provider: str | None = Field(default=None, description="The drive these files are on.")


class WorkboardTicketItem(BaseModel):
    """One ticket waiting on the person, as the workboard card lists it."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(..., description="Ticket id — the card links to the ticket itself.")
    title: str = Field(..., description="The ticket's title, as its owner wrote it.")
    status: str = Field(..., description="The ticket's column (a workboard TicketStatus value).")
    due_at: datetime | None = Field(default=None, description="Due instant (UTC), if any.")
    overdue: bool = Field(..., description="True when the due instant is past and still open.")
    category: str | None = Field(
        default=None,
        description=(
            "Name of the category the ticket is filed under, as its owner wrote it; "
            "None for a ticket filed under nothing — and in a cache predating categories."
        ),
    )


class WorkboardPreviews(BaseModel):
    """The first two visible tickets in each exact counter's set; overlaps are valid."""

    model_config = ConfigDict(frozen=True)

    needs_me: list[WorkboardTicketItem] = Field(..., max_length=2)
    # Empty in caches predating « my tickets »; its count says so (None).
    held_by_me: list[WorkboardTicketItem] = Field(default_factory=list, max_length=2)
    held_by_lia: list[WorkboardTicketItem] = Field(..., max_length=2)
    held_by_peers: list[WorkboardTicketItem] = Field(..., max_length=2)
    overdue: list[WorkboardTicketItem] = Field(..., max_length=2)
    open_total: list[WorkboardTicketItem] = Field(..., max_length=2)


class WorkboardData(BaseModel):
    """What on the board needs the person's attention (ADR-276).

    Every count is an exact aggregate over its whole set (ADR-185); ``items``
    is a short page of the « needs me » set, never its measure.
    """

    model_config = ConfigDict(frozen=True)

    needs_me: int = Field(..., ge=0, description="Tickets waiting on the person, or late.")
    held_by_me: int | None = Field(
        default=None,
        ge=0,
        description="Open tickets the person holds. None for caches predating this count.",
    )
    held_by_lia: int = Field(..., ge=0, description="Open tickets LIA holds.")
    held_by_peers: int | None = Field(
        default=None,
        ge=0,
        description="Open tickets another account holds. None for caches predating this count.",
    )
    overdue: int = Field(..., ge=0, description="Open tickets past their due date.")
    open_total: int = Field(..., ge=0, description="Every open ticket on the person's board.")
    items: list[WorkboardTicketItem] = Field(
        default_factory=list,
        description="The first tickets waiting on the person, earliest due first.",
    )
    previews: WorkboardPreviews | None = Field(
        default=None,
        description="Bounded UI previews for each counter. None means an older cache, not empty sets.",
    )


class ForYouLoopItem(BaseModel):
    """One tracked open loop surfaced on the For-you card (P15/Lot 2)."""

    model_config = ConfigDict(frozen=True)

    id: str
    subject: str
    counterparty: str | None = None
    direction: str = Field(description="user_owes | waiting_on_other")
    due_hint: datetime | None = None
    days_open: int = Field(ge=0)


class ForYouAutomationItem(BaseModel):
    """One automation line (recent execution or next upcoming) (P15/Lot 3)."""

    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    executed_at: datetime | None = None
    next_trigger_at: datetime | None = None
    next_trigger_local: str | None = Field(
        default=None,
        description=(
            "Pre-formatted local execution time for the NEXT upcoming "
            "automation ('09:00', '09:00 demain', …) — same doctrine as "
            "ReminderItem.trigger_at_local. None on recent-execution rows."
        ),
    )


class ForYouData(BaseModel):
    model_config = ConfigDict(frozen=True)

    open_loops: list[ForYouLoopItem]
    recent_automations: list[ForYouAutomationItem]
    next_automation: ForYouAutomationItem | None = None


# Tagged union for the per-card payload.
SectionPayload = Annotated[
    WeatherData
    | AgendaData
    | MailsData
    | BirthdaysData
    | RemindersData
    | HealthData
    | SmsData
    | ForYouData
    | TasksData
    | DocumentsData
    | WorkboardData
    | MediaData
    | NewsData
    | None,
    Field(description="Section-specific payload. None if status != OK."),
]


# =============================================================================
# Generic envelopes
# =============================================================================


class CardSection(BaseModel):
    """Generic envelope — same shape for every declared card.

    Note: not frozen because we deserialize from Redis and the frontend may
    serialize back via model_dump_json. Frozen Pydantic models still support
    serialization but writing tests is easier with mutable internals here.
    """

    model_config = ConfigDict(from_attributes=True)

    status: CardStatus
    data: SectionPayload = None
    generated_at: datetime = Field(
        ..., description="When this section was last fetched/computed (UTC)."
    )
    error_code: str | None = Field(
        None,
        description="Stable error code for frontend CTA mapping (see constants.py).",
    )
    error_message: str | None = Field(None, description="Localized human-readable error message.")
    # D-04 honest freshness — all additive with safe defaults, so payloads
    # cached before this change still validate on read.
    from_cache: bool = Field(
        False,
        description="True when this section was served from the Redis cache (not fetched live).",
    )
    stale_generated_at: datetime | None = Field(
        None,
        description=(
            "ERROR + data only: when the STALE payload shown alongside the error "
            "was originally generated (the last known-good fetch)."
        ),
    )
    last_attempt_at: datetime | None = Field(
        None, description="ERROR only: when the failed live fetch was attempted (UTC)."
    )


class TextSection(BaseModel):
    """Greeting or synthesis text — generated by the briefing LLM."""

    model_config = ConfigDict(frozen=True)

    text: str
    generated_at: datetime
    usage: LLMUsage | None = Field(
        None,
        description="Token + cost breakdown for this LLM call. None when no LLM call was made (e.g. fallback greeting).",
    )


class CardsBundle(BaseModel):
    """All declared cards bundled. Older payloads receive additive safe placeholders."""

    model_config = ConfigDict(frozen=True)

    weather: CardSection
    agenda: CardSection
    mails: CardSection
    birthdays: CardSection
    reminders: CardSection
    health: CardSection
    for_you: CardSection
    tasks: CardSection
    documents: CardSection
    workboard: CardSection
    sms: CardSection = Field(
        default_factory=lambda: CardSection(
            status=CardStatus.NOT_CONFIGURED, generated_at=datetime.now(UTC)
        ),
        description="Safe placeholder for pre-SMS cached bundles.",
    )
    media: CardSection = Field(
        default_factory=lambda: CardSection(
            status=CardStatus.NOT_CONFIGURED, generated_at=datetime.now(UTC)
        ),
        description="Safe placeholder for bundles cached before the Media card.",
    )
    news: CardSection = Field(
        default_factory=lambda: CardSection(
            status=CardStatus.NOT_CONFIGURED, generated_at=datetime.now(UTC)
        ),
        description="Safe placeholder for bundles cached before the News card.",
    )


class BriefingResponse(BaseModel):
    """Complete briefing payload — returned by GET /briefing/today.

    Kept for backward compatibility and refresh endpoint. Prefer the split
    endpoints (`/briefing/cards` + `/briefing/synthesis`) for non-blocking UI.
    """

    model_config = ConfigDict(frozen=True)

    greeting: TextSection = Field(
        ..., description="LLM-generated single-sentence greeting in user's language."
    )
    synthesis: TextSection | None = Field(
        None,
        description=(
            "LLM-generated 2-3 sentence synthesis. None when fewer than "
            "BRIEFING_SYNTHESIS_MIN_CARDS_WITH_DATA cards have OK data."
        ),
    )
    cards: CardsBundle
    windows: BriefingWindows = Field(..., description="The windows the cards were built with.")


class BriefingWindows(BaseModel):
    """The time windows the cards were built with — what the fetchers looked at.

    Published so the UI can say « nothing in the next N days » with the N the
    fetcher actually used, instead of a number typed into six locale files
    (prompt audit 2026-09-12, A.6: the locales said 14 while the fetcher looked
    7 days ahead on any instance living on the constants).
    """

    model_config = ConfigDict(frozen=True)

    birthdays_horizon_days: int = Field(
        ..., description="Forward window of the birthdays card (days)."
    )
    health_window_days: int = Field(
        ..., description="Rolling window of the health averages (days)."
    )
    agenda_lookahead_hours: int = Field(
        ..., description="Forward window of the agenda card (hours)."
    )
    tasks_horizon_days: int = Field(..., description="Forward window of the tasks card (days).")
    weather_forecast_days: int = Field(..., description="Forecast days shown on the weather card.")


class CardsResponse(BaseModel):
    """Cards-only payload — returned by GET /briefing/cards.

    Fast endpoint (no LLM): the dashboard cards grid renders as soon as this
    response arrives, without waiting for the LLM-generated greeting + synthesis.
    """

    model_config = ConfigDict(frozen=True)

    cards: CardsBundle
    windows: BriefingWindows = Field(..., description="The windows the cards were built with.")


class SynthesisResponse(BaseModel):
    """LLM payload — returned by GET /briefing/synthesis.

    Slow endpoint (LLM-bound, ~1-3 s). Reads the cards from cache to feed the
    LLM context. Frontend calls this in parallel with /briefing/cards so the
    page renders progressively.
    """

    model_config = ConfigDict(frozen=True)

    greeting: TextSection = Field(..., description="LLM-generated single-sentence greeting.")
    synthesis: TextSection | None = Field(
        None,
        description=("LLM-generated 2-3 sentence synthesis. None when too few cards have data."),
    )


# =============================================================================
# Request schemas
# =============================================================================


# Allowed section names for refresh — must match SECTION_* constants.
# Completeness vs SECTION_NAMES is PINNED by
# tests/unit/domains/briefing/test_preferences.py (UXR Lot 5 — this Literal
# had silently drifted to 6 sections while the grid grew to 9).
RefreshSectionLiteral = Literal[
    "weather",
    "agenda",
    "mails",
    "birthdays",
    "reminders",
    "health",
    "for_you",
    "tasks",
    "documents",
    "workboard",
    "sms",
    "media",
    "news",
    "all",
]


class RefreshRequest(BaseModel):
    """Payload for POST /briefing/refresh."""

    model_config = ConfigDict(frozen=True)

    sections: list[RefreshSectionLiteral] = Field(
        ...,
        min_length=1,
        max_length=len(SECTION_NAMES) + 1,
        description="Sections to force-refresh; 'all' bypasses every cache.",
    )


class BriefingInitialResponse(BaseModel):
    """GET /briefing/cards/initial — what the dashboard can show at once (spec §5.8).

    Every cached or local section, the slow ones ``pending``; the act the
    section reads and the text request belong to.
    """

    cards: CardsBundle
    pending: list[str] = Field(..., description="Sections to read next, one request each.")
    windows: BriefingWindows = Field(..., description="The windows the cards were built with.")
    act: str = Field(..., description="The signed act the section and text requests present.")
    act_expires_at: datetime = Field(..., description="When the act stops being honoured (UTC).")
    section_concurrency: int = Field(
        ..., ge=1, description="How many section requests the client may open at once."
    )


class BriefingTextRequest(BaseModel):
    """POST /briefing/text — the greeting and synthesis of an act."""

    act: str = Field(..., min_length=1, max_length=512, description="The act the text belongs to.")
    force: bool = Field(False, description="Bypass a text already generated for these inputs.")


class BriefingTextResponse(BaseModel):
    """The greeting and synthesis, and how they were obtained."""

    greeting: TextSection = Field(..., description="Single-sentence greeting (fallback if needed).")
    synthesis: TextSection | None = Field(None, description="The synthesis, when there is one.")
    reused: bool = Field(..., description="True when a text generated for the same inputs served.")
    state: Literal["ready", "uncertain", "sms_stale"] = Field(
        ...,
        description=(
            "ready; uncertain — the generation's lease was lost and nothing relaunched it; "
            "sms_stale — the SMS changed while the text was generated."
        ),
    )
