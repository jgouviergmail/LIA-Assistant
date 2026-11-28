"""
MCP OAuth 2.1 Flow Handler.

Implements the MCP authentication specification:
- RFC 9728: Protected Resource Metadata discovery
- RFC 8414: Authorization Server Metadata
- RFC 7636: PKCE (S256 code challenge)
- RFC 7591: Dynamic Client Registration (optional)
- RFC 8707: Resource Indicators

Flow:
1. discover_auth_server() — find auth server from MCP endpoint
2. initiate_flow() — build authorization URL with PKCE
3. handle_callback() — exchange code for tokens

Phase: evolution F2.1 — MCP Per-User
Created: 2026-02-28
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any, Literal
from urllib.parse import urlencode, urlparse
from uuid import UUID

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    MCP_OAUTH_CLIENT_NAME,
    MCP_USER_OAUTH_CALLBACK_PATH,
    MCP_USER_OAUTH_STATE_REDIS_PREFIX,
    MCP_USER_OAUTH_STATE_TTL_SECONDS,
)
from src.core.native_client import is_native_client
from src.core.oauth.flow_handler import NATIVE_FLOW_METADATA_KEY
from src.core.security.utils import (
    encrypt_data,
    generate_code_challenge,
    generate_code_verifier,
    generate_state_token,
)
from src.infrastructure.mcp.oauth_application_guard import (
    MCPApplicationOAuthCheck,
    application_command_from_state,
    application_oauth_state,
    check_application_oauth,
)
from src.infrastructure.mcp.oauth_discovery_documents import (
    MCPAuthServerMetadata,
    authorization_metadata_urls,
    is_server_metadata,
    named_authorization_server,
    resource_metadata_urls,
    www_authenticate_parameter,
)
from src.infrastructure.mcp.oauth_error_codes import safe_oauth_error_code
from src.infrastructure.mcp.oauth_failure import MCPOAuthFailure, MCPOAuthFlowError
from src.infrastructure.mcp.oauth_http import PinnedOAuthClient
from src.infrastructure.mcp.oauth_issuer import names_issuer, refuse_another_issuer
from src.infrastructure.mcp.oauth_scopes import (
    CHALLENGED_SCOPE_KEY,
    RESOURCE_SCOPES_KEY,
    declared_scopes,
    select_authorization_scope,
)
from src.infrastructure.mcp.oauth_token_response import parse_token_response
from src.infrastructure.mcp.oauth_transport import (
    REDIRECTIONS_KEY,
    OAuthRedirection,
    OAuthRedirectRefused,
    merge_redirections,
    redirections_from_metadata,
    redirections_to_metadata,
    send_following_redirects,
)
from src.infrastructure.mcp.oauth_vendor_parameters import vendor_parameters_for
from src.infrastructure.mcp.security import validate_http_endpoint
from src.infrastructure.observability.log_facts import url_host

logger = structlog.get_logger(__name__)


# OIDC application_type derivation (spec 2026-07-28: clients MUST specify an
# appropriate application_type during Dynamic Client Registration). A callback
# served from a loopback host is a locally-hosted deployment → "native"; any
# public host → "web".
_NATIVE_CALLBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})


def oauth_redirect_uri() -> str | None:
    """This instance's MCP OAuth callback: the one door every reader goes through.

    The authorization request, the code exchange and a dynamic registration must send
    the SAME address, and a person who brings their own OAuth application declares it
    there (``GET /mcp/servers/known`` publishes it).

    Returns:
        ``MCP_USER_OAUTH_CALLBACK_BASE_URL`` followed by the callback path, or ``None``
        when the base URL is not configured (no OAuth flow can run).
    """
    base = getattr(settings, "mcp_user_oauth_callback_base_url", None)
    return f"{base}{MCP_USER_OAUTH_CALLBACK_PATH}" if base else None


def _derive_application_type(callback_url: str) -> str:
    """Derive the OIDC ``application_type`` from the OAuth callback address.

    Args:
        callback_url: The callback ``oauth_redirect_uri`` answers.

    Returns:
        ``"native"`` for loopback-hosted callbacks, ``"web"`` otherwise.
    """
    host = urlparse(callback_url).hostname or ""
    return "native" if host in _NATIVE_CALLBACK_HOSTS else "web"


def _binding_from_state(state_data: dict) -> str | None:
    """The binding a consent's state recorded at initiation.

    Args:
        state_data: The consumed state.

    Returns:
        The recorded binding, or ``None`` for a state written before bindings existed.
    """
    recorded = state_data.get("binding")
    return recorded if isinstance(recorded, str) else None


class MCPOAuthFlowHandler:
    """
    Handles the MCP OAuth 2.1 authentication flow.

    Manages discovery, authorization, and token exchange
    for per-user MCP server authentication.

    Must be used as an async context manager to ensure HTTP client cleanup::

        async with MCPOAuthFlowHandler() as handler:
            url, meta = await handler.initiate_flow(...)
    """

    def __init__(self) -> None:
        self._http_client = PinnedOAuthClient()
        self.application_command_id: UUID | None = None
        # What the consent was asked for, read back from the state by the callback.
        self.binding: str | None = None
        # The hosts this handler's requests were redirected to, said to the person.
        self.redirections: tuple[OAuthRedirection, ...] = ()

    async def __aenter__(self) -> MCPOAuthFlowHandler:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http_client.aclose()

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._http_client.aclose()

    @staticmethod
    async def _is_safe_endpoint(url: str, *, phase: str) -> bool:
        """Whether a discovered OAuth endpoint may be contacted (SEC-008).

        The MCP server's own URL is validated when the server is created or
        updated (``user_mcp/service.py`` calls ``validate_http_endpoint``), but
        every endpoint reached *afterwards* comes out of a response body the
        server controls: ``authorization_servers[0]``, the ``resource_metadata``
        URL in a ``WWW-Authenticate`` header, ``authorization_endpoint``,
        ``token_endpoint``, ``registration_endpoint``. Without this check a
        user-registered MCP server could steer the backend at internal hosts, or
        receive an authorization code at an origin that was never approved.

        Reusing ``validate_http_endpoint`` keeps one single rule (HTTPS only,
        hostname blocklist, resolved IP not private/loopback/link-local/
        metadata/reserved) — the same one already enforced at registration, so a
        server that is legitimate today stays legitimate.

        Args:
            url: Endpoint URL to check.
            phase: Protocol phase, for the rejection log (no URL is logged).

        Returns:
            True when the endpoint is safe to contact.
        """
        is_valid, error = await validate_http_endpoint(url)
        if not is_valid:
            # The URL is attacker-influenced: log the host only, never the full
            # URL (it can carry query parameters).
            logger.warning(
                "mcp_oauth_endpoint_rejected",
                phase=phase,
                host=url_host(url) or "unparseable",
                reason=error,
            )
        return is_valid

    async def _send(
        self,
        send: Callable[[str], Awaitable[httpx.Response]],
        url: str,
        *,
        method: Literal["GET", "POST"],
        phase: str,
    ) -> tuple[httpx.Response, tuple[OAuthRedirection, ...]]:
        """Send one request to an authorization server through the redirect door.

        Args:
            send: Sends the request to an address with ``self._http_client``.
            url: The address, which the caller has already checked.
            method: ``POST`` for a request carrying a body.
            phase: The protocol phase, for the logs.

        Returns:
            The answer, and the hops that left their host (``oauth_transport``).
        """
        return await send_following_redirects(
            send,
            url,
            method=method,
            phase=phase,
            is_safe=lambda target: self._is_safe_endpoint(target, phase=f"{phase}_redirect"),
        )

    async def discover_auth_server(self, mcp_url: str) -> MCPAuthServerMetadata:
        """
        Discover the OAuth authorization server for an MCP endpoint.

        Follows the MCP auth spec:
        1. Try RFC 9728 Protected Resource Metadata (.well-known/oauth-protected-resource:
           the host's root document, then the server's path inserted — ``resource_metadata_urls``
           says why the root keeps its precedence)
        2. Try sending unauthenticated request → parse WWW-Authenticate header
        3. Fetch authorization server metadata (RFC 8414)
        4. Fallback: .well-known/openid-configuration

        The metadata carries what the resource declared and the challenge named
        (``oauth_scopes``): the scopes come from the SAME document that named the server.

        Raises:
            MCPOAuthFlowError: If no authorization server can be discovered, or its metadata
                cannot be read.
        """
        parsed = urlparse(mcp_url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"

        # Strategy 1: .well-known/oauth-protected-resource (RFC 9728 §3.1)
        for address in resource_metadata_urls(mcp_url):
            metadata = await self._from_protected_resource(address, challenged_scope=None)
            if metadata:
                return metadata

        # Strategy 2: Unauthenticated request → WWW-Authenticate header
        # SEC-008: `mcp_url` was validated when the server was registered, but
        # that was another point in time — DNS can have moved since (TOCTOU).
        # Revalidating immediately before the call costs one lookup and makes
        # the check hold at the moment it matters. A rejection only skips this
        # strategy; discovery continues with the well-known probes below, which
        # carry their own check.
        challenged_scope: str | None = None
        if await self._is_safe_endpoint(mcp_url, phase="www_authenticate_probe"):
            with suppress(httpx.HTTPError):
                resp = await self._http_client.get(mcp_url)
                if resp.status_code == 401:
                    www_auth = resp.headers.get("www-authenticate", "")
                    challenged_scope = www_authenticate_parameter(www_auth, "scope")
                    rm_url = www_authenticate_parameter(www_auth, "resource_metadata")
                    if rm_url:
                        metadata = await self._from_protected_resource(
                            rm_url, challenged_scope=challenged_scope
                        )
                        if metadata:
                            return metadata

        # Strategies 3 and 4: the server's own host as its authorization server (RFC 8414, then
        # OpenID Connect).
        for address in authorization_metadata_urls(base_url):
            document = await self._try_fetch_json(
                address, usable=is_server_metadata, issuer=base_url
            )
            if document:
                return MCPAuthServerMetadata(document, challenged_scope=challenged_scope)

        raise MCPOAuthFlowError(
            MCPOAuthFailure.AUTHORIZATION_SERVER_NOT_FOUND,
            f"Could not discover OAuth authorization server for {mcp_url}. "
            "The server may not support OAuth 2.1 authentication.",
        )

    async def initiate_flow(
        self,
        server_id: UUID,
        user_id: UUID,
        mcp_url: str,
        cached_metadata: dict | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        requested_scopes: str | None = None,
        stored_issuer: str | None = None,
        *,
        application_command_id: UUID | None = None,
        application_check: MCPApplicationOAuthCheck | None = None,
        binding: str | None = None,
    ) -> tuple[str, dict]:
        """
        Build the OAuth authorization URL with PKCE.

        Args:
            server_id: User MCP server identifier.
            user_id: Owner of the server.
            mcp_url: The MCP endpoint URL (RFC 8707 resource indicator).
            cached_metadata: Previously discovered auth server metadata.
            client_id: Stored or pre-registered OAuth client identifier.
            client_secret: Matching client secret, when one exists.
            requested_scopes: User-specified scopes overriding discovery.
            stored_issuer: Issuer the stored client credentials were obtained
                from. When the discovered issuer differs, the credentials are
                discarded and re-registration runs against the new server
                (spec 2026-07-28: credentials are bound to their issuer).
            application_command_id: The assistant command this consent serves, if any.
            application_check: The assistant's guard, run before every effect.
            binding: An opaque witness of the server row the consent is asked for,
                kept in the state and handed back to the callback (``self.binding``).

        Returns:
            Tuple of (authorization_url, metadata_to_cache).

        Raises:
            MCPOAuthFlowError: The authorization cannot start, for the reason it names
                (``MCPOAuthFailure``).
        """
        await check_application_oauth(server_id, user_id, application_command_id, application_check)
        metadata = await self._server_metadata(mcp_url, cached_metadata)

        if not metadata.supports_pkce_s256:
            raise MCPOAuthFlowError(
                MCPOAuthFailure.PKCE_UNSUPPORTED,
                "MCP OAuth server does not support PKCE S256 "
                "(required by MCP auth specification)",
            )

        selection = select_authorization_scope(
            requested=requested_scopes,
            challenged=metadata.challenged_scope,
            resource_scopes=metadata.resource_scopes_supported,
            server_scopes=metadata.scopes_supported,
        )
        resolved_client_id, resolved_client_secret = await self._resolve_client(
            metadata,
            mcp_url,
            server_id=server_id,
            client_id=client_id,
            client_secret=client_secret,
            stored_issuer=stored_issuer,
            scope=selection.scope,
        )

        # Generate PKCE
        code_verifier = generate_code_verifier()
        code_challenge = generate_code_challenge(code_verifier)

        # Generate state token (CSRF)
        state = generate_state_token()

        # Store state in Redis (single-use, TTL 5min)
        # Sensitive fields (code_verifier, client_secret) are encrypted at rest
        state_data = {
            "server_id": str(server_id),
            "user_id": str(user_id),
            "code_verifier": encrypt_data(code_verifier),
            "mcp_url": mcp_url,
            "client_id": resolved_client_id,
            "client_secret": (
                encrypt_data(resolved_client_secret) if resolved_client_secret else None
            ),
            "token_endpoint": metadata.token_endpoint,
            # RFC 9207: recorded issuer, validated against the callback `iss`
            "issuer": metadata.issuer or None,
            "binding": binding,
        }
        # Remember which surface started this, so the callback can send the
        # user back where they came from (ADR-246). Unlike the connector flows,
        # this state is CONSUMED in the callback, which therefore already holds
        # the payload — no peek is needed there.
        if is_native_client():
            state_data[NATIVE_FLOW_METADATA_KEY] = True

        await check_application_oauth(server_id, user_id, application_command_id, application_check)
        state_data.update(application_oauth_state(application_command_id))
        await self._store_state(state, state_data)

        # Build redirect URI
        redirect_uri = oauth_redirect_uri()
        if redirect_uri is None:
            raise MCPOAuthFlowError(
                MCPOAuthFailure.CALLBACK_NOT_CONFIGURED,
                "MCP_USER_OAUTH_CALLBACK_BASE_URL must be configured for OAuth flows",
            )

        # Build authorization URL: the scope is the selection's (``oauth_scopes``), absent when
        # it selected none.
        params = {
            "response_type": "code",
            "client_id": resolved_client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "scope": selection.scope or "",
        }
        # OpenID Connect Core §11: ``offline_access`` is honoured only with ``prompt=consent``.
        if selection.asks_offline_access:
            params["prompt"] = "consent"
        # RFC 8707: Resource Indicators
        params["resource"] = mcp_url

        # Remove empty params
        params = {k: v for k, v in params.items() if v}
        # What this authorization server requires beyond OAuth, declared by its issuer
        # (``oauth_vendor_parameters``): added where the request has no such key, never over one.
        vendor_parameters = vendor_parameters_for(metadata.issuer)
        for name, value in vendor_parameters.items():
            params.setdefault(name, value)

        # SEC-002/SEC-008: `authorization_endpoint` comes from the server's own
        # metadata (or from its cached copy) and is handed to the browser, which
        # assigns it to `window.location`. An unvalidated value there is a
        # navigation primitive — `javascript:`/`data:` would execute in the LIA
        # origin, and a private host would turn the browser into an SSRF probe.
        # Validate before building the URL, and fail the flow rather than
        # returning something the frontend has to second-guess.
        if not await self._is_safe_endpoint(
            metadata.authorization_endpoint, phase="authorization_endpoint"
        ):
            raise MCPOAuthFlowError(
                MCPOAuthFailure.AUTHORIZATION_ENDPOINT_REFUSED,
                "The MCP server advertised an unusable authorization endpoint "
                "(it must be an HTTPS URL on a public host).",
            )

        auth_url = f"{metadata.authorization_endpoint}?{urlencode(params)}"

        logger.info(
            "mcp_oauth_flow_initiated",
            server_id=str(server_id),
            user_id=str(user_id),
            auth_server=metadata.issuer,
            scope_source=selection.source,
            scope_count=len(selection.tokens),
            offline_access_requested=selection.asks_offline_access,
            vendor_parameters=sorted(vendor_parameters),
        )

        return auth_url, self._metadata_cache(metadata, requested_scopes)

    async def _server_metadata(
        self, mcp_url: str, cached_metadata: dict | None
    ) -> MCPAuthServerMetadata:
        """The authorization server's metadata: the cached discovery, else a new one.

        A cache written before the resource's scopes were kept (2026-11-25) does not say what
        the resource declares: reusing it would ask the server's whole list again, so it is
        refreshed by a discovery like a first sign-in.

        Args:
            mcp_url: The MCP endpoint the discovery starts from.
            cached_metadata: The discovery cached on the server record, if any.

        Returns:
            The metadata the authorization runs with.
        """
        if (
            cached_metadata
            and "authorization_endpoint" in cached_metadata
            and RESOURCE_SCOPES_KEY in cached_metadata
        ):
            # A reused discovery keeps the redirections it crossed when it was made.
            self.redirections = merge_redirections(
                redirections_from_metadata(cached_metadata), self.redirections
            )
            return MCPAuthServerMetadata.from_cache(cached_metadata)
        return await self.discover_auth_server(mcp_url)

    async def _resolve_client(
        self,
        metadata: MCPAuthServerMetadata,
        mcp_url: str,
        *,
        server_id: UUID,
        client_id: str | None,
        client_secret: str | None,
        stored_issuer: str | None,
        scope: str | None,
    ) -> tuple[str, str | None]:
        """The OAuth client this authorization runs with: the stored one, else a registered one.

        Issuer binding (spec 2026-07-28): credentials from authorization server A are never
        sent to server B. Only a positively-detected change triggers rebinding — a legacy
        record with no recorded issuer (or metadata without one) stays untouched.

        Args:
            metadata: The authorization server's metadata.
            mcp_url: The MCP endpoint (sent to a dynamic registration).
            server_id: The server, for the log.
            client_id: The stored or pre-registered client, if any.
            client_secret: Its secret, when one exists.
            stored_issuer: The issuer the stored client was obtained from.
            scope: The scope the authorization will ask, announced to a registration.

        Returns:
            The client identifier and its secret.

        Raises:
            MCPOAuthFlowError: ``ISSUER_CHANGED`` when the stored client belongs to another
                authorization server and none could be registered; ``CLIENT_REQUIRED`` when
                there is no client at all.
        """
        issuer_changed = bool(
            stored_issuer and metadata.issuer and stored_issuer != metadata.issuer
        )
        if issuer_changed and client_id:
            logger.warning(
                "mcp_oauth_issuer_changed",
                server_id=str(server_id),
                previous_issuer_host=url_host(stored_issuer) or "unparseable",
                new_issuer_host=url_host(metadata.issuer) or "unparseable",
            )
            client_id, client_secret = None, None

        # Dynamic Client Registration (RFC 7591) when no client is stored.
        if not client_id and metadata.registration_endpoint:
            registered = await self._try_dynamic_registration(
                metadata.registration_endpoint, mcp_url, scope=scope
            )
            if registered:
                client_id = registered.get("client_id")
                client_secret = registered.get("client_secret")

        if client_id:
            return client_id, client_secret
        if issuer_changed:
            raise MCPOAuthFlowError(
                MCPOAuthFailure.ISSUER_CHANGED,
                "The authorization server for this MCP server has changed. "
                "The stored OAuth client cannot be reused and re-registration "
                "with the new server was not possible — update the server "
                "configuration with credentials issued by the new "
                "authorization server.",
            )
        raise MCPOAuthFlowError(
            MCPOAuthFailure.CLIENT_REQUIRED,
            "No client_id available for OAuth flow. "
            "Provide oauth_client_id in server configuration, "
            "or the auth server must support Dynamic Client Registration (RFC 7591).",
        )

    def _metadata_cache(
        self, metadata: MCPAuthServerMetadata, requested_scopes: str | None
    ) -> dict[str, Any]:
        """What the server record caches of this authorization's discovery.

        Args:
            metadata: The authorization server's metadata.
            requested_scopes: The scopes the person asked for, kept with the discovery.

        Returns:
            The endpoints and issuer, what the resource declared and the challenge named (both
            always written: their presence marks a discovery that knows them), the person's
            scopes, and the other hosts this authorization goes through (for the person to read).
        """
        cache: dict[str, Any] = {
            "issuer": metadata.issuer,
            "authorization_endpoint": metadata.authorization_endpoint,
            "token_endpoint": metadata.token_endpoint,
            "registration_endpoint": metadata.registration_endpoint,
            "scopes_supported": metadata.scopes_supported,
            "code_challenge_methods_supported": metadata.code_challenge_methods_supported,
            RESOURCE_SCOPES_KEY: metadata.resource_scopes_supported,
            CHALLENGED_SCOPE_KEY: metadata.challenged_scope,
        }
        if requested_scopes:
            cache["requested_scopes"] = requested_scopes
        if self.redirections:
            cache[REDIRECTIONS_KEY] = redirections_to_metadata(self.redirections)
        return cache

    async def handle_callback(
        self,
        code: str,
        state: str,
        iss: str | None = None,
        *,
        application_check: MCPApplicationOAuthCheck | None = None,
    ) -> tuple[UUID, UUID, str]:
        """
        Exchange authorization code for tokens.

        Args:
            code: Authorization code returned by the authorization server.
            state: CSRF state token (single-use, consumed from Redis).
            iss: Issuer identifier from the authorization response (RFC 9207).
                When present AND an issuer was recorded at initiation, the two
                MUST match or the code is never redeemed. Absent on either
                side, validation is skipped (many providers do not emit it).

        Returns:
            Tuple of (server_id, user_id, encrypted_credentials).

        Raises:
            ValueError: If state is invalid/expired, the ``iss`` parameter
                does not match the recorded issuer, or token exchange fails.
        """
        # Validate and consume state (single-use)
        state_data = await self._consume_state(state)
        if not state_data:
            raise ValueError("Invalid or expired OAuth state token")
        self.application_command_id = application_command_from_state(state_data)
        self.binding = _binding_from_state(state_data)

        # RFC 9207: a present `iss` is checked BEFORE the authorization code goes anywhere.
        recorded_issuer = state_data.get("issuer")
        refuse_another_issuer(iss, recorded_issuer)

        from src.core.security.utils import decrypt_data

        server_id = UUID(state_data["server_id"])
        user_id = UUID(state_data["user_id"])
        await check_application_oauth(
            server_id, user_id, self.application_command_id, application_check
        )
        code_verifier = decrypt_data(state_data["code_verifier"])
        token_endpoint = state_data["token_endpoint"]
        client_id = state_data["client_id"]
        client_secret = (
            decrypt_data(state_data["client_secret"]) if state_data.get("client_secret") else None
        )
        mcp_url = state_data["mcp_url"]

        # Build redirect URI (must match initiate_flow)
        redirect_uri = oauth_redirect_uri()
        if redirect_uri is None:
            raise ValueError("MCP_USER_OAUTH_CALLBACK_BASE_URL must be configured for OAuth flows")

        # Exchange code for tokens
        token_data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
            "client_id": client_id,
            "resource": mcp_url,
        }
        if client_secret:
            token_data["client_secret"] = client_secret

        # SEC-008: this POST carries the authorization code, the PKCE verifier
        # and possibly the client secret. `token_endpoint` was discovered from
        # the server's metadata and stored in Redis at initiation, so revalidate
        # it here — the destination must never be inferred from data we did not
        # re-check at the moment of use.
        if not await self._is_safe_endpoint(token_endpoint, phase="token_endpoint"):
            raise ValueError(
                "Refusing to send the authorization code to an unvalidated token endpoint."
            )

        await check_application_oauth(
            server_id, user_id, self.application_command_id, application_check
        )
        try:
            resp, _ = await self._send(
                lambda target: self._http_client.post(
                    target,
                    data=token_data,
                    headers={"Accept": "application/json"},
                    timeout=settings.mcp_oauth_http_timeout_seconds,
                ),
                token_endpoint,
                method="POST",
                phase="token_endpoint",
            )
        except httpx.HTTPError as e:
            raise ValueError(f"Token exchange failed: {e}") from e
        except OAuthRedirectRefused as refusal:
            # The code went nowhere but the endpoint that was checked.
            raise ValueError(f"Token exchange failed: redirect {refusal.reason}") from refusal

        if resp.status_code != 200:
            logger.error(
                "mcp_oauth_token_exchange_http_error",
                status_code=resp.status_code,
                # SEC-030: never log the provider-controlled body.
                oauth_error=safe_oauth_error_code(resp),
                content_type=resp.headers.get("content-type", "")[:64],
                body_bytes=len(resp.content),
            )
            raise ValueError(
                f"Token exchange returned HTTP {resp.status_code}. "
                "Check server logs for details."
            )

        tokens = parse_token_response(resp)

        if "access_token" not in tokens:
            logger.error(
                "mcp_oauth_token_response_missing_access_token",
                response_keys=list(tokens.keys()),
            )
            raise ValueError(
                "Token endpoint response missing 'access_token'. " "Check server logs for details."
            )

        # Build credentials to store (encrypted)
        expires_in = int(tokens.get("expires_in", 3600))
        creds = {
            "access_token": tokens["access_token"],
            "refresh_token": tokens.get("refresh_token"),
            "expires_at": int(time.time()) + expires_in,
            "token_type": tokens.get("token_type", "Bearer"),
            "scope": tokens.get("scope", ""),
            "client_id": client_id,
            "client_secret": client_secret,
            # Issuer binding: later flows compare this against the discovered
            # issuer and re-register when the authorization server changed.
            "issuer": recorded_issuer,
        }
        encrypted_creds = encrypt_data(json.dumps(creds))

        granted = tokens.get("scope")
        logger.info(
            "mcp_oauth_tokens_exchanged",
            server_id=str(server_id),
            user_id=str(user_id),
            has_refresh_token=bool(tokens.get("refresh_token")),
            granted_scope_count=len(granted.split()) if isinstance(granted, str) else 0,
        )

        await check_application_oauth(
            server_id, user_id, self.application_command_id, application_check
        )
        return server_id, user_id, encrypted_creds

    # =========================================================================
    # Private helpers
    # =========================================================================

    async def _from_protected_resource(
        self, address: str, *, challenged_scope: str | None
    ) -> MCPAuthServerMetadata | None:
        """The authorization server a protected-resource document names, with its scopes.

        Args:
            address: Where the protected-resource document is read.
            challenged_scope: The ``scope`` the server's challenge named, if one was read.

        Returns:
            The named server's metadata carrying the document's ``scopes_supported``, or ``None``
            when the document names no server to use.

        Raises:
            MCPOAuthFlowError: The named server's metadata cannot be read
                (``_fetch_auth_server_metadata``).
        """
        document = await self._try_fetch_json(address, usable=named_authorization_server)
        server = named_authorization_server(document) if document else None
        if document is None or server is None:
            return None
        metadata = await self._fetch_auth_server_metadata(server)
        metadata.resource_scopes_supported = declared_scopes(document.get("scopes_supported"))
        metadata.challenged_scope = challenged_scope
        return metadata

    async def _try_fetch_json(
        self,
        url: str,
        *,
        usable: Callable[[dict[str, Any]], object] | None = None,
        issuer: str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a discovery document, returning None when there is none to use.

        SEC-008: this is the single funnel for every discovery GET, so the SSRF
        check lives here. A rejected endpoint returns ``None`` — the same shape
        as "not found" — which lets the caller fall through to the next
        discovery strategy instead of surfacing an SSRF probe as a hard error.

        A redirect is followed one checked hop at a time (``oauth_transport``), and it is
        recorded only for a document the caller uses: the person is told of a host only
        when the authorization goes through it. An authorization server's metadata reached
        on ANOTHER host is used only if it names the issuer that was asked (RFC 8414
        §3.3): the host that was asked sent us there, the document must still be about it.

        Args:
            url: The document's address.
            usable: What the caller reads in the document; one that lacks it is passed over.
            issuer: For authorization server metadata, the issuer whose address this is.

        Returns:
            The JSON object, or ``None``.
        """
        if not await self._is_safe_endpoint(url, phase="discovery"):
            return None
        try:
            resp, crossed = await self._send(
                lambda target: self._http_client.get(target), url, method="GET", phase="discovery"
            )
            result = resp.json() if resp.status_code == 200 else None
        except httpx.HTTPError, json.JSONDecodeError, OAuthRedirectRefused:
            return None
        if not isinstance(result, dict) or (usable is not None and not usable(result)):
            return None
        if crossed and issuer is not None and not names_issuer(result, issuer):
            logger.warning(
                "mcp_oauth_redirected_issuer_refused",
                asked_host=url_host(issuer) or "unparseable",
                contacted_host=crossed[-1].contacted_host,
            )
            return None
        self.redirections = merge_redirections(self.redirections, crossed)
        return result

    async def _fetch_auth_server_metadata(self, auth_server_url: str) -> MCPAuthServerMetadata:
        """Fetch OAuth authorization server metadata (RFC 8414).

        Discovery strategies (in order):
        1. RFC 8414 and OpenID Connect documents, where each places them for this issuer
           (``authorization_metadata_urls``: an issuer's path inserted first)
        2. Convention-based heuristic: {auth_server_url}/authorize + /access_token
           (for providers like GitHub that don't implement RFC 8414)
        """
        parsed = urlparse(auth_server_url)

        # Strategy 1: the published documents (RFC 8414 §3.1, OpenID Connect Discovery 1.0)
        for address in authorization_metadata_urls(auth_server_url):
            metadata = await self._try_fetch_json(
                address, usable=is_server_metadata, issuer=auth_server_url
            )
            if metadata:
                return MCPAuthServerMetadata(metadata)

        # Strategy 2: Convention-based heuristic
        # Many OAuth providers (e.g., GitHub) don't implement RFC 8414 metadata
        # discovery but expose endpoints as sub-paths of the auth server URL:
        #   {auth_server_url}/authorize   → authorization endpoint
        #   {auth_server_url}/access_token → token endpoint
        if parsed.path and parsed.path != "/":
            heuristic = await self._try_heuristic_endpoints(auth_server_url)
            if heuristic:
                return heuristic

        raise MCPOAuthFlowError(
            MCPOAuthFailure.METADATA_UNAVAILABLE,
            f"Could not fetch auth server metadata from {auth_server_url}",
        )

    async def _try_heuristic_endpoints(self, auth_server_url: str) -> MCPAuthServerMetadata | None:
        """Try convention-based endpoint discovery for non-RFC 8414 providers.

        Probes ``{auth_server_url}/authorize`` with a lightweight GET to verify
        the endpoint exists (any status except 404/5xx = valid).  If found,
        constructs metadata with ``/access_token`` as token endpoint (GitHub
        convention) and assumes PKCE S256 support (required by MCP spec).
        """
        authorize_url = f"{auth_server_url}/authorize"

        # SEC-008: this probe bypasses `_try_fetch_json`, so it needs its own
        # check. `auth_server_url` reaches here from `authorization_servers[0]`
        # — a value the MCP server controls — and the well-known probes above
        # returning nothing is exactly what routes a private address into this
        # fallback. Without this guard the heuristic path would still emit the
        # request the rest of the flow refuses to make.
        if not await self._is_safe_endpoint(authorize_url, phase="heuristic_probe"):
            return None

        try:
            resp = await self._http_client.get(
                authorize_url,
                follow_redirects=False,
                params={"response_type": "code", "client_id": "_probe"},
            )
            if resp.status_code == 404 or resp.status_code >= 500:
                return None
        except httpx.HTTPError:
            return None

        token_url = f"{auth_server_url}/access_token"
        parsed = urlparse(auth_server_url)
        base = f"{parsed.scheme}://{parsed.netloc}"

        logger.info(
            "mcp_oauth_heuristic_metadata_fallback",
            auth_server_host=url_host(auth_server_url),
            authorization_host=url_host(authorize_url),
            token_host=url_host(token_url),
        )

        return MCPAuthServerMetadata(
            {
                "issuer": base,
                "authorization_endpoint": authorize_url,
                "token_endpoint": token_url,
                "code_challenge_methods_supported": ["S256"],
            }
        )

    async def _try_dynamic_registration(
        self,
        registration_endpoint: str,
        mcp_url: str,
        *,
        scope: str | None = None,
    ) -> dict[str, Any] | None:
        """Try Dynamic Client Registration (RFC 7591).

        Args:
            registration_endpoint: The authorization server's registration endpoint.
            mcp_url: The MCP endpoint the client is registered for.
            scope: The scope the authorization will ask (``oauth_scopes``), announced so a
                server that bounds a client by its registration grants it; omitted when there
                is none, never sent empty (RFC 7591 §2 — an empty value is a degenerate list).

        Returns:
            The registration's answer, or ``None`` when no client could be registered.
        """
        redirect_uri = oauth_redirect_uri()
        if redirect_uri is None:
            return None

        # SEC-008: `registration_endpoint` is another server-supplied URL, and
        # this POST publishes our callback URI to it. Returning None keeps the
        # caller's existing "registration unavailable" path.
        if not await self._is_safe_endpoint(registration_endpoint, phase="registration_endpoint"):
            return None

        registration: dict[str, Any] = {
            "client_name": MCP_OAUTH_CLIENT_NAME,
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            # Spec 2026-07-28: MUST be specified; OIDC servers use it
            # to validate redirect URIs, non-OIDC servers ignore it.
            "application_type": _derive_application_type(redirect_uri),
        }
        if scope:
            registration["scope"] = scope
        try:
            resp, crossed = await self._send(
                lambda target: self._http_client.post(
                    target, json=registration, timeout=settings.mcp_oauth_http_timeout_seconds
                ),
                registration_endpoint,
                method="POST",
                phase="registration_endpoint",
            )
            if resp.status_code in (200, 201):
                data: dict[str, Any] = resp.json()
                self.redirections = merge_redirections(self.redirections, crossed)
                logger.info(
                    "mcp_oauth_dynamic_registration_success",
                    registration_endpoint=registration_endpoint,
                    client_id=data.get("client_id"),
                )
                return data
        except httpx.HTTPError as e:
            logger.debug("dynamic_registration_failed", error=str(e))
        except OAuthRedirectRefused as refusal:
            # The door said it with its hosts; here the registration is simply unavailable.
            logger.debug("dynamic_registration_failed", error=refusal.reason.value)

        return None

    @staticmethod
    async def _store_state(state: str, data: dict) -> None:
        """Store OAuth state in Redis (single-use, TTL 5min)."""
        from src.infrastructure.cache.redis import get_redis_session

        redis = await get_redis_session()
        key = f"{MCP_USER_OAUTH_STATE_REDIS_PREFIX}{state}"
        await redis.set(key, json.dumps(data), ex=MCP_USER_OAUTH_STATE_TTL_SECONDS)

    @staticmethod
    async def _consume_state(state: str) -> dict[str, Any] | None:
        """
        Consume OAuth state from Redis (atomic get-and-delete).

        Returns None if state is invalid or expired.
        """
        from src.infrastructure.cache.redis import get_redis_session

        redis = await get_redis_session()
        key = f"{MCP_USER_OAUTH_STATE_REDIS_PREFIX}{state}"

        # Atomic: get value and delete in pipeline
        pipe = redis.pipeline()
        pipe.get(key)
        pipe.delete(key)
        results = await pipe.execute()

        raw = results[0]
        if not raw:
            return None

        try:
            result: dict[str, Any] = json.loads(raw)
            return result
        except json.JSONDecodeError:
            return None


async def is_safe_oauth_endpoint(url: str, *, phase: str) -> bool:
    """The address check of the OAuth flow, for a request sent outside the handler.

    The token refresh (``auth.py``) posts to an endpoint stored long before: it asks the
    same question the flow asks of every endpoint, at the moment it uses it (SEC-008).

    Args:
        url: Endpoint URL to check.
        phase: Protocol phase, for the rejection log (no URL is logged).

    Returns:
        True when the endpoint is safe to contact.
    """
    return await MCPOAuthFlowHandler._is_safe_endpoint(url, phase=phase)
