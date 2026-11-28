"""Weather alert settings: a person's rules, preferences and history.

Everything here is the person's own record: reading it, changing it and deleting
it. Whether the instance offers the alerts at all is the router's question (the
acts are guarded there) and the sweep's (ADR-280: the switch removes the
capability, never the record).
"""

from __future__ import annotations

from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    WEATHER_ALERT_NAME_MAX_LENGTH,
    WEATHER_ALERTS_NOTIFY_END_HOUR_DEFAULT,
    WEATHER_ALERTS_NOTIFY_START_HOUR_DEFAULT,
)
from src.core.exceptions import (
    raise_not_found_or_unauthorized,
    raise_structured_validation_error,
    raise_user_inactive,
)
from src.domains.shared.display_query import DisplayQuery
from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.domains.users.user_location_service import UserLocationService
from src.domains.weather_alerts.evaluator import RuleView
from src.domains.weather_alerts.models import WeatherAlertRule
from src.domains.weather_alerts.repository import (
    WeatherAlertFiringRepository,
    WeatherAlertPreferencesRepository,
    WeatherAlertRuleRepository,
)
from src.domains.weather_alerts.schemas import (
    MetricSpecResponse,
    PlaceAvailability,
    PresetResponse,
    WeatherAlertFiringPage,
    WeatherAlertFiringResponse,
    WeatherAlertPreferencesResponse,
    WeatherAlertPreferencesUpdate,
    WeatherAlertRuleCreate,
    WeatherAlertRuleResponse,
    WeatherAlertRuleUpdate,
    WeatherAlertsOverviewResponse,
)
from src.domains.weather_alerts.vocabulary import (
    ALERT_PRESETS,
    METRIC_SPECS,
    OfficialLevel,
    threshold_within_bounds,
)

logger = structlog.get_logger(__name__)

_RESOURCE = "weather_alert_rule"


def rule_view(rule: WeatherAlertRule) -> RuleView:
    """What the evaluator reads of a stored rule."""
    return RuleView(
        id=rule.id,
        metric=rule.metric,
        operator=rule.operator,
        threshold=rule.threshold,
        window=rule.window,
        place=rule.place,
        severity=rule.severity,
    )


def default_preferences() -> WeatherAlertPreferencesResponse:
    """The preferences of a person who never changed them: alerts off."""
    return WeatherAlertPreferencesResponse(
        enabled=False,
        official_level=OfficialLevel.SEVERE,
        notify_start_hour=WEATHER_ALERTS_NOTIFY_START_HOUR_DEFAULT,
        notify_end_hour=WEATHER_ALERTS_NOTIFY_END_HOUR_DEFAULT,
    )


class WeatherAlertService:
    """A person's weather alert settings, on one session."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.rules = WeatherAlertRuleRepository(db)
        self.preferences = WeatherAlertPreferencesRepository(db)
        self.firings = WeatherAlertFiringRepository(db)

    async def _lock_owner(self, user_id: UUID) -> None:
        """Settings and confirmed assistant writes share the same account fence."""
        if await UserRepository(self.db).get_by_id_for_preference_update(user_id) is None:
            raise_user_inactive(user_id)

    async def get_preferences(self, user_id: UUID) -> WeatherAlertPreferencesResponse:
        """The person's preferences, the defaults when never changed."""
        row = await self.preferences.get_for_user(user_id)
        if row is None:
            return default_preferences()
        return WeatherAlertPreferencesResponse.model_validate(row)

    async def overview(self, user: User) -> WeatherAlertsOverviewResponse:
        """Everything the settings section shows: preferences, rules, bounds, presets, places."""
        places = await UserLocationService(self.db).get_person_places(user)
        rules = await self.rules.list_for_user(user.id)
        return WeatherAlertsOverviewResponse(
            preferences=await self.get_preferences(user.id),
            rules=[WeatherAlertRuleResponse.model_validate(rule) for rule in rules],
            max_rules=settings.weather_alerts_max_rules,
            name_max_length=WEATHER_ALERT_NAME_MAX_LENGTH,
            metrics=[
                MetricSpecResponse(
                    metric=metric,
                    unit=spec.unit,
                    minimum=spec.minimum,
                    maximum=spec.maximum,
                    step=spec.step,
                )
                for metric, spec in METRIC_SPECS.items()
            ],
            presets=[
                PresetResponse(
                    key=preset.key,
                    metric=preset.metric,
                    operator=preset.operator,
                    threshold=preset.threshold,
                    window=preset.window,
                    severity=preset.severity,
                )
                for preset in ALERT_PRESETS
            ],
            position=(
                PlaceAvailability.KNOWN if places.shares_position else PlaceAvailability.UNKNOWN
            ),
            home=PlaceAvailability.KNOWN if places.home is not None else PlaceAvailability.UNKNOWN,
        )

    async def create_rule(
        self, user_id: UUID, data: WeatherAlertRuleCreate, *, rule_id: UUID | None = None
    ) -> WeatherAlertRule:
        """Keep a new rule, within the person's rule count.

        Args:
            user_id: The person.
            data: The rule.
            rule_id: The id to give it (an approved command's own identity), or a new one.

        Raises:
            StructuredValidationError: The person already keeps the most rules allowed.
        """
        await self._lock_owner(user_id)
        maximum = settings.weather_alerts_max_rules
        if await self.rules.count_for_user(user_id) >= maximum:
            raise_structured_validation_error(
                error_type="weather_alert_rules_limit",
                loc=["body"],
                msg=f"at most {maximum} weather alert rules",
                input_value=None,
                ctx={"max": maximum},
            )
        values = {"user_id": user_id, **data.model_dump()}
        if rule_id is not None:
            values["id"] = rule_id
        rule = await self.rules.create(values)
        logger.info("weather_alert_rule_created", user_id=str(user_id), metric=rule.metric.value)
        return rule

    async def update_rule(
        self, user_id: UUID, rule_id: UUID, data: WeatherAlertRuleUpdate
    ) -> WeatherAlertRule:
        """Change a rule of the person's; the merged threshold must fit its measure.

        Raises:
            NotFoundError: The rule is not the person's (existence hidden).
            StructuredValidationError: The merged threshold is out of its measure's bounds.
        """
        rule = await self.rules.get_owned(user_id, rule_id, lock=True)
        if rule is None:
            raise_not_found_or_unauthorized(_RESOURCE, rule_id)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        metric = changes.get("metric", rule.metric)
        threshold = changes.get("threshold", rule.threshold)
        if not threshold_within_bounds(metric, threshold):
            spec = METRIC_SPECS[metric]
            raise_structured_validation_error(
                error_type="weather_alert_threshold_out_of_bounds",
                loc=["body", "threshold"],
                msg=f"threshold for {metric.value} must lie within [{spec.minimum}, {spec.maximum}]",
                input_value=threshold,
                ctx={"metric": metric.value, "min": spec.minimum, "max": spec.maximum},
            )
        updated = await self.rules.update(rule, changes)
        logger.info("weather_alert_rule_updated", user_id=str(user_id), fields=sorted(changes))
        return updated

    async def delete_rule(self, user_id: UUID, rule_id: UUID) -> None:
        """Delete a rule of the person's; its notified facts stay in the history.

        Raises:
            NotFoundError: The rule is not the person's (existence hidden).
        """
        rule = await self.rules.get_owned(user_id, rule_id, lock=True)
        if rule is None:
            raise_not_found_or_unauthorized(_RESOURCE, rule_id)
        await self.rules.delete(rule)
        logger.info("weather_alert_rule_deleted", user_id=str(user_id))

    async def update_preferences(
        self, user_id: UUID, data: WeatherAlertPreferencesUpdate
    ) -> WeatherAlertPreferencesResponse:
        """Apply a change to the person's preferences (created with the defaults first)."""
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        if not changes:
            return await self.get_preferences(user_id)
        await self._lock_owner(user_id)
        row = await self.preferences.upsert(user_id, changes)
        logger.info(
            "weather_alert_preferences_updated", user_id=str(user_id), fields=sorted(changes)
        )
        return WeatherAlertPreferencesResponse.model_validate(row)

    async def history(
        self, user_id: UUID, *, limit: int, offset: int, criteria: DisplayQuery = DisplayQuery()
    ) -> WeatherAlertFiringPage:
        """A page of recorded firings, with the exact matching total."""
        items, total = await self.firings.page_for_user(
            user_id, limit=limit, offset=offset, criteria=criteria
        )
        return WeatherAlertFiringPage(
            items=[WeatherAlertFiringResponse.model_validate(item) for item in items],
            total=total,
            as_of=criteria.as_of,
        )
