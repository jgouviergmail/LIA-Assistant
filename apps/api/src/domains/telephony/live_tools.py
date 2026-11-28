"""Live read-only tools on an owner call — the telephony half (lot 7).

During a call with the account holder, the vendor's voice agent may look
something up in LIA: the vendor calls a **webhook tool** back on this API,
which runs a read-only capability for the person and answers in plain text.
This module holds everything that side needs and that ``agents`` must not own
(the T2 cycle: ``telephony`` never imports ``agents``):

- the **token** a vendor tool presents, derived from the connector's webhook
  secret and never equal to it — the secret authenticates the post-call
  webhook by HMAC and must not travel as a bearer to a third party's config;
- the public **URL** a tool calls back on;
- the vendor **tool body** and the **fingerprint** of a whole set are the
  vendor's own (``vendor.TelephonyVendor.tool_body``, ``tools_fingerprint``),
  built from ONE declaration of the parameters a tool exposes
  (``tool_wire.LiveToolParameter``: the agents half declares them, the vendor
  serialises them) — a drift (a wording, a rotated secret, a new host)
  re-provisions the tools before the next owner call;
- the **authorization** of a call-back: an active OWNER call — a stranger's
  call, a finished call, an unknown or malformed id all read the same way, and
  the secret is compared only once the call qualifies;
- a per-call **budget** of lookups, keyed by the call and dying with it;
- the **attachment** of the tools to the agent for the owner's call, and their
  detachment after it. Measured on a real owner call 2026-09-16: the vendor
  refuses tool ids inside a per-call override (« Tool IDs not attached to
  this agent ») and the call dies at pickup, so the ids are PATCHed on the
  agent before the owner is dialled and removed once the call is over. The
  connector keeps a note of that state, but a dial READS the agent
  (``TelephonyService._arm_agent_tools``, owner decision 2026-11-11): the same
  agent may serve a live session, or be edited on the portal, and a stranger
  is never phoned by an agent still carrying the owner's tools.

The agents half (``domains/agents/telephony/live_tools.py``) composes these
into provisioning and execution.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Final
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import REDIS_KEY_TELEPHONY_LIVE_TOOL_PREFIX
from src.core.vendor_refusal import VOICE_VENDOR_FAILURES, VoiceVendorRefusal
from src.domains.connectors.service import ConnectorService
from src.domains.telephony.callback import callback_base_url
from src.domains.telephony.connector import TelephonyConnectorService
from src.domains.telephony.models import CallKind, PhoneCall, PhoneCallStatus
from src.domains.telephony.repository import TelephonyRepository
from src.domains.telephony.vendor import (
    AgentNotReady,
    PhoneLine,
    TelephonyVendor,
    phone_line_of,
)
from src.domains.telephony.vendors import (
    VendorResolver,
    active_telephony_connector,
    telephony_vendor,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    import redis.asyncio as aioredis
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.connectors.models import Connector, ConnectorType

logger = structlog.get_logger(__name__)

#: Statuses under which a call is on the line.
_LIVE_STATUSES: Final = frozenset({PhoneCallStatus.DIALING, PhoneCallStatus.IN_PROGRESS})
#: The label the token is derived under — a different purpose derives a
#: different token from the same secret.
_TOKEN_LABEL: Final = b"lia-telephony-live-tools"
#: Grace past the stale-call timeout: the vendor may deliver a last tool call
#: while it is wrapping the conversation up.
_AGE_GRACE: Final = timedelta(seconds=60)
#: The connector metadata key remembering whether the agent currently carries
#: the owner's live tools.
LIVE_TOOLS_ATTACHED_KEY: Final = "live_tools_attached"


@dataclass(frozen=True)
class LiveToolBinding:
    """A provisioned vendor tool: the capability's name and the vendor's id.

    Attributes:
        name: The registry name of the tool (also the route's last segment).
        vendor_id: The id the vendor gave the webhook tool.
        domain: The domain the tool reads (lot 8) — what the person's own
            switches decide on, and what the owner prompt names.
    """

    name: str
    vendor_id: str
    domain: str


class LiveToolAuthOutcome(str, Enum):
    """What the authorization of a call-back concluded."""

    OK = "ok"
    UNKNOWN_CALL = "unknown_call"
    BAD_SECRET = "bad_secret"
    NOT_CONFIGURED = "not_configured"


@dataclass(frozen=True)
class LiveToolAuth:
    """The verdict, and the call when it is positive.

    Attributes:
        outcome: The verdict.
        call: The owner call the lookup belongs to; None unless ``OK``.
        connector_type: The connector the call's vendor is stored under — whose
            wire the call-back's arguments are read off; None unless ``OK``.
    """

    outcome: LiveToolAuthOutcome
    call: PhoneCall | None = None
    connector_type: ConnectorType | None = None


def live_tool_token(api_secret: str) -> str:
    """Derive the call-back token from the connector's webhook secret.

    Args:
        api_secret: The connector's post-call webhook HMAC secret.

    Returns:
        A hex digest; deterministic, so the endpoint recomputes it rather than
        storing a second credential.
    """
    return hmac.new(api_secret.encode("utf-8"), _TOKEN_LABEL, hashlib.sha256).hexdigest()


def live_tool_url(tool_name: str) -> str:
    """The public URL the vendor calls a tool back on.

    Args:
        tool_name: The registry name of the tool.

    Returns:
        ``{callback base}{API_PREFIX}/telephony/tools/{tool_name}`` — the base
        being ``TELEPHONY_CALLBACK_BASE_URL`` when declared, else ``API_URL``
        (``callback.callback_base_url``, ONE reader for the two tool kinds).
    """
    return f"{callback_base_url()}{settings.api_prefix}/telephony/tools/{tool_name}"


def _is_live_owner_call(call: PhoneCall, *, now: datetime) -> bool:
    """Whether a row is an owner call still plausibly on the line.

    The duration cap is the portal's (owner decision, 2026-09-16), so the
    application cannot read it: the bound is the stale-call timeout the
    reaper already applies to a row whose webhook never came.
    """
    if call.call_kind is not CallKind.SELF or call.status not in _LIVE_STATUSES:
        return False
    started = call.initiated_at
    if started is None:
        return False
    max_age = timedelta(minutes=settings.telephony_stale_call_timeout_minutes) + _AGE_GRACE
    return now - started <= max_age


async def authorize_live_tool_call(
    db: AsyncSession, *, call_id_raw: str, presented_token: str
) -> LiveToolAuth:
    """Decide whether a vendor call-back may run a lookup for a call.

    The order is the security: the call must be a LIVE OWNER call before the
    secret is even looked up, and every refusal short of a wrong secret on a
    qualifying call reads as ``UNKNOWN_CALL`` — nothing tells a caller whether
    an id exists, belongs to a stranger's call, or has ended.

    Args:
        db: Session the call and the connector are read on.
        call_id_raw: The ``call_id`` the vendor echoed from the dial.
        presented_token: The header value the vendor sent.

    Returns:
        The verdict, with the call on ``OK``.
    """
    try:
        call_id = UUID(call_id_raw)
    except ValueError, TypeError:
        return LiveToolAuth(LiveToolAuthOutcome.UNKNOWN_CALL)
    call = await TelephonyRepository(db).get_by_call_id(call_id)
    if call is None or not _is_live_owner_call(call, now=datetime.now(UTC)):
        return LiveToolAuth(LiveToolAuthOutcome.UNKNOWN_CALL)
    connectors = ConnectorService(db)
    connector = await active_telephony_connector(connectors, call.user_id)
    creds = (
        await connectors.get_api_key_credentials(call.user_id, connector.connector_type)
        if connector is not None
        else None
    )
    if connector is None or creds is None or not creds.api_secret:
        return LiveToolAuth(LiveToolAuthOutcome.NOT_CONFIGURED)
    expected = live_tool_token(creds.api_secret)
    if not hmac.compare_digest(expected.encode("utf-8"), presented_token.encode("utf-8")):
        logger.warning("telephony_live_tool_bad_secret", call_id=str(call.id))
        return LiveToolAuth(LiveToolAuthOutcome.BAD_SECRET)
    return LiveToolAuth(LiveToolAuthOutcome.OK, call=call, connector_type=connector.connector_type)


async def consume_live_tool_budget(
    redis: aioredis.Redis, call_id: UUID, *, limit: int, ttl_seconds: int
) -> bool:
    """Count one lookup against the call's budget.

    Args:
        redis: The cache client.
        call_id: The owner call.
        limit: Lookups allowed per call.
        ttl_seconds: How long the counter lives (the call's own cap).

    Returns:
        True when this lookup is within the budget.
    """
    key = f"{REDIS_KEY_TELEPHONY_LIVE_TOOL_PREFIX}{call_id}"
    count = int(await redis.incr(key))
    if count == 1:
        await redis.expire(key, ttl_seconds)
    return count <= limit


async def attach_live_tools(
    vendor: TelephonyVendor, line: PhoneLine, tool_ids: Sequence[str]
) -> bool:
    """Make the agent carry exactly ``tool_ids`` (an empty sequence detaches).

    One write of the agent's tools, the vendor's way, then the connector notes
    the state as a NEW metadata dict (the JSONB rule); the caller commits. On
    a vendor refusal — or a request that got no answer — nothing is noted and
    False is answered: the dial then refuses its call, and the after-call
    detach leaves the note as it was for the next dial, which reads the agent
    anyway.

    Args:
        vendor: The vendor whose agent phones.
        line: The provisioned line (its agent, the person's key).
        tool_ids: The vendor tool ids, or nothing.

    Returns:
        True when the agent is in the requested state.

    Raises:
        AgentNotReady: When only the person can make the agent ready, on the
            vendor's portal — nothing was written.
    """
    connector = line.connector
    metadata = connector.connector_metadata or {}
    ids = list(tool_ids)
    try:
        await vendor.set_agent_tools(line, ids)
    except VOICE_VENDOR_FAILURES as exc:
        logger.warning(
            "telephony_live_tools_attach_failed",
            agent_id=line.agent_id,
            tool_count=len(ids),
            error_type=type(exc).__name__,
            status_code=exc.status_code if isinstance(exc, VoiceVendorRefusal) else None,
        )
        return False
    connector.connector_metadata = {**metadata, LIVE_TOOLS_ATTACHED_KEY: bool(ids)}
    return True


def live_tools_attached(connector: Connector) -> bool:
    """Whether the connector's agent currently carries the owner's live tools."""
    return bool((connector.connector_metadata or {}).get(LIVE_TOOLS_ATTACHED_KEY))


async def detach_live_tools(
    db: AsyncSession,
    *,
    user_id: UUID,
    vendor_of: VendorResolver | None = None,
) -> bool:
    """Take the owner's live tools off the agent once the owner call is over.

    Best-effort and idempotent: no active connector, or an agent already
    detached, is nothing to do. Commits the connector's new state.

    Args:
        db: Session the connector is read and committed on.
        user_id: The account whose agent carried the tools.
        vendor_of: Finds the vendor of a connector type (tests).

    Returns:
        True when the agent carries no live tools afterwards.
    """
    connector = await TelephonyConnectorService(db).get_active(user_id)
    if connector is None:
        return False
    if not live_tools_attached(connector):
        return True
    creds = await ConnectorService(db).get_api_key_credentials(user_id, connector.connector_type)
    if creds is None or not creds.api_key:
        return False
    line = phone_line_of(connector, api_key=creds.api_key, webhook_secret=creds.api_secret)
    if line is None:
        return False
    # The reads end before the vendor is asked (ADR-304).
    await db.commit()
    vendor = (vendor_of or telephony_vendor)(connector.connector_type)
    try:
        detached = await attach_live_tools(vendor, line, ())
    except AgentNotReady as exc:
        # The agent keeps the owner's tools until the person publishes or
        # discards their own edits; the next dial READS the agent, and never
        # phones a stranger through it in that state.
        logger.warning("telephony_live_tools_detach_deferred", reason=exc.reason)
        return False
    if not detached:
        return False
    await db.commit()
    logger.info("telephony_live_tools_detached", user_id=str(user_id))
    return True


__all__ = [
    "LIVE_TOOLS_ATTACHED_KEY",
    "LiveToolAuth",
    "LiveToolAuthOutcome",
    "LiveToolBinding",
    "attach_live_tools",
    "authorize_live_tool_call",
    "consume_live_tool_budget",
    "detach_live_tools",
    "live_tool_token",
    "live_tool_url",
    "live_tools_attached",
]
