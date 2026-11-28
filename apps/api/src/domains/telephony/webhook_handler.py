"""The post-call webhook: foreign-filter → per-user HMAC → reconcile.

The webhook is unauthenticated (no session) and the HMAC secret is per-user, so
we cannot verify a signature until we know *which* call it is. The order is
therefore deliberate and security-critical:

1. Parse the untrusted body; let the vendor whose route received it turn it
   into the call's record (``vendor.TelephonyVendor.call_record`` — an event
   that reports no call's end is dropped here); extract our injected
   ``call_id``.
2. Resolve ``call_id → PhoneCall`` (unknown ⇒ ignore — could be another
   workspace's webhook; never reveal existence).
3. Check the record's ``agent_id`` matches the agent of the call's connector
   OF THAT VENDOR (mismatch ⇒ ignore).
4. Only now, with the secret that connector STORES — read whatever its status:
   the end of a call already placed is still owed once its vendor is switched
   off (ADR-280) — verify the vendor's signature over the RAW body with a strict
   replay window (bad ⇒ reject 4xx — a known call with a forged signature is a
   genuine security event).

The record's field paths are read defensively, so a shape drift degrades to
"ignored", never a crash.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.api_key_credentials import stored_api_key_credentials
from src.domains.connectors.service import ConnectorService
from src.domains.telephony.models import PhoneCall
from src.domains.telephony.repository import TelephonyRepository

if TYPE_CHECKING:
    from src.domains.telephony.vendor import TelephonyVendor

logger = structlog.get_logger(__name__)


class WebhookOutcome(str, Enum):
    """Result of authenticating a post-call webhook."""

    OK = "ok"
    IGNORED_MALFORMED = "malformed"
    #: An event of the vendor that reports no call's end (one of several it sends).
    IGNORED_EVENT = "event"
    IGNORED_UNKNOWN = "unknown_call"
    IGNORED_AGENT_MISMATCH = "agent_mismatch"
    BAD_SIGNATURE = "bad_signature"


@dataclass(frozen=True)
class WebhookAuth:
    """Authentication outcome + the reconciled call/payload on success."""

    outcome: WebhookOutcome
    call: PhoneCall | None = None
    payload: dict[str, Any] | None = None


def _nested(payload: dict[str, Any], *path: str) -> Any:
    """Walk a dotted path through nested dicts, returning None if any hop misses."""
    current: Any = payload
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def extract_call_id(payload: dict[str, Any]) -> str | None:
    """Extract our injected ``call_id`` (echoed back in dynamic_variables)."""
    value = _nested(
        payload, "data", "conversation_initiation_client_data", "dynamic_variables", "call_id"
    )
    return value if isinstance(value, str) and value else None


def extract_agent_id(payload: dict[str, Any]) -> str | None:
    """Extract the vendor ``agent_id`` that handled the conversation."""
    value = _nested(payload, "data", "agent_id")
    return value if isinstance(value, str) and value else None


def _parsed_object(body: bytes) -> dict[str, Any] | None:
    """The untrusted body as a JSON object; None for anything else."""
    try:
        payload = json.loads(body)
    except ValueError:  # a JSONDecodeError is one, and so is a body that is not text
        return None
    return payload if isinstance(payload, dict) else None


def _call_uuid(record: dict[str, Any]) -> UUID | None:
    """The call a record names, as the id LIA gave it; None when it names none it could have."""
    raw = extract_call_id(record)
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


async def authenticate_and_reconcile(
    body: bytes,
    sig_header: str,
    db: AsyncSession,
    *,
    vendor: TelephonyVendor,
    tolerance_seconds: int,
) -> WebhookAuth:
    """Foreign-filter → resolve → agent match → per-user HMAC verify.

    Returns a :class:`WebhookAuth` whose ``outcome`` tells the router whether to
    process (``OK``), silently drop with a 200 (any ``IGNORED_*``), or reject
    with a 4xx (``BAD_SIGNATURE``). No PII is logged on any path.

    Args:
        body: The raw request body — what the vendor signed.
        sig_header: The value of the vendor's signature header.
        db: Request session.
        vendor: The vendor whose route received the event.
        tolerance_seconds: The replay window.
    """
    payload = _parsed_object(body)
    if payload is None:
        return WebhookAuth(WebhookOutcome.IGNORED_MALFORMED)
    record = vendor.call_record(payload)
    if record is None:
        return WebhookAuth(WebhookOutcome.IGNORED_EVENT)
    call_id = _call_uuid(record)
    if call_id is None:
        return WebhookAuth(WebhookOutcome.IGNORED_MALFORMED)

    call = await TelephonyRepository(db).get_by_call_id(call_id)
    if call is None:
        return WebhookAuth(WebhookOutcome.IGNORED_UNKNOWN)

    connector = await ConnectorService(db).repository.get_by_user_and_type(
        call.user_id, vendor.connector_type
    )
    if connector is None:
        return WebhookAuth(WebhookOutcome.IGNORED_AGENT_MISMATCH)
    connector_agent_id = (connector.connector_metadata or {}).get("agent_id")
    if not connector_agent_id or extract_agent_id(record) != connector_agent_id:
        return WebhookAuth(WebhookOutcome.IGNORED_AGENT_MISMATCH)

    # The secret the row STORES, whatever the connector's status: a call placed
    # before its vendor was switched off still reports its end (ADR-280), and the
    # vendor delivers that end once.
    creds = stored_api_key_credentials(connector)
    secret = creds.api_secret if creds else None
    if not secret or not vendor.verify_signature(
        body, sig_header, secret, tolerance_seconds=tolerance_seconds
    ):
        return WebhookAuth(WebhookOutcome.BAD_SIGNATURE, call=call)

    return WebhookAuth(WebhookOutcome.OK, call=call, payload=record)
