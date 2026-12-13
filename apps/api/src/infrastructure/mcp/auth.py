"""
MCP Authentication classes for per-user MCP servers.

Custom httpx2.Auth implementations for injecting authentication into the
MCP SDK v2 Streamable HTTP transport (the transport runs on httpx2; the
auth instances ride the httpx2.AsyncClient handed to it). The token-refresh
POST to the authorization server is an independent HTTP call and stays on
the httpx used by the rest of LIA.

Supports three strategies:
- MCPNoAuth: Pass-through (no auth header)
- MCPStaticTokenAuth: API Key or Bearer token (static header injection)
- MCPOAuth2Auth: OAuth 2.1 Bearer with auto-refresh on 401

Phase: evolution F2.1 — MCP Per-User
Created: 2026-02-28
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine, Generator
from contextlib import suppress
from secrets import token_urlsafe
from typing import TYPE_CHECKING, Any
from uuid import UUID

import anyio
import httpx2
import structlog

from src.core.config import settings
from src.core.constants import (
    MCP_OAUTH_REFRESH_LOCK_TTL_SECONDS,
    MCP_USER_DEFAULT_API_KEY_HEADER,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.infrastructure.mcp.catalogue_fingerprint import canonical_fingerprint
from src.infrastructure.mcp.oauth_error_codes import safe_oauth_error_code
from src.infrastructure.mcp.oauth_flow import is_safe_oauth_endpoint
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.mcp.oauth_transport import send_following_redirects
from src.infrastructure.mcp.utils import MCPAuthRequiredError

if TYPE_CHECKING:
    from src.domains.user_mcp.models import UserMCPServer

logger = structlog.get_logger(__name__)

_UNLOCK_OWNED_REFRESH = (
    "if redis.call('get', KEYS[1]) == ARGV[1] "
    "then return redis.call('del', KEYS[1]) else return 0 end"
)


class MCPRefreshTransientError(RuntimeError):
    """Refresh failed without proof that user credentials were revoked."""


class MCPRefreshCompletedByPeer(Exception):
    """Another worker persisted the rotation while this request waited."""

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.credentials = credentials


class MCPNoAuth(httpx2.Auth):
    """Pass-through authentication (no headers added)."""

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        yield request


class MCPStaticTokenAuth(httpx2.Auth):
    """
    Static token authentication for API Key or Bearer.

    Injects a fixed header (e.g., "Authorization: Bearer <token>"
    or "X-API-Key: <key>") into every request.
    """

    def __init__(self, header_name: str, header_value: str) -> None:
        self.header_name = header_name
        self.header_value = header_value

    @property
    def catalogue_identity(self) -> str:
        """Changing a static credential can change the server-visible catalogue."""
        return canonical_fingerprint({"header": self.header_name, "value": self.header_value})

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers[self.header_name] = self.header_value
        yield request


def _fingerprint(secret: str) -> str:
    """A secret's identity for comparison, never the secret itself."""
    return hashlib.sha256(secret.encode()).hexdigest()


#: RFC 6750 §3.1: the challenge of a bearer that is expired, revoked or malformed.
_INVALID_TOKEN_CHALLENGE = re.compile(r'error\s*=\s*"?invalid_token\b', re.IGNORECASE)


def _bearer_refused_for_good(response: httpx2.Response, creds: dict[str, Any]) -> bool:
    """Whether a 401 says the stored bearer can never authenticate again.

    Two facts say it, never the refusal alone: the token's own expiry has
    passed (``expires_at``, written when it was issued), or the server names it
    invalid (``WWW-Authenticate: Bearer error="invalid_token"``). A bare 401 on
    a token still within its lifetime may be a server's passing fault: it is
    logged, and the person is not asked to reconnect for it.

    Args:
        response: The refusal.
        creds: The stored credentials the request carried.

    Returns:
        True when one of the two facts holds.
    """
    expires_at = creds.get("expires_at")
    if isinstance(expires_at, int | float) and expires_at <= time.time():
        return True
    return bool(_INVALID_TOKEN_CHALLENGE.search(response.headers.get("www-authenticate", "")))


async def outside_transport_cancellation[T](make: Callable[[], Awaitable[T]]) -> T:
    """Run one database read or write of the auth flow to its end, then let a cancellation in.

    The MCP SDK sends every request from a task of its transport's AnyIO task
    group and cancels that group when the session ends or fails. AnyIO
    re-delivers the cancellation at EVERY await of the cancelled task, so a
    query cut there could not even terminate its connection: SQLAlchemy logged
    « Exception terminating connection » and the garbage collector reclaimed a
    connection nobody had checked in (production, 2026-11-19; 20 replays out of
    20 on the dev database). Shielded, the unit of work ends and the
    cancellation is delivered at the flow's next await. What bounds the wait is
    the database's alone — the pool's checkout timeout, asyncpg's connect
    timeout, the server's lock and idle-transaction bounds (ADR-304); there is
    no statement timeout, and an enclosing deadline waits for the unit to end.
    A native asyncio cancellation still cuts through: it is delivered once, and
    SQLAlchemy's own shielded termination then closes the connection cleanly.

    Args:
        make: Builds the database read or write; called once.

    Returns:
        What the read or write returned.
    """
    with anyio.CancelScope(shield=True):
        result = await make()
    return result


class MCPOAuth2Auth(httpx2.Auth):
    """
    OAuth 2.1 Bearer authentication with auto-refresh on 401.

    On first request, injects the stored access token.
    On 401 response, attempts to refresh using the refresh token.
    If refresh fails, marks the server as requiring re-authentication — and
    never replays that refused refresh token: the SDK's dual-era handshake
    sends a second request, which used to post the dead grant again.

    Callbacks use their own DB sessions (not request-scoped) since
    token refresh can happen at any time during pool usage.
    """

    requires_response_body = False

    def __init__(
        self,
        server_id: UUID,
        get_creds_fn: Callable[[], Coroutine[Any, Any, dict | None]],
        update_creds_fn: Callable[[dict], Coroutine[Any, Any, None]],
        mark_auth_required_fn: Callable[[], Coroutine[Any, Any, None]],
        token_endpoint: str,
        client_id: str | None = None,
        client_secret: str | None = None,
        resource: str | None = None,
        catalogue_scope: str = "",
        guarded_persistence: Callable[[dict | None, dict | None], Awaitable[bool]] | None = None,
    ) -> None:
        self.server_id = server_id
        self._get_creds_fn = get_creds_fn
        self._update_creds_fn = update_creds_fn
        self._mark_auth_required_fn = mark_auth_required_fn
        self._token_endpoint = token_endpoint
        self._client_id = client_id
        self._client_secret = client_secret
        self._resource = resource
        self._catalogue_scope = catalogue_scope
        self._guarded_persistence = guarded_persistence
        # A fingerprint of the refresh token the provider refused (never the secret).
        self._refused_refresh: str | None = None

    @property
    def catalogue_identity(self) -> str:
        """Rotating access tokens keep identity; changed OAuth scopes do not."""
        return canonical_fingerprint(
            {
                "endpoint": self._token_endpoint,
                "client_id": self._client_id,
                "resource": self._resource,
                "scope": self._catalogue_scope,
            }
        )

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        """Inject Bearer token, retry with refresh on 401.

        A 401 that no refresh token can answer requires the person when the
        bearer is refused for good (:func:`_bearer_refused_for_good`): the
        credentials can no longer authenticate and nothing can renew them.
        Before 2026-11-20 it ended the flow in silence — measured on Dropbox,
        which grants no refresh token by default: 106 refusals in 7 days, the
        server « active », offered to every turn, never shown to reconnect.
        """
        creds = await outside_transport_cancellation(self._get_creds_fn)
        if not creds or "access_token" not in creds:
            await self._mark_required(creds)
            yield request
            return

        request.headers["Authorization"] = f"Bearer {creds['access_token']}"
        response = yield request

        if response.status_code == 401 and not creds.get("refresh_token"):
            for_good = _bearer_refused_for_good(response, creds)
            logger.warning(
                "mcp_oauth_bearer_refused_without_refresh_token",
                server_id=str(self.server_id),
                requires_person=for_good,
            )
            if for_good:
                await self._mark_required(creds)
            return

        if response.status_code == 401:
            refresh = _fingerprint(creds["refresh_token"])
            if refresh == self._refused_refresh:
                await self._mark_required(creds)  # still said; the dead grant is not sent
                return
            logger.info(
                "mcp_oauth_token_expired_refreshing",
                server_id=str(self.server_id),
            )
            try:
                new_creds = await self._refresh_tokens(creds)
            except MCPRefreshCompletedByPeer as completed:
                new_creds = completed.credentials
            if new_creds:
                request.headers["Authorization"] = f"Bearer {new_creds['access_token']}"
                yield request
            else:
                self._refused_refresh = refresh
                await self._mark_required(creds)
                logger.warning(
                    "mcp_oauth_refresh_failed",
                    server_id=str(self.server_id),
                )

    async def _refresh_tokens(self, creds: dict) -> dict | None:
        """Exchange refresh token for new access token.

        Uses a Redis distributed lock to prevent concurrent refreshes from
        invalidating tokens (an MCP server's tokens are not the connectors': the
        connector refresh door is ``connectors/oauth_refresh.py``).

        The token endpoint may redirect to the host that answers (``oauth_transport``): the
        refresh follows it where the method is kept, one checked hop at a time.
        """
        lock_key = f"mcp_oauth_refresh_lock:{self.server_id}"
        lock_owner = token_urlsafe(24)
        lock_acquired, redis_available = await self._acquire_refresh_lock(lock_key, lock_owner)
        if redis_available and not lock_acquired:
            await self._wait_for_peer_refresh(creds)

        try:
            # Client identity: prefer the FRESH creds over the constructor
            # snapshot — a cached auth object must not replay a stale (or
            # missing) client_id after a re-registration updated the store.
            data = self._refresh_form(creds)

            # SEC-008: the endpoint was checked when the server was authorized, which may be
            # months ago; it is checked again where it is used, like every other OAuth call.
            # A refusal is transient: it proves nothing about the person's grant.
            if not await is_safe_oauth_endpoint(self._token_endpoint, phase="refresh"):
                raise MCPRefreshTransientError("MCP OAuth refresh endpoint failed its check")
            async with PinnedOAuthClient() as client:
                resp, _ = await send_following_redirects(
                    lambda target: client.post(
                        target, data=data, timeout=settings.mcp_oauth_http_timeout_seconds
                    ),
                    self._token_endpoint,
                    method="POST",
                    phase="refresh",
                    is_safe=lambda target: is_safe_oauth_endpoint(target, phase="refresh_redirect"),
                )

            if resp.status_code != 200:
                oauth_error = safe_oauth_error_code(resp)
                logger.error(
                    "mcp_oauth_refresh_http_error",
                    server_id=str(self.server_id),
                    status=resp.status_code,
                    # SEC-030: allowlisted RFC code only, never the raw body.
                    # Its absence cost a full misdiagnosis on 2026-09-02 (a
                    # 400 caused by our own missing client_id was read as a
                    # server-side token expiry).
                    oauth_error=oauth_error,
                )
                if oauth_error in {"invalid_grant", "interaction_required"}:
                    return None
                raise MCPRefreshTransientError(
                    "MCP OAuth refresh failed without revoked credentials"
                )

            token_data = resp.json()
            expires_in = int(token_data.get("expires_in", 3600))
            # Start from the STORED creds: the exchange only owns the token
            # fields. Rebuilding the dict from the response alone used to drop
            # client_id/client_secret/issuer, so every SECOND refresh posted
            # without client_id and died on 400 invalid_request (measured on
            # Era, 2026-09-02).
            new_credentials = {
                **creds,
                "access_token": token_data["access_token"],
                "refresh_token": token_data.get("refresh_token", creds["refresh_token"]),
                "expires_at": int(time.time()) + expires_in,
                "token_type": token_data.get("token_type", "Bearer"),
                "scope": token_data.get("scope", creds.get("scope", "")),
            }
            # Persist while still owning the distributed lock. Releasing it
            # before the DB write let another worker replay the old refresh
            # token and overwrite a successful rotation.
            await self._persist_refresh(creds, new_credentials)
            return new_credentials
        except MCPRefreshTransientError, MCPRefreshCompletedByPeer:
            raise
        except Exception as error:
            logger.error(
                "mcp_oauth_refresh_exception",
                server_id=str(self.server_id),
                error_type=type(error).__name__,
            )
            raise MCPRefreshTransientError("MCP OAuth refresh could not complete") from error
        finally:
            if lock_acquired:
                # Never remove a newer worker's lock after ours expired.
                with suppress(Exception):
                    from src.infrastructure.cache.redis import get_redis_session

                    redis = await get_redis_session()
                    await redis.eval(_UNLOCK_OWNED_REFRESH, 1, lock_key, lock_owner)

    @staticmethod
    async def _acquire_refresh_lock(lock_key: str, owner: str) -> tuple[bool, bool]:
        """Return (acquired, Redis available); an outage leaves refresh possible."""
        try:
            from src.infrastructure.cache.redis import get_redis_session

            redis = await get_redis_session()
            acquired = await redis.set(
                lock_key,
                owner,
                ex=max(
                    MCP_OAUTH_REFRESH_LOCK_TTL_SECONDS,
                    settings.mcp_oauth_http_timeout_seconds + 30,
                ),
                nx=True,
            )
            return bool(acquired), True
        except Exception:
            return False, False

    async def _mark_required(self, expected: dict | None) -> None:
        if self._guarded_persistence is not None:
            guarded = self._guarded_persistence
            await outside_transport_cancellation(lambda: guarded(expected, None))
        else:
            await outside_transport_cancellation(self._mark_auth_required_fn)

    async def _persist_refresh(self, expected: dict, replacement: dict) -> None:
        if self._guarded_persistence is not None:
            guarded = self._guarded_persistence
            if not await outside_transport_cancellation(lambda: guarded(expected, replacement)):
                raise MCPRefreshTransientError("MCP authentication changed during refresh")
        else:
            await outside_transport_cancellation(lambda: self._update_creds_fn(replacement))

    async def _wait_for_peer_refresh(self, creds: dict) -> None:
        """Never replay a refresh token while another request rotates it."""
        logger.info("mcp_oauth_refresh_lock_contention", server_id=str(self.server_id))
        for _ in range(5):
            await asyncio.sleep(0.1)
            fresh = await outside_transport_cancellation(self._get_creds_fn)
            if fresh and fresh.get("access_token") != creds.get("access_token"):
                raise MCPRefreshCompletedByPeer(fresh)
        raise MCPRefreshTransientError("MCP OAuth refresh is already in progress")

    def _refresh_form(self, creds: dict) -> dict[str, str]:
        """Use fresh stored registration fields, including rotated client identity."""
        data: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": creds["refresh_token"],
        }
        client_id = creds.get("client_id") or self._client_id
        client_secret = creds.get("client_secret") or self._client_secret
        if client_id:
            data["client_id"] = client_id
        if client_secret:
            data["client_secret"] = client_secret
        if self._resource:
            data["resource"] = self._resource
        return data


async def load_user_mcp_creds(
    server_id: UUID,
    display_name: str,
    *,
    expected_binding: tuple[UUID, str, str] | None = None,
) -> dict[str, Any] | None:
    """Fresh read of a user MCP server's stored OAuth credentials.

    Called on EVERY outgoing request by :class:`MCPOAuth2Auth`, so the status
    check below costs nothing extra — the row is already being read.

    Raises:
        MCPAuthRequiredError: When the stored status is ``auth_required``.
            Every call to that server is doomed until the user reconnects it;
            failing fast with the remedy replaces the 401 → refresh → 400
            dance this path used to replay on each call (six token-endpoint
            hits in one turn, measured 2026-09-02) and gives the model a
            message it can act on. A UI re-auth sets the status back to
            ``active``, which re-opens this path with no cache to invalidate.

    Args:
        server_id: The user MCP server row to read.
        display_name: Human-readable server name, used in the raised remedy.

    Returns:
        The decrypted credentials, or ``None`` when the server is gone or the
        stored blob is unreadable (the request then goes out unauthenticated,
        preserving the historical behaviour for servers with optional auth).
    """
    from src.domains.user_mcp.models import UserMCPServerStatus
    from src.domains.user_mcp.repository import UserMCPServerRepository
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        repo = UserMCPServerRepository(db)
        srv = await repo.get_by_id(server_id)
        if srv is None:
            return None
        if srv.status == UserMCPServerStatus.AUTH_REQUIRED.value:
            raise MCPAuthRequiredError(display_name)
        if expected_binding is not None and (
            srv.auth_type != "oauth2"
            or (srv.user_id, srv.url, (srv.oauth_metadata or {}).get("token_endpoint", ""))
            != expected_binding
        ):
            raise MCPAuthRequiredError(display_name)
        if srv.credentials_encrypted:
            try:
                result: dict[str, Any] = json.loads(decrypt_data(srv.credentials_encrypted))
                return result
            except ValueError, json.JSONDecodeError:
                return None
    return None


async def list_auth_required_server_names(user_id: UUID) -> list[str]:
    """Names of the user's enabled MCP servers awaiting re-authentication.

    The port through which agent context learns that a capability is one
    reconnection away rather than nonexistent: tool registration only loads
    ``active`` rows, so a disconnected server would otherwise vanish from the
    model's world (2026-09-02 incident — the model asserted "no access").
    Lives here, next to :func:`load_user_mcp_creds`, so the agents domain
    never imports the user_mcp domain directly (F009: no domain cycle).

    Args:
        user_id: The user whose servers to inspect.

    Returns:
        Sorted display names of enabled servers in ``auth_required`` status.
    """
    from src.domains.user_mcp.repository import UserMCPServerRepository
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        repo = UserMCPServerRepository(db)
        servers = await repo.get_auth_required_for_user(user_id)
        return [s.name for s in servers]


def _oauth_persistence(
    server_id: UUID, owner_id: UUID, token_endpoint: str, bound_url: str
) -> Callable[[dict | None, dict | None], Awaitable[bool]]:
    async def guarded_persistence(expected: dict | None, replacement: dict | None) -> bool:
        from src.domains.user_mcp.oauth_refresh import persist_matching_oauth_refresh

        return await persist_matching_oauth_refresh(
            server_id, owner_id, token_endpoint, bound_url, expected, replacement
        )

    return guarded_persistence


def _platform_auth(server: UserMCPServer) -> httpx2.Auth:
    """A platform's server: the platform's key, from its connector (ADR-413).

    Never in this server's row; a platform no version answers to sends no key.
    """
    from src.domains.user_mcp.platform_credentials import MCPPlatformAuth
    from src.domains.user_mcp.platforms import managed_platform_of, server_selection

    platform = managed_platform_of(server)
    if platform is None:
        return MCPNoAuth()
    return MCPPlatformAuth(server.user_id, platform, server_selection(server))


def _stored_credentials(server: UserMCPServer) -> dict[str, Any] | None:
    """The server's own decrypted credentials, or None (missing, unreadable)."""
    if not server.credentials_encrypted:
        logger.warning(
            "mcp_auth_missing_credentials",
            server_id=str(server.id),
            auth_type=server.auth_type,
        )
        return None
    try:
        creds: dict[str, Any] = json.loads(decrypt_data(server.credentials_encrypted))
    except ValueError, json.JSONDecodeError:
        logger.error(
            "mcp_auth_decrypt_failed",
            server_id=str(server.id),
        )
        return None
    return creds


def _static_auth(server: UserMCPServer, creds: dict[str, Any]) -> httpx2.Auth:
    """An API key or a bearer token in its header; nothing when the secret is empty."""
    from src.domains.user_mcp.models import UserMCPAuthType

    if server.auth_type == UserMCPAuthType.API_KEY.value:
        api_key = creds.get("api_key", "")
        if not api_key:
            logger.warning(
                "mcp_auth_empty_api_key",
                server_id=str(server.id),
            )
            return MCPNoAuth()
        return MCPStaticTokenAuth(
            header_name=creds.get("header_name", MCP_USER_DEFAULT_API_KEY_HEADER),
            header_value=api_key,
        )
    token = creds.get("token", "")
    if not token:
        logger.warning(
            "mcp_auth_empty_bearer_token",
            server_id=str(server.id),
        )
        return MCPNoAuth()
    return MCPStaticTokenAuth(
        header_name="Authorization",
        header_value=f"Bearer {token}",
    )


def build_auth_for_server(server: UserMCPServer) -> httpx2.Auth:
    """
    Factory: build the correct httpx2.Auth from a UserMCPServer's config.

    Decrypts stored credentials and instantiates the appropriate auth class.
    """
    from src.domains.user_mcp.models import UserMCPAuthType

    if server.auth_type == UserMCPAuthType.NONE.value:
        return MCPNoAuth()
    if server.auth_type == UserMCPAuthType.MANAGED.value:
        return _platform_auth(server)

    creds = _stored_credentials(server)
    if creds is None:
        return MCPNoAuth()
    if server.auth_type in (UserMCPAuthType.API_KEY.value, UserMCPAuthType.BEARER.value):
        return _static_auth(server, creds)

    if server.auth_type == UserMCPAuthType.OAUTH2.value:
        # Build async callbacks for credential management
        server_id = server.id
        display_name = server.name
        owner_id, bound_url = server.user_id, server.url

        async def get_creds() -> dict[str, Any] | None:
            return await load_user_mcp_creds(
                server_id, display_name, expected_binding=(owner_id, bound_url, token_endpoint)
            )

        async def update_creds(new_creds: dict) -> None:
            from src.domains.user_mcp.service import UserMCPServerService

            encrypted = encrypt_data(json.dumps(new_creds))
            await UserMCPServerService.update_oauth_credentials(server_id, encrypted)

        async def mark_auth_required() -> None:
            from src.domains.user_mcp.service import UserMCPServerService

            await UserMCPServerService.mark_auth_required(server_id)

        # Extract OAuth metadata for token endpoint
        oauth_metadata = server.oauth_metadata or {}
        token_endpoint = oauth_metadata.get("token_endpoint", "")

        if not token_endpoint:
            logger.error(
                "mcp_oauth_missing_token_endpoint",
                server_id=str(server_id),
            )
            return MCPNoAuth()

        return MCPOAuth2Auth(
            server_id=server_id,
            get_creds_fn=get_creds,
            update_creds_fn=update_creds,
            mark_auth_required_fn=mark_auth_required,
            token_endpoint=token_endpoint,
            client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"),
            resource=server.url,
            catalogue_scope=creds.get("scope", ""),
            guarded_persistence=_oauth_persistence(server_id, owner_id, token_endpoint, bound_url),
        )

    # Unknown auth type — pass through
    return MCPNoAuth()
