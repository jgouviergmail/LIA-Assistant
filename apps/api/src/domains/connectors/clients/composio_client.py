"""Composio's API, on the person's own key (ADR-413).

Built on ``BaseAPIKeyClient`` (per-account rate limit, circuit breaker, retries, pooling).
Authenticated by an ``x-api-key`` header. Every failure leaves as a ``ComposioError``
carrying LIA's code, the status and the vendor's request id — never the vendor's message,
which can quote the request or a fragment of the key. A request that creates something
(a session, a Connect Link) is sent ONCE: its lost answer is a failure, never a second
creation (ADR-221 amendment 2026-10-29); reads, updates and deletions are resendable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from src.core.config import settings
from src.core.constants import (
    COMPOSIO_ACCOUNTS_PAGE_LIMIT,
    COMPOSIO_CLIENT_RATE_LIMIT_PER_SECOND,
    COMPOSIO_MAX_PAGES,
    COMPOSIO_TOOLKITS_PAGE_LIMIT,
    COMPOSIO_TOOLS_PAGE_LIMIT,
)
from src.core.exceptions import ConnectorAPIError, ExternalServiceError, MaxRetriesExceededError
from src.domains.connectors.clients.base_api_key_client import BaseAPIKeyClient
from src.domains.connectors.clients.composio_models import (
    ComposioAuthScheme,
    ComposioConnectedAccount,
    ComposioConnectLink,
    ComposioError,
    ComposioErrorCode,
    ComposioSession,
    ComposioTool,
    ComposioToolkit,
    auth_config_creation,
    classify,
    request_id_of,
    session_config,
    session_update,
)
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: Resendable requests keep the base client's attempts; a creation gets one.
_RESENDABLE_ATTEMPTS = 3
_SENT_ONCE = 1


class ComposioClient(BaseAPIKeyClient):
    """The person's Composio project, as LIA reads and configures it."""

    connector_type = ConnectorType.COMPOSIO
    auth_header_name = "x-api-key"
    auth_header_prefix = ""

    def __init__(self, user_id: UUID | None, credentials: APIKeyCredentials) -> None:
        """Build a client on the person's key.

        Args:
            user_id: The account (logging and the rate limit's scope); None for a check.
            credentials: The decrypted key.
        """
        super().__init__(
            user_id=user_id,
            credentials=credentials,
            rate_limit_per_second=COMPOSIO_CLIENT_RATE_LIMIT_PER_SECOND,
        )
        self.api_base_url = settings.composio_api_base_url

    def _get_http_timeout(self) -> float:
        return float(settings.composio_http_timeout_seconds)

    async def _call(
        self,
        operation: str,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        resendable: bool = True,
    ) -> dict[str, Any]:
        """One request, its failure said by LIA's code.

        Args:
            operation: A fixed label of the request (logged; never an identifier's value).
            method: The HTTP method.
            endpoint: The path under the API origin.
            params: Query parameters.
            body: The JSON body.
            resendable: Whether a transport failure may be resent (never a creation).

        Returns:
            The parsed answer.

        Raises:
            ComposioError: The request failed.
        """
        try:
            return await self._make_request(
                method,
                endpoint,
                params=params,
                json_data=body,
                max_retries=_RESENDABLE_ATTEMPTS if resendable else _SENT_ONCE,
            )
        except httpx.HTTPStatusError as error:
            raise self._failure(operation, error.response) from None
        except ConnectorAPIError as error:  # a 429 once its attempts are spent
            headers = getattr(error, "headers", None) or {}
            raise self._said(
                operation,
                ComposioError(
                    ComposioErrorCode.RATE_LIMITED,
                    status=error.upstream_status_code,
                    retry_after=headers.get("Retry-After"),
                ),
            ) from None
        except ExternalServiceError as error:  # 401/403, or an open circuit
            code = (
                ComposioErrorCode.KEY_REJECTED
                if error.error_type == "unauthorized"
                else ComposioErrorCode.UNAVAILABLE
            )
            raise self._said(operation, ComposioError(code)) from None
        except MaxRetriesExceededError, httpx.RequestError:
            raise self._said(operation, ComposioError(ComposioErrorCode.UNAVAILABLE)) from None

    def _failure(self, operation: str, response: httpx.Response) -> ComposioError:
        try:
            body = response.json()
        except ValueError:
            body = None
        parsed = body if isinstance(body, Mapping) else None
        return self._said(
            operation,
            ComposioError(
                classify(response.status_code, parsed),
                status=response.status_code,
                request_id=request_id_of(parsed),
            ),
        )

    async def _drain(
        self, operation: str, endpoint: str, params: dict[str, Any]
    ) -> list[Mapping[str, Any]]:
        """Every item of a listing, page after page (a cut would be a silent lie).

        Raises:
            ComposioError: A request failed, or the cursor never ended within
                ``COMPOSIO_MAX_PAGES`` (unavailable: a listing that never ends is broken).
        """
        items: list[Mapping[str, Any]] = []
        cursor: str | None = None
        for _ in range(COMPOSIO_MAX_PAGES):
            page_params = {**params, "cursor": cursor} if cursor else params
            raw = await self._call(operation, "GET", endpoint, params=page_params)
            items.extend(item for item in raw.get("items") or () if isinstance(item, Mapping))
            cursor = raw.get("next_cursor") or None
            if cursor is None:
                return items
        raise self._said(operation, ComposioError(ComposioErrorCode.UNAVAILABLE))

    def _session(self, operation: str, raw: Mapping[str, Any]) -> ComposioSession:
        """A session answer, refused unless it names itself and its endpoint is the vendor's.

        The person's key is sent to that endpoint: never to another origin.
        """
        session = ComposioSession.from_api(raw)
        vendor = urlsplit(settings.composio_api_base_url)
        endpoint = urlsplit(session.mcp_url)
        if not session.session_id or (endpoint.scheme, endpoint.netloc) != (
            vendor.scheme,
            vendor.netloc,
        ):
            raise self._said(operation, ComposioError(ComposioErrorCode.UNAVAILABLE))
        return session

    def _said(self, operation: str, error: ComposioError) -> ComposioError:
        # The operation's label, the code, the status, the request id: never the vendor's
        # message, never the key.
        logger.info(
            "composio_request_failed",
            operation=operation,
            code=error.code.value,
            status=error.status,
            request_id=error.request_id,
        )
        return error

    # --- Catalogue ------------------------------------------------------------------

    async def list_toolkits(self) -> tuple[ComposioToolkit, ...]:
        """The vendor's whole toolkit catalogue, page after page (largest pages).

        Raises:
            ComposioError: A request failed, or the cursor never ended.
        """
        items = await self._drain(
            "toolkits.list", "/api/v3/toolkits", {"limit": COMPOSIO_TOOLKITS_PAGE_LIMIT}
        )
        return tuple(ComposioToolkit.from_api(item) for item in items if item.get("slug"))

    async def list_tools(self, toolkit: str) -> tuple[ComposioTool, ...]:
        """The tools a session of this toolkit can expose, in the vendor's order.

        Read at the toolkit's latest version — unversioned, the listing serves a base
        version whose slugs a session refuses (measured 2026-12-09) — deprecated tools
        apart (a session leaves them out).
        """
        items = await self._drain(
            "tools.list",
            "/api/v3/tools",
            {
                "toolkit_slug": toolkit,
                "toolkit_versions": "latest",
                "limit": COMPOSIO_TOOLS_PAGE_LIMIT,
            },
        )
        tools = (ComposioTool.from_api(item) for item in items if item.get("slug"))
        return tuple(tool for tool in tools if not tool.deprecated)

    async def project_auth_config(self, toolkit: str) -> str | None:
        """The person's project's enabled auth config for this toolkit, when it holds one.

        A toolkit with no Composio-managed app needs it NAMED by its session.
        """
        items = await self._drain(
            "auth_configs.list",
            "/api/v3/auth_configs",
            {"toolkit_slug": toolkit, "limit": COMPOSIO_ACCOUNTS_PAGE_LIMIT},
        )
        return next(
            (
                str(item["id"])
                for item in items
                if str(item.get("status", "")).upper() == "ENABLED"
                and isinstance(item.get("toolkit"), Mapping)
                and item["toolkit"].get("slug") == toolkit
                and isinstance(item.get("id"), str)
                and item["id"]
            ),
            None,
        )

    async def auth_schemes(self, toolkit: str) -> tuple[ComposioAuthScheme, ...]:
        """How a toolkit authenticates and what creating its auth config asks for.

        Read from the toolkit ALONE, the one answer that says it — and only for that: its
        connection kind is the catalogue's reading (one toolkit alone comes in another
        shape, measured 2026-12-09).
        """
        raw = await self._call("toolkits.get", "GET", f"/api/v3/toolkits/{toolkit}")
        return tuple(
            ComposioAuthScheme.from_details(detail)
            for detail in raw.get("auth_config_details") or ()
            if isinstance(detail, Mapping) and detail.get("mode")
        )

    async def create_auth_config(
        self, toolkit: str, mode: str, name: str, credentials: Mapping[str, str]
    ) -> str:
        """Create a project auth config from the person's values (sent once).

        The values leave for Composio in this one request and are kept nowhere by LIA.

        Returns:
            The new config's id (ac_…).

        Raises:
            ComposioError: The vendor refused, failed, or named no config.
        """
        raw = await self._call(
            "auth_configs.create",
            "POST",
            "/api/v3.1/auth_configs",
            body=auth_config_creation(toolkit, mode, name, credentials),
            resendable=False,
        )
        created = raw.get("auth_config")
        identifier = created.get("id") if isinstance(created, Mapping) else None
        if not isinstance(identifier, str) or not identifier:
            raise self._said("auth_configs.create", ComposioError(ComposioErrorCode.UNAVAILABLE))
        return identifier

    # --- Sessions -------------------------------------------------------------------

    async def create_session(
        self,
        user_id: str,
        toolkit: str,
        tools: Sequence[str],
        *,
        auth_config: str | None = None,
    ) -> ComposioSession:
        """Create a session exposing these tools (sent once: a lost answer is a failure).

        Args:
            user_id: The Composio user (``lia-`` and the account's UUID).
            toolkit: The toolkit's slug.
            tools: The tool slugs to expose.
            auth_config: The project's auth config to authenticate with: required by a
                toolkit with no Composio-managed app.

        Returns:
            The session, its endpoint on the vendor's origin.
        """
        raw = await self._call(
            "sessions.create",
            "POST",
            "/api/v3.1/tool_router/session",
            body=session_config(user_id, toolkit, tools, auth_config),
            resendable=False,
        )
        return self._session("sessions.create", raw)

    async def update_session(
        self, session_id: str, toolkit: str, tools: Sequence[str]
    ) -> ComposioSession:
        """Change the tools a session exposes; its MCP address is kept.

        Args:
            session_id: The session (trs_…).
            toolkit: Its toolkit's slug.
            tools: The tool slugs to expose now.

        Returns:
            The session as the vendor now holds it.
        """
        raw = await self._call(
            "sessions.update",
            "PATCH",
            f"/api/v3.1/tool_router/session/{session_id}",
            body=session_update(toolkit, tools),
        )
        return self._session("sessions.update", raw)

    async def delete_session(self, session_id: str) -> None:
        """Delete a session; one already gone is no failure."""
        try:
            await self._call(
                "sessions.delete", "DELETE", f"/api/v3.1/tool_router/session/{session_id}"
            )
        except ComposioError as error:
            if error.code is not ComposioErrorCode.SESSION_MISSING:
                raise

    async def create_link(
        self, session_id: str, toolkit: str, callback_url: str
    ) -> ComposioConnectLink:
        """A Connect Link for one toolkit of a session (sent once: it starts an account)."""
        raw = await self._call(
            "sessions.link",
            "POST",
            f"/api/v3.1/tool_router/session/{session_id}/link",
            body={"toolkit": toolkit, "callback_url": callback_url},
            resendable=False,
        )
        link = ComposioConnectLink(
            redirect_url=str(raw.get("redirect_url", "")),
            connected_account_id=str(raw.get("connected_account_id", "")),
        )
        # Where the person is sent: an HTTPS page of the vendor's, naming its account.
        if not link.redirect_url.startswith("https://") or not link.connected_account_id:
            raise self._said("sessions.link", ComposioError(ComposioErrorCode.UNAVAILABLE))
        return link

    # --- Connected accounts ---------------------------------------------------------

    async def list_connected_accounts(
        self, user_id: str, toolkits: Sequence[str] = ()
    ) -> tuple[ComposioConnectedAccount, ...]:
        """Every connected account of a Composio user, optionally for some toolkits."""
        params: dict[str, Any] = {"user_ids": user_id, "limit": COMPOSIO_ACCOUNTS_PAGE_LIMIT}
        if toolkits:
            params["toolkit_slugs"] = ",".join(toolkits)
        items = await self._drain("accounts.list", "/api/v3/connected_accounts", params)
        return tuple(ComposioConnectedAccount.from_api(item) for item in items if item.get("id"))

    async def get_connected_account(self, account_id: str) -> ComposioConnectedAccount:
        """One connected account."""
        raw = await self._call("accounts.get", "GET", f"/api/v3/connected_accounts/{account_id}")
        return ComposioConnectedAccount.from_api(raw)

    async def delete_connected_account(self, account_id: str) -> None:
        """Delete a connected account; one already gone is no failure."""
        try:
            await self._call(
                "accounts.delete", "DELETE", f"/api/v3/connected_accounts/{account_id}"
            )
        except ComposioError as error:
            if error.code is not ComposioErrorCode.NOT_FOUND:
                raise

    async def check_key(self) -> None:
        """A free authenticated read: raises ``ComposioError`` when the key is refused."""
        await self._call("key.check", "GET", "/api/v3/connected_accounts", params={"limit": 1})


__all__ = ["ComposioClient"]
