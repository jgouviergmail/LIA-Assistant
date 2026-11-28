"""One person's weather alerts, evaluated: what the sweep notifies and the preview shows.

Loaded in ONE session (preferences, enabled rules, places) and closed before any
provider is called (ADR-304); then each place is read only as far as its rules
ask, and evaluated. The same official alert read at the position and at home is
kept once (its key does not name the place).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time_utils import resolve_zone
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.users.models import User
from src.domains.users.user_location_service import UserLocationService
from src.domains.weather_alerts.evaluator import (
    OfficialTrigger,
    RuleTrigger,
    RuleView,
    evaluate_official,
    passes_quiet_hours,
    rules_for_place,
)
from src.domains.weather_alerts.place_weather import (
    needs_for,
    read_place_weather,
    triggers_for_place,
)
from src.domains.weather_alerts.repository import WeatherAlertRuleRepository
from src.domains.weather_alerts.schemas import (
    PreviewPlaceState,
    WeatherAlertPreferencesResponse,
)
from src.domains.weather_alerts.service import WeatherAlertService, rule_view
from src.domains.weather_alerts.vocabulary import AlertPlace
from src.infrastructure.proactive.eligibility import is_within_hour_window


@dataclass(frozen=True, slots=True)
class PersonAlerts:
    """What one person's evaluation needs, read in one session.

    Attributes:
        user: The person (zone and language).
        preferences: Their preferences.
        rules: Their ENABLED rules, as the evaluator reads them.
        rule_names: Each rule's name, for the notification's title.
        home: Their home's coordinates, when set.
        position: Their shared position, when distinct from home.
    """

    user: User
    preferences: WeatherAlertPreferencesResponse
    rules: list[RuleView]
    rule_names: dict[UUID, str]
    home: tuple[float, float] | None
    position: tuple[float, float] | None

    @property
    def zone(self) -> ZoneInfo:
        """The person's declared display zone, through the shared resolver."""
        return resolve_zone(self.user.timezone)


@dataclass(slots=True)
class PersonEvaluation:
    """What a person's places' weather meets, and what could be read of each place."""

    triggers: list[RuleTrigger | OfficialTrigger] = field(default_factory=list)
    states: dict[AlertPlace, PreviewPlaceState] = field(default_factory=dict)
    #: Whether the provider was asked anything (what is accounted and recorded).
    asked: bool = False

    @property
    def failed(self) -> bool:
        """Whether a read that was asked failed at some place."""
        return PreviewPlaceState.UNAVAILABLE in self.states.values()


async def load_person_alerts(db: AsyncSession, user: User) -> PersonAlerts:
    """Read a person's preferences, enabled rules and places, in the caller's session."""
    rules = await WeatherAlertRuleRepository(db).list_for_user(user.id, enabled_only=True)
    places = await UserLocationService(db).get_person_places(user)
    return PersonAlerts(
        user=user,
        preferences=await WeatherAlertService(db).get_preferences(user.id),
        rules=[rule_view(rule) for rule in rules],
        rule_names={rule.id: rule.name for rule in rules},
        home=places.home,
        position=places.position,
    )


def notification_refusal(
    current: PersonAlerts,
    previous: PersonAlerts,
    trigger: RuleTrigger | OfficialTrigger,
    *,
    now: datetime,
) -> Literal["changed", "quiet_hours"] | None:
    """Revalidate a weather fact against the consent and places read at its claim.

    No new provider read is needed: a changed rule or place waits for the next
    sweep. An unchanged fact uses the current hours, language and alert level.
    """
    if not current.preferences.enabled:
        return "changed"
    coordinates = current.home if trigger.place is AlertPlace.HOME else current.position
    observed = previous.home if trigger.place is AlertPlace.HOME else previous.position
    if coordinates is None or coordinates != observed:
        return "changed"
    if isinstance(trigger, RuleTrigger):
        watched = rules_for_place(
            current.rules, trigger.place, position_at_home=current.position is None
        )
        if trigger.rule not in watched:
            return "changed"
    elif not evaluate_official(
        [trigger.alert],
        trigger.place,
        level=current.preferences.official_level,
        now=now,
        zone=current.zone,
    ):
        return "changed"
    preferences = current.preferences
    in_hours = is_within_hour_window(
        now.astimezone(current.zone).hour,
        preferences.notify_start_hour,
        preferences.notify_end_hour,
    )
    return None if in_hours or passes_quiet_hours(trigger) else "quiet_hours"


async def evaluate_person(
    person: PersonAlerts, client: GoogleWeatherClient, *, now: datetime
) -> PersonEvaluation:
    """Read the person's places and evaluate their rules and level against them.

    Args:
        person: What :func:`load_person_alerts` read (its session is closed).
        client: An open weather client (the caller closes it).
        now: The evaluation instant.

    Returns:
        The triggers (one per rule met per place, one per official alert) and the
        state of each place.
    """
    evaluation = PersonEvaluation()
    level = person.preferences.official_level
    language = person.user.language
    places: dict[AlertPlace, tuple[float, float] | None] = {
        AlertPlace.HOME: person.home,
        AlertPlace.POSITION: person.position,
    }
    position_at_home = person.position is None
    seen_official: set[str] = set()
    for place, coordinates in places.items():
        if coordinates is None:
            evaluation.states[place] = PreviewPlaceState.NO_PLACE
            continue
        place_rules = rules_for_place(person.rules, place, position_at_home=position_at_home)
        needs = needs_for(place_rules, level)
        if not needs.any:
            evaluation.states[place] = PreviewPlaceState.NOT_REQUESTED
            continue
        evaluation.asked = True
        present = place is AlertPlace.POSITION or position_at_home
        weather = await read_place_weather(
            client, place, coordinates, needs, language, present=present
        )
        evaluation.states[place] = weather.state
        for trigger in triggers_for_place(
            weather, place_rules, level=level, now=now, zone=person.zone
        ):
            if isinstance(trigger, OfficialTrigger):
                if trigger.dedup_key in seen_official:
                    continue
                seen_official.add(trigger.dedup_key)
            evaluation.triggers.append(trigger)
    return evaluation
