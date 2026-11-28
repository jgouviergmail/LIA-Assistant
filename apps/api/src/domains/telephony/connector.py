"""Telephony connector activation (custom multi-step wizard — spec §4.2).

Storage reuses ``ConnectorService.activate_api_key_connector``: the vendor API
key and the post-call webhook HMAC secret both live encrypted in
``credentials_encrypted`` (key → ``api_key``, webhook secret → ``api_secret``).
Only non-secret values go in ``connector_metadata`` (JSONB) — never the
secret: ``agent_id``, ``agent_phone_number_id``, ``caller_number_display``,
the ``agent_config_hash`` of the lazy re-sync, and (lot 7) the vendor ids of
the live tools with their ``live_tools_hash``.

Which vendor is chosen in the wizard; the connector TYPE records it, and the
``telephony`` category being exclusive, activating one switches the other off
(ADR-393). Everything the vendor is asked goes through its seam
(``vendor.TelephonyVendor``).
"""

from __future__ import annotations

import secrets
from typing import Any, Final
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ExternalServiceError, raise_invalid_input
from src.core.vendor_refusal import VOICE_VENDOR_FAILURES, VoiceVendorRefusal
from src.domains.connectors.api_key_credentials import stored_api_key_credentials
from src.domains.connectors.models import Connector, ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.telephony.agent_prompt import build_agent_config
from src.domains.telephony.callback import live_unavailable_reason
from src.domains.telephony.schemas import KeyValidationResult, PhoneNumberInfo
from src.domains.telephony.vendor import TelephonyVendor
from src.domains.telephony.vendors import (
    VendorResolver,
    active_telephony_connector,
    telephony_connectors,
    telephony_vendor,
)

logger = structlog.get_logger(__name__)

#: Connector metadata: the vendor ids of the owner calls' lookups (lot 7) and
#: of the Live mode's delegation tool (ADR-301), removed with the agent.
_LIVE_TOOL_IDS_KEY: Final = "live_tool_ids"
_DELEGATION_TOOL_ID_KEY: Final = "delegation_tool_id"
#: How many bytes of entropy a post-call signing secret LIA draws carries.
_WEBHOOK_SECRET_BYTES: Final = 32
#: What an upstream refusal is told as: the vendor's prose may quote
#: configuration or content, so it never reaches a response (ADR-317).
_REFUSED: Final = "Provider request refused"


def _key_name(vendor: TelephonyVendor) -> str:
    """How the stored key is labelled for the person."""
    return f"{vendor.display_name} Telephony"


class TelephonyConnectorService:
    """Per-user telephony connector lifecycle (full BYO), whichever the vendor."""

    def __init__(self, db: AsyncSession, *, vendor_of: VendorResolver | None = None) -> None:
        self.db = db
        self._vendor_of = vendor_of or telephony_vendor

    async def get_active(self, user_id: UUID) -> Connector | None:
        """Return the user's telephony connector iff one is active.

        The telephony capability guard: ``place_phone_call`` refuses to build a
        draft (and ``initiate_call`` refuses to dial) when this returns ``None``.
        """
        return await active_telephony_connector(ConnectorService(self.db), user_id)

    async def validate_key(
        self, api_key: str, *, connector_type: ConnectorType
    ) -> KeyValidationResult:
        """Ping the vendor's API to confirm the key authenticates."""
        try:
            ok = await self._vendor_of(connector_type).validate_key(api_key)
        except Exception as exc:  # noqa: BLE001 — any failure means the key is unusable
            logger.warning("telephony_key_validation_error", error_type=type(exc).__name__)
            ok = False
        return KeyValidationResult(
            is_valid=ok,
            message="valid" if ok else "invalid",  # localized by the router/UI
        )

    async def list_numbers(
        self, api_key: str, *, connector_type: ConnectorType
    ) -> list[PhoneNumberInfo]:
        """List the phone numbers of the user's vendor workspace an agent may call from."""
        vendor = self._vendor_of(connector_type)
        try:
            return await vendor.list_numbers(api_key)
        except VoiceVendorRefusal as exc:
            raise ExternalServiceError(
                service_name=vendor.service_name,
                detail=f"{vendor.display_name} phone-number listing failed: {_REFUSED}",
                status_code_upstream=exc.status_code,
            ) from exc

    async def activate(
        self,
        *,
        user_id: UUID,
        connector_type: ConnectorType,
        api_key: str,
        agent_phone_number_id: str,
        webhook_secret: str | None,
        user_language: str,
        user_name: str,
        caller_number_display: str | None = None,
    ) -> Connector:
        """Provision the LIA-controlled agent and persist the encrypted connector.

        The agent is created with what is LIA's (prompt, greeting, data
        contract, override permission). The model, the language, the voice,
        the audio format and the duration cap are set on the vendor's portal
        afterwards (owner decision, 2026-09-16 — activation runbook in
        ``docs/technical/TELEPHONY.md``) and never touched by a sync.

        The post-call signing secret is the person's where the vendor's
        webhook is set by hand on its portal, and drawn here where LIA writes
        the webhook on the agent itself — stored encrypted either way.
        """
        vendor = self._vendor_of(connector_type)
        if vendor.webhook_secret_from_person:
            if not webhook_secret:
                raise_invalid_input("webhook_secret is required for this telephony provider")
            secret = webhook_secret
        else:
            # LIA writes the post-call webhook on the agent: a base only this
            # machine resolves would be refused by the vendor, and — were it
            # accepted — no call would ever report its end. Said here, before
            # anything is created in the person's workspace.
            if live_unavailable_reason() is not None:
                raise_invalid_input(
                    "This telephony provider reports a call's end to this API: set "
                    "TELEPHONY_CALLBACK_BASE_URL (or API_URL) to a public address first."
                )
            secret = secrets.token_urlsafe(_WEBHOOK_SECRET_BYTES)
        cfg = build_agent_config(user_language, user_name, vendor.agent_toolbox)
        try:
            agent_id = await vendor.provision_agent(api_key, cfg, webhook_secret=secret)
        except VoiceVendorRefusal as exc:
            raise ExternalServiceError(
                service_name=vendor.service_name,
                detail=f"{vendor.display_name} agent provisioning failed: {_REFUSED}",
                status_code_upstream=exc.status_code,
            ) from exc

        metadata: dict[str, Any] = {
            "agent_id": agent_id,
            "agent_phone_number_id": agent_phone_number_id,
            "caller_number_display": caller_number_display,
            # Lazy re-sync anchor: initiate_call compares this against the
            # current config and rewrites the agent in place on drift.
            "agent_config_hash": vendor.agent_fingerprint(cfg, webhook_secret=secret),
        }
        connector_service = ConnectorService(self.db)
        await connector_service.activate_api_key_connector(
            user_id=user_id,
            connector_type=connector_type,
            api_key=api_key,
            api_secret=secret,  # webhook HMAC secret — encrypted, never in JSONB
            key_name=_key_name(vendor),
            metadata=metadata,
        )
        connector = await connector_service.repository.get_by_user_and_type(user_id, connector_type)
        if connector is None:  # pragma: no cover — just persisted above
            raise RuntimeError("telephony connector not found immediately after activation")
        logger.info(
            "telephony_connector_activated",
            user_id=str(user_id),
            agent_id=agent_id,
            vendor=vendor.service_name,
        )
        return connector

    async def deactivate(self, user_id: UUID) -> None:
        """Best-effort vendor cleanup, then remove every telephony connector row.

        A connector the exclusive category switched off when another vendor
        was activated is still the person's stored key, and its agent still
        sits in their workspace: unlinking telephony takes them all back.
        Deletion goes through ``ConnectorService.delete_connector`` so the
        Redis ``user_connectors`` cache is invalidated like every other
        disconnect — a direct row delete left the cached list serving the
        connector as still connected until its TTL expired.
        """
        connector_service = ConnectorService(self.db)
        for connector in await telephony_connectors(connector_service, user_id):
            metadata = connector.connector_metadata or {}
            # The key the row STORES, whatever its status: the door of whoever
            # ACTS answers only for an active connector, and would leave the
            # switched-off vendor's agent behind in the person's workspace.
            creds = stored_api_key_credentials(connector)
            if creds is not None:
                await self._release(connector, creds.api_key, metadata)
            await connector_service.delete_connector(user_id, connector.id)
        logger.info("telephony_connector_deactivated", user_id=str(user_id))

    async def _release(self, connector: Connector, api_key: str, metadata: dict[str, Any]) -> None:
        """Remove the agent and its tools from the person's workspace; never keeps the row.

        The cleanup is best effort, the removal is not: the stored key is the
        person's own record (ADR-280), and a vendor that refuses or cannot be
        reached must not hold it. What stays in the workspace is then theirs to
        delete on the vendor's portal, and the log says so.
        """
        vendor = self._vendor_of(connector.connector_type)
        try:
            # The tools go after the agent that referenced them.
            await vendor.release(
                api_key,
                agent_id=str(metadata["agent_id"]) if metadata.get("agent_id") else None,
                tool_ids=_recorded_tool_ids(metadata),
            )
        except VOICE_VENDOR_FAILURES as exc:
            logger.warning(
                "telephony_vendor_cleanup_failed",
                vendor=vendor.service_name,
                error_type=type(exc).__name__,
            )


def _recorded_tool_ids(metadata: dict[str, Any]) -> list[str]:
    """Every workspace tool the connector remembers: the lookups, then the delegation."""
    ids = [str(tool_id) for tool_id in (metadata.get(_LIVE_TOOL_IDS_KEY) or {}).values()]
    delegation = metadata.get(_DELEGATION_TOOL_ID_KEY)
    if delegation:
        ids.append(str(delegation))
    return ids
