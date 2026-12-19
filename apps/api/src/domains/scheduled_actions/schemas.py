"""
Scheduled Actions Pydantic v2 schemas.

Input/output models for the scheduled actions CRUD API.
"""

from datetime import date as calendar_date
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_TITLE_MAX_LENGTH,
    CONVERSATION_TITLE_PATTERN,
    OUT_OF_TURN_EXECUTION_MODE_DEFAULT,
    ROUTINE_BIRTHDAY_MAX_DAYS,
    ROUTINE_MCP_PREAPPROVAL_MAX_SERVERS,
    ROUTINE_MCP_SERVER_KEY_MAX_LENGTH,
    SCHEDULED_ACTION_OCCURRENCES_PREVIEW,
    ExecutionMode,
)
from src.core.i18n import resolve_language
from src.core.recurrence import RecurrenceSpec, occurrences, week_slots
from src.core.time_utils import now_utc
from src.domains.connectors.models import ConnectorType
from src.domains.conversations.titles import readable_title, trimmed_title
from src.domains.scheduled_actions.condition_ledger import ConditionCheckError, ConditionLedger
from src.domains.scheduled_actions.condition_schemas import (
    HEALTH_CONDITION_METRICS,
    ConditionConfig,
    routine_control,
    routine_description,
)
from src.domains.scheduled_actions.discussion_target import RoutineDiscussion, discussion_of
from src.domains.scheduled_actions.models import (
    ScheduledRunOutcome,
    TriggerKind,
)
from src.domains.scheduled_actions.recurrence_limits import routine_recurrence_limits
from src.domains.scheduled_actions.trigger import (
    TriggerPlan,
    check_minutes,
    published_check_minutes,
    schedule_sentence,
)
from src.domains.scheduled_actions.webhooks import routine_webhook_url
from src.domains.shared.mcp_preapproval import stored_server_keys


class ScheduledActionWeekSlot(BaseModel):
    """One instant of the CURRENT week, carried by the routine itself.

    The weekly grid draws its chips from these, never from a second request:
    an empty grid is a blocking regression (owner arbitration 2026-09-06), and
    a monthly or stepped recurrence cannot be positioned by the browser without
    re-reading the schedule — the second authority ADR-265 forbids.

    `/scheduled-actions/week` still carries the run OUTCOMES. The division is
    the point: position always arrives with the cards, and losing the outcomes
    costs a colour, never a chip.
    """

    model_config = ConfigDict(frozen=True)

    day: int = Field(..., ge=1, le=7, description="ISO weekday in the routine's zone.")
    date: calendar_date = Field(..., description="The local calendar date.")
    slot_at: datetime = Field(..., description="The instant it fires at (UTC).")
    hour: int = Field(..., ge=0, le=23, description="Local hour — the grid row.")
    minute: int = Field(..., ge=0, le=59, description="Local minute.")


class _DiscussionNameGrammar(BaseModel):
    """The discussion a routine names is held to the discussion catalogue's title grammar.

    A name is created as is at the routine's first run, so it obeys the rule a
    person creating or renaming a discussion obeys (``conversations/titles``).
    """

    @field_validator("target_conversation_title", mode="before", check_fields=False)
    @classmethod
    def trim_discussion_name(cls, value: object) -> object:
        """Trim the name as a discussion title is trimmed, before its bound applies."""
        return trimmed_title(value)

    @field_validator("target_conversation_title", check_fields=False)
    @classmethod
    def require_readable_discussion_name(cls, value: str | None) -> str | None:
        """Refuse a name nobody could read."""
        return readable_title(value)


class ScheduledActionCreate(_DiscussionNameGrammar):
    """Schema for creating a new scheduled action."""

    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="User-facing title, e.g. 'Weather lookup'",
    )
    action_prompt: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Prompt sent to agent pipeline, e.g. 'look up today's weather'",
    )
    recurrence: RecurrenceSpec | None = Field(
        default=None,
        description=(
            "time routines only (required): which calendar days the routine "
            "serves, and the moments inside them. A condition routine has none."
        ),
    )
    # N-07 phase 1 — additive with time defaults, so the ADR-140 chat tool
    # (which builds this schema without the new fields) keeps its behavior.
    trigger_kind: TriggerKind = Field(
        default=TriggerKind.TIME,
        description=(
            "time = runs on its recurrence; condition = checked by the system, "
            "runs on a new fact (ADR-322)."
        ),
    )
    condition_config: ConditionConfig | None = Field(
        default=None, description="condition routines only (required)."
    )
    requires_approval: bool = Field(
        default=False,
        description="True = propose via notification instead of executing.",
    )
    notify_only_when_new: bool = Field(
        default=False,
        description=(
            "True = a run that found nothing new is answered in the chat and not "
            "notified. Refused together with requires_approval."
        ),
    )
    execution_mode: ExecutionMode = Field(
        default=OUT_OF_TURN_EXECUTION_MODE_DEFAULT,
        description="How LIA runs it: react (autonomous loop) or pipeline.",
    )
    # ADR-378 amendment 2026-12-18: the discussion it runs in. Both omitted: Main.
    target_conversation_id: UUID | None = Field(
        default=None,
        json_schema_extra=routine_control("The side discussion a routine runs in"),
        description=(
            "The side discussion the routine runs in, by id: one of the account's live side "
            "discussions. Omit both target fields to run in Main."
        ),
    )
    target_conversation_title: str | None = Field(
        default=None,
        min_length=1,
        max_length=CONVERSATION_TITLE_MAX_LENGTH,
        pattern=CONVERSATION_TITLE_PATTERN,
        json_schema_extra=routine_control("The name of the side discussion a routine runs in"),
        description=(
            "Without an id, the name of the side discussion the routine runs in: the live side "
            "discussion bearing exactly this name, else a new one created under it at the "
            "routine's first run. Refused when several bear it. A deleted one is recreated "
            "under its last name at the next run."
        ),
    )

    # No schedule cap here: this model is also how a STORED routine is re-read
    # (the Studio's snapshots), and a cap the operator lowered since must not
    # make it unreadable. A new routine meets the caps in
    # `service.validate_routine_creation`; a changed schedule in
    # `ScheduledActionUpdate` (ADR-268 amendment 2026-10-30).

    @model_validator(mode="after")
    def validate_trigger_mode(self) -> ScheduledActionCreate:
        """One clock per routine: a schedule, or a condition — never both.

        Returns:
            The validated instance.

        Raises:
            ValueError: When the fields do not match the chosen mode.
        """
        refusal = trigger_mode_refusal(
            self.trigger_kind.value,
            has_recurrence=self.recurrence is not None,
            has_condition=self.condition_config is not None,
            proposes_first=self.requires_approval,
        )
        if refusal:
            raise ValueError(refusal)
        refusal = delivery_refusal(
            requires_approval=self.requires_approval,
            notify_only_when_new=self.notify_only_when_new,
        )
        if refusal:
            raise ValueError(refusal)
        return self


def delivery_refusal(*, requires_approval: bool, notify_only_when_new: bool) -> str | None:
    """Why a routine cannot reach its owner both ways, or ``None`` when it can.

    ONE rule for the create schema and the service's update (which sees the
    stored half of the pair): a routine that proposes first always notifies —
    its proposal IS the notification — so « only when there is something new »
    would be stored and never read (ADR-265 amendment 2026-11-12 c).

    Args:
        requires_approval: Whether the resulting routine proposes first.
        notify_only_when_new: Whether it asks to be told only of something new.

    Returns:
        The refusal, worded for the API caller, or ``None``.
    """
    if requires_approval and notify_only_when_new:
        return (
            "notify_only_when_new does not apply to a routine that proposes first: "
            "its proposal is always notified"
        )
    return None


def trigger_mode_refusal(
    kind: str, *, has_recurrence: bool, has_condition: bool, proposes_first: bool = False
) -> str | None:
    """Why a routine's fields do not match its mode, or ``None`` when they do.

    ONE rule for the create schema and the service's update (which sees the
    stored half of the pair the schema cannot): a time routine runs on its
    recurrence and carries no condition; a condition routine runs on the
    system's checks and carries no recurrence (ADR-322); a webhook routine runs
    when its address is called and carries neither, and it never proposes first
    — a proposal hands the run to the chat, which would never read the calls it
    was started for (ADR-386). The same pairing is the table's CHECK constraint.

    Args:
        kind: The resulting ``trigger_kind``.
        has_recurrence: Whether the resulting row has a recurrence.
        has_condition: Whether the resulting row has a condition.
        proposes_first: Whether the resulting routine proposes before running.

    Returns:
        The refusal, worded for the API caller, or ``None``.
    """
    if kind == TriggerKind.WEBHOOK.value:
        if has_recurrence or has_condition:
            return (
                "a webhook routine runs when its address is called: "
                "it has no recurrence and no condition"
            )
        if proposes_first:
            return "a webhook routine cannot propose first: the calls it serves would be lost"
        return None
    if kind == TriggerKind.CONDITION.value:
        if not has_condition:
            return "condition_config is required when trigger_kind is condition"
        if has_recurrence:
            return "a condition routine has no recurrence: the system checks it"
        return None
    if not has_recurrence:
        return "recurrence is required when trigger_kind is time"
    if has_condition:
        return "condition_config only applies to condition routines"
    return None


class ScheduledActionUpdate(_DiscussionNameGrammar):
    """Schema for updating a scheduled action (all fields optional)."""

    title: str | None = Field(
        None,
        min_length=1,
        max_length=200,
        description="User-facing title",
    )
    action_prompt: str | None = Field(
        None,
        min_length=1,
        max_length=2000,
        description="Prompt sent to agent pipeline",
    )
    recurrence: RecurrenceSpec | None = Field(
        None, description="New recurrence; absent leaves the schedule alone."
    )
    trigger_kind: TriggerKind | None = Field(
        None,
        description=(
            "time = runs on its recurrence; condition = checked by the system. "
            "Switching to condition drops the recurrence; switching to time "
            "drops the condition and needs a recurrence."
        ),
    )
    condition_config: ConditionConfig | None = Field(
        None, description="New condition (kind/config coherence enforced in the service)."
    )
    requires_approval: bool | None = Field(
        None, description="True = propose via notification instead of executing."
    )
    notify_only_when_new: bool | None = Field(
        None,
        description=(
            "True = a run that found nothing new is answered in the chat and not "
            "notified (pair coherence with requires_approval enforced in the service)."
        ),
    )
    execution_mode: ExecutionMode | None = Field(
        None, description="react (autonomous loop) or pipeline; the next firing reads it."
    )
    # ADR-378 amendment 2026-12-18: the PAIR is replaced as a whole (see the service).
    target_conversation_id: UUID | None = Field(
        default=None,
        json_schema_extra=routine_control("The side discussion a routine runs in"),
        description=(
            "A new side discussion to run in, by id. Sending either target field replaces "
            "both (the other reads as null); both null runs in Main again; omit both to keep it."
        ),
    )
    target_conversation_title: str | None = Field(
        default=None,
        min_length=1,
        max_length=CONVERSATION_TITLE_MAX_LENGTH,
        pattern=CONVERSATION_TITLE_PATTERN,
        json_schema_extra=routine_control("The name of the side discussion a routine runs in"),
        description=(
            "Without an id, the name of the side discussion to run in: the live one bearing "
            "exactly this name, else one created under it at the next run. Refused when several "
            "bear it. Sending either target field replaces both."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def refuse_an_explicit_null_recurrence(cls, data: object) -> object:
        """An explicit ``null`` is not an absent field.

        Omitting ``recurrence`` means "leave the schedule alone"; sending
        ``null`` means "set it to nothing". A routine loses its schedule by
        becoming a condition routine (``trigger_kind``), which the service
        applies to the WHOLE row (ADR-322) — a bare null would leave a time
        routine with no clock, which the table's CHECK refuses: a 500 where a
        422 belongs.

        Args:
            data: The raw payload.

        Returns:
            The payload, unchanged.

        Raises:
            ValueError: When ``recurrence`` is present and null.
        """
        if isinstance(data, dict) and "recurrence" in data and data["recurrence"] is None:
            raise ValueError("recurrence cannot be null — omit it to leave the schedule alone")
        return data

    @field_validator("notify_only_when_new")
    @classmethod
    def refuse_an_explicit_null_delivery(cls, value: bool | None) -> bool | None:
        """Refuse ``null`` for a column that holds a boolean: omit it to leave it alone.

        Args:
            value: The option as sent; the validator only runs when it was sent.

        Returns:
            The value, when it is a boolean.

        Raises:
            ValueError: When the option is present and null.
        """
        if value is None:
            raise ValueError("notify_only_when_new cannot be null — omit it to leave it alone")
        return value

    @model_validator(mode="after")
    def validate_against_routine_limits(self) -> ScheduledActionUpdate:
        """Refuse a new recurrence beyond what a routine may ask.

        An update carries the schedule only when it CHANGES it, so this holds a
        changed schedule to the operator's caps as they are now, read at
        validation time (``routine_recurrence_limits``), and leaves a stored one
        alone.

        Returns:
            The validated instance.

        Raises:
            ValidationError: On a recurrence over the routine cap.
        """
        if self.recurrence is not None:
            self.recurrence.validate_against(routine_recurrence_limits())
        return self


#: One server key of a pre-approval, as the routine form sends it.
MCPServerKey = Annotated[
    str, StringConstraints(min_length=1, max_length=ROUTINE_MCP_SERVER_KEY_MAX_LENGTH)
]


class _MCPPreapprovalField(BaseModel):
    """The pre-approval the routine FORM may write — and nothing else (spec D9).

    Kept out of ``ScheduledActionCreate`` and ``ScheduledActionUpdate`` on
    purpose: the agent's routine tools build those (the chat's automation tool,
    the Studio's subclasses), and none of them may name a server.
    """

    mcp_preapproved_servers: list[MCPServerKey] | None = Field(
        default=None,
        max_length=ROUTINE_MCP_PREAPPROVAL_MAX_SERVERS,
        description=(
            "MCP server keys whose confirmations this routine's runs give "
            "themselves: the account's own enabled servers, or administrator "
            "servers it has not switched off. Null or empty = none."
        ),
    )


class ScheduledActionFormCreate(ScheduledActionCreate, _MCPPreapprovalField):
    """What the routine form creates: a routine, and its MCP pre-approval."""


class ScheduledActionFormUpdate(ScheduledActionUpdate, _MCPPreapprovalField):
    """What the routine form edits; an absent pre-approval is left as it is."""

    def routine_changes(self) -> ScheduledActionUpdate:
        """The routine's own changes, without the pre-approval the service writes apart.

        Returns:
            The changes as the shared schema states them, the fields set kept set.
        """
        return ScheduledActionUpdate.model_validate(
            self.model_dump(exclude={"mcp_preapproved_servers"}, exclude_unset=True)
        )


class ScheduledActionResponse(BaseModel):
    """Schema for a single scheduled action response."""

    id: UUID
    user_id: UUID
    title: str
    action_prompt: str
    recurrence: RecurrenceSpec | None
    user_timezone: str
    trigger_kind: str
    condition_config: dict | None
    requires_approval: bool
    notify_only_when_new: bool
    execution_mode: str
    next_trigger_at: datetime | None
    is_enabled: bool
    status: str
    last_executed_at: datetime | None
    execution_count: int
    consecutive_failures: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    # Computed field: human-readable schedule display
    schedule_display: str = ""

    model_config = ConfigDict(from_attributes=True)

    # The next runs, as INSTANTS. Structured rather than pre-formatted: the
    # client renders them with `Intl` in the routine's OWN timezone (which it
    # already receives), so a traveller reads the hours the routine will really
    # fire at rather than their current wall clock. Never recomputed in the
    # browser — a second interpretation of the cron would be a second
    # authority, and the daylight-saving edges are exactly where the two would
    # disagree.
    next_occurrences: list[datetime] = Field(
        default_factory=list,
        description="Next runs in UTC, from the engine that arms them.",
    )

    # The moments of a served day, `HH:MM`, MATERIALISED here. The browser
    # never expands a `mode: "every"` step itself — that would be a second
    # reading of the schedule, and the two would disagree at the DST edges.
    times_of_day: list[str] = Field(
        default_factory=list,
        description="The moments a served day fires at, HH:MM, in the routine's zone.",
    )
    # An UPPER BOUND, never an exact count: a clock change makes the real
    # number differ on one day a year (24 declared, 23 served in spring).
    runs_per_day: int = Field(default=0, description="Most times a served day fires.")
    # The CURRENT week's instants, so the grid ALWAYS has something to draw.
    # Owner arbitration 2026-09-06: an empty grid is a blocking regression, and
    # a monthly or stepped recurrence cannot be positioned by the browser
    # without re-reading the schedule. `/week` keeps the run outcomes, whose
    # absence costs a colour and never a chip.
    #
    # Measured 2026-09-06 on a full listing of 20 routines (the per-user cap):
    # 9.9 ms for the ordinary shape (one moment a day), 75 ms for the absolute
    # worst case (twelve moments a day, seven days, a four-year-old anchor).
    # The listing is polled every 30 s, so that ceiling is paid rarely and buys
    # a grid that never comes up empty.
    week_slots: list[ScheduledActionWeekSlot] = Field(
        default_factory=list,
        description="Every instant of the current week, in the routine's zone.",
    )

    # A condition routine's clock and its last check (ADR-322). The interval is
    # the one APPLIED — published because it is enforced (ADR-184); the check
    # fields come from the ledger, whose facts themselves are never served.
    check_interval_minutes: int | None = Field(
        default=None, description="condition routines: how often the system checks, in minutes."
    )
    last_checked_at: datetime | None = Field(
        default=None, description="condition routines: when the condition was last checked."
    )
    last_check_error: ConditionCheckError | None = Field(
        default=None,
        description=(
            "condition routines: why the last check could not read its source — "
            "not_configured (nothing to read) or unavailable (it did not answer)."
        ),
    )
    condition_state: dict | None = Field(
        default=None, exclude=True, description="The fact ledger, read here and never served."
    )
    # Spec 2026-10-29 D9: the MCP servers a run may confirm for itself.
    mcp_preapproved_servers: list[str] = Field(
        default_factory=list,
        description="MCP server keys this routine's runs may confirm for themselves.",
    )
    # ADR-386: a webhook routine's address, composed from its key — read here
    # and served only inside the URL. Its secret is NEVER read from the row (no
    # field bears the column's name): it leaves the server once, in
    # ``new_webhook_secret``, filled by the request that drew it.
    webhook_key: str | None = Field(
        default=None, exclude=True, description="The address key, served only in webhook_url."
    )
    webhook_url: str | None = Field(
        default=None, description="webhook routines: the address another system calls."
    )
    new_webhook_secret: str | None = Field(
        default=None,
        description=(
            "webhook routines: the secret just drawn, present ONLY in the answer of the "
            "request that drew it (creation, a switch to this clock, a new secret)."
        ),
    )
    # ADR-378 amendment 2026-12-18: the discussion it runs in. The columns are read
    # here and never served; `ScheduledActionService.describe` says how each
    # discussion is NOW (renamed, deleted), which the row alone cannot know.
    target_conversation_id: UUID | None = Field(
        default=None, exclude=True, description="The side discussion held, read from the row."
    )
    target_conversation_title: str | None = Field(
        default=None, exclude=True, description="The name the row keeps for it."
    )
    target_discussion: RoutineDiscussion = Field(
        default_factory=lambda: discussion_of(None, None, {}),
        json_schema_extra=routine_description("Where a routine runs, as the discussions stand now"),
        description="Where the routine runs: Main, a side discussion, or one made at its next run.",
    )

    @field_validator("mcp_preapproved_servers", mode="before")
    @classmethod
    def read_preapproval_forgivingly(cls, value: object) -> list[str]:
        """A stored pre-approval never fails a read (``stored_server_keys``)."""
        return stored_server_keys(value)

    @model_validator(mode="after")
    def read_target_discussion(self) -> ScheduledActionResponse:
        """Say what the row holds when no reading of the discussions was supplied.

        Never more than it read: a held identity is said under the name the row
        keeps, as if it lived; only ``describe`` knows a renamed or deleted one.
        """
        if "target_discussion" not in self.model_fields_set:
            held = self.target_conversation_id
            self.target_discussion = discussion_of(
                held,
                self.target_conversation_title,
                (
                    {held: self.target_conversation_title}
                    if held is not None and self.target_conversation_title is not None
                    else {}
                ),
            )
        return self

    @model_validator(mode="after")
    def compute_schedule_display(self) -> ScheduledActionResponse:
        """Fill the sentence, the moments, the upcoming runs and the last check."""
        plan = TriggerPlan(
            action_id=self.id,
            trigger_kind=self.trigger_kind,
            recurrence=self.recurrence,
            condition_config=self.condition_config,
            timezone=self.user_timezone,
        )
        if not self.schedule_display:
            self.schedule_display = schedule_sentence(plan, resolve_language())
        if self.webhook_key and not self.webhook_url:
            self.webhook_url = routine_webhook_url(self.webhook_key)
        if plan.is_condition:
            ledger = ConditionLedger.read(self.condition_state)
            self.check_interval_minutes = check_minutes(plan)
            self.last_checked_at = ledger.last_checked_at
            self.last_check_error = ledger.last_check_error
            return self
        if self.recurrence is not None:
            self._fill_schedule(self.recurrence)
        return self

    def _fill_schedule(self, recurrence: RecurrenceSpec) -> None:
        """The moments, the next runs and the week of a scheduled routine."""
        if not self.times_of_day:
            self.times_of_day = [
                f"{moment.hour:02d}:{moment.minute:02d}"
                for moment in recurrence.times.materialise()
            ]
        if not self.runs_per_day:
            self.runs_per_day = recurrence.per_day()
        if not self.next_occurrences:
            self.next_occurrences = occurrences(
                recurrence,
                self.user_timezone,
                after=now_utc(),
                count=SCHEDULED_ACTION_OCCURRENCES_PREVIEW,
            )
        if not self.week_slots:
            zone = ZoneInfo(self.user_timezone)
            self.week_slots = [
                ScheduledActionWeekSlot(
                    day=local.isoweekday(),
                    date=local.date(),
                    slot_at=slot,
                    hour=local.hour,
                    minute=local.minute,
                )
                for slot, local in (
                    (slot, slot.astimezone(zone))
                    for slot in week_slots(recurrence, self.user_timezone)
                )
            ]


class WeatherConditionRule(BaseModel):
    """When a weather routine fires, exactly as the executor applies it (ADR-184)."""

    horizon_hours: int = Field(
        description="A change is announced when it is due within this many hours."
    )
    min_precipitation_percent: int = Field(
        description="A forecast hour counts only when its precipitation probability is "
        "STRICTLY above this percentage."
    )
    source: Literal["google_weather"] = Field(
        default=ConnectorType.GOOGLE_WEATHER.value,
        description="The one forecast source read, whatever weather provider the person chose.",
    )


def published_weather_rule() -> WeatherConditionRule:
    """The weather rule as the settings define it — the executor's own reading."""
    return WeatherConditionRule(
        horizon_hours=settings.scheduled_actions_weather_horizon_hours,
        min_precipitation_percent=settings.scheduled_actions_weather_min_precipitation_percent,
    )


class RoutineRecurrenceLimits(BaseModel):
    """What a time routine's schedule may ask, as every routine door enforces it."""

    max_times_per_day: int = Field(..., description="Most runs one day of the schedule may hold.")
    min_step_minutes: int = Field(
        ..., description="Shortest step of a schedule at a regular interval, in minutes."
    )
    max_series_count: int = Field(..., description="Most runs a series may count in total.")


def published_recurrence_limits() -> RoutineRecurrenceLimits:
    """The routine's limits as the validators read them — the form's own bounds."""
    limits = routine_recurrence_limits()
    return RoutineRecurrenceLimits(
        max_times_per_day=limits.max_times_per_day,
        min_step_minutes=limits.min_step_minutes,
        max_series_count=limits.max_series_count,
    )


class RoutineWebhookSecretResponse(BaseModel):
    """A webhook routine's address and its newly drawn secret (ADR-386).

    The only answer a secret is ever in: it is not served again.
    """

    webhook_url: str = Field(..., description="The address another system calls.")
    webhook_secret: str = Field(
        ..., description="The HMAC-SHA256 secret, shown this once; the previous one is retired."
    )


#: One way a health measure may be watched, and the ways of one measure: the
#: positions inside the published table, each classified (a disposition does not
#: classify a descendant).
_HEALTH_WAY = Field(json_schema_extra=routine_control("A way a health measure may be watched"))
_HEALTH_WAYS = Field(
    json_schema_extra=routine_control("The ways one health measure may be watched")
)


class ScheduledActionListResponse(BaseModel):
    """Schema for listing scheduled actions.

    Also publishes the clock of a routine NOT YET created (ADR-322): the studio
    states it before the person saves, and these are the values the executor and
    the validators enforce — never a copy typed into the browser (ADR-184).
    """

    scheduled_actions: list[ScheduledActionResponse]
    total: int
    recurrence_limits: RoutineRecurrenceLimits = Field(
        default_factory=published_recurrence_limits,
        description="What a time routine's schedule may ask (the operator's settings).",
    )
    condition_check_minutes: dict[str, int] = Field(
        default_factory=published_check_minutes,
        description="How often the system checks each condition type, in minutes.",
    )
    condition_max_fires_per_day: int = Field(
        default_factory=lambda: settings.scheduled_actions_condition_max_fires_per_day,
        description="Most runs one condition routine may start in one local day.",
    )
    weather_condition_rule: WeatherConditionRule = Field(
        default_factory=published_weather_rule,
        description="When a weather-change routine fires: horizon, probability floor, source.",
    )
    health_condition_metrics: dict[
        str, Annotated[list[Annotated[str, _HEALTH_WAY]], _HEALTH_WAYS]
    ] = Field(
        default_factory=lambda: {
            metric: sorted(ways) for metric, ways in HEALTH_CONDITION_METRICS.items()
        },
        json_schema_extra=routine_control("The health measures a routine may watch"),
        description="The health measures a routine may watch, and the ways each may be watched.",
    )
    birthday_condition_max_days: int = Field(
        default=ROUTINE_BIRTHDAY_MAX_DAYS,
        json_schema_extra=routine_control("The farthest ahead a birthday routine may look"),
        description="Most days ahead a birthday routine may announce a contact's birthday.",
    )


# =============================================================================
# The current week (ADR-265)
# =============================================================================


class ScheduledActionWeekCell(BaseModel):
    """One configured day of the current week for one routine."""

    day: int = Field(..., ge=1, le=7, description="ISO weekday in the routine's zone.")
    date: calendar_date = Field(..., description="The local calendar date.")
    slot_at: datetime = Field(..., description="The instant the routine fires at (UTC).")
    hour: int = Field(..., ge=0, le=23, description="Local hour of that instant.")
    minute: int = Field(..., ge=0, le=59, description="Local minute of that instant.")
    outcome: ScheduledRunOutcome | None = Field(
        None,
        description=(
            "How the LAST run serving this slot ended; null = no run served it "
            "(not yet due, or the tick never happened)."
        ),
    )
    run_at: datetime | None = Field(None, description="When that run started (UTC).")
    error: str | None = Field(None, description="Its error message, for a failure.")
    manual: bool | None = Field(None, description="Whether the user started that run.")


class ScheduledActionWeek(BaseModel):
    """The current week of one routine, drawn by the client cell by cell."""

    id: UUID = Field(..., description="The routine.")
    timezone: str = Field(..., description="The zone the days and the week are read in.")
    week_start: calendar_date = Field(..., description="The local Monday.")
    today: int = Field(..., ge=1, le=7, description="ISO weekday of now, in that zone.")
    cells: list[ScheduledActionWeekCell] = Field(
        default_factory=list, description="One per configured day, Monday first."
    )


class ScheduledActionWeekResponse(BaseModel):
    """Every routine's current week — the facts the timeline colours from.

    Computed server-side from the same cron engine that arms the runs, so the
    browser never re-reads a schedule; it only paints.
    """

    actions: list[ScheduledActionWeek]
    generated_at: datetime = Field(..., description="When this was computed (UTC).")
