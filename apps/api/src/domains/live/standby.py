"""The live standby (ADR-329): a session asleep holds no provider connection and bills nothing.

The browser closes the provider connection and says so here; the record stays
claimed, lives to the standby bound instead of its frozen cap, and leaves the
instance count. A wake — the phrase, or the person's button — re-renders the
setup at the wake's instant (the clock, LIA's inner state, the person's current
switches: never the start's), shifts the cap by the length of the sleep, and
mints a fresh credential: one session, many connections beneath it.

A DIRECT session's words since its last wake become the person's own turn at
each standby, as a single session's did at its end (ADR-301): the kept turns
are drained in one command and relayed off the request path, the fate kept for
the closing card. A delegated session owes nothing: its exchanges were archived
as they happened.

Extracted from ``service.py``, which is size-capped; the service routes here
and lends its doors.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

import structlog

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, LIVE_DIRECT_TRANSCRIPT_MAX_ROWS
from src.core.reservation_work import require_reserved_work
from src.domains.connectors.models import ConnectorType
from src.domains.live.activity import phone_call_in_progress
from src.domains.live.errors import (
    LiveRefusedError,
    raise_live_mint_rate_limited,
    raise_live_phone_call_in_progress,
    raise_live_session_awake,
    raise_live_session_expired,
    raise_live_session_not_found,
)
from src.domains.live.opening_clock import OpeningClock, OpeningOutcome, agent_phase_name
from src.domains.live.providers import (
    live_provider_of,
    setup_inputs_from_dict,
    setup_inputs_to_dict,
)
from src.domains.live.schemas import (
    LiveStandbyRequest,
    LiveStandbyResponse,
    LiveWakeRequest,
    LiveWakeResponse,
)
from src.domains.live.setup_render import render_setup_inputs
from src.domains.voice.expressive_cues import dialect_named
from src.domains.voice_sessions.session import VoiceSession, as_voice_session_mode
from src.domains.voice_sessions.transcript import VoiceTranscript
from src.infrastructure.observability.metrics_live import (
    live_session_standby_total,
    live_session_wakes_total,
    live_sessions_active,
    live_sessions_standby,
)
from src.infrastructure.scheduler.voice_session_closing import schedule_standby_relay
from src.infrastructure.streaming.live_capacity import (
    release_live_capacity_when_joined,
    waking_capacity,
)

if TYPE_CHECKING:
    from src.domains.connectors.models import Connector
    from src.domains.live.providers import LiveProvider, LiveSetupInputs
    from src.domains.live.service import LiveService
    from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
    from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: What a standby says of a direct session's words: relayed off the request
#: path, or nothing was said; None for a delegated session.
StandbyRelay = Literal["scheduled", "empty"] | None


def _asleep_response(
    record: LiveSessionRecord, *, relay: StandbyRelay = None
) -> LiveStandbyResponse:
    if record.standby_since is None:
        raise ValueError("a standby response needs a record asleep")
    return LiveStandbyResponse(
        standby_since=record.standby_since,
        awake_seconds=record.awake_seconds,
        standby_deadline_at=record.standby_deadline(settings.live_standby_max_seconds),
        relay=relay,
    )


async def enter_standby(
    service: LiveService,
    user: User,
    session_id: str,
    payload: LiveStandbyRequest,
    *,
    language: str,
) -> LiveStandbyResponse:
    """Put the session to sleep — the browser already closed the provider connection.

    Idempotent: a session already asleep answers the figures of that sleep.
    """
    record = await service._owned_record(user, session_id, language=language)
    if record.in_standby:
        return _asleep_response(record)
    store = await service._store()
    now = datetime.now(UTC)
    asleep = record.entering_standby(now, conversation_id=payload.provider_conversation_id)
    life = asleep.life_seconds(now, standby_max_seconds=settings.live_standby_max_seconds)
    if not await store.extend(asleep, ttl_seconds=life):
        # The claim is a successor's: this session is over for this tab.
        raise_live_session_not_found(language)
    await release_live_capacity_when_joined()
    await store.unregister_active(session_id)
    await store.register_standby(
        session_id, asleep.standby_deadline(settings.live_standby_max_seconds)
    )
    relay = await _relay_kept_words(store, user, asleep, language=language)
    live_sessions_active.set(await store.count_active(now))
    live_sessions_standby.set(await store.count_standby(now))
    live_session_standby_total.labels(provider=record.provider, reason=payload.reason).inc()
    logger.info(
        "live_session_standby",
        session_id=session_id,
        reason=payload.reason,
        awake_seconds=asleep.awake_seconds,
        standbys=asleep.standbys,
    )
    return _asleep_response(asleep, relay=relay)


async def _relay_kept_words(
    store: LiveSessionStore,
    user: User,
    asleep: LiveSessionRecord,
    *,
    language: str,
) -> StandbyRelay:
    """A direct session's words since its last wake, relayed; None for a delegated one."""
    if asleep.mode != "direct":
        return None
    rows = await store.drain_turns(asleep, max_rows=LIVE_DIRECT_TRANSCRIPT_MAX_ROWS)
    if not rows:
        return "empty"
    session = VoiceSession.browser(
        session_id=asleep.session_id,
        run_id=asleep.run_id,
        mode=as_voice_session_mode(asleep.mode),
        user_id=user.id,
        conversation_id=require_reserved_work().admission.target.id,
        reservation=require_reserved_work(),
        language=language,
        timezone=str(user.timezone or DEFAULT_USER_DISPLAY_TIMEZONE),
    )

    await schedule_standby_relay(session, VoiceTranscript.from_rows(rows))
    return "scheduled"


async def wake(
    service: LiveService,
    user: User,
    session_id: str,
    payload: LiveWakeRequest,
    *,
    language: str,
    timezone: str,
    display_name: str,
) -> LiveWakeResponse:
    """Wake a sleeping session: refuse in order, re-render, mint, then write it awake.

    The credential is minted BEFORE the record is written: a refused mint
    leaves the session asleep, exactly as it was, and the person's next wake
    tries again. Every phase is timed (latency lot 0).
    """
    clock = OpeningClock("wake")
    provider_label, mode_label = "none", "none"
    outcome: OpeningOutcome = "refused"
    try:
        with clock.phase("admit"):
            record = await service._owned_record(user, session_id, language=language)
        provider_label, mode_label = record.provider, record.mode
        woken = await _wake(
            service,
            user,
            record,
            payload,
            clock,
            language=language,
            timezone=timezone,
            display_name=display_name,
        )
        outcome = "ok"
        return woken
    finally:
        clock.finish(provider=provider_label, mode=mode_label, outcome=outcome)


async def _render_on_wake(
    service: LiveService,
    user: User,
    record: LiveSessionRecord,
    *,
    now: datetime,
    language: str,
    timezone: str,
    display_name: str,
) -> tuple[Connector, LiveProvider, LiveSetupInputs]:
    """The session's connector, provider and a setup rendered NOW, on the wire it started on."""
    connector = await service.connectors.connector_of(user, record.provider, language=language)
    provider = live_provider_of(ConnectorType(connector.connector_type), record.model)
    kept = setup_inputs_from_dict(record.setup_inputs)
    inputs = await render_setup_inputs(
        service.connectors,
        provider,
        user,
        service.connectors.settings_for_model(connector, record.model),
        mode=as_voice_session_mode(record.mode),
        language=language,
        timezone=timezone,
        display_name=display_name,
        now=now,
        personality=await service._personality_of(user.id),
        psyche_block=await service._inner_state_of(user.id, timezone),
        # The wire the session STARTED on: never a fresh read (ADR-373).
        cue_dialect=dialect_named(kept.cue_dialect),
    )
    # The wire the session opened on stays the session's.
    return connector, provider, replace(inputs, audio_transport=kept.audio_transport)


async def _wake(
    service: LiveService,
    user: User,
    record: LiveSessionRecord,
    payload: LiveWakeRequest,
    clock: OpeningClock,
    *,
    language: str,
    timezone: str,
    display_name: str,
) -> LiveWakeResponse:
    """The wake itself, on the record the person owns, phase by phase."""
    session_id = record.session_id

    def refused(outcome: str) -> None:
        live_session_wakes_total.labels(
            provider=record.provider, reason=payload.reason, outcome=outcome
        ).inc()

    if not record.in_standby:
        refused("session_awake")
        raise_live_session_awake(language)
    now = datetime.now(UTC)
    awake = record.waking(now)
    if now >= awake.expires_at:
        # It went to sleep past its cap: the client offers the extension, then wakes.
        refused("session_expired")
        raise_live_session_expired(language)
    if await service._rate_limited(user.id):
        refused("rate_limited")
        raise_live_mint_rate_limited(language)
    if await phone_call_in_progress(user.id):
        # One voice session at a time (owner rule 2026-12-16): it sleeps on.
        refused("phone_call_in_progress")
        raise_live_phone_call_in_progress(language)
    store = await service._store()
    connector, provider, inputs = await clock.timed(
        "render",
        _render_on_wake(
            service,
            user,
            record,
            now=now,
            language=language,
            timezone=timezone,
            display_name=display_name,
        ),
    )
    api_key = await clock.timed(
        "credential",
        service.connectors.api_key_of(user.id, ConnectorType(connector.connector_type)),
    )
    # An agent-bound provider learns a tool set that changed meanwhile before
    # the credential exists; a vendor refusal leaves the session asleep. The
    # render's reads end before the vendor is asked (ADR-304).
    await service.db.commit()

    async def _asleep_still() -> None:
        refused("provider_error")

    try:
        async with waking_capacity(language=language):
            await clock.timed(
                agent_phase_name(provider),
                service._sync_agent(provider, connector, api_key, inputs, language=language),
            )
            credential = await clock.timed(
                "mint",
                service._mint(
                    provider,
                    api_key,
                    inputs,
                    expires_at=awake.expires_at,
                    holder=awake.credential_holder,
                    language=language,
                    on_failure=_asleep_still,
                ),
            )
            with clock.phase("claim"):
                awake = replace(awake, setup_inputs=setup_inputs_to_dict(inputs))
                if provider.connection == "offer":
                    awake = replace(
                        awake,
                        nonce=credential.credential,
                        nonce_until=credential.connect_deadline_at,
                    )
                if not await store.extend(awake, ttl_seconds=awake.remaining_life_seconds(now)):
                    raise_live_session_not_found(language)
    except LiveRefusedError as error:
        if error.code == "instance_busy":
            refused("instance_busy")
        raise
    await store.unregister_standby(session_id)
    await store.register_active(session_id, awake.expires_at)
    live_sessions_active.set(await store.count_active(now))
    live_sessions_standby.set(await store.count_standby(now))
    live_session_wakes_total.labels(
        provider=record.provider, reason=payload.reason, outcome="ok"
    ).inc()
    logger.info(
        "live_session_woken",
        session_id=session_id,
        reason=payload.reason,
        slept_seconds=int((now - (record.standby_since or now)).total_seconds()),
    )
    return LiveWakeResponse(
        credential=credential, expires_at=awake.expires_at, extensions=awake.extensions
    )


__all__ = ["enter_standby", "wake"]
