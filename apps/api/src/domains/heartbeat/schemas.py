"""
Heartbeat Autonome domain schemas.

Schemas:
- HeartbeatDecision: Structured LLM output for decision phase
- HeartbeatTarget: Internal transport between select_target → generate_content
- HeartbeatContext: Aggregated context from multiple sources
- Settings & History API schemas
"""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Final, Literal, get_args
from uuid import UUID

import structlog
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    PrivateAttr,
    field_validator,
    model_validator,
)

from src.core.llm_usage import LLMBillingRecord
from src.domains.heartbeat.context_prompt import render_context
from src.domains.heartbeat.sms_context import repair_sms_ids
from src.domains.sms.summary import SmsSignal
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.owner_identity import OwnerIdentity

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# LLM Structured Output
# ---------------------------------------------------------------------------


HeartbeatSourceLabel = Literal[
    "UPCOMING_CALENDAR_EVENTS",
    "PENDING_TASKS",
    "UNREAD_EMAILS",
    "CURRENT_WEATHER",
    "WEATHER_CHANGES",
    "USER_INTERESTS",
    "USER_MEMORIES",
    "JOURNAL_ENTRIES",
    "HEALTH_SIGNALS",
    "SMS",
    "UPCOMING_BIRTHDAYS",
    "OPEN_LOOPS",
    "DEPARTURE_ADVICE",
    "WORKBOARD",
    "FOCUS_SESSIONS",
    "THEATRE_REHEARSALS",
    "TONIGHT_ON_SCREENS",
    "NEWS_FEED",
    "ANTICIPATED_MOMENT",
]
"""Canonical source labels for the decision structured output (ADR-135).

Free-text labels drifted in production ("USER_MEMORIES" vs "USER MEMORIES"),
making per-source statistics approximate. The Literal is published to the model
as the schema's enum, and what comes back is held to it by REPAIR, never by
refusal (``HeartbeatDecision.keep_canonical_source_labels``): refusing cost the
whole decision — production 2026-10-17, three ticks of five for one account;
replayed on five model families, 6 calls of 120 cited a section that has no
label (``USER RHYTHM``, the recent notifications). ``HABITS`` labelled the
missed-routine section ADR-375 retired: notifications written before it keep
the label in their history, a new decision is no longer offered it."""

_SOURCE_LABELS: frozenset[str] = frozenset(get_args(HeartbeatSourceLabel))


def _canonical_source_label(raw: object) -> str | None:
    """The canonical label ``raw`` spells, whatever its case and separators.

    Args:
        raw: One item the model wrote in ``sources_used``.

    Returns:
        The label of :data:`HeartbeatSourceLabel` it spells, or None when it
        names no source.
    """
    if not isinstance(raw, str):
        return None
    label = "_".join(raw.replace("-", " ").split()).upper()
    return label if label in _SOURCE_LABELS else None


HeartbeatSkipReason = Literal[
    "none",
    "nothing_notable",
    "low_value",
    "already_covered",
    "bad_timing",
]
"""The ground of a skip, as the model may name it — and ``none`` for a notification.

Every silence used to keep only the LENGTH of its free-text reason, so nothing
could tell less noise from lost information when the prompt or the slot's model
changed (2026-12-08: the share of decisions that notified went from 25 % to 6 %
in two months on one instance, unexplained). Four grounds, one per question an
operator asks: was there nothing, was it too weak, was it already said, was it
the wrong moment. Published as the schema's enum and stated in the prompt; what
comes back is held to it by REPAIR, like the source labels."""

_SKIP_REASONS: frozenset[str] = frozenset(get_args(HeartbeatSkipReason))


class HeartbeatOutcome(StrEnum):
    """What became of one heartbeat decision — the closed vocabulary its counter reads.

    Every way out of ``HeartbeatProactiveTask.select_target`` is exactly one
    member, so the share of decisions that notified is a ratio of ONE series
    (``heartbeat_decisions_total``). The grounds the model names carry the
    values of :data:`HeartbeatSkipReason`; the others are decided by the code
    and never offered to the model.
    """

    NOTIFY = "notify"
    NOTHING_NOTABLE = "nothing_notable"
    LOW_VALUE = "low_value"
    ALREADY_COVERED = "already_covered"
    BAD_TIMING = "bad_timing"
    #: The model skipped and named no ground the list knows.
    UNSPECIFIED = "unspecified"
    #: The model notified and rated its own notification « low ».
    LOW_PRIORITY_WITHHELD = "low_priority_withheld"
    #: The person was writing to LIA: the pass was admitted for the departure
    #: advice alone, and the notification did not tell it.
    WITHHELD_WHILE_WRITING = "withheld_while_writing"
    #: The model notified from background sources alone (``BACKGROUND_SOURCE_LABELS``).
    BACKGROUND_ONLY_WITHHELD = "background_only_withheld"
    #: What the decision rested on changed, or was not the model's to use.
    SOURCE_WITHDRAWN = "source_withdrawn"
    #: Nothing was aggregated that a decision could rest on: no model call.
    NO_CONTEXT = "no_context"
    #: The account has been away for too long: no model call.
    INACTIVE = "inactive"
    #: The decision could not be taken — never a silence.
    FAILED = "failed"
    #: The decision notified, and the work on it (``heartbeat/work``) found nothing worth
    #: telling: a silence the work decided, the subject remembered for a few hours.
    NOTHING_PREPARED = "nothing_prepared"


class HeartbeatDecision(OutputSchema):
    """Structured output from LLM decision phase.

    The LLM evaluates aggregated context and decides whether to proactively
    notify the user. If action="notify", a message_draft is provided for
    Phase 2 (personality-aware rewrite).
    """

    action: Literal["skip", "notify"] = Field(
        description="Whether to skip (no useful info) or notify the user"
    )
    reason: str = Field(
        description="Why this decision was made (kept with the notification when one is sent)"
    )
    skip_reason: HeartbeatSkipReason = Field(
        default="none",
        description=(
            "When action=skip, the ONE ground of the skip (exact value); "
            "'none' when action=notify."
        ),
    )
    message_draft: str | None = Field(
        None,
        description="Draft notification message (required when action=notify)",
    )
    priority: Literal["low", "medium", "high"] = Field(
        default="low",
        description="Notification priority level",
    )
    sources_used: list[HeartbeatSourceLabel] = Field(
        default_factory=list,
        description="Which context sources contributed (exact labels only)",
    )
    interest_topic: str | None = Field(
        None,
        description=(
            "EXACT topic string copied from the USER INTERESTS list, ONLY when "
            "the notification centers on that interest; null otherwise."
        ),
    )
    sms_actionable: bool = Field(
        default=False,
        description="True only for a concrete useful action or fact from an offered SMS, never receipt alone.",
    )
    sms_message_ids: list[UUID] = Field(
        default_factory=list,
        description="Exact offered SMS IDs actually used for that useful fact; empty otherwise.",
    )

    #: Set only by :meth:`withheld`: the skip is the code's, and which one.
    _withheld_as: HeartbeatOutcome | None = PrivateAttr(default=None)

    @classmethod
    def withheld(cls, reason: str, outcome: HeartbeatOutcome) -> HeartbeatDecision:
        """A skip the CODE decided, saying which — never the model's own silence.

        Args:
            reason: Why, in technical English; read by no model.
            outcome: What the counter files this skip under.

        Returns:
            The skip decision, carrying its outcome.
        """
        decision = cls(action="skip", reason=reason)
        decision._withheld_as = outcome
        return decision

    @property
    def outcome(self) -> HeartbeatOutcome:
        """What became of this decision, on the vocabulary the counter reads.

        The action decides: a notification is a notification whatever ground it
        also wrote, and a skip that names none is ``unspecified`` rather than
        guessed.
        """
        if self._withheld_as is not None:
            return self._withheld_as
        if self.action == "notify":
            return HeartbeatOutcome.NOTIFY
        if self.skip_reason == "none":
            return HeartbeatOutcome.UNSPECIFIED
        return HeartbeatOutcome(self.skip_reason)

    @field_validator("skip_reason", mode="before")
    @classmethod
    def keep_a_known_skip_reason(cls, value: object) -> str:
        """Repair the ground's spelling; read anything outside the list as ``none``.

        The ground annotates a decision already paid for: a word outside the
        vocabulary must never cost it (the source labels' own rule).

        Args:
            value: What the model wrote for the field.

        Returns:
            A member of :data:`HeartbeatSkipReason`.
        """
        if not isinstance(value, str):
            return "none"
        spelled = "_".join(value.replace("-", " ").split()).lower()
        return spelled if spelled in _SKIP_REASONS else "none"

    @model_validator(mode="before")
    @classmethod
    def read_an_unwritten_notification_priority_as_medium(cls, data: Any) -> Any:
        """Never read a priority the model did not write as its own « low ».

        A function declared to a permissive decoder may leave a defaulted field
        out (``output_schema``), and the default exists for a skip, where the
        priority says nothing. On a notification it would read as a « low »
        rating, which the decision door withholds
        (:func:`withhold_low_priority`): the send would be lost to an omission.
        « medium » is the lowest rating a notification may carry.

        Args:
            data: What the model wrote, before any field is read.

        Returns:
            The same answer, its unwritten priority settled; anything but a
            mapping is returned unchanged, so a wrong type stays an error.
        """
        if not isinstance(data, dict) or data.get("priority") is not None:
            return data
        settled = {key: value for key, value in data.items() if key != "priority"}
        if settled.get("action") == "notify":
            settled["priority"] = "medium"
        return settled

    @field_validator("sms_message_ids", mode="before")
    @classmethod
    def keep_valid_sms_ids(cls, value: object) -> list[UUID]:
        return repair_sms_ids(value)

    @field_validator("sources_used", mode="before")
    @classmethod
    def keep_canonical_source_labels(cls, value: Any) -> Any:
        """Repair a label's spelling and drop a label that names no source.

        The labels are an audit trail: a word outside the vocabulary must never
        cost the decision it annotates. A section the prompt shows without a
        label of its own is dropped, never mapped — ``USER RHYTHM`` is context,
        not a source of news.

        Args:
            value: What the model wrote for the field.

        Returns:
            The canonical labels in their order; anything but a list, a single
            label or null is returned unchanged, so a wrong type stays an error.
        """
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return value
        kept = [label for label in map(_canonical_source_label, value) if label is not None]
        if len(kept) < len(value):
            logger.info(
                "heartbeat_source_labels_dropped",
                dropped=len(value) - len(kept),
                kept=len(kept),
            )
            logger.debug("heartbeat_source_labels_dropped_values", labels=value)
        return kept

    @model_validator(mode="after")
    def validate_message_draft_on_notify(self) -> HeartbeatDecision:
        """Ensure message_draft is provided when action is 'notify'."""
        if self.action == "notify" and not self.message_draft:
            msg = "message_draft is required when action='notify'"
            raise ValueError(msg)
        return self


#: Why a withheld notification was skipped: technical English, read by no model.
_LOW_PRIORITY_WITHHELD = "The decision rated its own notification low priority: withheld."


def withhold_low_priority(decision: HeartbeatDecision) -> HeartbeatDecision:
    """Turn a notification its own author rated « low » into a skip.

    The decision prompt publishes the rule twice — a signal that only qualifies
    as « low » does not notify, and a notification is « medium » or « high » —
    so the code holds it (ADR-284): what the model judged not worth an
    interruption is not sent on the strength of its ``action`` alone.

    Args:
        decision: What the model decided.

    Returns:
        The decision as it was, or a skip in its place.
    """
    if decision.action != "notify" or decision.priority != "low":
        return decision
    return HeartbeatDecision.withheld(
        _LOW_PRIORITY_WITHHELD, HeartbeatOutcome.LOW_PRIORITY_WITHHELD
    )


#: The sources there is something of for everyone, every day: what the person did in Focus
#: and in the Theatre this week, tonight's picks, the day's unread articles. Never alone a
#: reason to interrupt, at both levels — none of them makes a context « meaningful »
#: (``HeartbeatContext.has_meaningful_context``: alone, none buys a decision), and a
#: notification citing nothing else is withheld (``withhold_background_alone``). Each lands
#: on the context field named after its label.
BACKGROUND_SOURCE_LABELS: frozenset[HeartbeatSourceLabel] = frozenset(
    {"FOCUS_SESSIONS", "THEATRE_REHEARSALS", "TONIGHT_ON_SCREENS", "NEWS_FEED"}
)

_BACKGROUND_WITHHELD = "The decision rested on background sources alone: withheld."


def withhold_background_alone(
    decision: HeartbeatDecision, *, interest_topics: Collection[str] = frozenset()
) -> HeartbeatDecision:
    """Turn a notification that rests on background sources alone into a skip.

    The decision prompt publishes the rule (« BACKGROUND ALONE ») and the code holds it
    (ADR-284): a programme or an article is told when it meets something of the person's —
    an interest, a memory, their agenda — which the decision then cites beside it. Centred
    on one of their interests (``interest_topic``), it meets one, whatever label it forgot;
    a topic they do not have anchors nothing. One that cites nothing at all is left as
    decided: no citation is no evidence of what it rests on.

    Args:
        decision: What the model decided.
        interest_topics: The interests the decision was shown.

    Returns:
        The decision as it was, or a skip in its place.
    """
    cited = set(decision.sources_used)
    rests_on_background = bool(cited) and cited <= BACKGROUND_SOURCE_LABELS
    anchored = decision.interest_topic in interest_topics
    if decision.action != "notify" or not rests_on_background or anchored:
        return decision
    return HeartbeatDecision.withheld(
        _BACKGROUND_WITHHELD, HeartbeatOutcome.BACKGROUND_ONLY_WITHHELD
    )


# ---------------------------------------------------------------------------
# Context Aggregation
# ---------------------------------------------------------------------------


@dataclass
class WeatherChange:
    """A detected weather transition (notable change).

    Represents an actionable weather change such as rain starting/stopping,
    significant temperature drops, or wind alerts.
    """

    change_type: str  # rain_start | rain_end | temp_drop | temp_rise | wind_alert
    expected_at: datetime  # When the change is expected
    description: str  # Human-readable description for the LLM prompt
    severity: str  # info | warning


@dataclass
class HeartbeatContext:
    """Aggregated context from multiple sources for LLM decision.

    Each source is independently failable — None means the source was
    unavailable or returned no data. The LLM only sees sections with data.
    """

    # ADR-261: the push provider that woke this decision (None = periodic tick).
    wake_trigger: str | None = None
    # Why the decision is being taken at THIS instant (ADR-281). Not a
    # fetched source: the sweep places it, exactly like ``wake_trigger``.
    moment: Any | None = None
    # The person is writing to LIA, and the pass was admitted past the activity
    # cooldown for the departure advice alone (``proactive/admission``): told to
    # the decision, and held by the decision door.
    departure_only: bool = False
    # Who the person is (ADR-412): told to the decision and to the writing, which read
    # the person's own mail and agenda. Not a fetched source: read with the context.
    owner_identity: OwnerIdentity = field(default_factory=OwnerIdentity.empty)

    # Calendar
    calendar_events: list[dict[str, Any]] | None = None

    # Weather — current conditions + detected transitions
    weather_current: dict[str, Any] | None = None
    weather_changes: list[WeatherChange] | None = None

    # Weather location provenance (Phase 3): "home" or "last_known".
    # ``weather_location_city`` is the reverse-geocoded city name shown in
    # notification content so the user understands where the forecast is from.
    weather_location_source: Literal["home", "last_known"] | None = None
    weather_location_city: str | None = None

    # Tasks — pending Google Tasks (due soon or overdue)
    pending_tasks: list[dict[str, Any]] | None = None

    # Emails — today's unread inbox emails (any provider)
    unread_emails: list[dict[str, str]] | None = None

    # Interests — trending topics (names only)
    trending_interests: list[dict[str, str]] | None = None

    # Memories — relevant user memories from LangGraph Store
    user_memories: list[str] | None = None

    # Journals — relevant assistant journal entries (semantic search)
    journal_entries: list[dict[str, str]] | None = None

    # Health signals — per-kind summary + baseline deltas + recent variations.
    # Populated by the Health Metrics aggregator source when the user has
    # opted into assistant integrations. Never contains raw sensor values —
    # only deltas, trends, and freshness metadata.
    health_signals: dict[str, Any] | None = None

    sms: SmsSignal | None = None

    # Upcoming contact birthdays (P7) — {contact_name, days_until, age_at_next}
    # entries within the configured look-ahead (today + N days).
    upcoming_birthdays: list[dict[str, Any]] | None = None

    # Traffic-aware leave-by advice for the next located event (P6).
    departure_advice: dict[str, Any] | None = None

    # Nudge-worthy open loops (P5, ADR-139) — {id, subject, counterparty,
    # direction, due_local, days_open}. The ids travel to proactive_task for
    # the post-notification cooldown bump.
    open_loops: list[dict[str, Any]] | None = None

    # ADR-276 D14: tickets overdue, due soon, or waiting on the person.
    workboard: list[dict[str, Any]] | None = None

    # What the person did in their private workspaces this week (owner rule
    # 2026-11-18): the lines ``domains/shared/private_sessions`` renders, how
    # many, how long, and for Focus under which titles. A rehearsal's title
    # never reaches a notification. Background, like the learned rhythm:
    # never alone a reason to interrupt (absent from has_meaningful_context).
    focus_sessions: list[str] | None = None
    theatre_rehearsals: list[str] | None = None

    # Tonight's picks of the Media section — {screen, title} plus the channel and
    # the start on the person's clock for a broadcast, what a Stream pick is and
    # whether the person keeps it. And what is unread and newly published in the
    # person's News — {unread, hours, headlines: [{title, source, published,
    # figure_to_check when the title holds a figure in doubt}]}.
    # Serendipity, and third parties' words (rendered as external content): there
    # are picks every evening and articles every day, so neither is alone a reason
    # to ask for a decision (absent from has_meaningful_context).
    tonight_on_screens: list[dict[str, Any]] | None = None
    news_feed: dict[str, Any] | None = None

    # Learned rhythm (ADR-214) — {"rhythm": {class: [window labels]}}. The
    # missed-routine offer it used to carry is retired (ADR-375): proposals
    # are shown by the code, in the chat and in Alertes › Propositions.
    habits: dict[str, Any] | None = None

    # Activity
    last_interaction_at: datetime | None = None
    hours_since_last_interaction: float | None = None

    # Time context (always available)
    user_local_time: datetime | None = None
    day_of_week: str | None = None
    time_of_day: str | None = None  # morning | afternoon | evening
    # The person's own window (first hour inclusive, last hour exclusive), as
    # the eligibility check enforces it: the decision is told, never guesses.
    notify_window: tuple[int, int] | None = None

    # Recent notification history (anti-redundancy cross-type)
    recent_heartbeats: list[dict[str, str]] | None = None
    recent_interest_notifications: list[dict[str, str]] | None = None
    # Other proactive surfaces told in the same window (P10): the events
    # ``other_surfaces.WINDOW_EVENTS`` declares, plus the routines that ran
    # (title and last run). Entries carry {kind, created_at, content} so the
    # decision LLM can detect a same-topic multi-surface pile-up.
    recent_other_notifications: list[dict[str, str]] | None = None
    # While the work is on: the subjects it found nothing worth telling about lately
    # (``heartbeat/worked_memory``), {created_at, subject}, so no pass works them again.
    recent_worked: list[dict[str, str]] | None = None

    # Source tracking
    available_sources: list[str] = field(default_factory=list)
    failed_sources: list[str] = field(default_factory=list)

    def has_meaningful_context(self) -> bool:
        """Check if at least one source returned useful data."""
        return any(
            (
                self.calendar_events,
                self.pending_tasks,
                self.unread_emails,
                self.weather_current,
                self.weather_changes,
                self.trending_interests,
                self.user_memories,
                self.journal_entries,
                self.health_signals,
                self.sms,
                self.upcoming_birthdays,
                self.open_loops,
                self.workboard,
                self.departure_advice,
                # A moment IS the reason this decision is being taken now: it
                # must never be dropped by the « nothing to say » shortcut.
                self.moment,
            )
        )

    def to_prompt_context(self) -> str:
        return render_context(self)

    @property
    def recent_heartbeats_summary(self) -> str | None:
        """Format recent heartbeats for the LLM prompt.

        Renders the CONTENT the user actually received (ADR-135) rather than
        sources + decision reason: topic-level anti-repetition needs to see
        what was said, not which source said it. A notification the person
        reacted to says so (``liked``, ``disliked``, ``answered``): silence is
        never shown as a verdict.
        """
        if not self.recent_heartbeats:
            return None
        lines = []
        for hb in self.recent_heartbeats:
            sent_at = hb.get("created_at", "?")
            content = hb.get("content") or hb.get("decision_reason") or "?"
            reaction = hb.get("reaction")
            lines.append(
                f"  - [{sent_at}] {content}" + (f" (user reaction: {reaction})" if reaction else "")
            )
        return "\n".join(lines)

    @property
    def recent_interest_notifications_summary(self) -> str | None:
        """Format recent interest notifications for cross-type dedup."""
        if not self.recent_interest_notifications:
            return None
        lines = []
        for n in self.recent_interest_notifications:
            topic = n.get("topic", "?")
            created_at = n.get("created_at", "?")
            lines.append(f"  - [{created_at}] Topic: {topic}")
        return "\n".join(lines)

    @property
    def recent_worked_summary(self) -> str | None:
        """The subjects looked into lately, for the decision that knows a work follows."""
        if not self.recent_worked:
            return None
        return "\n".join(
            f"  - [{entry.get('created_at', '?')}] {entry.get('subject', '?')}"
            for entry in self.recent_worked
        )

    @property
    def recent_other_notifications_summary(self) -> str | None:
        """Format other proactive surfaces (reminders, automations, calls).

        P10 — content excerpts, same rationale as ``recent_heartbeats_summary``
        (ADR-135): topic-level anti-repetition needs to see what was delivered,
        whatever the surface that delivered it.
        """
        if not self.recent_other_notifications:
            return None
        lines = []
        for n in self.recent_other_notifications:
            kind = n.get("kind", "?")
            created_at = n.get("created_at", "?")
            content = n.get("content", "?")
            lines.append(f"  - [{created_at}] ({kind}) {content}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Internal Target (select_target → generate_content transport)
# ---------------------------------------------------------------------------


@dataclass
class HeartbeatTarget:
    """Validated target from LLM decision: context + decision + decision tokens.

    Carries all state needed by generate_content() to produce the final message. The
    ``decision_*`` counts are what the SELECTION spent: the decision, and the work on it
    when one ran (``heartbeat/work``), so every path that bills a target bills both.
    """

    context: HeartbeatContext
    decision: HeartbeatDecision
    decision_tokens_in: int = 0
    decision_tokens_out: int = 0
    decision_tokens_cache: int = 0
    #: The part of ``decision_tokens_in`` Claude wrote to its prompt cache.
    decision_tokens_cache_write: int = 0
    billing_records: tuple[LLMBillingRecord, ...] = ()
    #: The message the work wrote, sent as it is; None writes it in one call, as before.
    prepared_message: str | None = None


# ---------------------------------------------------------------------------
# API Schemas — Settings
# ---------------------------------------------------------------------------


#: What the settings projection's panel note IS for the semantic contract: the source keys
#: a moment kind waits on, a vocabulary the panel names, never an entity a tool acts on.
#: Written as data, the heartbeat importing nothing of the agents' registry.
_PANEL_NOTE: Final[dict[str, JsonValue]] = {
    "x-semantic-disposition": {
        "category": "description",
        "reason": "A switched-off source a moment kind waits on, said by the settings panel",
    }
}


class HeartbeatSettingsResponse(BaseModel):
    """User heartbeat settings response with source availability indicators."""

    heartbeat_enabled: bool = Field(description="Whether heartbeat is enabled")
    heartbeat_notify_start_hour: int = Field(
        ge=0, le=23, description="Start hour for notification window (0-23)"
    )
    heartbeat_notify_end_hour: int = Field(
        ge=0, le=23, description="End hour for notification window (0-23)"
    )
    available_sources: list[str] = Field(
        description="Connected data sources (calendar, tasks, emails, weather, interests, memories)"
    )
    # Availability and permission are DIFFERENT questions: a source can be
    # connected and refused, or unavailable and permitted. Conflating them is
    # what forced "disconnect the connector" as the only way to stop being
    # interrupted (ADR-197).
    disabled_sources: list[str] = Field(
        default_factory=list,
        description="Sources the user refuses to be interrupted from (empty = none).",
    )
    all_sources: list[str] = Field(
        default_factory=list,
        description=(
            "Every source that can be toggled, in display order. Published so "
            "the client never re-declares the vocabulary the server enforces."
        ),
    )
    # A switch that is ON and yields nothing is worse than one that is off:
    # `fetch_departure_advice` returns None without calendar events, so
    # refusing `calendar` silently neutralises `departure`. Enforced here,
    # therefore published here (ADR-184).
    source_dependencies: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "Sources whose result requires another source. A dependency the "
            "user refused makes the dependent switch a no-op, so the panel "
            "can say so instead of leaving a live control that does nothing."
        ),
    )
    moment_kinds_disabled: list[str] = Field(
        default_factory=list,
        description=(
            "Kinds of anticipated moment the user refuses. The refusal set, so an "
            "empty list means every kind is allowed (ADR-281)."
        ),
    )
    all_moment_kinds: list[str] = Field(
        default_factory=list,
        description=(
            "Every kind of moment, in display order. Published so the panel never "
            "re-declares a vocabulary it does not enforce."
        ),
    )
    moment_kind_dependencies: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "Kinds that would yield nothing on this account, and the connector "
            "category each is waiting for (ADR-184)."
        ),
    )
    moment_kind_switched_off: dict[
        str,
        Annotated[
            list[Annotated[str, Field(json_schema_extra=_PANEL_NOTE)]],
            Field(json_schema_extra=_PANEL_NOTE),
        ],
    ] = Field(
        default_factory=dict,
        description=(
            "Kinds the person left on that rest on a source they switched off, and "
            "which: the sweep serves none of them while it is off (ADR-184)."
        ),
        json_schema_extra=_PANEL_NOTE,
    )


class HeartbeatSettingsUpdate(BaseModel):
    """Partial update for heartbeat settings."""

    heartbeat_enabled: bool | None = None
    heartbeat_notify_start_hour: int | None = Field(None, ge=0, le=23)
    heartbeat_notify_end_hour: int | None = Field(None, ge=0, le=23)
    # `None` means "not part of this PATCH" — an empty LIST means "I refuse
    # nothing", which is a different, storable answer.
    heartbeat_disabled_sources: list[str] | None = Field(
        None, description="Full replacement of the refused-source set."
    )
    moment_kinds_disabled: list[str] | None = Field(
        None,
        description=(
            "Full replacement of the refused moment kinds. Unknown values are "
            "dropped rather than stored."
        ),
    )


# ---------------------------------------------------------------------------
# API Schemas — History & Feedback
# ---------------------------------------------------------------------------


class HeartbeatNotificationResponse(BaseModel):
    """Single heartbeat notification for API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    content: str
    sources_used: list[str]  # Parsed from JSON string
    priority: str
    user_feedback: str | None
    # ADR-261: tick (periodic runner) or push (a Google push notification woke
    # the decision) — the timeline says so.
    trigger: str = "tick"

    @classmethod
    def from_model(cls, notification: Any) -> HeartbeatNotificationResponse:
        """Create from ORM model, parsing JSON sources_used."""
        try:
            sources = json.loads(notification.sources_used)
        except json.JSONDecodeError, TypeError:
            sources = []
        return cls(
            id=notification.id,
            created_at=notification.created_at,
            content=notification.content,
            sources_used=sources,
            priority=notification.priority,
            user_feedback=notification.user_feedback,
            trigger=str(getattr(notification, "trigger", None) or "tick"),
        )


class HeartbeatHistoryResponse(BaseModel):
    """Paginated list of heartbeat notifications."""

    notifications: list[HeartbeatNotificationResponse]
    total: int
    as_of: datetime | None = Field(default=None, description="Upper creation instant for this list")


class HeartbeatFeedbackRequest(BaseModel):
    """User feedback on a heartbeat notification."""

    feedback: Literal["thumbs_up", "thumbs_down"]
