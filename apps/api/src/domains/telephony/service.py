"""Telephony call orchestration — ``TelephonyService.initiate_call`` (spec P3.4).

Called by ``execute_phone_call_draft`` once the user confirms the PHONE_CALL
draft. Every dial kind freshly checks the platform capability before reading
the active connector, enforces one active call per user (F12 partial unique
index, atomic), pre-fetches free/busy, creates the
``dialing`` row with the callee number encrypted, then dials via the user's
vendor agent and persists the conversation id for webhook reconciliation.

Which vendor phones is the connector's (``vendors``), and everything the vendor
is asked goes through its seam (``vendor.TelephonyVendor``, ADR-393): this
module decides — one active call, the mandate, the tool state a call needs,
what a refusal means — and names no vendor.

Vendor call costs are the user's own (D-9): nothing here is metered to money.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, Literal
from uuid import UUID

import httpx
import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.conversation_source import current_origin
from src.core.security import encrypt_data
from src.core.time_utils import format_datetime_for_display
from src.core.user_display import resolve_user_display_name
from src.core.vendor_refusal import VOICE_VENDOR_FAILURES, VoiceVendorRefusal
from src.domains.connectors.service import ConnectorService
from src.domains.feature_switches.admission import require_capabilities_fresh_owned
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.personalities.service import PersonalityService
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.shared.voice_exclusivity import (
    close_sleeping_live_session,
    live_session_awake,
)
from src.domains.telephony.agent_prompt import build_agent_config
from src.domains.telephony.availability import AvailabilityRead, build_availability
from src.domains.telephony.connector import TelephonyConnectorService
from src.domains.telephony.live_tools import (
    LIVE_TOOLS_ATTACHED_KEY,
    LiveToolBinding,
    attach_live_tools,
)
from src.domains.telephony.mandates import (
    MandateInputs,
    append_owner_portrait,
    build_override,
    mandate_for,
    third_party_manner,
)
from src.domains.telephony.models import CallKind, PhoneCall, PhoneCallStatus
from src.domains.telephony.repository import TelephonyRepository
from src.domains.telephony.vendor import (
    AgentNotReady,
    AgentNotReadyReason,
    AgentState,
    DialRequest,
    PhoneLine,
    TelephonyVendor,
    phone_line_of,
)
from src.domains.telephony.vendors import VendorResolver, telephony_vendor
from src.domains.users.models import User
from src.domains.voice_sessions.session import VoiceSessionMode
from src.infrastructure.database.conversation_origin import origin_columns
from src.infrastructure.utils.request_outcome import never_reached_the_server

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from src.domains.telephony.mandates import CallMandate
    from src.domains.voice.expressive_cues import CueDialect

logger = structlog.get_logger(__name__)

# "failed"   → transient (network, vendor 5xx): retrying can work.
# "rejected" → the vendor DECLINED for a configuration reason (unverified
#              source number, exhausted credit). Retrying changes nothing, so
#              the two must not share a message that says "try again".
# "agent_sync_failed" → the vendor agent could not be put in the state the
#              call needs: an owner or verification mandate not installed
#              (the write failed), or the agent's tools not made exactly the
#              call's (owner decision 2026-11-11). Dialling anyway would serve
#              the owner the stranger's rules, a stranger the owner's tools,
#              or the owner a voice without its own; the call is refused, and
#              retrying can work once the vendor answers.
# "agent_unpublished" / "agent_draft_pending" → the agent of a vendor that runs
#              a PUBLISHED version cannot be prepared until the PERSON acts on
#              the vendor's portal (ADR-393): never published, or carrying edits
#              of their own LIA will not publish for them. Retrying changes
#              nothing, and the message says what to do.
_InitiateStatus = Literal[
    "placed",
    "already_active",
    # An awake Live session holds the account's one voice session (owner rule 2026-12-16).
    "live_in_progress",
    "not_configured",
    "failed",
    "rejected",
    "refused",
    "unknown",
    "auth_failed",
    "agent_sync_failed",
    "agent_unpublished",
    "agent_draft_pending",
]

#: The status a call is refused under, by why its agent cannot be prepared.
_NOT_READY_STATUS: Final[Mapping[AgentNotReadyReason, _InitiateStatus]] = {
    "unpublished": "agent_unpublished",
    "draft_pending": "agent_draft_pending",
}

#: Vendor statuses that may pass: a timeout and a rate limit (the 5xx too).
_PASSING_CLIENT_STATUSES = frozenset({408, 429})


def _is_definitive_refusal(status_code: int) -> bool:
    """Whether a vendor HTTP status refuses the request itself (retrying cannot help)."""
    return 400 <= status_code < 500 and status_code not in _PASSING_CLIENT_STATUSES


#: The consultation surface the dial path records on (ADR-263): the calendar
#: is opened from here, not from a tool, so the gate never sees it.
_SURFACE = "phone_call"
_AVAILABILITY_SECTION = "availability"


class TelephonyExecutionError(Exception):
    """Raised by the draft executor for a call that was not placed.

    The framework records a failure and renders its deterministic refusal card;
    exception text and tracebacks never become the card's message.
    """


@dataclass(frozen=True)
class InitiateCallResult:
    """Outcome of an initiate-call attempt (no money, ever — D-9)."""

    status: _InitiateStatus
    call_id: UUID | None = None


@dataclass(frozen=True)
class _ActiveConnector:
    """The account's telephony connector: the vendor that phones, and its line."""

    vendor: TelephonyVendor
    line: PhoneLine


@dataclass(frozen=True)
class _PreparedAgent:
    """The agent, in the state the call needs.

    Attributes:
        live_tools: The bindings the agent now carries, which the prompt may name.
        cue_dialect: What the agent's speaking engine performs.
    """

    live_tools: tuple[LiveToolBinding, ...]
    cue_dialect: CueDialect


class TelephonyService:
    """Places admitted outbound calls under the callee's native mandate."""

    def __init__(self, db: AsyncSession, *, vendor_of: VendorResolver | None = None) -> None:
        self.db = db
        self._vendor_of = vendor_of or telephony_vendor

    async def call_in_flight(self, user_id: UUID) -> bool:
        """Whether a call of the account is really under way, a zombie closed on the way.

        The one-active-call guard's own reading, offered to the other voice
        doors (one voice session at a time, owner rule 2026-12-16): a row a lost
        webhook left dialing or in progress is probed and closed exactly as the
        dial's guard does, so a Live start is never refused for a call that is
        over. With no connector to probe through, the stale threshold alone decides.

        Args:
            user_id: The account.

        Returns:
            True while one of the account's calls is genuinely in flight.
        """
        repo = TelephonyRepository(self.db)
        existing = await repo.get_active_for_user(user_id)
        active = await self._active_connector(user_id) if existing is not None else None
        # The reads end before the vendor is probed (ADR-304).
        await self.db.commit()
        if existing is None:
            return False
        return not await self._resolve_zombie_call(existing, repo, active)

    async def _resolve_zombie_call(
        self,
        existing: PhoneCall,
        repo: TelephonyRepository,
        active: _ActiveConnector | None,
    ) -> bool:
        """Try to close an active-looking row that is actually over (two tiers).

        Tier 1 — vendor probe: when the row carries a conversation id, ask the
        vendor what became of the conversation; an ended one means the call
        ended but the webhook never arrived (no public webhook in dev, webhook
        lost in prod) → close the row and let the new call proceed immediately.
        Tier 2 — stale threshold: same rule as the reaper, applied inline so the
        guard never depends on the reaper's 5-minute tick.

        Best-effort: any vendor failure — a refusal, or a probe that got no
        answer — falls through to the threshold. Returns True when the row was
        closed (``close_zombie`` is the atomic transition and keeps refusing
        RECEIVED rows — their return is in flight).
        """
        conversation_id = existing.vendor_conversation_id
        # No connector (another voice door asking): nothing to probe through.
        if (
            conversation_id
            and active is not None
            and await self._closed_by_probe(existing, repo, active, conversation_id)
        ):
            return True

        initiated_at = existing.initiated_at
        stale_after = timedelta(minutes=settings.telephony_stale_call_timeout_minutes)
        if initiated_at is not None and datetime.now(UTC) - initiated_at >= stale_after:
            closed = await repo.close_zombie(existing.id, error="stale_no_webhook")
            if closed:
                logger.info("telephony_zombie_closed_stale", call_id=str(existing.id))
                return True
        return False

    @staticmethod
    async def _closed_by_probe(
        existing: PhoneCall,
        repo: TelephonyRepository,
        active: _ActiveConnector,
        conversation_id: str,
    ) -> bool:
        """Ask the vendor about the conversation, and close the row when it is over or gone."""
        try:
            probe = await active.vendor.probe_conversation(active.line, conversation_id)
        except VoiceVendorRefusal as exc:
            if exc.status_code == 404:
                # The conversation document is GONE vendor-side (observed:
                # a mid-call connector deactivation deleted the agent and
                # its conversation — the end-of-call webhook can never
                # arrive, and the row blocked calls until the stale
                # threshold). A missing conversation is terminal by
                # definition — but only past a short grace window, in case
                # a freshly dialed conversation is not readable yet
                # (closing a LIVE call would allow a concurrent second one).
                initiated_at = existing.initiated_at
                grace = timedelta(seconds=settings.telephony_probe_not_found_grace_seconds)
                if initiated_at is not None and datetime.now(UTC) - initiated_at >= grace:
                    closed = await repo.close_zombie(existing.id, error="conversation_gone")
                    if closed:
                        logger.info(
                            "telephony_zombie_closed_conversation_gone",
                            call_id=str(existing.id),
                        )
                        return True
            logger.debug(
                "telephony_zombie_probe_failed",
                call_id=str(existing.id),
                status_code=exc.status_code,
            )
            return False
        except httpx.RequestError as exc:
            # A probe that got no answer says nothing of the call: the stale
            # threshold decides, exactly as for a refusal.
            logger.debug(
                "telephony_zombie_probe_unanswered",
                call_id=str(existing.id),
                error_type=type(exc).__name__,
            )
            return False
        if not probe.ended:
            return False
        closed = await repo.close_zombie(existing.id, error="ended_no_webhook")
        if closed:
            logger.info(
                "telephony_zombie_closed_vendor_terminal",
                call_id=str(existing.id),
                vendor_status=probe.status,
            )
        return closed

    async def _sync_agent_config(
        self,
        active: _ActiveConnector,
        *,
        user_language: str,
        user_name: str,
        required: bool,
    ) -> bool:
        """Rewrite the vendor agent in place when the local config drifted.

        Compares the current config fingerprint (prompt file + greeting + data
        contract + the override permission — nothing the portal administers)
        against the one stored at activation. Best-effort for the THIRD-PARTY
        mandate: a vendor failure — a refusal, or a request that got no answer —
        logs a warning and the call proceeds on the old config; a sync must
        never block a call. The owner and verification mandates read the
        verdict instead: without the permission the vendor refuses their
        override, and dialling would serve the owner the stranger's rules.
        On success the new fingerprint is committed (short transaction, before
        the dialing-row one).

        Args:
            active: The vendor and the provisioned line.
            user_language: The language the greeting is localized in.
            user_name: What the agent calls the person.
            required: Whether the call cannot leave without the sync (a mandate
                that overrides the agent).

        Returns:
            True when the agent is in sync (already, or after this write).

        Raises:
            AgentNotReady: When the sync is ``required`` and only the person
                can make the agent ready on the vendor's portal.
        """
        connector = active.line.connector
        cfg = build_agent_config(user_language, user_name, active.vendor.agent_toolbox)
        current = active.vendor.agent_fingerprint(cfg, webhook_secret=active.line.webhook_secret)
        metadata = connector.connector_metadata or {}
        if metadata.get("agent_config_hash") == current:
            return True

        try:
            await active.vendor.update_agent(active.line, cfg)
        except AgentNotReady as exc:
            if required:
                raise
            # The baked mandate runs on the version already published: the
            # person's pending edits are theirs, and never block a stranger's call.
            logger.info(
                "telephony_agent_sync_deferred", agent_id=active.line.agent_id, reason=exc.reason
            )
            return False
        except VOICE_VENDOR_FAILURES as exc:
            logger.warning(
                "telephony_agent_sync_failed",
                agent_id=active.line.agent_id,
                status_code=exc.status_code if isinstance(exc, VoiceVendorRefusal) else None,
                error_type=type(exc).__name__,
            )
            return False

        # JSONB rule: always assign a NEW dict (in-place mutation is silently
        # dropped by SQLAlchemy). Committed now — the dialing row opens its own
        # transaction right after.
        connector.connector_metadata = {**metadata, "agent_config_hash": current}
        await self.db.commit()
        logger.info("telephony_agent_synced", agent_id=active.line.agent_id)
        return True

    @staticmethod
    async def _read_agent(active: _ActiveConnector) -> AgentState | None:
        """The agent as the vendor serves it, read ONCE before a dial; None when unreadable.

        One read serves the tools and the palette: what the agent carries is
        never inferred from a note LIA kept (owner decision 2026-11-11).
        """
        try:
            return await active.vendor.read_agent(active.line)
        except VOICE_VENDOR_FAILURES as exc:
            logger.warning("telephony_agent_unreadable", error_type=type(exc).__name__)
            return None

    async def _prepare_agent(
        self,
        active: _ActiveConnector,
        *,
        user_id: UUID,
        kind: CallKind,
        mandate: CallMandate,
        live_tools: Sequence[LiveToolBinding],
        delegation_tool_id: str | None,
        user_language: str,
        user_name: str,
    ) -> _PreparedAgent | InitiateCallResult:
        """Put the vendor agent in the state THIS call needs, or say why the call is refused.

        Three vendor steps, outside any transaction, each of which may refuse
        the call rather than let it leave wrong:

        1. the lazy re-sync of LIA's configuration — prompt and settings
           changes reach the provisioned agent on the next call instead of
           requiring a connector deactivate/reactivate cycle. Best-effort for
           the baked mandate; MANDATORY for an override, whose permission
           travels in this very sync;
        2. the agent's tools made exactly the call's (:meth:`_arm_agent_tools`);
        3. the cue palette of the call, which costs the cues and never the call.

        Args:
            active: The vendor and the provisioned line.
            user_id: Owner of the call (logging only).
            kind: The mandate of the call about to leave.
            mandate: What that mandate needs.
            live_tools: The lookups of a direct owner call; empty otherwise.
            delegation_tool_id: The delegation tool of a Live owner call, or None.
            user_language: The language the greeting is localized in.
            user_name: What the agent calls the person.

        Returns:
            The prepared agent, or the refusal to hand back to the caller.
        """
        try:
            synced = await self._sync_agent_config(
                active,
                user_language=user_language,
                user_name=user_name,
                required=mandate.overrides_agent,
            )
            if mandate.overrides_agent and not synced:
                logger.warning(
                    "telephony_override_refused_unsynced_agent",
                    user_id=str(user_id),
                    kind=kind.value,
                )
                return InitiateCallResult(status="agent_sync_failed")
            agent = await self._read_agent(active)
            armed = await self._arm_agent_tools(active, kind, live_tools, delegation_tool_id, agent)
        except AgentNotReady as exc:
            # Nothing was written, and only the person can change that: they
            # are told what to do on the vendor's portal, never to « try again ».
            logger.warning(
                "telephony_call_refused_agent_not_ready",
                user_id=str(user_id),
                kind=kind.value,
                reason=exc.reason,
            )
            return InitiateCallResult(status=_NOT_READY_STATUS[exc.reason])
        if armed is None:
            # The agent could not be put in this call's tool state: dialling would
            # hand a stranger the person's tools, or the person a voice without
            # its own (owner decision 2026-11-11). Refused in the agent's words.
            logger.warning(
                "telephony_call_refused_agent_tools", user_id=str(user_id), kind=kind.value
            )
            return InitiateCallResult(status="agent_sync_failed")
        cue_dialect = await active.vendor.arm_expression(active.line, kind, agent)
        return _PreparedAgent(live_tools=armed, cue_dialect=cue_dialect)

    async def _arm_agent_tools(
        self,
        active: _ActiveConnector,
        kind: CallKind,
        live_tools: Sequence[LiveToolBinding],
        delegation_tool_id: str | None,
        agent: AgentState | None,
    ) -> tuple[LiveToolBinding, ...] | None:
        """Put the agent in the tool state THIS call needs, or refuse the call (lot 7, ADR-301).

        The owner's tools serve the owner's call only, and no vendor lets a
        call name them (measured 2026-09-16 at ElevenLabs: « Tool IDs not
        attached to this agent », the call dies at pickup), so they live on the
        AGENT between the dial and the end of the owner call. A DIRECT owner
        call attaches its lookups; a LIVE one attaches the one delegation tool;
        any other call needs an agent carrying nothing — a stranger is never
        phoned by an agent holding the owner's lookups or their delegation.
        What the agent carries is READ (``agent``), never taken from the
        connector's note: the same agent may serve a Live session, or be
        edited on the portal. An agent that cannot be read is written anyway,
        an agent only the person can make ready raises (``AgentNotReady``),
        and one that cannot be put in this call's state refuses the call
        (owner decision 2026-11-11: never an agent with tools out of date or
        incomplete). Vendor HTTP outside any transaction; the connector's new
        state is committed before the dialing row opens its own.

        Args:
            active: The vendor and the provisioned line.
            kind: The mandate of the call about to leave.
            live_tools: The bindings a direct owner call was handed.
            delegation_tool_id: The delegation tool a Live owner call was
                handed, or None.
            agent: The agent as read before the dial, or None when unreadable.

        Returns:
            The bindings the prompt may name; None when the agent could not be
            put in this call's state — the call is then refused.
        """
        wanted = tuple(live_tools) if kind is CallKind.SELF else ()
        delegation = delegation_tool_id if kind is CallKind.SELF else None
        ids = [binding.vendor_id for binding in wanted] + ([delegation] if delegation else [])
        connector = active.line.connector
        if agent is not None and list(agent.tool_ids) == ids:
            metadata = connector.connector_metadata or {}
            if metadata.get(LIVE_TOOLS_ATTACHED_KEY) is not bool(ids):
                # The note follows the agent (the JSONB rule: a NEW dict).
                connector.connector_metadata = {
                    **metadata,
                    LIVE_TOOLS_ATTACHED_KEY: bool(ids),
                }
                await self.db.commit()
            return wanted
        if not await attach_live_tools(active.vendor, active.line, ids):
            return None
        await self.db.commit()
        return wanted

    async def _personality_for(self, user_id: UUID) -> str:
        """The instruction the person configured for LIA's personality (lot 9).

        The same door the chat and the voice flow read; best-effort, because
        a voice with the default manner beats no call at all.
        """
        try:
            return str(await PersonalityService(self.db).get_prompt_instruction_for_user(user_id))
        except Exception as exc:  # noqa: BLE001 — a personality is colour, never a gate
            logger.warning(
                "telephony_personality_unreadable",
                user_id=str(user_id),
                error_type=type(exc).__name__,
            )
            return ""

    async def _read_availability(
        self,
        *,
        user_id: UUID,
        window_start: datetime,
        window_end: datetime,
        user_tz: str,
        user_language: str,
    ) -> AvailabilityRead:
        """Read the free/busy projection and RECORD that the calendar was opened.

        The read happens on the dial path, through a client, so the tool gate
        never sees it: the service files the consultation itself (ADR-263). A
        calendar that could not be read files ``failed``; no calendar at all
        opened nothing and files nothing.
        """
        started = time.monotonic()
        read = await build_availability(user_id, window_start, window_end, user_tz, user_language)
        if read.opened:
            record_surface_consultations(
                surface=_SURFACE,
                user_id=user_id,
                opened=[_AVAILABILITY_SECTION],
                failed=[_AVAILABILITY_SECTION] if read.failed else [],
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        return read

    async def initiate_call(
        self,
        *,
        user_id: UUID,
        callee_display: str,
        callee_phone: str,
        objective: str,
        date_window: str | None,
        user_language: str,
        kind: CallKind = CallKind.THIRD_PARTY,
        user_context: str = "",
        verification_code: str = "",
        live_tools: Sequence[LiveToolBinding] = (),
        call_mode: VoiceSessionMode = "direct",
        delegation_tool_id: str | None = None,
    ) -> InitiateCallResult:
        """Dial the callee via the user's vendor agent.

        Args:
            user_id: Owner of the telephony connector.
            callee_display: Human-readable callee name (never the raw number).
            callee_phone: Plaintext E.164 number (stored encrypted; sent to the vendor).
            objective: What the agent must accomplish on the call.
            date_window: The availability window the person stated — ignored:
                the pre-fetch window is [now, now + prefetch_window_days]
                whatever it says.
            user_language: Language for the availability summary + agent.
            kind: Which mandate the call runs under (lot 2). The baked agent
                serves ``THIRD_PARTY``; ``SELF`` and ``VERIFICATION`` send a
                per-call override the agent must have been synced to allow.
            user_context: The rendered context block of an owner call (lot 4);
                "" when the person switched it off or none was built.
            verification_code: The digits a ``VERIFICATION`` call reads aloud.
            live_tools: The webhook tools an owner call may use (lot 7),
                already provisioned vendor-side by the caller and attached
                to the agent here for the call; empty when the flag is off
                or nothing is available.
            call_mode: How an owner call runs (ADR-301): ``delegated`` (Live —
                the one delegation tool, no context, no lookup) or ``direct``.
                Written on the row, so the closing reads what the call RAN.
            delegation_tool_id: The provisioned delegation tool of a Live
                owner call; None when it could not be provisioned — the call
                then runs DIRECT, honestly, rather than Live without a way
                to delegate.

        Returns:
            InitiateCallResult with the terminal status and the call id.

        Raises:
            CapabilityAdmissionError: Telephony was withdrawn or its live
                authority could not be read; no connector or vendor was reached.
        """
        await require_capabilities_fresh_owned((PlatformCapability.TELEPHONY,))
        if kind is not CallKind.SELF or (call_mode == "delegated" and delegation_tool_id is None):
            call_mode = "direct"
        mandate = mandate_for(kind, mode=call_mode)
        active = await self._dialable_connector(user_id)
        if isinstance(active, InitiateCallResult):
            return active

        # One-active-call guard with SELF-HEALING: a row stuck DIALING because
        # its webhook never arrived used to block the next call until the stale
        # reaper's 5-minute tick happened to sweep it (observed: a call refused
        # 5 seconds BEFORE the sweep, then the retry passed). The guard now
        # closes the zombie itself when the vendor says the conversation ended
        # or the stale threshold elapsed.
        repo = TelephonyRepository(self.db)
        existing = await repo.get_active_for_user(user_id)
        user = await self.db.get(User, user_id)
        personality = await self._personality_for(user_id)
        # Every read of the dial ends HERE (ADR-304): the zombie probe, the
        # agent sync, the tools attach and the calendar read below are vendor
        # calls, and none of them may hold this transaction. Each write below
        # commits its own.
        await self.db.commit()
        if existing is not None:
            cleared = await self._resolve_zombie_call(existing, repo, active)
            if not cleared:
                return InitiateCallResult(status="already_active", call_id=existing.id)

        now = datetime.now(UTC)
        window_start = now
        window_end = now + timedelta(days=settings.telephony_prefetch_window_days)
        user_name = resolve_user_display_name(user.full_name, user.email) if user else ""
        user_tz = user.timezone if user and user.timezone else DEFAULT_USER_DISPLAY_TIMEZONE

        prepared = await self._prepare_agent(
            active,
            user_id=user_id,
            kind=kind,
            mandate=mandate,
            live_tools=live_tools if call_mode == "direct" else (),
            delegation_tool_id=delegation_tool_id if call_mode == "delegated" else None,
            user_language=user_language,
            user_name=user_name,
        )
        if isinstance(prepared, InitiateCallResult):
            return prepared
        live_tools, cue_dialect = prepared.live_tools, prepared.cue_dialect

        availability_summary = ""
        if mandate.prefetch_availability:
            read = await self._read_availability(
                user_id=user_id,
                window_start=window_start,
                window_end=window_end,
                user_tz=user_tz,
                user_language=user_language,
            )
            availability_summary = read.summary

        override = build_override(
            kind,
            MandateInputs(
                language=user_language,
                user_name=user_name,
                objective=objective,
                user_context=user_context if mandate.rich_context else "",
                availability_summary=availability_summary,
                now=now,
                timezone=user_tz,
                toolbox=active.vendor.agent_toolbox,
                verification_code=verification_code,
                live_tool_domains=tuple(sorted({binding.domain for binding in live_tools})),
                personality=personality,
                result_budget_tokens=settings.live_delegation_result_max_tokens,
                cue_dialect=cue_dialect,
            ),
            mode=call_mode,
        )

        override = await append_owner_portrait(
            override,
            user=user,
            kind=kind,
            user_context=user_context if mandate.rich_context else "",
            rich_context_allowed=mandate.rich_context,
        )

        created = await self._create_dialing_row(
            repo,
            {
                "user_id": user_id,
                "callee_display": callee_display,
                "callee_phone": encrypt_data(callee_phone),  # PII encrypted at rest
                "objective": objective,
                "call_kind": kind,
                "call_mode": call_mode,
                "objective_window_start": window_start,
                "objective_window_end": window_end,
                "status": PhoneCallStatus.DIALING,
                "initiated_at": now,
                "expires_at": now + timedelta(days=settings.telephony_call_retention_days),
                # The discussion the call was placed from: its return comes
                # back there while that generation lives (ADR-378 amendment).
                **origin_columns(current_origin()),
            },
        )
        if isinstance(created, InitiateCallResult):
            return created
        call_id = created

        dynamic_variables = {
            "user_name": user_name,
            "callee_name": callee_display,
            "objective": objective,
            "availability_summary": availability_summary,
            # Temporal anchor — the voice agent has no clock of its own: without
            # "today" a callee's "tomorrow at 10" is unresolvable (observed on a
            # real call: "tomorrow"=Saturday spoken back as Sunday). Same
            # formatter as the availability summary (user tz + language).
            "current_datetime": format_datetime_for_display(now, user_tz, user_language),
            "recording_disclosure": "",  # D-8: recording disabled → no disclosure
            "call_id": str(call_id),  # webhook reconciliation key
            # The baked agent's slot is a STRANGER's: LIA's cordial manner,
            # never the person's personality (owner rule 2026-11-07). The
            # person's own call carries its personality in its override.
            "personality_profile": third_party_manner(),
        }

        # Vendor HTTP call — OUTSIDE any DB transaction.
        return await self._dial_and_interpret(
            active,
            repo,
            user_id=user_id,
            request=DialRequest(
                call_id=call_id,
                to_number=callee_phone,  # plaintext to the vendor; only the column is encrypted
                dynamic_variables=dynamic_variables,
                override=override,
                ringing_timeout_seconds=settings.telephony_ringing_timeout_seconds,
            ),
        )

    async def _dialable_connector(self, user_id: UUID) -> _ActiveConnector | InitiateCallResult:
        """The connector a call dials through, or why no call may be dialled now.

        Returns:
            The account's connector; ``not_configured`` when it has none;
            ``live_in_progress`` when an awake Live session holds the account's
            one voice session — no call, to the person or on their behalf,
            beside it (owner rule 2026-12-16).
        """
        active = await self._active_connector(user_id)
        if active is None:
            return InitiateCallResult(status="not_configured")
        if await live_session_awake(user_id):
            return InitiateCallResult(status="live_in_progress")
        # A SLEEPING session holds no connection: the call closes it, as a new
        # Live start does — its closing reads the vendor's bill, so this read
        # ends first (ADR-304).
        await self.db.commit()
        await close_sleeping_live_session(user_id)
        return active

    async def _active_connector(self, user_id: UUID) -> _ActiveConnector | None:
        """The user's active telephony connector with everything a dial needs.

        Returns:
            None when the connector is absent, incomplete, or without a key —
            the three ``not_configured`` cases, one answer.
        """
        connector = await TelephonyConnectorService(self.db).get_active(user_id)
        if connector is None:
            return None
        creds = await ConnectorService(self.db).get_api_key_credentials(
            user_id, connector.connector_type
        )
        if creds is None:
            return None
        line = phone_line_of(connector, api_key=creds.api_key, webhook_secret=creds.api_secret)
        if line is None:
            return None
        return _ActiveConnector(vendor=self._vendor_of(connector.connector_type), line=line)

    async def _create_dialing_row(
        self, repo: TelephonyRepository, data: dict[str, Any]
    ) -> UUID | InitiateCallResult:
        """Persist the DIALING row and COMMIT it BEFORE dialing.

        Two reasons:
         1. Crash-safety / reconciliation: the call_id is sent to the vendor as
            a dynamic variable, so the row MUST exist before the call is placed
            — a crash after dialing still leaves a row for the post-call
            webhook (or the stale reaper). Committing after the vendor call
            would risk an orphan call whose webhook can never reconcile.
         2. The vendor HTTP call is then never held inside a DB transaction
            (no connection nor uncommitted F12 row locked across external I/O).
        The F12 partial unique index keeps "one active call per user" atomic.

        The row is the call's claim on the account's one voice session (owner
        rule 2026-12-16): once committed, an awake Live session is looked for
        again — one opened since the dial's first check is seen here, before any
        vendor dials, since whichever door claims second sees the first.

        Returns:
            The committed call id, the ``already_active`` result when the index
            refused a concurrent second call, or ``live_in_progress`` — the row
            closed — when a Live session is awake.
        """
        try:
            call = await repo.create(data)
            call_id = call.id  # capture before commit (may expire the ORM object)
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            racing = await repo.get_active_for_user(data["user_id"])
            return InitiateCallResult(
                status="already_active", call_id=racing.id if racing else None
            )
        if await live_session_awake(data["user_id"]):
            await repo.mark_dial_failed(call_id, error="live_in_progress")
            return InitiateCallResult(status="live_in_progress", call_id=call_id)
        return call_id

    async def _dial_and_interpret(
        self,
        active: _ActiveConnector,
        repo: TelephonyRepository,
        *,
        user_id: UUID,
        request: DialRequest,
    ) -> InitiateCallResult:
        """Place the call and turn the vendor's answer into a terminal status.

        Extracted from :meth:`initiate_call` because reading that answer is a
        subject of its own — a vendor has three ways of saying something other
        than "placed", and only one of them is an HTTP error. Keeping the four
        branches here also keeps the caller under the complexity ratchet.

        The DIALING row already exists and is committed; this method owns its
        transition. It runs entirely outside any DB transaction.

        Args:
            active: The vendor and the provisioned line.
            repo: Repository bound to the caller's session.
            user_id: Owner of the call (logging only).
            request: The call, its committed DIALING row named by ``call_id``.

        Returns:
            ``placed``, ``failed`` (transient) or ``rejected`` (configuration).
        """
        call_id = request.call_id
        try:
            answer = await active.vendor.dial(active.line, request)
        except VoiceVendorRefusal as exc:
            return await self._refused_dial(repo, exc, user_id=user_id, call_id=call_id)
        except httpx.RequestError as exc:
            return await self._lost_dial(repo, exc, user_id=user_id, call_id=call_id)

        # A vendor may answer 200 even when it REFUSES to dial (unverified number,
        # exhausted credit, bad phone id): the rejection lives in the body.
        # Ignoring it left a DIALING row that no call would ever end — and,
        # having no conversation id, one the self-healing probe cannot even ask
        # about, so it blocked every further call until the 15-minute stale
        # threshold. Observed in dev: a user unable to place a call for a
        # quarter of an hour after a silent refusal.
        if not answer.accepted:
            await repo.mark_dial_failed(call_id, error="initiate_rejected")
            logger.warning(
                "telephony_initiate_call_rejected",
                user_id=str(user_id),
                call_id=str(call_id),
            )
            logger.debug("telephony_initiate_call_rejected_detail", vendor_message=answer.message)
            return InitiateCallResult(status="rejected", call_id=call_id)

        await repo.set_conversation_id(call_id, answer.conversation_id)
        if not answer.conversation_id:
            # Accepted but unidentifiable: the call may well be ringing, so the
            # row STAYS active (closing it would allow a concurrent second
            # call). It is simply unprobeable — the stale threshold is then the
            # only way out, and that is worth saying out loud.
            logger.warning(
                "telephony_call_initiated_without_conversation_id",
                user_id=str(user_id),
                call_id=str(call_id),
            )
        logger.info("telephony_call_initiated", user_id=str(user_id), call_id=str(call_id))
        return InitiateCallResult(status="placed", call_id=call_id)

    @staticmethod
    async def _refused_dial(
        repo: TelephonyRepository,
        exc: VoiceVendorRefusal,
        *,
        user_id: UUID,
        call_id: UUID,
    ) -> InitiateCallResult:
        """Close the call the vendor refused, and say whether retrying can help.

        A credential rejection is NOT transient: "try again in a moment" is a
        lie until the connector key is replaced (prod 2026-08-15: the vendor
        stopped accepting the stored legacy credential and every call died
        behind the generic retry message). Neither is another 4xx: it refuses
        THIS request (prod: ``initiate_failed:404`` and ``:400`` were told to
        retry). A timeout, a rate limit or a vendor error may pass.

        Args:
            repo: Repository bound to the caller's session.
            exc: The vendor's refusal.
            user_id: Owner of the call (logging only).
            call_id: The DIALING row to close.

        Returns:
            ``auth_failed``, ``refused`` or ``failed`` (transient).
        """
        status: _InitiateStatus
        if exc.is_auth_error:
            status, error = "auth_failed", f"initiate_auth_failed:{exc.status_code}"
        elif _is_definitive_refusal(exc.status_code):
            status, error = "refused", f"initiate_refused:{exc.status_code}"
        else:
            status, error = "failed", f"initiate_failed:{exc.status_code}"
        await repo.mark_dial_failed(call_id, error=error)
        logger.warning(
            "telephony_initiate_call_failed",
            user_id=str(user_id),
            call_id=str(call_id),
            status_code=exc.status_code,
            outcome=status,
        )
        return InitiateCallResult(status=status, call_id=call_id)

    @staticmethod
    async def _lost_dial(
        repo: TelephonyRepository,
        exc: httpx.RequestError,
        *,
        user_id: UUID,
        call_id: UUID,
    ) -> InitiateCallResult:
        """Settle a dial whose HTTP exchange failed, by whether the request left.

        A request that never reached the vendor placed no call: the row closes
        and retrying is right. One whose answer was lost may have placed the
        call: the row STAYS active — a second call must not ring beside it —
        and the post-call webhook or the stale sweep settles it, the sweep
        telling the person (``closing_notices``). The outcome is said to be
        unknown, never guessed (ADR-221 amendment, ``request_outcome``).

        Args:
            repo: Repository bound to the caller's session.
            exc: The transport failure.
            user_id: Owner of the call (logging only).
            call_id: The DIALING row.

        Returns:
            ``failed`` when nothing left, ``unknown`` otherwise.
        """
        if never_reached_the_server(exc):
            await repo.mark_dial_failed(call_id, error="initiate_unreachable")
            logger.warning(
                "telephony_initiate_call_unreachable",
                user_id=str(user_id),
                call_id=str(call_id),
                error_type=type(exc).__name__,
            )
            return InitiateCallResult(status="failed", call_id=call_id)
        logger.warning(
            "telephony_initiate_call_outcome_unknown",
            user_id=str(user_id),
            call_id=str(call_id),
            error_type=type(exc).__name__,
        )
        return InitiateCallResult(status="unknown", call_id=call_id)
