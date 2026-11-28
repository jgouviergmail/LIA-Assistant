"""Weather alerts API: a person's preferences, rules, history and a preview.

The ACTS are guarded by the operator's switch (``PlatformCapability.WEATHER_ALERTS``):
turning the alerts on or changing them, keeping or changing a rule, and the
preview (a paid read of the places' weather, rate limited). The RECORD stays
readable and deletable whatever the switch says (ADR-280): the overview, the
history, deleting a rule.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    RATE_LIMIT_WEATHER_ALERT_PREVIEW_PER_MINUTE,
    WEATHER_ALERT_HISTORY_PAGE_SIZE,
)
from src.core.dependencies import get_db
from src.core.exceptions import raise_unprocessable_entity
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
)
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.shared.display_query import DisplayQuery, display_query
from src.domains.users.models import User
from src.domains.weather_alerts.schemas import (
    WeatherAlertFiringPage,
    WeatherAlertPreferencesResponse,
    WeatherAlertPreferencesUpdate,
    WeatherAlertPreviewResponse,
    WeatherAlertRuleCreate,
    WeatherAlertRuleResponse,
    WeatherAlertRuleUpdate,
    WeatherAlertsOverviewResponse,
)
from src.domains.weather_alerts.service import WeatherAlertService
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter
from src.infrastructure.scheduler.weather_alerts_runs import preview_weather_alerts

router = APIRouter(prefix="/weather-alerts", tags=["Weather Alerts"])

#: The operator's switch, on the routes that ARE the ability.
_ACT = capability_dependencies(PlatformCapability.WEATHER_ALERTS)

rate_limit_preview = create_user_rate_limiter(
    action="weather_alert_preview",
    max_calls=RATE_LIMIT_WEATHER_ALERT_PREVIEW_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)


@router.get(
    "",
    response_model=WeatherAlertsOverviewResponse,
    summary="Weather alerts overview",
    description="Preferences, rules, the measures' bounds, the presets and the known places.",
)
async def get_overview(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> WeatherAlertsOverviewResponse:
    """Everything the settings section shows, in one read."""
    return await WeatherAlertService(db).overview(user)


@router.patch(
    "/preferences",
    response_model=WeatherAlertPreferencesResponse,
    summary="Change the weather alert preferences",
    dependencies=_ACT,
)
async def update_preferences(
    payload: WeatherAlertPreferencesUpdate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> WeatherAlertPreferencesResponse:
    """Turn the alerts on or off, set the authorities' level and the hours."""
    return await WeatherAlertService(db).update_preferences(user.id, payload)


@router.post(
    "/rules",
    response_model=WeatherAlertRuleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Keep a weather alert rule",
    dependencies=_ACT,
)
async def create_rule(
    payload: WeatherAlertRuleCreate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> WeatherAlertRuleResponse:
    """Keep a new rule (within the person's rule count and the measure's bounds)."""
    rule = await WeatherAlertService(db).create_rule(user.id, payload)
    return WeatherAlertRuleResponse.model_validate(rule)


@router.patch(
    "/rules/{rule_id}",
    response_model=WeatherAlertRuleResponse,
    summary="Change a weather alert rule",
    dependencies=_ACT,
)
async def update_rule(
    rule_id: UUID,
    payload: WeatherAlertRuleUpdate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> WeatherAlertRuleResponse:
    """Change one of the person's rules (404 for a rule that is not theirs)."""
    rule = await WeatherAlertService(db).update_rule(user.id, rule_id, payload)
    return WeatherAlertRuleResponse.model_validate(rule)


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a weather alert rule",
)
async def delete_rule(
    rule_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete one of the person's rules; what it notified stays in the history."""
    await WeatherAlertService(db).delete_rule(user.id, rule_id)


@router.get(
    "/history",
    response_model=WeatherAlertFiringPage,
    summary="What the weather alerts notified",
)
async def get_history(
    limit: int = Query(
        default=WEATHER_ALERT_HISTORY_PAGE_SIZE,
        ge=1,
        le=WEATHER_ALERT_HISTORY_PAGE_SIZE,
        description="Page size.",
    ),
    offset: int = Query(default=0, ge=0, description="How many newer facts to skip."),
    criteria: DisplayQuery = Depends(display_query),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> WeatherAlertFiringPage:
    """A page of the history, with its exact matching total."""
    return await WeatherAlertService(db).history(
        user.id, limit=limit, offset=offset, criteria=criteria
    )


@router.post(
    "/preview",
    response_model=WeatherAlertPreviewResponse,
    summary="What the places' weather meets now",
    description="Reads the places' weather now and evaluates the rules; nothing is notified.",
    dependencies=[*_ACT, Depends(rate_limit_preview)],
)
async def preview(
    user: User = Depends(get_current_active_session_for_stream),
) -> WeatherAlertPreviewResponse:
    """Evaluate now, without notifying (a paid read of the places' weather).

    Raises:
        UnprocessableEntityError: Nothing to evaluate — no rule and the authorities'
            alerts off, no place, or the instance does not serve the weather
            (the detail names which).
    """
    answer = await preview_weather_alerts(user.id)
    if isinstance(answer, str):
        raise_unprocessable_entity(answer, reason=answer)
    return answer
