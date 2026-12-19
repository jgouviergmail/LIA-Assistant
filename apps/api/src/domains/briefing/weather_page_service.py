"""The weather's accounted acts: read the person's place, account for it, file it.

The page answers a REQUEST (nothing schedules it): its Google Weather calls run
on the deployment's key and are filed for the person under the page's own run
(``out_of_turn_spend``), the read of their place and its weather is recorded in
the consultation register as the briefing's weather source (the same read the
dashboard card makes), and the act is filed in the decision register when it
read something. A refusal is said by its status, never as an empty reading.

The agenda's days (2026-11-26) are the same act under a route of their own
(``weather_days``): the owner chose the page's accounting for them, so each
reading is billed, recorded and filed exactly as the page's.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import structlog

from src.domains.briefing.act_decision import file_briefing_act
from src.domains.briefing.consultations import SURFACE as BRIEFING_SURFACE
from src.domains.briefing.exceptions import (
    ConnectorAccessError,
    ConnectorNotConfiguredError,
)
from src.domains.briefing.schemas import CardStatus
from src.domains.briefing.service import BriefingService
from src.domains.briefing.weather_fetchers import (
    fetch_weather_days,
    fetch_weather_page,
    fetch_weather_page_alerts,
)
from src.domains.briefing.weather_page_schemas import (
    LivePosition,
    OfficialAlertsPageData,
    OfficialAlertsPageResponse,
    WeatherDaysData,
    WeatherDaysResponse,
    WeatherPageData,
    WeatherPageResponse,
    WeatherReading,
)
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.shared.run_cost import RunCost
from src.domains.users.models import User
from src.infrastructure.proactive.tracking import out_of_turn_spend

logger = structlog.get_logger(__name__)

#: The decision route and the spend session label of the page's act.
WEATHER_PAGE_ROUTE = "weather_page"
#: The same, for the provider's days alone (the agenda's weather).
WEATHER_DAYS_ROUTE = "weather_days"
#: The briefing section whose source the page reads.
_WEATHER_SECTION = "weather"


async def read_weather_page(
    user: User, live: LivePosition | None = None
) -> WeatherReading[WeatherPageData]:
    """Read the full weather page under its accounted briefing act.

    Args:
        user: Whose weather.
        live: Where the browser says the person is, for this read alone (never stored).

    Returns:
        The reading, its status saying a refusal, and what it cost.
    """
    context = BriefingService(user)

    def read() -> Awaitable[WeatherPageData]:
        return fetch_weather_page(
            user=user, user_tz=context.user_tz, language=context.language, live=live
        )

    return await _read_weather(user, read, WeatherPageResponse, route=WEATHER_PAGE_ROUTE)


async def read_weather_days(user: User) -> WeatherReading[WeatherDaysData]:
    """Read the provider's days alone under their own accounted act."""
    context = BriefingService(user)

    def read() -> Awaitable[WeatherDaysData]:
        return fetch_weather_days(user=user, user_tz=context.user_tz, language=context.language)

    return await _read_weather(user, read, WeatherDaysResponse, route=WEATHER_DAYS_ROUTE)


async def read_weather_page_alerts(user: User) -> WeatherReading[OfficialAlertsPageData]:
    """Read the warnings alone under the same accounted briefing act."""
    context = BriefingService(user)

    def read() -> Awaitable[OfficialAlertsPageData]:
        return fetch_weather_page_alerts(
            user=user, user_tz=context.user_tz, language=context.language
        )

    return await _read_weather(user, read, OfficialAlertsPageResponse, route=WEATHER_PAGE_ROUTE)


async def _read_weather[T](
    user: User,
    read: Callable[[], Awaitable[T]],
    response: type[WeatherReading[T]],
    *,
    route: str,
) -> WeatherReading[T]:
    """Read the person's weather, attribute spend and file the consultation.

    Args:
        user: Whose weather.
        read: The reading itself, run inside the act's accounting.
        response: The reading's response model.
        route: The act's decision route and spend session label.

    Returns:
        The reading, its status saying a refusal, and what the act cost once it read (the
        chat meter's figures, read from the act's own tracker: a surface showing the reading
        shows its price, owner rule ADR-272).
    """
    run_id = f"{route}_{uuid.uuid4().hex[:12]}"
    started = time.perf_counter()
    generated_at = datetime.now(UTC)
    answer: WeatherReading[T]
    async with (
        consultation_collector(run_id),
        out_of_turn_spend(run_id, user.id, route) as tracker,
    ):
        try:
            data = await read()
            answer = response(status=CardStatus.OK, generated_at=generated_at, data=data)
        except ConnectorNotConfiguredError as exc:
            # Nothing was read: no provider call, no consultation, no act.
            return response(
                status=CardStatus.NOT_CONFIGURED,
                error_code=exc.error_code,
                generated_at=generated_at,
            )
        except ConnectorAccessError as exc:
            logger.info(
                "weather_page_unavailable",
                user_id=str(user.id),
                route=route,
                error_code=exc.error_code,
            )
            answer = response(
                status=CardStatus.ERROR, error_code=exc.error_code, generated_at=generated_at
            )
        _record(user, run_id, answered=answer.status is CardStatus.OK, started=started)
        # Read inside the act: the summary the tracker persists at its exit, by the meter's
        # own consolidation (a cached answer bills no request).
        cost: RunCost | None
        try:
            cost = RunCost.from_meter(tracker.get_summary_dto().to_metadata())
        except (
            Exception
        ) as exc:  # noqa: BLE001 - the price is shown beside the reading, never instead
            logger.warning("weather_act_cost_unread", route=route, error_type=type(exc).__name__)
            cost = None
    await file_briefing_act(user_id=user.id, run_id=run_id, route=route)
    return answer.model_copy(update={"cost": cost})


def _record(user: User, run_id: str, *, answered: bool, started: float) -> None:
    """Tell the register the weather source was read, and how it went. Never raises."""
    try:
        record_surface_consultations(
            surface=BRIEFING_SURFACE,
            user_id=user.id,
            run_id=run_id,
            opened=[_WEATHER_SECTION],
            failed=() if answered else [_WEATHER_SECTION],
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug("weather_page_consultation_not_recorded", error_type=type(exc).__name__)
