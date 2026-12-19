"""Async client for the Fish Audio Agents API, on the PERSON's own key (ADR-393).

The same seam as the live listings beside it (``gemini_live_listing``,
``openai_live_listing``, ``elevenlabs_live_listing``): the live provider, the
phone and the API-key verifier all reach the vendor through this module, so
``connectors`` never imports ``live`` nor ``telephony``.

Everything below was MEASURED on the real API (2026-11-18, a throwaway agent on
the owner's test workspace) — the documentation, in public beta, contradicts
itself in several places:

- a session or a call runs the last PUBLISHED version of an agent; a
  configuration ``PATCH`` only moves the draft. ``POST …/publish`` with a
  ``config`` patches the draft AND publishes it, in one call; with nothing
  changed it answers ``created: false`` and creates no version; a stale
  ``expected_config_hash`` answers 409 ``reason: draft_changed``;
- ``PATCH /agents/{id}`` REPLACES ``overrides_allowed`` at once, no version
  created — an agent the API creates allows all six;
- two tools may share a name; a listing row is a summary without the tool's
  parameters, so a tool is read by id; ``PATCH /tools/{id}`` MERGES what is sent
  and refuses ``tool_type``; a delete answers 409 while any agent's draft names
  the tool, and knows no force;
- a refusal is ``{"status", "message"}`` with a ``reason`` code on a few
  conflicts, or a LIST of validation errors on 422.

A failure is classified by its status and that ``reason`` code, never by its
words (ADR-303); the words are logged at DEBUG only (ADR-317). The HTTP client
is built per call on the person's key and never kept (the singleton rule) —
measured 2026-11-18, sharing one pool across a preparation's reads bought
nothing: the vendor's own latency per request is what a start waits on, and
what shortens it is how many reads run at once (``read_tools``). Its TLS
context is the process's shared one (``utils/tls_context``): measured
2026-12-16, building a context per client spent about 1.15 s of the event
loop on a start's 74 tool reads.
``transport`` is the seam the tests drive with ``httpx.MockTransport``.
"""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

import httpx
import structlog

from src.core.constants import (
    DEFAULT_FISHAUDIO_BASE_URL,
    FISHAUDIO_AGENTS_HTTP_TIMEOUT_SECONDS,
    FISHAUDIO_AGENTS_LIST_MAX_PAGES,
    FISHAUDIO_AGENTS_PAGE_SIZE,
)
from src.core.vendor_refusal import VoiceVendorRefusal
from src.domains.voice_sessions.tool_sets import ToolRelease
from src.domains.voice_sessions.vendor_timing import send_to_vendor
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

_AGENTS_PATH = "/v1/agent"
#: The one field a tool keeps for life: sent at creation, refused by a rewrite.
_TOOL_KIND_FIELD = "tool_type"


class FishAudioAgentsError(VoiceVendorRefusal):
    """The vendor answered a refusal.

    Attributes:
        status_code: The HTTP status.
        reason: The vendor's own structured code when its body names one
            (``draft_changed`` …), else None.
        is_auth_error: The key no longer authenticates: retrying is pointless,
            the connector's key must be replaced.
    """

    def __init__(self, status_code: int, *, reason: str | None = None) -> None:
        self.status_code = status_code
        self.reason = reason
        self.is_auth_error = status_code == HTTPStatus.UNAUTHORIZED
        suffix = f" ({reason})" if reason else ""
        super().__init__(f"Fish Audio Agents API refused the request: {status_code}{suffix}")


#: What a vendor operation may fail with: a refusal, or a request that never got an answer.
FISHAUDIO_AGENTS_FAILURES: tuple[type[Exception], ...] = (FishAudioAgentsError, httpx.RequestError)


def _reason_of(response: httpx.Response) -> str | None:
    """The structured code of a refusal, when its body is an object naming one."""
    try:
        payload = response.json()
    except ValueError:
        return None
    reason = payload.get("reason") if isinstance(payload, dict) else None
    return reason if isinstance(reason, str) and reason else None


def _mapping(payload: object) -> dict[str, Any]:
    """A JSON object as a mapping; anything else as an empty one."""
    return payload if isinstance(payload, dict) else {}


class FishAudioAgentsClient:
    """Thin async wrapper over the Fish Audio Agents REST API."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = FISHAUDIO_AGENTS_HTTP_TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout_seconds
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=f"{DEFAULT_FISHAUDIO_BASE_URL}{_AGENTS_PATH}",
            headers=self._headers,
            timeout=self._timeout,
            transport=self._transport,
            verify=shared_http1_tls_context(),
        )

    async def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        async with self._client() as client:
            return await client.request(method, path, **kwargs)

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = await send_to_vendor(
                "fishaudio", method, path, lambda: self._send(method, path, **kwargs)
            )
        except httpx.RequestError as error:
            logger.warning(
                "fishaudio_agents_transport_error", method=method, error_type=type(error).__name__
            )
            # A missing answer is not a refusal: a write may have been acted
            # on. Its transport category is kept, its words are not.
            raise type(error)(
                "Fish Audio Agents API transport failed", request=error.request
            ) from error
        if response.status_code >= HTTPStatus.BAD_REQUEST:
            reason = _reason_of(response)
            logger.warning(
                "fishaudio_agents_refused",
                method=method,
                path=path,
                status_code=response.status_code,
                reason=reason,
            )
            # The vendor's prose may quote configuration or content: DEBUG only.
            logger.debug("fishaudio_agents_refusal_detail", text=response.text)
            raise FishAudioAgentsError(response.status_code, reason=reason)
        return response

    async def _pages(self, path: str, key: str) -> list[dict[str, Any]]:
        """Every row of a cursor-paged listing, bounded."""
        rows: list[dict[str, Any]] = []
        cursor: str | None = None
        for _page in range(FISHAUDIO_AGENTS_LIST_MAX_PAGES):
            params: dict[str, Any] = {"page_size": FISHAUDIO_AGENTS_PAGE_SIZE}
            if cursor:
                params["cursor"] = cursor
            payload = _mapping((await self._request("GET", path, params=params)).json())
            rows.extend(row for row in payload.get(key) or [] if isinstance(row, dict))
            cursor = payload.get("next_cursor")
            if not payload.get("has_more") or not isinstance(cursor, str) or not cursor:
                return rows
        logger.warning(
            "fishaudio_agents_listing_bounded",
            listing=key,
            pages=FISHAUDIO_AGENTS_LIST_MAX_PAGES,
            row_count=len(rows),
        )
        return rows

    # -- agents ----------------------------------------------------------------------

    async def authenticates(self) -> bool:
        """Whether the key authenticates, asked of ONE row of the agents listing.

        Returns:
            False when the vendor refuses the key itself.

        Raises:
            FishAudioAgentsError: On a refusal that says nothing of the key (a
                vendor error, a rate limit) — never read as a wrong key.
            httpx.RequestError: When the request got no answer.
        """
        try:
            await self._request("GET", "/agents", params={"page_size": 1})
        except FishAudioAgentsError as error:
            if error.is_auth_error:
                return False
            raise
        return True

    async def list_agents(self) -> list[dict[str, Any]]:
        """The workspace's active agents as the vendor serves them, page after page."""
        return await self._pages("/agents", "agents")

    async def create_agent(
        self, name: str, config: dict[str, Any], *, description: str = ""
    ) -> str:
        """Create an agent as a DRAFT carrying ``config`` atop the platform defaults.

        Measured 2026-11-18: the agent answers ``publication_state: draft`` and
        allows all six overrides; nothing runs it until it is published.

        Returns:
            The vendor's agent id.

        Raises:
            FishAudioAgentsError: On a refusal, and on an answer naming no id
                (``invalid_response``).
        """
        body: dict[str, Any] = {"name": name, "config": config}
        if description:
            body["description"] = description
        response = await self._request("POST", "/agents", json=body)
        agent_id = _mapping(response.json()).get("agent_id")
        if not isinstance(agent_id, str) or not agent_id:
            raise FishAudioAgentsError(response.status_code, reason="invalid_response")
        logger.info("fishaudio_agent_created", agent_id=agent_id)
        return agent_id

    async def delete_agent(self, agent_id: str) -> None:
        """Best-effort removal of an agent LIA created: never raises (the failure is logged)."""
        try:
            await self._request("DELETE", f"/agents/{agent_id}")
        except FISHAUDIO_AGENTS_FAILURES as error:
            logger.warning(
                "fishaudio_agent_delete_failed", agent_id=agent_id, error_type=type(error).__name__
            )

    async def get_agent(self, agent_id: str) -> dict[str, Any]:
        """The agent entity: its name, publication state and allowed overrides."""
        return _mapping((await self._request("GET", f"/agents/{agent_id}")).json())

    async def set_overrides_allowed(self, agent_id: str, allowed: Sequence[str]) -> None:
        """Replace what a session may override on the agent — at once, no version created."""
        await self._request(
            "PATCH", f"/agents/{agent_id}", json={"overrides_allowed": list(allowed)}
        )
        logger.info("fishaudio_agent_overrides_set", agent_id=agent_id, count=len(allowed))

    async def set_description(self, agent_id: str, description: str) -> None:
        """Replace what the portal shows under the agent's name — no version created."""
        await self._request("PATCH", f"/agents/{agent_id}", json={"description": description})
        logger.info("fishaudio_agent_described", agent_id=agent_id)

    async def get_draft_config(self, agent_id: str) -> dict[str, Any]:
        """The agent's DRAFT configuration, with its ``config_hash``."""
        return _mapping((await self._request("GET", f"/agents/{agent_id}/config")).json())

    async def live_version(self, agent_id: str) -> dict[str, Any] | None:
        """The version sessions run today, with its ``config``; None when never published."""
        listing = _mapping(
            (
                await self._request("GET", f"/agents/{agent_id}/versions", params={"page_size": 1})
            ).json()
        )
        versions = [row for row in listing.get("versions") or [] if isinstance(row, dict)]
        if not versions:
            return None
        number = versions[0].get("version_number")
        return _mapping(
            (await self._request("GET", f"/agents/{agent_id}/versions/{number}")).json()
        )

    async def publish(
        self,
        agent_id: str,
        *,
        config: dict[str, Any],
        title: str,
        expected_config_hash: str | None = None,
    ) -> dict[str, Any]:
        """Patch the draft with ``config`` and publish it, in one vendor call.

        Args:
            agent_id: The agent.
            config: The partial configuration, deep-merged by the vendor (a
                list is replaced whole).
            title: The new version's title.
            expected_config_hash: The draft the caller read; a draft that
                moved since is refused (409 ``draft_changed``) rather than
                published blind.

        Returns:
            The version, with ``created`` — False when the draft already was
            the live version (nothing published).
        """
        body: dict[str, Any] = {"config": config, "version_title": title}
        if expected_config_hash is not None:
            body["expected_config_hash"] = expected_config_hash
        published = _mapping(
            (await self._request("POST", f"/agents/{agent_id}/publish", json=body)).json()
        )
        logger.info(
            "fishaudio_agent_published",
            agent_id=agent_id,
            version_number=published.get("version_number"),
            created=published.get("created"),
        )
        return published

    # -- tools -----------------------------------------------------------------------

    async def create_tool(self, body: dict[str, Any]) -> str:
        """Create a workspace tool; returns the vendor's id.

        Raises:
            FishAudioAgentsError: On a refusal — and on an answer that names no
                id (``invalid_response``): raised as the vendor's own failure,
                so a set being created is rolled back rather than left half made.
        """
        response = await self._request("POST", "/tools", json=body)
        tool_id = _mapping(response.json()).get("tool_id")
        if not isinstance(tool_id, str) or not tool_id:
            raise FishAudioAgentsError(response.status_code, reason="invalid_response")
        logger.info("fishaudio_tool_created", tool_id=tool_id)
        return tool_id

    async def list_tools(self) -> list[dict[str, Any]]:
        """The workspace's tools as listed: a summary each, with its ``updated_at``.

        Measured 2026-12-17: a row carries the tool's ``updated_at``, the very stamp
        its entity serves, and any rewrite moves it — an identical one included.
        """
        return await self._pages("/tools", "tools")

    async def get_tool(self, tool_id: str) -> dict[str, Any] | None:
        """The tool as the workspace serves it, whole; None when it no longer holds it."""
        try:
            response = await self._request("GET", f"/tools/{tool_id}")
        except FishAudioAgentsError as error:
            if error.status_code == HTTPStatus.NOT_FOUND:
                return None
            raise
        return _mapping(response.json())

    async def update_tool(self, tool_id: str, body: dict[str, Any]) -> None:
        """Write LIA's body over the tool, under its id.

        The vendor merges what it is sent and refuses a tool's kind in a
        rewrite: everything LIA sends but the kind travels, and what was set by
        hand on a field LIA does not send stays the person's.
        """
        rewrite = {key: value for key, value in body.items() if key != _TOOL_KIND_FIELD}
        await self._request("PATCH", f"/tools/{tool_id}", json=rewrite)
        logger.info("fishaudio_tool_rewritten", tool_id=tool_id)

    async def release_tool(self, tool_id: str) -> ToolRelease:
        """Delete a workspace tool and say what became of it; never raises.

        Returns:
            ``freed`` (deleted), ``in_use`` (409: an agent's draft still names
            it, kept) or ``refused`` (any other answer, a lost request included).
        """
        try:
            await self._request("DELETE", f"/tools/{tool_id}")
        except FishAudioAgentsError as error:
            return "in_use" if error.status_code == HTTPStatus.CONFLICT else "refused"
        except httpx.RequestError:
            return "refused"
        return "freed"

    async def delete_tool(self, tool_id: str) -> None:
        """Best-effort removal of a tool LIA created: never raises (the refusal is logged)."""
        await self.release_tool(tool_id)

    # -- sessions --------------------------------------------------------------------

    async def create_session(self, body: dict[str, Any]) -> dict[str, Any]:
        """Create one conversation; returns the session token the browser connects with."""
        return _mapping((await self._request("POST", "/sessions", json=body)).json())

    async def end_session(self, session_id: str) -> None:
        """End a session server-side; one the vendor no longer holds is already ended."""
        try:
            await self._request("POST", f"/sessions/{session_id}/end")
        except FishAudioAgentsError as error:
            if error.status_code != HTTPStatus.NOT_FOUND:
                raise

    async def get_session(self, session_id: str) -> dict[str, Any]:
        """The session's record: its status, its duration, its items."""
        return _mapping((await self._request("GET", f"/sessions/{session_id}")).json())

    # -- telephony -------------------------------------------------------------------

    async def list_phone_numbers(self) -> list[dict[str, Any]]:
        """The team's phone numbers as the vendor serves them, page after page."""
        return await self._pages("/phone-numbers", "phone_numbers")

    async def create_phone_call(self, body: dict[str, Any], *, idempotency_key: str) -> str | None:
        """Dispatch one outbound dial; returns the session the call runs as.

        ``idempotency_key`` is the vendor's own guard on a dial (24 hours): the
        same key with the same body answers the call ALREADY placed, never a
        second one — a dial rings a real phone, and its answer may be lost.

        Returns:
            The session's id — or None when the vendor ACCEPTED the dial and its
            answer names no session. That is a call placed, which nobody can
            probe: never a refusal, or the caller would be told to try again
            and a second call would ring the same phone.

        Raises:
            FishAudioAgentsError: On a refusal — its ``reason`` is the vendor's
                structured code (``number_not_found``, ``agent_not_published``,
                ``destination_not_allowed``…).
            httpx.RequestError: When the request got no answer.
        """
        response = await self._request(
            "POST", "/phone-calls", json=body, headers={"Idempotency-Key": idempotency_key}
        )
        try:
            session_id = _mapping(response.json()).get("session_id")
        except ValueError:  # an accepted dial whose answer is not JSON is still accepted
            session_id = None
        if not isinstance(session_id, str) or not session_id:
            logger.warning("fishaudio_phone_call_dispatched_without_session")
            return None
        logger.info("fishaudio_phone_call_dispatched", session_id=session_id)
        return session_id


__all__ = ["FISHAUDIO_AGENTS_FAILURES", "FishAudioAgentsClient", "FishAudioAgentsError"]
