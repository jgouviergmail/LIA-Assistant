"""The cards of the routine operations (ADR-410).

A routine is a name, an instruction for the assistant, and what starts it: a
schedule, a condition LIA checks for itself, or a signed call to its address.
When it runs is said by the routine domain's own sentence (``schedule_sentence``,
the one the studio and the hub read), what a condition watches by the
interface's own words. A routine also carries how it runs — its mode, whether
it asks first, whether it stays quiet without news — and the MCP servers it
confirms for itself, which the person approves knowing it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final
from uuid import UUID

from pydantic import ValidationError

from src.core.recurrence import RecurrenceSpec
from src.domains.agents.application.cards.checks import (
    agrees_with_its_snapshot,
    creates_its_own,
    every,
    shares,
    starts_from_nothing,
)
from src.domains.agents.application.cards.engine import choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_false,
    said_when_it_is,
    said_when_true,
)
from src.domains.agents.display.icons import Icons
from src.domains.scheduled_actions.models import TriggerKind
from src.domains.scheduled_actions.trigger import TriggerPlan, schedule_sentence

_FAMILY: Final = "routine"

_CREATED: Final = "routine_to_create"
_RUN: Final = "routine_to_run"
_EDITED: Final = "routine_configuration"
_SWITCHED: Final = "routine_state"
_REMOVED: Final = "routine_to_delete"

#: What a health threshold compares with, as a sign every language reads.
_DIRECTION_SIGNS: Final[Mapping[str, str]] = {"above": "≥", "below": "≤"}
#: Where a routine runs: Main's name, and a discussion made at its first run.
_MAIN_DISCUSSION: Final = "card.word.main_discussion"
_DISCUSSION_TO_CREATE: Final = "card.word.discussion_to_create"
#: The two leaves the discussion is read from, relative to the configuration.
_DISCUSSION_LEAVES: Final = ("target_conversation_id", "target_conversation_title")
#: The interface's own words of a condition (``setting_choices.json``).
_CONDITIONS: Final = "routines.condition"
_FORECASTS: Final = "routines.weather_kind"
_HEALTH_METRICS: Final = "routines.health_metric"
_HEALTH_UNITS: Final = "routines.health_unit"


def _when(routine: object, context: CardContext) -> str:
    """When a routine runs, in the routine domain's own sentence.

    A schedule is a WALL time kept in the routine's zone: that zone is named
    beside it when the card is read from another one (ADR-380). A condition's
    cadence and a call are no wall time.
    """
    if not isinstance(routine, Mapping) or not isinstance(routine.get("configuration"), Mapping):
        raise ValueError("A routine card with no routine")
    configuration, zone = routine["configuration"], routine.get("user_timezone")
    stored = routine.get("expected")
    identity = routine.get("id") or (stored.get("id") if isinstance(stored, Mapping) else None)
    if not isinstance(zone, str) or not isinstance(identity, str):
        raise ValueError("A routine with no zone or no identity")
    try:
        recurrence = (
            RecurrenceSpec.model_validate(configuration["recurrence"])
            if configuration.get("recurrence") is not None
            else None
        )
    except ValidationError as error:
        raise ValueError("A routine schedule the card cannot read") from error
    plan = TriggerPlan(
        action_id=UUID(identity),
        trigger_kind=str(configuration.get("trigger_kind")),
        recurrence=recurrence,
        condition_config=configuration.get("condition_config"),
        timezone=zone,
    )
    words = schedule_sentence(plan, context.language)
    if words and plan.trigger_kind == TriggerKind.TIME.value and zone != context.timezone:
        return f"{words} ({zone})"
    return words


def _threshold(condition: object, context: CardContext) -> str:
    """A health threshold (« Pas du jour ≥ 8000 pas »); nothing for another condition."""
    if not isinstance(condition, Mapping) or condition.get("metric") is None:
        return ""
    metric, value = condition["metric"], condition.get("value")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("A health threshold that is not a number")
    sign = _DIRECTION_SIGNS[str(condition.get("direction"))]
    measure = choice_words(_HEALTH_METRICS, metric, context)
    return f"{measure} {sign} {value:g} {choice_words(_HEALTH_UNITS, metric, context)}"


def _where(configuration: object, context: CardContext) -> str:
    """Where a routine runs (ADR-378 amendment 2026-12-18): Main, a side discussion, or one to make.

    Said on every creation — the person reads where it will run before consenting,
    Main included — and on an edit when it moves.
    """
    if not isinstance(configuration, Mapping):
        raise ValueError("A routine card with no configuration")
    title = configuration.get("target_conversation_title")
    if title is None:
        return context.labels[_MAIN_DISCUSSION]
    if not isinstance(title, str):
        raise ValueError("A discussion name that is not text")
    if configuration.get("target_conversation_id") is None:
        return context.labels[_DISCUSSION_TO_CREATE].format(title=title)
    return title


def _asked(request: str | None, name: str) -> str | None:
    """Where the command names what the person asked of one setting, if it holds a request."""
    return f"{request}.{name}" if request else None


def _routine(root: str, moving: Show, request: str | None = None) -> tuple[Fact, ...]:
    """What a routine card says of one routine.

    Args:
        root: Path of the object holding ``configuration`` and ``user_timezone``.
        moving: When what is not the routine's name is said: always for a
            routine to create, on a change for one that stands.
        request: Path, in the command, of the changes asked of a routine that
            stands: a setting the person named is said even when it stays.
    """
    configured, condition = f"{root}.configuration", f"{root}.configuration.condition_config"
    return (
        Fact(f"{configured}.title", "card.label.name", asked=_asked(request, "title")),
        Fact(
            f"{configured}.action_prompt",
            "card.label.instruction",
            Kind.BLOCK,
            moving,
            asked=_asked(request, "action_prompt"),
        ),
        Fact(
            root,
            "card.label.when",
            Kind.OWN,
            moving,
            icon=Icons.SCHEDULE,
            words=_when,
            reads=(
                "configuration.trigger_kind",
                "configuration.recurrence",
                "configuration.condition_config.until",
                "user_timezone",
            ),
        ),
        Fact(f"{condition}.type", "card.label.condition", Kind.CHOICE, moving, choices=_CONDITIONS),
        Fact(f"{condition}.kinds", "card.label.forecast", Kind.CHOICE, moving, choices=_FORECASTS),
        Fact(f"{condition}.query", "card.label.filter", show=moving),
        Fact(f"{condition}.url", "card.label.page", show=moving, icon=Icons.LINK),
        Fact(f"{condition}.contains", "card.label.lines_containing", show=moving),
        Fact(
            condition,
            "card.label.threshold",
            Kind.OWN,
            moving,
            words=_threshold,
            reads=("metric", "direction", "value"),
        ),
        Fact(f"{condition}.within_hours", "card.label.hours_ahead", show=moving),
        Fact(f"{condition}.within_days", "card.label.days_ahead", show=moving),
        Fact(
            configured,
            "card.label.discussion",
            Kind.OWN,
            moving,
            icon=Icons.CHAT,
            words=_where,
            reads=_DISCUSSION_LEAVES,
        ),
        *_how_it_runs(configured, moving, request),
    )


def _how_it_runs(configured: str, moving: Show, request: str | None = None) -> tuple[Fact, ...]:
    """How a routine runs: its mode, and the two options when they are on."""
    return (
        Fact(
            f"{configured}.execution_mode",
            "card.label.execution",
            Kind.CHOICE,
            moving,
            choices="execution_mode",
            asked=_asked(request, "execution_mode"),
        ),
        Fact(
            f"{configured}.requires_approval",
            "card.label.asks_first",
            Kind.OPTION,
            moving,
            asked=_asked(request, "requires_approval"),
        ),
        Fact(
            f"{configured}.notify_only_when_new",
            "card.label.only_when_new",
            Kind.OPTION,
            moving,
            asked=_asked(request, "notify_only_when_new"),
        ),
    )


def _preapproved(root: str) -> Fact:
    """The MCP servers a routine confirms for itself (spec 2026-10-29 D9): named, never hidden."""
    return Fact(f"{root}.mcp_preapproval", "card.label.mcp_preapproval", icon=Icons.EXTENSION)


_RUNS_COST: Final = Consequence("card.note.runs_count_in_usage")

ROUTINE_VIEWS: Final[Mapping[str, View]] = {
    "routine.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_routine(_CREATED, Show.ALWAYS),
        consequences=(
            # ADR-386: the secret of a routine started by calls never reaches the chat.
            Consequence(
                "card.note.webhook_secret",
                f"{_CREATED}.configuration.trigger_kind",
                said_when_it_is(TriggerKind.WEBHOOK.value),
                Icons.WARNING,
            ),
            _RUNS_COST,
        ),
        consistent=creates_its_own(_CREATED),
    ),
    "routine.execute": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_RUN}.configuration.title", "card.label.name"),
            Fact(f"{_RUN}.configuration.action_prompt", "card.label.instruction", Kind.BLOCK),
            *_how_it_runs(f"{_RUN}.configuration", Show.ALWAYS),
            _preapproved(_RUN),
        ),
        hidden={
            f"{_RUN}.configuration.trigger_kind": "what starts it on its own: a manual run is now",
            f"{_RUN}.configuration.recurrence": "what starts it on its own: a manual run is now",
            f"{_RUN}.configuration.condition_config": (
                "what starts it on its own: a manual run is now"
            ),
            f"{_RUN}.user_timezone": "the zone its schedule is kept in, which a manual run skips",
            f"{_RUN}.configuration.target_conversation_id": (
                "where its scheduled runs go: a run asked in the chat runs where it is asked"
            ),
            f"{_RUN}.configuration.target_conversation_title": (
                "where its scheduled runs go: a run asked in the chat runs where it is asked"
            ),
            f"{_RUN}.expected.title": "the stored title, the same as the one the card names",
            f"{_RUN}.expected.enabled": "the routine's state, which a manual run leaves as it is",
        },
        consequences=(
            Consequence("card.note.runs_after_turn"),
            Consequence("card.note.counts_in_usage"),
        ),
        consistent=starts_from_nothing(_RUN),
    ),
    "routine.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_routine(_EDITED, Show.CHANGED, f"{_EDITED}.changes"),
            Fact(
                f"{_EDITED}.enabled",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices="activity",
            ),
            _preapproved(_EDITED),
        ),
        consistent=every(
            shares(_EDITED, "expected", "changes", "user_timezone", "mcp_preapproval"),
            agrees_with_its_snapshot(_EDITED, "enabled"),
        ),
    ),
    "routine_state.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_SWITCHED}.expected.title", "card.label.name"),
            Fact(f"{_SWITCHED}.enabled", "card.label.status", Kind.CHOICE, choices="activity"),
            _preapproved(_SWITCHED),
        ),
        consequences=(
            Consequence("card.note.routine_paused", f"{_SWITCHED}.enabled", said_when_false),
            Consequence(_RUNS_COST.label, f"{_SWITCHED}.enabled", said_when_true),
        ),
        consistent=agrees_with_its_snapshot(_SWITCHED, "enabled"),
    ),
    "routine.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(Fact(f"{_REMOVED}.title", "card.label.name"),),
        consequences=(Consequence("card.note.run_history_removed"),),
    ),
}
