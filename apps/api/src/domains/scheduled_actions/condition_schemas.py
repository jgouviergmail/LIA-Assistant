"""What a condition routine waits for: its contract at the API boundary (ADR-322).

One schema for every door that writes a condition — the studio's form, the API, the
assistant's own creation — and the tables it is validated against: the parameters each
type READS (one a type does not read is refused, never stored and dropped), those it
cannot do without, and the measures a health routine may watch.
"""

from __future__ import annotations

from datetime import date as calendar_date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import JsonDict

from src.core.constants import (
    PAGE_WATCH_CONTAINS_MAX_CHARS,
    PAGE_WATCH_URL_MAX_CHARS,
    ROUTINE_BIRTHDAY_MAX_DAYS,
    ROUTINE_HEALTH_LEVEL_MAX,
)
from src.domains.scheduled_actions.models import (
    CONDITION_TYPE_BIRTHDAY_UPCOMING,
    CONDITION_TYPE_CALENDAR_EVENT,
    CONDITION_TYPE_DOCUMENT_ADDED,
    CONDITION_TYPE_HEALTH_THRESHOLD,
    CONDITION_TYPE_MAIL_MATCH,
    CONDITION_TYPE_NEWS_MATCH,
    CONDITION_TYPE_PAGE_CHANGE,
    CONDITION_TYPE_SMS_RECEIVED,
    CONDITION_TYPE_TASK_OVERDUE,
    CONDITION_TYPE_TICKET_NEEDS_ME,
    CONDITION_TYPE_WEATHER_CHANGE,
    CONDITION_TYPES,
)
from src.domains.scheduled_actions.page_watch import page_url_refusal
from src.domains.shared.text_normalization import normalize_search_text

# Weather-change kinds accepted by the condition (mirror of the briefing
# ForecastAlertKind values — a wrong kind would silently never fire).
WEATHER_CONDITION_KINDS: frozenset[str] = frozenset({"rain", "thunderstorm", "snow", "drizzle"})

#: The measures a health routine may watch, and the ways each may be watched. A
#: measure SUMMED over the day (steps) only grows: « below » would hold from
#: midnight, so it is refused there. Held equal to the measures the dashboard
#: reads and to how each is aggregated by ``test_condition_evaluators`` (ADR-322
#: amendment 2026-12-04).
HEALTH_CONDITION_METRICS: dict[str, frozenset[str]] = {
    "steps": frozenset({"above"}),
    "heart_rate": frozenset({"above", "below"}),
}

#: The parameters each condition type actually READS (``until`` aside, which
#: every type reads). A parameter absent from its type's set is not « unused »:
#: it would be accepted, stored, shown and DROPPED — the trap ADR-268 closed
#: for recurrence selectors, closed here the same way (ADR-322).
CONDITION_PARAMS_READ_BY: dict[str, frozenset[str]] = {
    CONDITION_TYPE_TASK_OVERDUE: frozenset(),
    CONDITION_TYPE_WEATHER_CHANGE: frozenset({"kinds"}),
    CONDITION_TYPE_MAIL_MATCH: frozenset({"query"}),
    CONDITION_TYPE_DOCUMENT_ADDED: frozenset(),
    CONDITION_TYPE_CALENDAR_EVENT: frozenset({"query", "within_hours"}),
    CONDITION_TYPE_PAGE_CHANGE: frozenset({"url", "contains"}),
    CONDITION_TYPE_NEWS_MATCH: frozenset({"query"}),
    CONDITION_TYPE_SMS_RECEIVED: frozenset({"query"}),
    CONDITION_TYPE_HEALTH_THRESHOLD: frozenset({"metric", "direction", "value"}),
    CONDITION_TYPE_TICKET_NEEDS_ME: frozenset(),
    CONDITION_TYPE_BIRTHDAY_UPCOMING: frozenset({"within_days"}),
}
if set(CONDITION_PARAMS_READ_BY) != set(CONDITION_TYPES):  # pragma: no cover - boot guard
    raise RuntimeError("CONDITION_PARAMS_READ_BY must cover exactly CONDITION_TYPES")

#: The parameters a type cannot do without: a watch lacking one would watch
#: nothing, or everything. Each is one its type reads.
CONDITION_PARAMS_REQUIRED: dict[str, tuple[str, ...]] = {
    CONDITION_TYPE_MAIL_MATCH: ("query",),
    CONDITION_TYPE_PAGE_CHANGE: ("url",),
    CONDITION_TYPE_NEWS_MATCH: ("query",),
    CONDITION_TYPE_HEALTH_THRESHOLD: ("metric", "direction", "value"),
}
if any(  # pragma: no cover - boot guard
    not set(names) <= CONDITION_PARAMS_READ_BY[kind]
    for kind, names in CONDITION_PARAMS_REQUIRED.items()
):
    raise RuntimeError("CONDITION_PARAMS_REQUIRED names a parameter its type does not read")

#: Every per-type parameter of a condition, ``until`` aside (read by every type).
_CONDITION_PARAMS: tuple[str, ...] = (
    "kinds",
    "query",
    "within_hours",
    "url",
    "contains",
    "metric",
    "direction",
    "value",
    "within_days",
)


def routine_control(reason: str) -> JsonDict:
    """The semantic disposition of a routine's own setting: a control value, never an entity.

    Maintenance metadata the agents' semantic contracts read (``task semantic:check``
    refuses an unclassified new field), never an instruction to a model. Spelled as a
    schema extra so this domain imports nothing of the agents'.

    Args:
        reason: What the value controls.

    Returns:
        The ``json_schema_extra`` of the field.
    """
    return {"x-semantic-disposition": {"category": "control", "reason": reason}}


def routine_description(reason: str) -> JsonDict:
    """The semantic disposition of what a routine's reader is told: a description, never an entity.

    The reading side of :func:`routine_control`, for the same contracts.

    Args:
        reason: What the value describes.

    Returns:
        The ``json_schema_extra`` of the field.
    """
    return {"x-semantic-disposition": {"category": "description", "reason": reason}}


def _is_blank(value: object) -> bool:
    """Whether a parameter says nothing: absent, or a text of blanks."""
    return value is None or (isinstance(value, str) and not value.strip())


class ConditionConfig(BaseModel):
    """Condition of a CONDITION-kind routine (N-07, ADR-322).

    Per-type params, all bounded, each refused on a type that does not read it:
    - ``task_overdue``: no params — fires on a NEW overdue task;
    - ``weather_change``: ``kinds`` ⊆ WEATHER_CONDITION_KINDS (default: all);
    - ``mail_match``: ``query`` (2–120 chars) matched against the subjects and
      senders of the unread mail, the inbox's and what was filed in the last days;
    - ``document_added``: no params — fires on a Drive file newly in the
      recent list;
    - ``calendar_event``: ``within_hours`` (1–48, default 4) and optional
      ``query`` matched against event titles;
    - ``page_change`` (ADR-387): ``url`` (required), a public page's address,
      refused at the door when its spelling rules a public page out; optional
      ``contains``, only the page's lines holding that text are watched;
    - ``news_match``: ``query`` (required), matched against the titles and
      previews of the articles LIA keeps for the person's News;
    - ``sms_received``: optional ``query``, matched against the sender and the
      words of the SMS received lately; none watches every SMS received;
    - ``health_threshold``: ``metric``, ``direction`` and ``value`` (all
      required) — today's value of the measure reaching the level, once a day;
    - ``ticket_needs_me``: no params — fires on a workboard ticket newly
      waiting on the person, or newly late on their board;
    - ``birthday_upcoming``: ``within_days`` (0 by default, the day itself) —
      a contact's birthday entering that window, once a year.

    ``until`` — the last local day watched, that day included — applies to
    every type: a condition routine has no schedule, so this is its only end.
    """

    model_config = ConfigDict(frozen=True)

    type: str = Field(..., description="One of CONDITION_TYPES.")
    kinds: list[str] | None = Field(
        default=None, description="weather_change only: alert kinds to react to."
    )
    query: str | None = Field(
        default=None,
        min_length=2,
        max_length=120,
        description=(
            "Text filter, case-insensitive: required for mail_match (subjects and "
            "senders) and news_match (article titles and previews); optional for "
            "calendar_event (event titles) and sms_received (senders and words)."
        ),
    )
    within_hours: int | None = Field(
        default=None, ge=1, le=48, description="calendar_event only: look-ahead window."
    )
    url: str | None = Field(
        default=None,
        max_length=PAGE_WATCH_URL_MAX_CHARS,
        description=(
            "page_change only (required): the public web page to watch, http(s). "
            "Read by the system with no model; a run starts only for lines new on it."
        ),
    )
    contains: str | None = Field(
        default=None,
        min_length=1,
        max_length=PAGE_WATCH_CONTAINS_MAX_CHARS,
        description=(
            "page_change only (optional): only the page's lines containing this text "
            "are watched, case-insensitive — e.g. a currency sign for a price."
        ),
    )
    metric: str | None = Field(
        default=None,
        json_schema_extra=routine_control("The health measure a routine watches"),
        description=(
            "health_threshold only (required): the measure watched — steps (the "
            "day's total) or heart_rate (the day's average, in bpm)."
        ),
    )
    direction: Literal["above", "below"] | None = Field(
        default=None,
        json_schema_extra=routine_control("Which side of its level fires a health routine"),
        description=(
            "health_threshold only (required): fires once a day when today's value "
            "is at or above (above) or at or below (below) `value`. steps admits "
            "above alone: a total only grows through the day."
        ),
    )
    value: float | None = Field(
        default=None,
        gt=0,
        le=ROUTINE_HEALTH_LEVEL_MAX,
        json_schema_extra=routine_control("The level a health measure is compared with"),
        description="health_threshold only (required): the level, in the measure's own unit.",
    )
    within_days: int | None = Field(
        default=None,
        ge=0,
        le=ROUTINE_BIRTHDAY_MAX_DAYS,
        json_schema_extra=routine_control("How many days ahead a birthday is announced"),
        description=(
            "birthday_upcoming only: how many days ahead a contact's birthday is "
            "announced; 0 or absent = on the day itself."
        ),
    )
    until: calendar_date | None = Field(
        default=None,
        description="Last local day watched, included; absent = no end.",
    )

    @field_validator("kinds")
    @classmethod
    def one_order_for_the_kinds(cls, kinds: list[str] | None) -> list[str] | None:
        """The kinds as a SET, in one order: another order is not another condition.

        Stored as sent, ticking « snow » then « rain » made a condition the
        service read as new, whose ledger started over (ADR-322).

        Args:
            kinds: The kinds as sent.

        Returns:
            The same kinds, sorted, each once; ``None`` stays ``None``.
        """
        return sorted(set(kinds)) if kinds is not None else None

    @field_validator("url")
    @classmethod
    def a_public_page_address(cls, url: str | None) -> str | None:
        """The address trimmed, refused when its spelling rules a public page out.

        No network call here (an API boundary): where the name resolves is
        judged by every read, at every hop (ADR-387).

        Args:
            url: The address as sent.

        Returns:
            The address, trimmed; ``None`` stays ``None``.

        Raises:
            ValueError: ``url refused: <why>``.
        """
        if url is None:
            return None
        refusal = page_url_refusal(url)
        if refusal is not None:
            raise ValueError(f"url refused: {refusal}")
        return url.strip()

    @field_validator("contains")
    @classmethod
    def a_filter_that_says_something(cls, contains: str | None) -> str | None:
        """The filter trimmed: a filter of blanks would watch every line, silently.

        Args:
            contains: The filter as sent.

        Returns:
            The filter, trimmed; ``None`` stays ``None``.

        Raises:
            ValueError: When it holds nothing but blanks.
        """
        if contains is None:
            return None
        if not contains.strip():
            raise ValueError("contains is blank")
        return contains.strip()

    @model_validator(mode="after")
    def validate_per_type(self) -> ConditionConfig:
        """Refuse unknown types and per-type nonsense at the API boundary."""
        if self.type not in CONDITION_TYPES:
            raise ValueError(f"Unknown condition type: {self.type}")
        stray = [
            name
            for name in _CONDITION_PARAMS
            if getattr(self, name) is not None and name not in CONDITION_PARAMS_READ_BY[self.type]
        ]
        if stray:
            raise ValueError(f"{', '.join(stray)} does not apply to {self.type}")
        unknown = [k for k in self.kinds or [] if k not in WEATHER_CONDITION_KINDS]
        if unknown:
            raise ValueError(f"Unknown weather kinds: {unknown}")
        for name in CONDITION_PARAMS_REQUIRED.get(self.type, ()):
            if _is_blank(getattr(self, name)):
                raise ValueError(f"{self.type} requires a {name}")
        refusal = self._health_refusal() or self._news_refusal()
        if refusal:
            raise ValueError(refusal)
        return self

    def _news_refusal(self) -> str | None:
        """Why a News watch cannot be kept as asked; ``None`` for any other type.

        The filter is handed to the News' own search, which refuses a needle
        holding no searchable character (accents with no letter under them):
        refused here, where the person reads why, never at every check.
        """
        if self.type != CONDITION_TYPE_NEWS_MATCH:
            return None
        if not normalize_search_text(self.query or "").strip():
            return "query holds no searchable character"
        return None

    def _health_refusal(self) -> str | None:
        """Why a health watch cannot be kept as asked; ``None`` for any other type."""
        if self.type != CONDITION_TYPE_HEALTH_THRESHOLD:
            return None
        ways = HEALTH_CONDITION_METRICS.get(self.metric or "")
        if ways is None:
            return f"Unknown health metric: {self.metric}"
        if self.direction not in ways:
            return (
                f"{self.metric} cannot be watched {self.direction}: it only grows through the day"
            )
        return None

    def stored(self) -> dict[str, object]:
        """The JSONB value: a NEW dict, JSON-typed (a date is its ISO string).

        Returns:
            The condition as the column stores it, absent parameters omitted.
        """
        return self.model_dump(mode="json", exclude_none=True)


__all__ = [
    "CONDITION_PARAMS_READ_BY",
    "CONDITION_PARAMS_REQUIRED",
    "HEALTH_CONDITION_METRICS",
    "WEATHER_CONDITION_KINDS",
    "ConditionConfig",
]
