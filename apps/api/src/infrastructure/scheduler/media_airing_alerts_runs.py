"""The airing alerts' sweep (Media, lot I): who is served, what was read, what was told.

Run by the scheduler leader (``startup/scheduler_media.py``). What a tick decides for one
person is the domain's (``domains/media/airing_alerts.py``); this runner adds what the register
owes them, as the weather alerts' runner does: the guide's read, made on their standing
instruction, is a consultation of the TV guide filed ``scheduled`` (surface
``media_airing_alerts``) under the tick's run id, beside the act that run is, and the
notifications it sends are that run's claimed actions. A tick that never asks the guide
(switched off, outside the hours, nothing kept) files nothing. It lives here because the
register's act door is ``agents``', which imports the Media domain.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from uuid import UUID

import structlog

from src.core.constants import MEDIA_AIRING_ALERTS_SWEEP_BATCH_SIZE
from src.domains.agents.effects.decision_recorder import record_decision
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import DecisionOutcome, EffectSource
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.media.airing_alerts import Person, load_person, tell_due, within_hours
from src.domains.media.preferences import opted_in_accounts
from src.domains.media.tv_airings import GuideAirings, airings_of
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_media import media_airing_alert_people_total

logger = structlog.get_logger(__name__)

#: The sweep's run label, shared with the register's act and actions.
SWEEP_ROUTE = "media_airing_alerts"
#: The register's surface of the sweep's reads (``domains/shared/consultation_surfaces``).
SWEEP_SURFACE = "media_airing_alerts"
_GUIDE_SECTION = "guide"


def _now() -> datetime:
    """The sweep's clock (one seam, so a test pins the hour)."""
    return datetime.now(UTC)


async def _read_guide(person: Person, *, run_id: str) -> GuideAirings | None:
    """The guide's read of the person's kept films, filed in their register."""
    started = time.perf_counter()
    async with consultation_collector(run_id):
        read = await airings_of(person.code, [film.tmdb_id for film in person.films])
        _record(person.user.id, run_id, failed=read is None, started=started)
    return read


def _record(user_id: UUID, run_id: str, *, failed: bool, started: float) -> None:
    """Tell the register the guide was read for the person, and how it went. Never raises."""
    try:
        record_surface_consultations(
            surface=SWEEP_SURFACE,
            user_id=user_id,
            run_id=run_id,
            opened=[_GUIDE_SECTION],
            failed=[_GUIDE_SECTION] if failed else (),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug("media_airing_alert_consultation_not_recorded", error_type=type(exc).__name__)


async def _file_act(*, user_id: UUID, run_id: str) -> None:
    """File the act the tick's consultation belongs to: the person's instruction, deferred."""
    try:
        decision = out_of_turn_decision(
            run_id=run_id,
            user_id=user_id,
            thread_id=run_id,
            source=EffectSource.SCHEDULED.value,
        )
        decision.outcome = DecisionOutcome.ANSWERED
        decision.route = SWEEP_ROUTE
        await record_decision(decision)
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.warning(
            "media_airing_alert_decision_not_recorded",
            run_id=run_id,
            error_type=type(exc).__name__,
        )


async def _serve(user_id: UUID) -> str:
    """One person's tick: their hours, their films, the guide, what is due.

    Returns:
        The outcome the sweep counts.
    """
    if not await is_capability_enabled(PlatformCapability.MEDIA):
        return "switched_off"
    person = await load_person(user_id)
    if isinstance(person, str):
        return person
    now = _now()
    if not within_hours(person, now):
        return "outside_hours"
    if not person.films:
        return "nothing_kept"
    run_id = f"{SWEEP_ROUTE}_{uuid.uuid4().hex[:12]}"
    read = await _read_guide(person, run_id=run_id)
    await _file_act(user_id=person.user.id, run_id=run_id)
    if read is None:
        return "guide_unread"
    return await tell_due(person, read, now=now, run_id=run_id)


async def run_media_airing_alerts_sweep() -> None:
    """Serve every account that turned the airing alert on, one page at a time.

    A section switched off (the deployment ceiling or the operator's switch) lists nobody. One
    person's failure never stops the others.
    """
    if not await is_capability_enabled(PlatformCapability.MEDIA):
        logger.info("media_airing_alerts_sweep_switched_off")
        return
    after: UUID | None = None
    while True:
        async with get_db_context() as db:
            user_ids = await opted_in_accounts(
                db, after=after, limit=MEDIA_AIRING_ALERTS_SWEEP_BATCH_SIZE
            )
        if not user_ids:
            return
        for user_id in user_ids:
            try:
                outcome = await _serve(user_id)
            except Exception as exc:  # noqa: BLE001 - one person never stops the sweep
                outcome = "error"
                logger.exception(
                    "media_airing_alerts_person_failed",
                    user_id=str(user_id),
                    error_type=type(exc).__name__,
                )
            media_airing_alert_people_total.labels(outcome=outcome).inc()
        after = user_ids[-1]


__all__ = ["SWEEP_ROUTE", "SWEEP_SURFACE", "run_media_airing_alerts_sweep"]
