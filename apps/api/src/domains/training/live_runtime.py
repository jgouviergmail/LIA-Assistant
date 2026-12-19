"""Private rehearsal opens the existing native Live owner and provider transport."""

import asyncio
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from src.core.config import settings
from src.core.constants import TRAINING_MESSAGE_MAX_CHARS
from src.core.conversation_execution import TrainingLiveTarget
from src.domains.connectors.models import ConnectorType
from src.domains.live.activity import phone_call_in_progress
from src.domains.live.binding import training_opening_work
from src.domains.live.errors import (
    raise_live_phone_call_in_progress,
    raise_live_session_in_progress,
)
from src.domains.live.providers import IsolatedAgents, served_audio_transport
from src.domains.live.schemas import LiveConnectorSettings, LiveModelCapabilitiesResponse
from src.domains.live.service import LiveService
from src.domains.live.session_start import live_session_run_id
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.training.active_context import read_active_context
from src.domains.training.language_live import remaining_duration
from src.domains.training.language_schemas import ImmersionProfile
from src.domains.training.live_agent import prepare_rehearsal_agent
from src.domains.training.live_inputs import input_digest, opening_signal, private_inputs
from src.domains.training.live_offers import require_voice_offer
from src.domains.training.live_schemas import TrainingLiveConnection, TrainingLiveStart
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.live_voice import spoken_setup
from src.domains.users.models import User
from src.domains.voice.expressive_cues import dialect_named
from src.domains.voice_sessions.expression import expression_of
from src.infrastructure.cache.pricing_cache import get_cached_usd_eur_rate
from src.infrastructure.observability.metrics_live import live_sessions_active
from src.infrastructure.streaming.live_binding import prepare_live_retirement
from src.infrastructure.streaming.live_orphans import make_room_for_live
from src.infrastructure.streaming.reservation_work import require_live_work


async def _connection_deadline(
    service: LiveService,
    owner: UUID,
    attempt: UUID,
    deadline: datetime,
    now: datetime,
    chosen: LiveConnectorSettings,
    profile: ImmersionProfile | None,
) -> datetime:
    """Bound an opening by its session's deadline and, for a language, its voice time left."""
    expires = min(
        deadline,
        now + timedelta(minutes=chosen.session_max_minutes or settings.live_extension_minutes),
    )
    if profile is not None:
        expires = min(expires, now + await remaining_duration(service.db, owner, attempt))
    return expires


async def _free_voice_slot(service: LiveService, user: User, *, language: str) -> LiveSessionStore:
    """Reconcile what earlier sessions left, then refuse a rehearsal beside another voice session.

    The reconciliation every Live start runs: work dead workers left is freed, a
    closed session's record released, an empty orphan retired; then an awake slot a
    dead worker left taken is given back (ADR-378 amendment 2026-12-04). One voice
    session at a time (owner rule 2026-12-16): a rehearsal is one too, so a session
    of the account or a phone call in flight refuses it.

    Returns:
        The session store, free of the account's session.
    """
    await prepare_live_retirement(user.id)
    await make_room_for_live()
    store = await service._store()
    if await store.get(user.id) is not None:
        raise_live_session_in_progress(language)
    if await phone_call_in_progress(user.id):
        raise_live_phone_call_in_progress(language)
    return store


async def _claim_voice_slot(
    store: LiveSessionStore, record: LiveSessionRecord, *, now: datetime, language: str
) -> None:
    """Claim the account's one voice session for the rehearsal, then look for a call again.

    Claim, then check (owner rule 2026-12-16): a call dialled since the first
    check is seen here, before any credential exists — whichever door claims
    second sees the first.

    Raises:
        LiveRefusedError: ``session_in_progress`` when the slot is taken,
            ``phone_call_in_progress`` — the claim released — when a call is in flight.
    """
    if not await store.claim(record, ttl_seconds=record.remaining_life_seconds(now)):
        raise_live_session_in_progress(language)
    if await phone_call_in_progress(record.user_id):
        await store.release(record.user_id, record.token)
        raise_live_phone_call_in_progress(language)


async def open_connection(
    service: LiveService,
    user: User,
    attempt: UUID,
    request: TrainingLiveStart,
    *,
    language: str,
) -> TrainingLiveConnection:
    """One explicit start uses only selected private context and the person's native Live key.

    Each provider uses the same admission, private context and native transport.
    No ordinary context renderer, agent synchronization, transcript store,
    archive or graph is reachable here.
    """
    connector, provider, chosen, rates = await service._admit(
        user, "direct", language=language, require_tools=False
    )
    transport = served_audio_transport(provider, request.audio_transport)
    require_voice_offer(provider)
    await service.db.commit()
    store = await _free_voice_slot(service, user, language=language)
    session_id = request.command_id.hex
    run_id = live_session_run_id(session_id)
    async with training_opening_work(
        service,
        user,
        attempt,
        request.revision,
        session_id=session_id,
        run_id=run_id,
        language=language,
    ) as work:
        target = work.admission.destination
        if not isinstance(target, TrainingLiveTarget):
            raise ValueError("Private Live requires a training destination")
        async with consultation_collector(run_id):
            authority, row, _, content = await read_active_context(
                service.db, user.id, attempt, live=True, record_read=True
            )
        now = authority.now
        profile = content.preparation.immersion
        expires = await _connection_deadline(
            service, user.id, attempt, row.expires_at, now, chosen, profile
        )
        prefs = service.connectors.preferences(user)
        inputs = replace(
            await asyncio.to_thread(
                private_inputs, chosen, prefs, content, target.feature, language
            ),
            audio_transport=transport,
        )
        api_key = await service.connectors.api_key_of(
            user.id, ConnectorType(connector.connector_type)
        )
        await service.db.commit()
        # A language session speaks in a voice of the practised language and of
        # the character it plays: the person's everyday voice carries the accent
        # of its own language, and one gender.
        inputs, spoken = await spoken_setup(provider, api_key, inputs, content)
        # An agent-bound provider rehearses on an empty agent of its own; the
        # offer already refused one that cannot build it (``require_voice_offer``).
        if isinstance(provider, IsolatedAgents):
            inputs = await prepare_rehearsal_agent(
                service.db,
                connector,
                provider,
                api_key,
                inputs,
                provider_id=provider.provider_id,
                language=language,
                target=profile.language if profile else None,
                voice=spoken.voice,
            )
        record = LiveSessionRecord(
            session_id=session_id,
            user_id=user.id,
            provider=provider.provider_id,
            model=inputs.model,
            run_id=run_id,
            started_at=now,
            expires_at=expires,
            token=uuid4().hex,
            mode="direct",
            purpose="training",
            training=target,
            training_setup_digest=input_digest(inputs),
            lia_activity_id=work.admission.activity_id,
        )
        await _claim_voice_slot(store, record, now=now, language=language)

        async def undo() -> None:
            await store.release(user.id, record.token)

        credential = await service._mint(
            provider,
            api_key,
            inputs,
            expires_at=expires,
            holder=record.credential_holder,
            language=language,
            on_failure=undo,
        )
        # A source/account/switch may have changed while the vendor answered.
        await require_live_work()
        current = await store.get(user.id)
        if current is None or current.token != record.token:
            raise_live_session_in_progress(language)
        if await service._keep_nonce(store, provider, record, credential) is None:
            raise_live_session_in_progress(language)
        exchange_rate = get_cached_usd_eur_rate()
        service.db.add(
            TrainingLiveUsage(
                id=request.command_id,
                user_id=user.id,
                attempt_id=attempt,
                generation=target.generation,
                provider=provider.provider_id,
                model=inputs.model,
                rates=rates.model_dump(mode="json") if rates is not None else None,
                usd_eur_rate=Decimal(str(exchange_rate)),
            )
        )
        await service.db.commit()
        await store.register_active(session_id, expires)
        live_sessions_active.set(await store.count_active(now))
        return TrainingLiveConnection(
            **credential.model_dump(),
            session_id=session_id,
            attempt_id=attempt,
            opening_text=opening_signal(content, target.generation),
            partner_voice_native=spoken.native,
            revision=target.revision,
            generation=target.generation,
            provider=provider.provider_id,
            model=chosen.model,
            run_id=run_id,
            mode="direct",
            expression=expression_of(dialect_named(inputs.cue_dialect)),
            usd_eur_rate=exchange_rate,
            expires_at=expires,
            session_max_minutes=chosen.session_max_minutes or settings.live_extension_minutes,
            idle_timeout_seconds=chosen.idle_timeout_seconds,
            standby_max_seconds=0,
            preferences=prefs,
            capabilities=LiveModelCapabilitiesResponse(
                **asdict(provider.capabilities_of(chosen.model))
            ),
            delegation_tool_name="",
            tool_names=[],
            delegation_timeout_seconds=0,
            delegation_result_max_tokens=0,
            turn_text_max_chars=TRAINING_MESSAGE_MAX_CHARS,
            rates=rates,
            session_budget_eur=chosen.session_budget_eur,
        )
