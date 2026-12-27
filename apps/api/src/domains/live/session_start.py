"""Opening a Live session after its discussion reservation has committed."""

from __future__ import annotations

import uuid
from contextlib import AsyncExitStack
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.core.constants import (
    LIVE_DELEGATION_TOOL_NAME,
    LIVE_DURATION_UNLIMITED,
    LIVE_SESSION_RUN_PREFIX,
    LIVE_TURN_TEXT_MAX_CHARS,
)
from src.core.conversation_execution import ExecutionRevoked, ReservedWork
from src.core.conversation_selection import ConversationSelection
from src.domains.connectors.models import Connector, ConnectorType
from src.domains.live.activity import phone_call_in_progress
from src.domains.live.agent_overlap import SetupRequest, context_read_ahead, prepared_setup
from src.domains.live.binding import opening_work
from src.domains.live.errors import (
    raise_live_device_wire_unsupported,
    raise_live_phone_call_in_progress,
    raise_live_session_closing,
    raise_live_session_in_progress,
    raise_live_session_not_found,
)
from src.domains.live.opening_clock import OpeningClock, OpeningOutcome, agent_phase
from src.domains.live.providers import (
    AudioTransport,
    LiveProvider,
    connector_provider,
    device_transport,
    served_audio_transport,
    setup_inputs_to_dict,
)
from src.domains.live.schemas import (
    LiveConnectorSettings,
    LiveModelCapabilitiesResponse,
    LiveRates,
    LiveSessionMode,
    LiveSessionStartResponse,
)
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.live.video import video_input_for
from src.domains.voice_sessions.expression import expression_of
from src.infrastructure.observability.metrics_live import live_mint_total, live_sessions_active
from src.infrastructure.streaming.live_binding import (
    live_session_closing,
    prepare_live_retirement,
)
from src.infrastructure.streaming.live_orphans import make_room_for_live

if TYPE_CHECKING:
    from src.domains.live.preferences import LivePreferences
    from src.domains.live.providers.protocol import LiveModelCapabilities, LiveSetupInputs
    from src.domains.live.schemas import LiveCredentialResponse
    from src.domains.live.service import LiveService
    from src.domains.users.models import User
    from src.domains.voice.expressive_cues import CueDialect

logger = structlog.get_logger(__name__)


def live_session_run_id(session_id: str) -> str:
    """The stable accounting key, separate from the LIA business discussion."""
    return f"{LIVE_SESSION_RUN_PREFIX}{session_id}"


def _device_audio_transport(
    connector: Connector,
    provider: LiveProvider,
    device_wires: tuple[str, ...] | None,
    requested: AudioTransport,
    *,
    language: str,
) -> AudioTransport:
    """The transport a device's key opens the chosen model on, or the refusal said.

    A firmware that declared its wires (design 2026-12-17) is served the first of its list the
    model runs on; one of before, its provider's OWN wire alone (the Fish Audio agents'
    LiveKit), never another the same connector opens (the Realtime API's socket). Either is
    refused before any vendor is asked, rather than handed a credential it cannot use.
    """
    if device_wires is not None:
        transport = device_transport(provider, device_wires)
        if transport is None:
            raise_live_device_wire_unsupported(language)
        return transport
    if provider is not connector_provider(ConnectorType(connector.connector_type)):
        raise_live_device_wire_unsupported(language)
    return requested


async def start_session(
    service: LiveService,
    user: User,
    *,
    language: str,
    timezone: str,
    display_name: str,
    mode: LiveSessionMode,
    audio_transport: AudioTransport,
    selection: ConversationSelection,
    provider_id: str | None = None,
    device_wires: tuple[str, ...] | None = None,
    external_grant_id: uuid.UUID | None = None,
) -> LiveSessionStartResponse:
    """Close a predecessor before reserving a new target and contacting its provider."""
    clock = OpeningClock("start")
    provider_label = "none"
    outcome: OpeningOutcome = "refused"
    try:
        with clock.phase("admit"):
            connector, provider, chosen, rates = await service._admit(
                user, mode, language=language, provider_id=provider_id
            )
            # A device's key opens a wire its firmware speaks, and no other.
            if external_grant_id is not None:
                audio_transport = _device_audio_transport(
                    connector, provider, device_wires, audio_transport, language=language
                )
            await service.db.commit()
        provider_label = provider.provider_id
        started = await _retire_and_open(
            service,
            user,
            clock,
            connector,
            provider,
            chosen,
            rates,
            language=language,
            timezone=timezone,
            display_name=display_name,
            mode=mode,
            audio_transport=audio_transport,
            selection=selection,
            external_grant_id=external_grant_id,
        )
        outcome = "ok"
        return started
    finally:
        clock.finish(provider=provider_label, mode=mode, outcome=outcome)


async def _retire_and_open(
    service: LiveService,
    user: User,
    clock: OpeningClock,
    connector: Connector,
    provider: LiveProvider,
    chosen: LiveConnectorSettings,
    rates: LiveRates | None,
    *,
    language: str,
    timezone: str,
    display_name: str,
    mode: LiveSessionMode,
    audio_transport: AudioTransport,
    selection: ConversationSelection,
    external_grant_id: uuid.UUID | None,
) -> LiveSessionStartResponse:
    """Retire what an earlier session left, reserve the target, then open on the provider."""
    with clock.phase("retire"):
        await prepare_live_retirement(user.id)
        # An awake slot a dead worker left taken is given back before this one is claimed.
        await make_room_for_live()
        previous = await (await service._store()).get(user.id)
        # A session whose end was asked keeps the slot until its words have been relayed:
        # nothing is left to end or to take, and « in progress » would send a page to an
        # end that answers « not found », a device to « already in a conversation ».
        if previous is not None and await live_session_closing(user.id):
            raise_live_session_closing(language)
        # One voice session at a time (owner rule 2026-12-16): an AWAKE session
        # refuses the start — the page offers to end it —, a sleeping one holds
        # no provider connection and is closed; a phone call in flight refuses too.
        # A device's key takes the slot (owner rule 2026-12-22): it has no page to
        # offer « end this session » on, so its start closes the session the account
        # holds, awake or asleep, wherever it runs — one it lost track of included.
        takes_the_slot = external_grant_id is not None
        if previous is not None and (
            (not previous.in_standby and not takes_the_slot)
            or not await service._supersede(user, previous, language=language)
        ):
            raise_live_session_in_progress(language)
        if await phone_call_in_progress(user.id):
            raise_live_phone_call_in_progress(language)
    session_id = uuid.uuid4().hex
    try:
        # The reservation spans the whole opening; only ENTERING it is the reserve phase.
        async with AsyncExitStack() as reservation:
            with clock.phase("reserve"):
                work = await reservation.enter_async_context(
                    opening_work(
                        service,
                        user,
                        selection,
                        session_id=session_id,
                        run_id=live_session_run_id(session_id),
                        language=language,
                    )
                )
            return await _open_session(
                service,
                user,
                connector,
                provider,
                chosen,
                rates,
                work,
                clock,
                session_id=session_id,
                language=language,
                timezone=timezone,
                display_name=display_name,
                mode=mode,
                audio_transport=audio_transport,
                external_grant_id=external_grant_id,
            )
    except ExecutionRevoked:
        # The reservation stopped being current while the provider was prepared — the
        # discussion reset, another opening retired it. The opening's work is already closed
        # (`opening_work`); the refusal is coded as every revoked request's (`session_work`),
        # never a bare 500.
        raise_live_session_not_found(language)


async def _open_session(
    service: LiveService,
    user: User,
    connector: Connector,
    provider: LiveProvider,
    chosen: LiveConnectorSettings,
    rates: LiveRates | None,
    work: ReservedWork,
    clock: OpeningClock,
    *,
    session_id: str,
    language: str,
    timezone: str,
    display_name: str,
    mode: LiveSessionMode,
    audio_transport: AudioTransport,
    external_grant_id: uuid.UUID | None,
) -> LiveSessionStartResponse:
    """All provider effects belong to the already admitted target and opening worker."""
    connector_type = ConnectorType(connector.connector_type)
    capabilities = provider.capabilities_of(chosen.model)
    prefs = service.connectors.preferences(user)
    now = datetime.now(UTC)
    # An unlimited cap (0) rolls by extension slices the client renews without
    # asking; a bounded one is the model's own. Either way the credential and
    # the record live to the cap, never for ever (a key with no TTL is never written).
    cap_minutes = chosen.session_max_minutes or settings.live_extension_minutes
    expires_at = now + timedelta(minutes=cap_minutes)
    # A direct mandate's context is read from here, beside everything below
    # (latency lot 2026-12-17): it needs neither the key nor the expression.
    async with context_read_ahead(user.id, mode, language=language, timezone=timezone) as context:
        with clock.phase("credential"):
            api_key = await service.connectors.api_key_of(user.id, connector_type)
            # The credential read ends before the vendor is asked (ADR-304).
            await service.db.commit()
        with agent_phase(clock, provider):
            cue_dialect = await service._expression_of(provider, api_key, chosen.model)
        # The mandate, and the person's agent prepared for THIS setup under the already
        # committed reservation — side by side for a direct session on an agent-bound
        # provider (latency lot 2026-12-16); both settle before anything is claimed.
        inputs = await prepared_setup(
            service,
            user,
            connector,
            provider,
            chosen,
            api_key,
            clock,
            SetupRequest(
                mode=mode,
                language=language,
                timezone=timezone,
                display_name=display_name,
                now=now,
                cue_dialect=cue_dialect,
                # The wire the browser asked for, where the provider speaks it; else its own.
                audio_transport=served_audio_transport(provider, audio_transport),
                context=context,
            ),
        )
    with clock.phase("claim"):
        record = LiveSessionRecord(
            session_id=session_id,
            user_id=user.id,
            provider=provider.provider_id,
            model=chosen.model,
            run_id=live_session_run_id(session_id),
            started_at=now,
            expires_at=expires_at,
            token=uuid.uuid4().hex,
            setup_inputs=setup_inputs_to_dict(inputs),
            unlimited_cap=chosen.session_max_minutes == LIVE_DURATION_UNLIMITED,
            mode=mode,
            lia_conversation_id=work.admission.target.id,
            lia_conversation_revision=work.admission.target.revision,
            lia_activity_id=work.admission.activity_id,
            external_grant_id=external_grant_id,
        )
        store = await service._store()
        ttl_seconds = record.remaining_life_seconds(now)
        if not await store.claim(record, ttl_seconds=ttl_seconds):
            raise_live_session_in_progress(language)
        # Claim, then check: a call dialled since the first check is seen here,
        # before any credential exists — whichever door claims second sees the first.
        if await phone_call_in_progress(user.id):
            await store.release(user.id, record.token)
            raise_live_phone_call_in_progress(language)

    async def _undo() -> None:
        await store.release(user.id, record.token)

    with clock.phase("mint"):
        credential = await service._mint(
            provider,
            api_key,
            inputs,
            expires_at=expires_at,
            holder=record.credential_holder,
            language=language,
            on_failure=_undo,
        )
    with clock.phase("finish"):
        return await _finish_opening(
            service,
            user,
            provider,
            chosen,
            rates,
            work,
            store,
            record,
            credential,
            inputs,
            cue_dialect=cue_dialect,
            capabilities=capabilities,
            prefs=prefs,
            mode=mode,
            now=now,
            language=language,
        )


async def _finish_opening(
    service: LiveService,
    user: User,
    provider: LiveProvider,
    chosen: LiveConnectorSettings,
    rates: LiveRates | None,
    work: ReservedWork,
    store: LiveSessionStore,
    record: LiveSessionRecord,
    credential: LiveCredentialResponse,
    inputs: LiveSetupInputs,
    *,
    mode: LiveSessionMode,
    cue_dialect: CueDialect,
    capabilities: LiveModelCapabilities,
    prefs: LivePreferences,
    now: datetime,
    language: str,
) -> LiveSessionStartResponse:
    """Keep the minted credential under the claim, count the session, answer the browser."""
    # Two starts of one account in the same second: the second superseded
    # this record while the credential was being minted. The slot is the
    # other tab's now — count nothing for this one and refuse it honestly.
    session_id = record.session_id
    expires_at = record.expires_at
    current = await store.get(user.id)
    kept = (
        await service._keep_nonce(store, provider, record, credential)
        if current is not None and current.token == record.token
        else None
    )
    if kept is None:
        live_mint_total.labels(provider=provider.provider_id, outcome="session_in_progress").inc()
        raise_live_session_in_progress(language)
    await store.register_active(session_id, expires_at)
    live_sessions_active.set(await store.count_active(now))
    logger.info(
        "live_session_minted", session_id=session_id, provider=provider.provider_id, mode=mode
    )
    return LiveSessionStartResponse(
        **credential.model_dump(),
        session_id=session_id,
        conversation_id=work.admission.target.id,
        conversation_revision=work.admission.target.revision,
        provider=provider.provider_id,
        model=chosen.model,
        run_id=record.run_id,
        mode=mode,
        expression=expression_of(cue_dialect),
        expires_at=expires_at,
        session_max_minutes=chosen.session_max_minutes,
        idle_timeout_seconds=chosen.idle_timeout_seconds,
        standby_max_seconds=settings.live_standby_max_seconds,
        preferences=prefs,
        capabilities=LiveModelCapabilitiesResponse(**asdict(capabilities)),
        delegation_tool_name=LIVE_DELEGATION_TOOL_NAME,
        tool_names=[
            str(tool["name"])
            for tool in (
                [inputs.tool_declaration]
                if inputs.tool_declaration is not None
                else inputs.direct_tools
            )
        ],
        delegation_timeout_seconds=settings.live_delegation_timeout_seconds,
        delegation_result_max_tokens=settings.live_delegation_result_max_tokens,
        turn_text_max_chars=LIVE_TURN_TEXT_MAX_CHARS,
        rates=rates,
        session_budget_eur=chosen.session_budget_eur,
        video=video_input_for(capabilities, rates),
    )
