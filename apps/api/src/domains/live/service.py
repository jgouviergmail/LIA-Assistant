"""The live session, server side (ADR-299): the connector, the credentials, the trace.

What this service does NOT do is the point: it executes no request. A
delegated request goes through the chat's own door from the browser; this
module only frappes the credentials, keeps the session record, archives the
voice-only exchanges and closes the books at the end.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    LIVE_DIRECT_TRANSCRIPT_MAX_ROWS,
    LIVE_TURN_TEXT_MAX_CHARS,
    REDIS_KEY_LIVE_MINT_PREFIX,
)
from src.core.conversation_publication import PinnedReservationPublication
from src.core.conversation_selection import ConversationSelection
from src.core.reservation_work import require_reserved_work
from src.domains.agents.api.archive_metadata import (
    build_live_turn_metadata,
)
from src.domains.connectors.models import (
    Connector,
    ConnectorType,
)
from src.domains.conversations.models import ConversationMessage
from src.domains.live.binding import quarantine_uncertain, session_work
from src.domains.live.connector_service import LiveConnectorService
from src.domains.live.errors import (
    raise_live_agent_not_ready,
    raise_live_connector_missing,
    raise_live_mint_rate_limited,
    raise_live_mode_unsupported,
    raise_live_model_unpriced,
    raise_live_provider_refused,
    raise_live_session_expired,
    raise_live_session_not_found,
    raise_live_session_standby,
)
from src.domains.live.offer_exchange import exchange_owned_offer
from src.domains.live.opening_clock import OpeningClock, OpeningOutcome, agent_phase
from src.domains.live.pricing import rates_for
from src.domains.live.providers import (
    AgentSyncing,
    CredentialHolder,
    LiveAgentNotReady,
    LiveProvider,
    LiveSetupInputs,
    live_provider_of,
    provider_by_id,
    setup_inputs_from_dict,
)
from src.domains.live.schemas import (
    LiveConnectorSettings,
    LiveCredentialResponse,
    LiveEndRequest,
    LiveEndResponse,
    LiveExtendResponse,
    LiveOfferRequest,
    LiveOfferResponse,
    LiveRates,
    LiveSessionMode,
    LiveSessionStartResponse,
    LiveStandbyRequest,
    LiveStandbyResponse,
    LiveToolCallRequest,
    LiveToolCallResponse,
    LiveTurnRequest,
    LiveTurnResponse,
    LiveWakeRequest,
    LiveWakeResponse,
)
from src.domains.live.session_end import end_session
from src.domains.live.session_start import live_session_run_id as live_session_run_id
from src.domains.live.session_start import start_session
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.live.standby import enter_standby, wake
from src.domains.live.tool_door import run_session_tool
from src.domains.users.models import User
from src.domains.voice.expressive_cues import (
    NO_CUES,
    CueDialect,
    dialect_named,
    strip_transcript_cues,
)
from src.domains.voice_sessions.expression import expression_of, invented_cues
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.observability.metrics_live import (
    live_mint_total,
    live_session_extensions_total,
    live_turns_archived_total,
    live_voice_cues_invented_total,
    live_voice_cues_per_turn,
)
from src.infrastructure.rate_limiting.redis_limiter import RedisRateLimiter, get_rate_limiter
from src.infrastructure.streaming.reservation_work import require_live_work

logger = structlog.get_logger(__name__)


class LiveService:
    """The session lifecycle: claim, credentials, offer, extension, trace, closing.

    The connectors, the catalogue, the samples and the reflexes are
    `LiveConnectorService`'s, composed here and never re-implemented.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.connectors = LiveConnectorService(db)

    # -- thin doors the tests replace ------------------------------------------------

    async def _store(self) -> LiveSessionStore:
        return LiveSessionStore(await get_redis_cache())

    async def _limiter(self) -> RedisRateLimiter:
        return await get_rate_limiter()

    async def _personality_of(self, user_id: uuid.UUID) -> str:
        from src.domains.personalities.service import PersonalityService

        try:
            return str(await PersonalityService(self.db).get_prompt_instruction_for_user(user_id))
        except Exception as exc:  # noqa: BLE001 - a personality is colour, never a gate
            logger.warning("live_personality_unreadable", error_type=type(exc).__name__)
            return ""

    async def _inner_state_of(self, user_id: uuid.UUID, timezone: str) -> str:
        """LIA's inner state for the mandate — the psyche engine's own block, or "".

        The block is the one every secondary generation point carries (the
        reminders, the proactive messages, the spoken comments); it answers
        "" when the engine is off for the instance or the person, and on any
        failure — colour, never a gate (owner question 5, 2026-09-19).
        """
        from src.domains.psyche.service import build_psyche_prompt_block

        return await build_psyche_prompt_block(user_id=user_id, user_timezone=timezone)

    @staticmethod
    async def _expression_of(provider: LiveProvider, api_key: str, model: str) -> CueDialect:
        """What the session's engine performs — words alone when it cannot be read (ADR-373).

        A cue LIA cannot prove the engine performs is never offered, and a read
        that fails never refuses a start: the session then speaks in words.
        """
        try:
            return await provider.expression_dialect(api_key, model)
        except Exception as exc:  # noqa: BLE001 - expression is colour, never a gate
            logger.warning("live_expression_unreadable", error_type=type(exc).__name__)
            return NO_CUES

    async def _archive(
        self,
        *,
        conversation_id: uuid.UUID | PinnedReservationPublication,
        role: str,
        content: str,
        metadata: dict[str, Any],
    ) -> ConversationMessage:
        from src.domains.conversations.service import ConversationService

        return await ConversationService().archive_message(
            conversation_id, role, content, metadata, self.db
        )

    # -- connector -------------------------------------------------------------------

    # -- session ---------------------------------------------------------------------

    async def _sync_agent(
        self,
        provider: LiveProvider,
        connector: Connector,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        language: str,
    ) -> None:
        """Let an agent-bound provider prepare the person's agent; keep what it holds on the connector.

        A failure here — lost in transit or cancelled included — is never quarantined:
        the preparation is idempotent (the next one re-reads the agent and repairs its
        tools) and precedes any credential, so no session nor anything billable can
        exist at the vendor. Retaining the opening would only block the account's Live
        until a restart (measured in dev 2026-12-16).
        """
        if not isinstance(provider, AgentSyncing):
            return
        await self.db.commit()
        await require_live_work()
        try:
            synced = await provider.sync_agent(
                api_key, dict(connector.connector_metadata or {}), inputs
            )
        except LiveAgentNotReady as exc:
            # A KNOWN refusal: the provider wrote nothing, and the person is
            # told what to settle on its portal (ADR-393).
            live_mint_total.labels(provider=provider.provider_id, outcome="agent_not_ready").inc()
            logger.info("live_agent_not_ready", provider=provider.provider_id, reason=exc.reason)
            raise_live_agent_not_ready(language, exc.reason)
        except Exception as exc:
            live_mint_total.labels(provider=provider.provider_id, outcome="provider_error").inc()
            logger.warning("live_agent_sync_failed", error_type=type(exc).__name__)
            raise_live_provider_refused(language, type(exc).__name__)
        if synced != (connector.connector_metadata or {}):
            connector.connector_metadata = synced  # a NEW dict: the JSONB rule
            self.db.add(connector)
            await self.db.commit()

    async def _mint(
        self,
        provider: LiveProvider,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        expires_at: datetime,
        holder: CredentialHolder,
        language: str,
        on_failure: Callable[[], Awaitable[None]],
    ) -> LiveCredentialResponse:
        connect_deadline_at = datetime.now(UTC) + timedelta(
            seconds=settings.live_connect_window_seconds
        )
        await self.db.commit()
        await require_live_work()
        try:
            credential = await provider.mint(
                api_key,
                inputs,
                expires_at=expires_at,
                connect_deadline_at=connect_deadline_at,
                holder=holder,
            )
        except asyncio.CancelledError as exc:
            await quarantine_uncertain(exc)
            raise
        except Exception as exc:
            await quarantine_uncertain(exc)
            await on_failure()
            live_mint_total.labels(provider=provider.provider_id, outcome="provider_error").inc()
            logger.warning("live_mint_failed", error_type=type(exc).__name__)
            raise_live_provider_refused(language, type(exc).__name__)
        live_mint_total.labels(provider=provider.provider_id, outcome="ok").inc()
        return LiveCredentialResponse(
            credential=credential.name,
            credential_expires_at=credential.expires_at,
            connect_deadline_at=credential.connect_deadline_at,
            connection=provider.connection,
            # An offer connection's setup is posted by the API in the exchange; the
            # browser replays nothing and is handed nothing.
            setup=provider.build_setup(inputs) if provider.connection == "token" else {},
            audio_transport=(
                "webrtc" if provider.connection == "offer" else inputs.audio_transport
            ),
        )

    @staticmethod
    async def _keep_nonce(
        store: LiveSessionStore,
        provider: LiveProvider,
        record: LiveSessionRecord,
        minted: LiveCredentialResponse,
    ) -> LiveSessionRecord | None:
        """For an ``offer`` connection, write the minted nonce on the record under its claim.

        Returns:
            The record as it now reads, or None when the claim was lost meanwhile.
        """
        if provider.connection != "offer":
            return record
        nonced = replace(record, nonce=minted.credential, nonce_until=minted.connect_deadline_at)
        if not await store.rewrite(nonced, now=datetime.now(UTC)):
            return None
        return replace(nonced, record_revision=nonced.record_revision + 1)

    async def _admit(
        self,
        user: User,
        mode: LiveSessionMode,
        *,
        language: str,
        require_tools: bool = True,
        provider_id: str | None = None,
    ) -> tuple[Connector, LiveProvider, LiveConnectorSettings, LiveRates | None]:
        """The refusals of a start, in order: no connector, rate limit, no tariff, no such mode.

        Args:
            user: The account.
            mode: The session's mode.
            language: The refusals' language.
            require_tools: Whether a direct session needs the model's direct tools.
            provider_id: The provider a device named (spec 2026-12-15 § 5.2): its connector,
                whatever the account's choice; None keeps the account's choice.

        Returns:
            The connector, its provider, the chosen settings and the model's
            rates — None on a vendor-billed provider, which the platform
            prices nothing of.
        """
        connector = (
            await self.connectors.chosen_connector(user)
            if provider_id is None
            else await self.connectors.active_connector_of(user.id, provider_id)
        )
        if connector is None:
            live_mint_total.labels(provider="none", outcome="connector_missing").inc()
            raise_live_connector_missing(language)
        chosen = self.connectors.connector_settings(connector)
        provider = live_provider_of(ConnectorType(connector.connector_type), chosen.model)
        await self.db.commit()
        if await self._rate_limited(user.id):
            live_mint_total.labels(provider=provider.provider_id, outcome="rate_limited").inc()
            raise_live_mint_rate_limited(language)
        # A tariff-billed model with no tariff is not offered and does not
        # start (owner rule 2026-09-19): the meter it feeds would have nothing
        # to multiply by. A vendor-billed provider's session (an ElevenLabs
        # agent) starts with no rates: the platform prices nothing of it, the
        # vendor states its bill at the end.
        rates = rates_for(chosen.model) if provider.billing == "tariff" else None
        if provider.billing == "tariff" and rates is None:
            live_mint_total.labels(provider=provider.provider_id, outcome="model_unpriced").inc()
            raise_live_model_unpriced(language, chosen.model)
        if (
            require_tools
            and mode == "direct"
            and not provider.capabilities_of(chosen.model).direct_tools
        ):
            live_mint_total.labels(provider=provider.provider_id, outcome="mode_unsupported").inc()
            raise_live_mode_unsupported(language)
        return connector, provider, chosen, rates

    async def _rate_limited(self, user_id: uuid.UUID) -> bool:
        limiter = await self._limiter()
        allowed = await limiter.acquire(
            key=f"{REDIS_KEY_LIVE_MINT_PREFIX}{user_id}",
            max_calls=settings.live_mint_rate_limit_max_calls,
            window_seconds=settings.live_mint_rate_limit_window_seconds,
        )
        return not allowed

    async def start(
        self,
        user: User,
        *,
        language: str,
        timezone: str,
        display_name: str,
        mode: LiveSessionMode = "delegated",
        audio_transport: Literal["websocket", "webrtc"] = "websocket",
        selection: ConversationSelection | None = None,
        provider_id: str | None = None,
        device_wires: tuple[str, ...] | None = None,
        external_grant_id: uuid.UUID | None = None,
    ) -> LiveSessionStartResponse:
        """Pin the target before setup, through the common Live opening protocol.

        ``provider_id`` opens on that provider's connector, whatever the account's choice;
        ``device_wires`` are the wires a device's firmware speaks, in its order (design
        2026-12-17); ``external_grant_id`` names the Audio Direct key that opens the session,
        which alone drives it afterwards (spec 2026-12-15 § 5.3). All are None for the browser.
        """
        return await start_session(
            self,
            user,
            language=language,
            timezone=timezone,
            display_name=display_name,
            mode=mode,
            audio_transport=audio_transport,
            selection=selection or ConversationSelection(),
            provider_id=provider_id,
            device_wires=device_wires,
            external_grant_id=external_grant_id,
        )

    async def run_tool(
        self,
        user: User,
        session_id: str,
        payload: LiveToolCallRequest,
        *,
        language: str,
        timezone: str,
        display_name: str,
    ) -> LiveToolCallResponse:
        """Run one lookup the voice asked for on a DIRECT session (ADR-300 wave 4).

        The record must be the person's; the rest is ``tool_door.run_session_tool``.
        """
        async with session_work(self, user, session_id, language=language):
            record = await self._awake_record(user, session_id, language=language)
            return await run_session_tool(
                record,
                await self._store(),
                user,
                payload,
                language=language,
                timezone=timezone,
                display_name=display_name,
            )

    async def _owned_record(
        self,
        user: User,
        session_id: str,
        *,
        language: str,
        purpose: Literal["ordinary", "training"] = "ordinary",
    ) -> LiveSessionRecord:
        store = await self._store()
        record = await store.get(user.id)
        if record is None or record.session_id != session_id or record.purpose != purpose:
            raise_live_session_not_found(language)
        return record

    async def _awake_record(
        self, user: User, session_id: str, *, language: str
    ) -> LiveSessionRecord:
        """The person's session, awake: asleep, only a wake opens a connection (ADR-329)."""
        record = await self._owned_record(user, session_id, language=language)
        if record.in_standby:
            raise_live_session_standby(language)
        return record

    async def require_key_session(
        self, user: User, session_id: str, grant_id: uuid.UUID, *, language: str
    ) -> None:
        """A session an Audio Direct key drives is one that key opened (spec 2026-12-15 § 5.3).

        Args:
            user: The key's account.
            session_id: The session the device names.
            grant_id: The key the device calls with.
            language: The refusal's language.

        Raises:
            LiveRefusedError: 404 ``session_not_found`` for another session, a browser's
                session, or one another key opened.
        """
        record = await self._owned_record(user, session_id, language=language)
        if record.external_grant_id != grant_id:
            raise_live_session_not_found(language)

    async def standby(
        self, user: User, session_id: str, payload: LiveStandbyRequest, *, language: str
    ) -> LiveStandbyResponse:
        """Put the session to sleep (ADR-329) — ``standby.enter_standby``."""
        async with session_work(self, user, session_id, language=language):
            return await enter_standby(self, user, session_id, payload, language=language)

    async def wake(
        self,
        user: User,
        session_id: str,
        payload: LiveWakeRequest,
        *,
        language: str,
        timezone: str,
        display_name: str,
    ) -> LiveWakeResponse:
        """Wake a sleeping session (ADR-329) — ``standby.wake``."""
        async with session_work(self, user, session_id, language=language):
            return await wake(
                self,
                user,
                session_id,
                payload,
                language=language,
                timezone=timezone,
                display_name=display_name,
            )

    async def renew_credential(
        self, user: User, session_id: str, *, language: str
    ) -> LiveCredentialResponse:
        """A fresh credential for a RECONNECTION of the same session (same setup).

        Measured 2026-09-18: a ``uses: 1`` credential cannot reopen its session;
        a fresh one with the resumption handle can. The session's expiry does
        not move — the credential expires with the session it belongs to.
        """
        async with session_work(self, user, session_id, language=language):
            record = await self._awake_record(user, session_id, language=language)
            if await self._rate_limited(user.id):
                live_mint_total.labels(provider=record.provider, outcome="rate_limited").inc()
                raise_live_mint_rate_limited(language)
            return await self._remint(user, record, language=language)

    async def _remint(
        self, user: User, record: LiveSessionRecord, *, language: str
    ) -> LiveCredentialResponse:
        """A fresh credential for the SAME record, minted to the record's own expiry.

        On the SESSION's provider (the record's), never the account's current
        choice: a switch made mid-session must not reconnect elsewhere. An
        agent-bound provider prepares the person's agent first, for the
        session's own setup (owner decision 2026-11-11): a reconnection opens a
        new conversation on the agent, which must find its tools exact like the
        start and the wake did — a refusal refuses the reconnection.
        """

        async def _nothing() -> None:
            return None

        clock = OpeningClock("reconnect")
        outcome: OpeningOutcome = "refused"
        try:
            with clock.phase("credential"):
                connector = await self.connectors.connector_of(
                    user, record.provider, language=language
                )
                connector_type = ConnectorType(connector.connector_type)
                inputs = setup_inputs_from_dict(record.setup_inputs)
                provider = live_provider_of(connector_type, inputs.model)
                api_key = await self.connectors.api_key_of(user.id, connector_type)
                await self.db.commit()
            with agent_phase(clock, provider):
                await self._sync_agent(provider, connector, api_key, inputs, language=language)
            with clock.phase("mint"):
                minted = await self._mint(
                    provider,
                    api_key,
                    inputs,
                    expires_at=record.expires_at,
                    holder=record.credential_holder,
                    language=language,
                    on_failure=_nothing,
                )
            with clock.phase("finish"):
                if await self._keep_nonce(await self._store(), provider, record, minted) is None:
                    # The claim went to a successor while the credential was minted.
                    raise_live_session_not_found(language)
            outcome = "ok"
            return minted
        finally:
            clock.finish(provider=record.provider, mode=record.mode, outcome=outcome)

    async def exchange_offer(
        self, user: User, session_id: str, payload: LiveOfferRequest, *, language: str
    ) -> LiveOfferResponse:
        """Exchange the browser's SDP offer on the person's key — once per credential.

        The nonce is consumed BEFORE the exchange: a refused exchange burns it,
        and the browser asks for a fresh credential to try again (« one
        credential opens one connection », on both providers).
        """
        clock = OpeningClock("offer")
        provider_label, mode_label = "none", "none"
        outcome: OpeningOutcome = "refused"
        try:
            async with session_work(self, user, session_id, language=language):
                with clock.phase("credential"):
                    record = await self._awake_record(user, session_id, language=language)
                    provider_label, mode_label = record.provider, record.mode
                    connector = await self.connectors.connector_of(
                        user, record.provider, language=language
                    )
                    provider = live_provider_of(
                        ConnectorType(connector.connector_type),
                        str(record.setup_inputs.get("model", "")),
                    )
                    api_key = await self.connectors.api_key_of(
                        user.id, ConnectorType(connector.connector_type)
                    )
                with clock.phase("offer_exchange"):
                    answer = await exchange_owned_offer(
                        self.db,
                        await self._store(),
                        record,
                        provider,
                        api_key,
                        setup_inputs_from_dict(record.setup_inputs),
                        payload,
                        language=language,
                    )
            outcome = "ok"
            return answer
        finally:
            clock.finish(provider=provider_label, mode=mode_label, outcome=outcome)

    async def extend(self, user: User, session_id: str, *, language: str) -> LiveExtendResponse:
        """Prolong the session by the published extension, on the person's explicit word.

        The cap moves from its CURRENT value (« ten more minutes » means ten),
        unlimited times, each explicit (owner decision 2026-09-19) — except on
        a model whose cap is « no limit », where the client renews the slice
        in silence and the renewal is counted as ROLLING, never as the
        person's extension. Measured
        the same day: Gemini closes an OPEN connection at its credential's
        expiry (1011 « auth token has expired »), so on a ``token`` connection
        a fresh credential is minted to the new cap and handed back for an
        immediate reconnection on the resumption handle. A WebRTC
        connection (GPT-Live or ElevenLabs) holds no expiring credential — the
        session outlives the cap on its own — so nothing is minted and the
        browser keeps its connection (measured 2026-09-19: a reconnection
        there would be a NEW provider session, its context lost).
        """
        async with session_work(self, user, session_id, language=language):
            record = await self._owned_record(user, session_id, language=language)
            model = str(record.setup_inputs.get("model", ""))
            provider = provider_by_id(record.provider, model)
            reconnects = (
                provider is not None
                and provider.connection == "token"
                # A model that cannot resume would open a NEW conversation: its
                # token outlives any cap (Fish Realtime), nothing reconnects.
                and provider.capabilities_of(model).resumes
                and record.setup_inputs.get("audio_transport") != "webrtc"
                # Asleep there is no connection to reconnect (ADR-329).
                and not record.in_standby
            )
            now = datetime.now(UTC)
            if now >= record.expires_at:
                raise_live_session_expired(language)
            if reconnects and await self._rate_limited(user.id):
                live_mint_total.labels(provider=record.provider, outcome="rate_limited").inc()
                raise_live_mint_rate_limited(language)
            extended = replace(
                record,
                expires_at=record.expires_at + timedelta(minutes=settings.live_extension_minutes),
                extensions=record.extensions + (0 if record.unlimited_cap else 1),
            )
            ttl_seconds = extended.life_seconds(
                now, standby_max_seconds=settings.live_standby_max_seconds
            )
            store = await self._store()
            if not await store.extend(extended, ttl_seconds=ttl_seconds):
                # The claim is a successor's: this session is over for this tab.
                raise_live_session_not_found(language)
            extended = replace(extended, record_revision=extended.record_revision + 1)
            if not extended.in_standby:
                await store.register_active(session_id, extended.expires_at)
            credential = (
                await self._remint(user, extended, language=language) if reconnects else None
            )
            live_session_extensions_total.labels(
                provider=record.provider, kind="rolling" if record.unlimited_cap else "explicit"
            ).inc()
            logger.info(
                "live_session_extended",
                session_id=session_id,
                extensions=extended.extensions,
                expires_at=extended.expires_at.isoformat(),
            )
            return LiveExtendResponse(
                expires_at=extended.expires_at,
                extensions=extended.extensions,
                credential=credential,
            )

    # -- trace -----------------------------------------------------------------------

    async def archive_turn(
        self, user: User, session_id: str, payload: LiveTurnRequest, *, language: str
    ) -> LiveTurnResponse:
        """Archive a voice-only exchange, one row per role, at once (spec A7).

        A DIRECT session archives nothing turn by turn (ADR-300 wave 4): its
        exchanges are KEPT in its record and become, at its end, the message
        the person would have typed (ADR-301) — so the same door accumulates
        them, and answers no row ids.
        """
        async with session_work(self, user, session_id, language=language):
            record = await self._awake_record(user, session_id, language=language)
            payload = payload.model_copy(
                update={"assistant_text": _as_heard(record, payload.assistant_text)}
            )
            if record.mode == "direct":
                # ADR-301: kept in the record until the end, when the exchanges
                # become the person's own turn — never archived one by one.
                kept = await (await self._store()).append_turns(
                    record,
                    [
                        (role, text.strip()[:LIVE_TURN_TEXT_MAX_CHARS])
                        for role, text in (
                            ("user", payload.user_text),
                            ("assistant", payload.assistant_text),
                        )
                        if text and text.strip()
                    ],
                    ttl_seconds=record.remaining_life_seconds(datetime.now(UTC)),
                    max_rows=LIVE_DIRECT_TRANSCRIPT_MAX_ROWS,
                )
                logger.debug("live_direct_turn_kept", session_id=session_id, rows=kept)
                return LiveTurnResponse(user_message_id=None, assistant_message_id=None)
            conversation_id = PinnedReservationPublication(require_reserved_work())
            ids: dict[str, uuid.UUID | None] = {"user": None, "assistant": None}
            for role, text in (("user", payload.user_text), ("assistant", payload.assistant_text)):
                if not text or not text.strip():
                    continue
                row = await self._archive(
                    conversation_id=conversation_id,
                    role=role,
                    content=text.strip()[:LIVE_TURN_TEXT_MAX_CHARS],
                    metadata=build_live_turn_metadata(
                        run_id=record.run_id,
                        live_session_id=session_id,
                        started_at=payload.started_at,
                        ended_at=payload.ended_at,
                    ),
                )
                ids[role] = row.id
                live_turns_archived_total.labels(role=role).inc()
            await self.db.commit()
            return LiveTurnResponse(
                user_message_id=ids["user"], assistant_message_id=ids["assistant"]
            )

    async def _supersede(self, user: User, previous: LiveSessionRecord, *, language: str) -> bool:
        """Close a same-account session a new start replaces; False when it could not."""
        try:
            await self.end(
                user, previous.session_id, LiveEndRequest(outcome="superseded"), language=language
            )
        except Exception as exc:  # noqa: BLE001 - the new session is then refused honestly
            logger.warning("live_session_supersede_failed", error_type=type(exc).__name__)
            return False
        logger.info("live_session_superseded", session_id=previous.session_id)
        return True

    async def end_current(self, user: User, *, language: str) -> LiveEndResponse:
        """End the session the account holds, wherever it runs — the person's own act.

        One voice session at a time (owner rule 2026-12-16): a start refused by
        a session another tab or device holds offers « end this session »; the
        refused page does not know that session's id, so this door reads it from
        the account's record. Its open page is told at once (``session_end``).
        """
        record = await (await self._store()).get(user.id)
        if record is None:
            raise_live_session_not_found(language)
        return await self.end(
            user, record.session_id, LiveEndRequest(outcome="ended"), language=language
        )

    async def end(
        self, user: User, session_id: str, payload: LiveEndRequest, *, language: str
    ) -> LiveEndResponse:
        """Close the books, then free the slot — ``session_end.end_session``."""
        async with session_work(self, user, session_id, language=language, closing=True):
            return await end_session(self, user, session_id, payload, language=language)


def _as_heard(record: LiveSessionRecord, text: str | None) -> str | None:
    """The voice's turn as the person heard it; a ``cues`` session's tags counted (ADR-373).

    Both modes pass here, so the archive AND a direct session's relayed words are
    clean; a ``prose`` session's text is kept as transcribed — a bracket there
    is words.
    """
    if not text:
        return text
    dialect = dialect_named(setup_inputs_from_dict(record.setup_inputs).cue_dialect)
    if expression_of(dialect) != "cues":
        return text
    heard, tags = strip_transcript_cues(text)
    live_voice_cues_per_turn.observe(len(tags))
    invented = invented_cues(tags, dialect)
    if invented:
        live_voice_cues_invented_total.inc(invented)
    return heard


__all__ = ["LiveService", "live_session_run_id"]
