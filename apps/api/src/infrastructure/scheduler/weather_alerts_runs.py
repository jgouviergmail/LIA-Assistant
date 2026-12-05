"""The weather alerts' two acts: the sweep (scheduled) and the preview (a person's request).

Both read the person's places on the deployment's weather key, under their own
run: the calls are filed for the person (``out_of_turn_spend``), the read of their
places is recorded in the consultation register, and the act is filed in the
decision register when the provider was asked anything.

The sweep notifies. Each fact (a rule met at a place on a local day, an
authority's alert) is CLAIMED before its push leaves — one row per person and
fact, so two sweeps never notify it twice — and SETTLED from the delivery's
explicit result (ADR-263). Outside the person's hours only a CRITICAL rule and an
EXTREME official alert are sent; the rest is evaluated again once the hours open.

Lives here, not in the domain: it reaches the registers of ``agents``, which the
assistant's own weather alert operations make import ``weather_alerts`` — the
domain importing ``agents`` back would close a cycle.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select

from src.core.config import settings
from src.core.constants import (
    WEATHER_ALERT_FIRING_TITLE_MAX_LENGTH,
    WEATHER_ALERTS_SWEEP_BATCH_SIZE,
)
from src.core.i18n_weather_alerts import (
    format_value,
    official_notification,
    rule_notification,
)
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.service import ConnectorService
from src.domains.connectors.weather_provider import open_weather_client
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.shared.proactive_sink import send_proactive_notification
from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.domains.weather_alerts.evaluation import (
    PersonAlerts,
    PersonEvaluation,
    evaluate_person,
    load_person_alerts,
    notification_refusal,
)
from src.domains.weather_alerts.evaluator import (
    OfficialTrigger,
    RuleTrigger,
    passes_quiet_hours,
)
from src.domains.weather_alerts.models import FiringKind, FiringStatus
from src.domains.weather_alerts.repository import (
    WeatherAlertFiringRepository,
    WeatherAlertPreferencesRepository,
    WeatherAlertRuleRepository,
)
from src.domains.weather_alerts.schemas import (
    PreviewPlaceState,
    PreviewTrigger,
    WeatherAlertPreviewResponse,
)
from src.domains.weather_alerts.vocabulary import (
    COMPARISON_SYMBOLS,
    METRIC_SPECS,
    AlertPlace,
    OfficialLevel,
)
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_weather_alerts import (
    ALERT_DELIVERED,
    ALERT_FAILED,
    ALERT_KIND_OFFICIAL,
    ALERT_KIND_RULE,
    weather_alert_notifications_total,
    weather_alerts_sweep_people_total,
)
from src.infrastructure.proactive.tracking import out_of_turn_spend

logger = structlog.get_logger(__name__)

#: The sweep's run label, decision route and consultation surface.
SWEEP_ROUTE = "weather_alerts_sweep"
SWEEP_SURFACE = "weather_alerts"
#: The preview's run label, decision route and consultation surface.
PREVIEW_ROUTE = "weather_alert_preview"
PREVIEW_SURFACE = "weather_alert_preview"
#: The notification surface (its default title lives in ``core/i18n_proactive``).
NOTIFICATION_TASK_TYPE = "weather_alert"
#: The one section both surfaces read: the places' weather.
_WEATHER_SECTION = "weather"


def _now() -> datetime:
    """The runs' clock (one seam, so a test pins the hour without patching ``datetime``)."""
    return datetime.now(UTC)


async def _available() -> bool:
    """Read both deployment and operator authority at the act being admitted."""
    return settings.weather_alerts_enabled and await is_capability_enabled(
        PlatformCapability.WEATHER_ALERTS
    )


async def _open(
    user_id: UUID, *, honour_switch: bool = True
) -> tuple[PersonAlerts, GoogleWeatherClient] | str:
    """Load the person and open the instance's weather client, in one closed session.

    Args:
        user_id: The person.
        honour_switch: Whether the person's own switch gates the read (the sweep);
            a preview the person asks for works before they turn the alerts on.

    Returns:
        ``(person, client)`` (the caller closes the client), or the reason nothing
        is read: ``inactive``, ``disabled``, ``nothing_watched``, ``no_place``,
        ``weather_withheld``.
    """
    async with get_db_context() as db:
        user: User | None = await db.scalar(
            select(User).where(User.id == user_id, User.is_active, User.deleted_at.is_(None))
        )
        if user is None:
            return "inactive"
        person = await load_person_alerts(db, user)
        if honour_switch and not person.preferences.enabled:
            return "disabled"
        if not person.rules and person.preferences.official_level is OfficialLevel.OFF:
            return "nothing_watched"
        if person.home is None and person.position is None:
            return "no_place"
        client = await open_weather_client(user.id, ConnectorService(db))
        if client is None:
            return "weather_withheld"
    return person, client


async def _evaluate(
    person: PersonAlerts,
    client: GoogleWeatherClient,
    *,
    run_id: str,
    route: str,
    surface: str,
    now: datetime,
) -> PersonEvaluation:
    """Read and evaluate under the run's accounting and consultation collector."""
    started = time.perf_counter()
    try:
        async with (
            consultation_collector(run_id),
            out_of_turn_spend(run_id, person.user.id, route),
        ):
            evaluation = await evaluate_person(person, client, now=now)
            if evaluation.asked:
                _record(surface, person.user.id, run_id, evaluation=evaluation, started=started)
    finally:
        await client.close()
    return evaluation


def _record(
    surface: str,
    user_id: UUID,
    run_id: str,
    *,
    evaluation: PersonEvaluation,
    started: float,
) -> None:
    """Tell the register the places' weather was read, and how it went. Never raises."""
    try:
        record_surface_consultations(
            surface=surface,
            user_id=user_id,
            run_id=run_id,
            opened=[_WEATHER_SECTION],
            failed=[_WEATHER_SECTION] if evaluation.failed else (),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug("weather_alert_consultation_not_recorded", error_type=type(exc).__name__)


async def _file_act(*, user_id: UUID, run_id: str, route: str, source: str) -> None:
    """File the act the run's consultations belong to. Never raises."""
    try:
        from src.domains.agents.effects.decision_recorder import record_decision
        from src.domains.agents.effects.decisions import out_of_turn_decision
        from src.domains.agents.effects.models import DecisionOutcome

        decision = out_of_turn_decision(
            run_id=run_id, user_id=user_id, thread_id=run_id, source=source
        )
        decision.outcome = DecisionOutcome.ANSWERED
        decision.route = route
        await record_decision(decision)
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.warning(
            "weather_alert_decision_not_recorded", run_id=run_id, error_type=type(exc).__name__
        )


def _trigger_title(person: PersonAlerts, trigger: RuleTrigger | OfficialTrigger) -> str:
    if isinstance(trigger, RuleTrigger):
        return person.rule_names.get(trigger.rule.id, "")
    return str(trigger.alert.get("title") or "")


def _instant(value: object) -> datetime | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return datetime.fromtimestamp(value, UTC)
    return None


def _firing_values(person: PersonAlerts, trigger: RuleTrigger | OfficialTrigger) -> dict[str, Any]:
    """The firing row a trigger claims."""
    common = {
        "user_id": person.user.id,
        "dedup_key": trigger.dedup_key,
        "place": trigger.place,
        "title": _trigger_title(person, trigger)[:WEATHER_ALERT_FIRING_TITLE_MAX_LENGTH],
    }
    if isinstance(trigger, RuleTrigger):
        return {
            **common,
            "kind": FiringKind.RULE,
            "rule_id": trigger.rule.id,
            "severity": trigger.rule.severity.value,
            "metric": trigger.rule.metric,
            "operator": trigger.rule.operator,
            "threshold": trigger.rule.threshold,
            "observed": trigger.observed,
            "event_at": trigger.at,
        }
    return {
        **common,
        "kind": FiringKind.OFFICIAL,
        "severity": str(trigger.alert.get("severity") or "unknown").lower(),
        "event_at": _instant(trigger.alert.get("start")) or _now(),
    }


def _words(
    person: PersonAlerts, trigger: RuleTrigger | OfficialTrigger, now: datetime
) -> tuple[str, str]:
    """The notification's title and body, in the person's language."""
    if isinstance(trigger, RuleTrigger):
        unit = METRIC_SPECS[trigger.rule.metric].unit
        return rule_notification(
            name=person.rule_names.get(trigger.rule.id, ""),
            metric=trigger.rule.metric.value,
            comparison=COMPARISON_SYMBOLS[trigger.rule.operator],
            threshold=format_value(trigger.rule.threshold, unit),
            observed=format_value(trigger.observed, unit),
            at=trigger.at,
            now=now,
            place=trigger.place.value,
            zone=person.zone,
            language=person.user.language,
        )
    return official_notification(
        title=str(trigger.alert.get("title") or ""),
        severity=str(trigger.alert.get("severity") or ""),
        source=str(trigger.alert.get("source_name") or trigger.alert.get("publisher") or ""),
        start=_instant(trigger.alert.get("start")),
        end=_instant(trigger.alert.get("end")),
        now=now,
        place=trigger.place.value,
        zone=person.zone,
        language=person.user.language,
    )


async def _settle(firing_id: UUID, status: FiringStatus) -> None:
    async with get_db_context() as db:
        await WeatherAlertFiringRepository(db).settle(firing_id, status)


async def _claim_notification(
    person: PersonAlerts, trigger: RuleTrigger | OfficialTrigger, *, now: datetime
) -> tuple[UUID, PersonAlerts] | str:
    """Claim only after re-reading consent under the settings writers' locks.

    The commit is the authorization point. Every lock and transaction ends
    before notification delivery; subsequent preference writes govern later acts.
    """
    if not await _available():
        return "switched_off"
    async with get_db_context() as db:
        user = await UserRepository(db).get_by_id_for_preference_update(person.user.id)
        if user is None:
            return "inactive"
        if isinstance(trigger, RuleTrigger):
            rule = await WeatherAlertRuleRepository(db).get_owned(
                user.id, trigger.rule.id, lock=True
            )
            if rule is None:
                return "changed"
        current = await load_person_alerts(db, user)
        refusal = notification_refusal(current, person, trigger, now=now)
        if refusal is not None:
            return refusal
        identity = await WeatherAlertFiringRepository(db).claim(_firing_values(current, trigger))
    return "already_notified" if identity is None else (identity, current)


async def _notify(
    person: PersonAlerts,
    trigger: RuleTrigger | OfficialTrigger,
    *,
    run_id: str,
    now: datetime,
) -> bool:
    """Claim the fact, send it, settle the claim from the delivery's result.

    Returns:
        True when a channel the person finds later accepted it.
    """
    kind = ALERT_KIND_RULE if isinstance(trigger, RuleTrigger) else ALERT_KIND_OFFICIAL
    claimed = await _claim_notification(person, trigger, now=now)
    if isinstance(claimed, str):
        weather_alert_notifications_total.labels(kind=kind, outcome=claimed).inc()
        return False
    firing_id, person = claimed
    delivered = False
    status = FiringStatus.FAILED
    try:
        title, body = _words(person, trigger, now)
        async with get_db_context() as db:
            delivered = await send_proactive_notification(
                db=db,
                user=person.user,
                content=body,
                task_type=NOTIFICATION_TASK_TYPE,
                target_id=str(firing_id),
                metadata={"kind": kind, "place": trigger.place.value},
                run_id=run_id,
                # They set the rules: their instruction, deferred, like the sweep's
                # reading of their places and its decision.
                source="scheduled",
                title=title,
                occurrence=trigger.dedup_key,
            )
        status = FiringStatus.DELIVERED if delivered else FiringStatus.FAILED
    finally:
        # Through a cancellation too: a claim left « claimed » would keep its fact
        # from ever being said, and say nothing of why. And a stop that lands during
        # the write stays a stop: the sweep it ends does not go on to the next person.
        if await write_through_cancellation(
            partial(_settle, firing_id, status), attempts=3, label="weather_alert_settle"
        ):
            raise asyncio.CancelledError
    weather_alert_notifications_total.labels(
        kind=kind, outcome=ALERT_DELIVERED if delivered else ALERT_FAILED
    ).inc()
    return delivered


async def _serve(user_id: UUID) -> str:
    """One person's sweep: read, evaluate, notify what their hours allow.

    Returns:
        The outcome label (what the sweep counts).
    """
    if not await _available():
        return "switched_off"
    opened = await _open(user_id)
    if isinstance(opened, str):
        return opened
    person, client = opened
    run_id = f"{SWEEP_ROUTE}_{uuid.uuid4().hex[:12]}"
    now = _now()
    evaluation = await _evaluate(
        person, client, run_id=run_id, route=SWEEP_ROUTE, surface=SWEEP_SURFACE, now=now
    )
    if evaluation.asked:
        await _file_act(user_id=user_id, run_id=run_id, route=SWEEP_ROUTE, source="scheduled")
    for trigger in evaluation.triggers:
        await _notify(person, trigger, run_id=run_id, now=_now())
    return "failed" if evaluation.failed else "evaluated"


async def run_weather_alerts_sweep() -> None:
    """Serve every person who turned the alerts on, one page at a time.

    A switched-off capability (the deployment ceiling or the operator's switch)
    reads and notifies nothing. One person's failure never stops the others.
    """
    if not await _available():
        logger.info("weather_alerts_sweep_switched_off")
        return
    after: UUID | None = None
    while True:
        async with get_db_context() as db:
            user_ids = await WeatherAlertPreferencesRepository(db).enabled_user_ids(
                after=after, limit=WEATHER_ALERTS_SWEEP_BATCH_SIZE
            )
        if not user_ids:
            return
        for user_id in user_ids:
            try:
                outcome = await _serve(user_id)
            except Exception as exc:  # noqa: BLE001 - one person never stops the sweep
                outcome = "error"
                logger.exception(
                    "weather_alerts_sweep_person_failed",
                    user_id=str(user_id),
                    error_type=type(exc).__name__,
                )
            weather_alerts_sweep_people_total.labels(outcome=outcome).inc()
        after = user_ids[-1]


def _preview_trigger(
    person: PersonAlerts, trigger: RuleTrigger | OfficialTrigger
) -> PreviewTrigger:
    values = _firing_values(person, trigger)
    return PreviewTrigger(
        kind=values["kind"],
        rule_id=values.get("rule_id"),
        title=values["title"],
        severity=values["severity"],
        place=trigger.place,
        metric=values.get("metric"),
        operator=values.get("operator"),
        threshold=values.get("threshold"),
        observed=values.get("observed"),
        event_at=values["event_at"],
        quiet_hours_pass=passes_quiet_hours(trigger),
    )


async def preview_weather_alerts(user_id: UUID) -> WeatherAlertPreviewResponse | str:
    """What the person's places' weather meets now, read at their request; nothing is sent.

    Args:
        user_id: The person asking.

    Returns:
        The preview, or the reason nothing was read (``nothing_watched``,
        ``no_place``, ``weather_withheld``, ``inactive``).
    """
    opened = await _open(user_id, honour_switch=False)
    if isinstance(opened, str):
        return opened
    person, client = opened
    run_id = f"{PREVIEW_ROUTE}_{uuid.uuid4().hex[:12]}"
    evaluation = await _evaluate(
        person,
        client,
        run_id=run_id,
        route=PREVIEW_ROUTE,
        surface=PREVIEW_SURFACE,
        now=_now(),
    )
    if evaluation.asked:
        await _file_act(user_id=user_id, run_id=run_id, route=PREVIEW_ROUTE, source="user")
    return WeatherAlertPreviewResponse(
        triggers=[_preview_trigger(person, trigger) for trigger in evaluation.triggers],
        position=evaluation.states.get(AlertPlace.POSITION, PreviewPlaceState.NO_PLACE),
        home=evaluation.states.get(AlertPlace.HOME, PreviewPlaceState.NO_PLACE),
    )
