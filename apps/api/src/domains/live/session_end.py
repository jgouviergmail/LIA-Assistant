"""How a live session closes its books, browser side (ADR-299, ADR-301, ADR-329).

Everything a session owes at its end — the card with EXACT figures, the
decision row, the learning of the voice-only rows — is the carrier-neutral
closing (``voice_session_closing``): the phone's post-call path calls the same
function. What stays here is the browser's own: the record, the claim, the
counts, the metrics and the vendor's bill. A session that slept is measured on
its time AWAKE, names its sleeps, hands the closing the fates of its standbys'
relays, and its vendor bill is read over every conversation its connections
opened. Extracted from ``service.py``, which is size-capped.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import structlog

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.reservation_work import require_reserved_work
from src.domains.live.schemas import LiveEndRequest, LiveEndResponse, LiveOpeningTimings
from src.domains.live.vendor_bill import fetch_vendor_bill
from src.domains.voice_sessions.session import VoiceSession, as_voice_session_mode
from src.domains.voice_sessions.transcript import VoiceTranscript
from src.infrastructure.cache.user_channel import ChannelSignal, publish_to_user
from src.infrastructure.observability.metrics_live import (
    live_client_opening_seconds,
    live_session_duration_seconds,
    live_sessions_active,
    live_sessions_standby,
    live_sessions_total,
)
from src.infrastructure.scheduler.voice_session_closing import close_voice_session

if TYPE_CHECKING:
    from uuid import UUID

    from src.domains.live.service import LiveService
    from src.domains.live.session_store import LiveSessionRecord
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)


async def end_session(
    service: LiveService,
    user: User,
    session_id: str,
    payload: LiveEndRequest,
    *,
    language: str,
) -> LiveEndResponse:
    """Close the books through the voice session's own policy, then free the slot."""
    record = await service._owned_record(user, session_id, language=language)
    store = await service._store()
    now = datetime.now(UTC)
    # The card, the histogram and the decision measure the time AWAKE (ADR-329).
    duration = record.awake_duration_seconds(now)
    standby_seconds = max(0, int((now - record.started_at).total_seconds()) - duration)
    session = VoiceSession.browser(
        session_id=session_id,
        run_id=record.run_id,
        mode=as_voice_session_mode(record.mode),
        user_id=user.id,
        conversation_id=require_reserved_work().admission.target.id,
        reservation=require_reserved_work(),
        language=language,
        timezone=str(user.timezone or DEFAULT_USER_DISPLAY_TIMEZONE),
    )
    direct = record.mode == "direct"
    closed = await close_voice_session(
        service.db,
        session=session,
        memory_enabled=bool(user.memory_enabled),
        outcome=payload.outcome,
        duration_seconds=duration,
        extensions=record.extensions,
        transcript=VoiceTranscript.from_rows(await store.turns(record)) if direct else None,
        standbys=record.standbys,
        standby_relays=await store.relays(record) if direct else None,
    )
    # The SQL contribution's finalizer releases Redis only after every actual
    # relay has joined, including work running on another API worker.
    await store.unregister_active(session_id)
    await store.unregister_standby(session_id)
    live_sessions_active.set(await store.count_active(now))
    live_sessions_standby.set(await store.count_standby(now))
    live_sessions_total.labels(provider=record.provider, outcome=payload.outcome).inc()
    live_session_duration_seconds.observe(duration)
    _observe_opening(record, payload.opening)
    await _tell_open_pages(user.id, session_id)
    # The vendor's own bill, read on the person's key and SHOWN — after the
    # books are closed and the slot freed, so a slow vendor delays nothing that
    # matters; never written anywhere (the platform re-bills none of it).
    vendor_bill = await fetch_vendor_bill(
        service.connectors,
        user,
        record,
        [*record.provider_conversation_ids, *filter(None, [payload.provider_conversation_id])],
    )
    logger.info(
        "live_session_ended",
        session_id=session_id,
        outcome=payload.outcome,
        detail=payload.detail,
        audio_diagnostics=(
            payload.audio_diagnostics.model_dump() if payload.audio_diagnostics else None
        ),
        opening_ms=payload.opening.model_dump(exclude_none=True) if payload.opening else None,
        duration_seconds=duration,
        standbys=record.standbys,
        delegations=closed.delegations,
        voice_turns=closed.voice_turns,
    )
    return LiveEndResponse(
        summary_message_id=closed.summary_message_id,
        duration_seconds=duration,
        delegations=closed.delegations,
        voice_turns=closed.voice_turns,
        relay=closed.relay,
        extensions=record.extensions,
        standbys=record.standbys,
        standby_seconds=standby_seconds,
        usage=closed.usage,
        vendor_bill=vendor_bill,
    )


async def _tell_open_pages(user_id: UUID, session_id: str) -> None:
    """Tell the person's open pages the session ended, whoever ended it.

    The page that holds the session's provider connection — another tab, the
    one whose books another closed — cuts it at once: several vendors bill by
    the minute, and that page would otherwise learn it only at its next request
    to the API (owner rule 2026-12-16). Best effort: the books are closed
    already, and a channel that cannot publish never costs the closing.
    """
    try:
        await publish_to_user(
            user_id, {"type": ChannelSignal.LIVE_SESSION_ENDED, "session_id": session_id}
        )
    except Exception as exc:  # noqa: BLE001 - the closing is done; the signal is a courtesy
        logger.warning("live_session_end_not_signalled", error_type=type(exc).__name__)


def _observe_opening(record: LiveSessionRecord, opening: LiveOpeningTimings | None) -> None:
    """Observe each opening stage the browser reached, in seconds from the start click."""
    if opening is None:
        return
    for stage, milliseconds in (
        ("minted", opening.minted_ms),
        ("media", opening.media_ms),
        ("connected", opening.connected_ms),
    ):
        if milliseconds is not None:
            live_client_opening_seconds.labels(
                provider=record.provider, mode=record.mode, stage=stage
            ).observe(milliseconds / 1000)


__all__ = ["end_session"]
