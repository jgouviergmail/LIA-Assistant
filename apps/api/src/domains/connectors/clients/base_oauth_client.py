"""
Base OAuth API client with common functionality.

Provides shared functionality for all OAuth-based API clients (Google, Microsoft, etc.):
- OAuth token management with automatic refresh
- Rate limiting (Redis + local fallback)
- HTTP client with connection pooling
- Retry logic with exponential backoff
- Circuit breaker pattern for fault tolerance (Sprint 16)

This is the super-abstraction that Google, Microsoft, and other OAuth clients inherit from.
Provider-specific token refresh is implemented by subclasses.

Sprint 14 - Gold-Grade Architecture
Sprint 16 - Added Circuit Breaker integration
Created: 2025-12-18
"""

import asyncio
import time
from abc import ABC
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any, Generic, NoReturn, TypeVar
from uuid import UUID

import httpx
import structlog

from src.core.card_composition import ensure_composition_account
from src.core.config import settings
from src.core.constants import (
    DEFAULT_RATE_LIMIT_PER_SECOND,
    HTTP_MAX_CONNECTIONS,
    HTTP_MAX_KEEPALIVE_CONNECTIONS,
    OAUTH_TOKEN_REFRESH_MARGIN_SECONDS,
)
from src.core.exceptions import (
    AuthenticationError,
    ConnectorAPIError,
    ExternalServiceError,
    RateLimitError,
    ResourceNotFoundError,
    ValidationError,
)
from src.core.i18n_api_messages import APIMessages
from src.core.read_budget import source_http_hooks
from src.domains.connectors.clients.operation_label import operation_label
from src.domains.connectors.clients.retry_policy import (
    CONNECTOR_REQUEST_ATTEMPTS,
    backoff_seconds,
    may_resend,
)
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import connector_unit_of_work
from src.infrastructure.rate_limiting import RedisRateLimiter, get_rate_limiter
from src.infrastructure.resilience import CircuitBreaker, CircuitBreakerError, get_circuit_breaker
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

# Type variable for connector type (allows subclasses to use specific enum values)
ConnectorTypeT = TypeVar("ConnectorTypeT")


def json_answer(response: httpx.Response) -> dict[str, Any]:
    """What a success answers: its JSON, or nothing."""
    return response.json() if response.content else {}


def _call_timeout(timeout: httpx.Timeout | None) -> httpx.Timeout | Any:
    """The budget a call hands httpx: its own, else the client's (``USE_CLIENT_DEFAULT``)."""
    return httpx.USE_CLIENT_DEFAULT if timeout is None else timeout


class BaseOAuthClient(ABC, Generic[ConnectorTypeT]):  # noqa: UP046
    """
    Abstract base class for OAuth-based API clients.

    Provides common infrastructure for all OAuth clients:
    - Token expiration checking and refresh coordination
    - Distributed rate limiting via Redis (with local fallback)
    - HTTP client with connection pooling
    - Retry logic with exponential backoff

    Subclasses must implement:
    - connector_type: The specific connector type enum value
    - api_base_url: Base URL for the API
    - _refresh_access_token(): Provider-specific token refresh logic

    Example:
        class BaseGoogleClient(BaseOAuthClient[ConnectorType]):
            async def _refresh_access_token(self) -> str:
                # Google-specific OAuth refresh
                ...

        class BaseMicrosoftClient(BaseOAuthClient[ConnectorType]):
            async def _refresh_access_token(self) -> str:
                # Microsoft-specific OAuth refresh
                ...
    """

    # Must be defined by subclasses
    connector_type: ConnectorTypeT
    api_base_url: str

    def __init__(
        self,
        user_id: UUID,
        credentials: ConnectorCredentials,
        connector_service: Any,  # ConnectorService or DetachedConnectorService
        rate_limit_per_second: int = DEFAULT_RATE_LIMIT_PER_SECOND,
    ) -> None:
        """
        Initialize OAuth API client.

        Args:
            user_id: User UUID.
            credentials: OAuth credentials (access_token, refresh_token, expires_at).
            connector_service: Where the client's own writes (a refreshed token,
                an invalidated connector) run: the caller's ``ConnectorService``,
                whose session the client never closes, or a
                ``DetachedConnectorService`` when the caller holds no session
                (``connectors/session_scope.py``, ADR-304).
            rate_limit_per_second: Max requests per second (default: 10).
        """
        self.user_id = user_id
        self.credentials = credentials
        self.connector_service = connector_service
        self._rate_limit_per_second = rate_limit_per_second
        self._rate_limit_interval = 1.0 / rate_limit_per_second
        self._last_request_time = 0.0
        self._http_client: httpx.AsyncClient | None = None
        self._redis_rate_limiter: RedisRateLimiter | None = None
        self._circuit_breaker: CircuitBreaker | None = None

    # =========================================================================
    # HTTP CLIENT MANAGEMENT
    # =========================================================================

    async def _get_client(self) -> httpx.AsyncClient:
        """
        Get or create reusable HTTP client with connection pooling.

        Best practices 2025:
        - Connection pooling reduces latency (35-90ms saved per request)
        - Reuses TCP connections for same host
        - Default limits: max_keepalive_connections=20, max_connections=100
        """
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                verify=shared_http1_tls_context(),
                event_hooks=source_http_hooks(self.user_id),
                timeout=settings.http_timeout_external_api,
                limits=httpx.Limits(
                    max_keepalive_connections=HTTP_MAX_KEEPALIVE_CONNECTIONS,
                    max_connections=HTTP_MAX_CONNECTIONS,
                    keepalive_expiry=30.0,
                ),
            )
        return self._http_client

    async def close(self) -> None:
        """
        Cleanup HTTP client and close connections.

        IMPORTANT: Call this when the client is no longer needed to prevent resource leaks.
        """
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    # =========================================================================
    # CIRCUIT BREAKER (Sprint 16 - Fault Tolerance)
    # =========================================================================

    def _get_circuit_breaker_service_name(self) -> str:
        """
        Get the circuit breaker service name for this client.

        Override in subclasses to customize the service name.
        Default uses connector_type value.

        Returns:
            Service name for circuit breaker identification
        """
        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )
        return f"oauth_{connector_type_value}"

    def _is_circuit_breaker_enabled(self) -> bool:
        """
        Check if circuit breaker is enabled for this client type.

        Override in subclasses to customize enablement logic.

        Returns:
            True if circuit breaker should be used
        """
        # NOTE: Circuit breaker is always enabled
        return True

    def _get_circuit_breaker(self) -> CircuitBreaker:
        """
        Get or create circuit breaker for this client.

        Lazy initialization to avoid creating circuit breaker if not needed.

        Returns:
            CircuitBreaker instance for this service
        """
        if self._circuit_breaker is None:
            service_name = self._get_circuit_breaker_service_name()
            self._circuit_breaker = get_circuit_breaker(service_name)
        return self._circuit_breaker

    # =========================================================================
    # RATE LIMITING (Redis + Local Fallback)
    # =========================================================================

    async def _get_redis_rate_limiter(self) -> RedisRateLimiter:
        """
        Get the shared Redis rate limiter (module-level singleton, cache DB).

        Previously created one limiter per client instance on the SESSION
        Redis DB — paying a Lua SCRIPT LOAD per client creation and scattering
        rate-limit counters outside the cache DB where all other limiters
        live. Counters are ephemeral (60s window), so the DB move is safe.
        """
        if self._redis_rate_limiter is None:
            self._redis_rate_limiter = await get_rate_limiter()
        return self._redis_rate_limiter

    def _get_rate_limit_key(self) -> str:
        """
        Get the rate limit key for this client.

        Override in subclasses if a different key pattern is needed.

        Returns:
            Rate limit key string (e.g., "user:{user_id}:{connector_type}")
        """
        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )
        return f"user:{self.user_id}:{connector_type_value}"

    async def _rate_limit(self) -> None:
        """
        Apply distributed rate limiting using Redis.

        Uses Redis sliding window algorithm for accurate rate limiting across
        multiple application instances (horizontal scaling).

        Falls back to local time-based throttling if Redis is unavailable or
        rate limiting is disabled.
        """
        if not settings.rate_limit_enabled:
            logger.debug(
                "rate_limit_disabled",
                user_id=str(self.user_id),
                client_type=self.__class__.__name__,
            )
            return

        try:
            limiter = await self._get_redis_rate_limiter()
            rate_limit_key = self._get_rate_limit_key()

            # Convert per-second limit to per-minute for sliding window
            max_calls = self._rate_limit_per_second * 60
            window_seconds = 60

            # Try to acquire rate limit token with retries
            max_retries = 5
            for attempt in range(max_retries):
                allowed = await limiter.acquire(
                    key=rate_limit_key,
                    max_calls=max_calls,
                    window_seconds=window_seconds,
                )

                if allowed:
                    logger.debug(
                        "rate_limit_acquired",
                        user_id=str(self.user_id),
                        client_type=self.__class__.__name__,
                        max_calls=max_calls,
                    )
                    return

                # Rate limit exceeded, wait and retry
                wait_time = 1.0 * (attempt + 1)
                logger.warning(
                    "rate_limit_exceeded_retrying",
                    user_id=str(self.user_id),
                    client_type=self.__class__.__name__,
                    attempt=attempt + 1,
                    wait_time_seconds=wait_time,
                )
                await asyncio.sleep(wait_time)

            # Max retries exceeded - let subclass handle the error
            logger.error(
                "rate_limit_max_retries_exceeded",
                user_id=str(self.user_id),
                client_type=self.__class__.__name__,
            )
            self._on_rate_limit_exceeded()

        except RateLimitError:
            raise
        except Exception as e:
            # On Redis failure, fall back to local time-based throttling
            logger.warning(
                "rate_limit_redis_fallback",
                user_id=str(self.user_id),
                client_type=self.__class__.__name__,
                error_type=type(e).__name__,
            )
            await self._local_rate_limit()

    async def _local_rate_limit(self) -> None:
        """
        Apply local time-based rate limiting (fallback when Redis unavailable).
        """
        now = time.monotonic()
        elapsed = now - self._last_request_time

        if elapsed < self._rate_limit_interval:
            wait_time = self._rate_limit_interval - elapsed
            logger.debug(
                "rate_limit_local_throttle",
                user_id=str(self.user_id),
                client_type=self.__class__.__name__,
                wait_time_ms=int(wait_time * 1000),
            )
            await asyncio.sleep(wait_time)

        self._last_request_time = time.monotonic()

    def _on_rate_limit_exceeded(self) -> None:
        """
        Called when the client-side rate limit is exceeded after all retries.

        Override in subclasses to raise more specific exceptions if needed.

        Raises:
            RateLimitError: 429 with the effective per-minute limit.
        """
        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )
        raise RateLimitError(
            limit=max(1, int(self._rate_limit_per_second * 60)),
            window_seconds=60,
            retry_after=60,
            detail=f"Rate limit exceeded for {connector_type_value}. Please try again later.",
            connector_type=connector_type_value,
        )

    # =========================================================================
    # TOKEN MANAGEMENT
    # =========================================================================

    def _is_token_expired_or_expiring_soon(self) -> bool:
        """
        Check if token is expired or will expire within the safety margin.

        The safety margin (OAUTH_TOKEN_REFRESH_MARGIN_SECONDS) prevents race conditions
        and clock skew issues between our server and the OAuth provider.

        Returns:
            True if token needs refresh, False otherwise.
        """
        if not self.credentials.expires_at:
            return False

        refresh_threshold = datetime.now(UTC) + timedelta(
            seconds=OAUTH_TOKEN_REFRESH_MARGIN_SECONDS
        )
        return self.credentials.expires_at < refresh_threshold

    async def _refresh_access_token(self) -> str:
        """
        Obtain a valid access token through the one refresh door (audit AC-029).

        ``read_connector_credentials`` reads the stored token inside the connector's
        unit of work; once the unit is over, ``fresh()`` hands it to the door, which
        refreshes it at most once at a time across this worker's callers and every
        other worker — so a token another worker already refreshed is served as it
        is, with no exchange (the « double check » this method used to perform under
        a lock that guarded one path of four).

        Returns:
            Valid access token string.

        Raises:
            ResourceNotFoundError: If the connector row no longer exists (404).
            ValidationError: If no credentials are stored for the connector (400).
        """
        time_until_expiry = (
            (self.credentials.expires_at - datetime.now(UTC)).total_seconds()
            if self.credentials.expires_at
            else 0
        )

        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )

        logger.info(
            "oauth_token_refresh_needed",
            user_id=str(self.user_id),
            connector_type=connector_type_value,
            expires_at=(
                self.credentials.expires_at.isoformat() if self.credentials.expires_at else None
            ),
            seconds_until_expiry=round(time_until_expiry),
            refresh_margin_seconds=OAUTH_TOKEN_REFRESH_MARGIN_SECONDS,
        )

        # The read runs through the one seam that never closes a caller's session
        # (ADR-304); the door's own reads and writes run on sessions of its own.
        async with connector_unit_of_work(self.connector_service) as service:
            stored = await service.read_connector_credentials(self.user_id, self.connector_type)
            if stored is None:
                from src.domains.connectors.repository import ConnectorRepository

                # Used, never entered: entering an AsyncSession closes it and
                # expunges the caller's rows.
                connector = await ConnectorRepository(service.db).get_by_user_and_type(
                    self.user_id, self.connector_type
                )
                if not connector:
                    raise ResourceNotFoundError(
                        resource_type="connector",
                        detail=f"{connector_type_value} connector not found",
                        connector_type=connector_type_value,
                    )
                logger.error(
                    "oauth_token_refresh_no_credentials",
                    user_id=str(self.user_id),
                    connector_type=connector_type_value,
                )
                raise ValidationError(
                    detail=f"No credentials found for {connector_type_value} connector",
                    connector_type=connector_type_value,
                )

        # Asked once the unit is over: a session the unit owns is released by then,
        # so no pooled connection waits on the token endpoint.
        fresh_credentials = await stored.fresh()
        self.credentials = fresh_credentials
        return str(fresh_credentials.access_token)

    async def _ensure_valid_token(self) -> str:
        """
        Ensure we have a valid access token, refreshing if needed.

        This is the main entry point for token management. It checks if the
        current token is expired or expiring soon, and refreshes if needed.

        Returns:
            Valid access token string.
        """
        if self._is_token_expired_or_expiring_soon():
            logger.info(
                "oauth_token_refresh_needed",
                user_id=str(self.user_id),
                client_type=self.__class__.__name__,
                expires_at=(
                    self.credentials.expires_at.isoformat() if self.credentials.expires_at else None
                ),
            )
            return await self._refresh_access_token()

        return self.credentials.access_token

    # =========================================================================
    # HTTP REQUEST HELPERS
    # =========================================================================

    async def _make_authenticated_request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """
        Make an authenticated HTTP request with the current access token.

        This is a low-level helper that handles token injection. Subclasses
        should use this in their _make_request implementations.

        Includes circuit breaker protection to prevent cascade failures when
        the external service is unavailable.

        Args:
            method: HTTP method (GET, POST, etc.)
            url: Full URL to request
            params: Query parameters
            json_data: JSON body for POST/PUT/PATCH
            headers: Additional headers (Authorization added automatically)

        Returns:
            httpx.Response object

        Raises:
            ExternalServiceError: If circuit breaker is open (503 Service Unavailable)
        """
        # Check circuit breaker first (fail fast if service is down)
        if self._is_circuit_breaker_enabled():
            cb = self._get_circuit_breaker()
            try:
                # Check if we can proceed
                await cb.check()
            except CircuitBreakerError as e:
                connector_type_value = (
                    self.connector_type.value
                    if hasattr(self.connector_type, "value")
                    else str(self.connector_type)
                )
                logger.warning(
                    "circuit_breaker_rejected_request",
                    service=e.service,
                    state=e.state.value,
                    connector_type=connector_type_value,
                    user_id=str(self.user_id),
                    retry_after=e.retry_after,
                )
                raise ExternalServiceError(
                    service_name=connector_type_value,
                    detail=f"{connector_type_value} service temporarily unavailable. Please try again later.",
                    error_type="circuit_open",
                    retry_after=e.retry_after,
                    headers={"Retry-After": str(int(e.retry_after))} if e.retry_after else None,
                ) from e

        self._check_composition_account()
        access_token = await self._ensure_valid_token()
        self._check_composition_account()

        request_headers = {"Authorization": f"Bearer {access_token}"}
        if headers:
            request_headers.update(headers)

        client = await self._get_client()

        try:
            if method.upper() == "GET":
                response = await client.get(url, headers=request_headers, params=params)
            elif method.upper() == "POST":
                response = await client.post(
                    url, headers=request_headers, params=params, json=json_data
                )
            elif method.upper() == "PUT":
                response = await client.put(
                    url, headers=request_headers, params=params, json=json_data
                )
            elif method.upper() == "PATCH":
                response = await client.patch(
                    url, headers=request_headers, params=params, json=json_data
                )
            elif method.upper() == "DELETE":
                response = await client.delete(url, headers=request_headers, params=params)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")

            # Record circuit breaker success/failure based on response
            if self._is_circuit_breaker_enabled():
                cb = self._get_circuit_breaker()
                if response.status_code >= 500 or response.status_code == 429:
                    # Server error or rate limited - record failure
                    await cb.record_failure(Exception(f"HTTP {response.status_code}"))
                else:
                    # Success (including 4xx client errors - those are valid responses)
                    await cb.record_success()

            return response

        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as e:
            # Network-level failures should trip the circuit breaker
            if self._is_circuit_breaker_enabled():
                cb = self._get_circuit_breaker()
                await cb.record_failure(RuntimeError(type(e).__name__))
            raise

    def _should_retry_status(self, status_code: int) -> bool:
        """
        Check if a status code should trigger a retry.

        Override in subclasses for provider-specific retry logic.

        Args:
            status_code: HTTP status code

        Returns:
            True if the request should be retried
        """
        return status_code == 429 or status_code >= 500

    def _calculate_backoff(self, attempt: int) -> float:
        """
        Calculate backoff time for retry attempts.

        Uses exponential backoff: 1s, 2s, 4s, 8s... (``retry_policy.backoff_seconds``,
        which the Drive drain's boot guard reads too).

        Args:
            attempt: Current attempt number (0-indexed)

        Returns:
            Wait time in seconds
        """
        return backoff_seconds(attempt)

    # =========================================================================
    # TEMPLATE METHOD: _make_request (with 3 hooks)
    # =========================================================================

    def _parse_error_detail(self, response: httpx.Response) -> str:
        """
        Describe a refusal by its status, never by provider-controlled prose.
        """
        return f"HTTP {response.status_code}"

    def _get_retry_delay(self, response: httpx.Response, attempt: int) -> float:
        """
        Calculate retry delay for 429/5xx responses. Override to honor Retry-After.

        Default: exponential backoff (matches Google behavior).
        """
        return self._calculate_backoff(attempt)

    def _enrich_request_params(self, params: dict[str, Any] | None) -> dict[str, Any] | None:
        """
        Enrich request parameters before sending. Override for provider defaults.

        Default: pass-through (matches Google behavior).
        """
        return params

    def _request_url(self, endpoint: str, base_url: str | None) -> str:
        """
        Resolve the URL of one call, outside the template method's branches.

        Args:
            endpoint: API endpoint path, appended to the root.
            base_url: Another root than ``api_base_url`` for this call only.

        Returns:
            The absolute URL the request is sent to.
        """
        return f"{self.api_base_url if base_url is None else base_url}{endpoint}"

    def _check_composition_account(self) -> None:
        ensure_composition_account(
            self.user_id, self.connector_type, self.credentials.account_binding
        )

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        max_retries: int = CONNECTOR_REQUEST_ATTEMPTS,
        extra_headers: dict[str, str] | None = None,
        *,
        content: bytes | None = None,
        base_url: str | None = None,
        idempotent: bool | None = None,
        timeout: httpx.Timeout | None = None,
        answer: Callable[[httpx.Response], dict[str, Any]] = json_answer,
        expected_refusals: frozenset[int] = frozenset(),
    ) -> dict[str, Any]:
        """
        Make HTTP request to provider API with retry logic.

        A transport failure is retried only when the request cannot repeat an act
        (``retry_policy.may_resend``): a POST that may have reached the provider is
        never sent again — measured, a lost answer to one event creation made three
        events (S1).

        Template Method: uses 3 hooks for provider customization:
        - _parse_error_detail(): Extract error from response
        - _get_retry_delay(): Calculate retry delay for 429/5xx
        - _enrich_request_params(): Enrich params before sending

        Args:
            method: HTTP method (GET, POST, etc.).
            endpoint: API endpoint path (e.g., /people/me/connections).
            params: Query parameters.
            json_data: JSON body for POST/PUT requests.
            max_retries: Max retry attempts for 429/5xx errors.
            extra_headers: Additional headers to include.
            content: A raw POST, PUT or PATCH body, in place of ``json_data`` — its
                type goes in ``extra_headers`` (Gmail's upload URI takes RFC 822
                bytes, or a multipart body carrying them).
            base_url: Another root than ``api_base_url`` for this call only.
            idempotent: True for a POST that is a read or whose effect cannot
                repeat, so a lost answer is resent; None lets the method decide.
            timeout: A budget for this call only, in place of the client's.
            answer: What a success answers, for a call whose answer is not its
                JSON (the address of a Drive upload session is a header).
            expected_refusals: The client-error statuses this caller reads as an
                answer (a 404 to « is it still there? »): raised all the same,
                never logged nor counted as an error. 401 and 429 are not its to
                declare: they are handled before.

        Returns:
            JSON response from API.

        Raises:
            AuthenticationError: On 401 from the provider (connector invalidated).
            ConnectorAPIError: On other upstream client errors (status forwarded).
            ExternalServiceError: On network failure or retry exhaustion (503).
        """
        import time as _time

        self._check_composition_account()
        await self._rate_limit()

        # Hook: enrich params before sending
        params = self._enrich_request_params(params)

        url = self._request_url(endpoint, base_url)
        client = await self._get_client()
        request_timeout = _call_timeout(timeout)

        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )
        _conn_start = _time.perf_counter()
        # A route, never a resource id nor an address (bounded cardinality, ADR-317).
        _conn_op = operation_label(method, endpoint)

        for attempt in range(max_retries):
            # Fetch a fresh token on each attempt (token may expire between retries)
            self._check_composition_account()
            access_token = await self._ensure_valid_token()
            self._check_composition_account()
            headers: dict[str, str] = {"Authorization": f"Bearer {access_token}"}
            if extra_headers:
                headers.update(extra_headers)

            try:
                if method.upper() == "GET":
                    response = await client.get(
                        url, headers=headers, params=params, timeout=request_timeout
                    )
                elif method.upper() == "POST":
                    response = await client.post(
                        url,
                        headers=headers,
                        params=params,
                        json=json_data,
                        content=content,
                        timeout=request_timeout,
                    )
                elif method.upper() == "PUT":
                    response = await client.put(
                        url,
                        headers=headers,
                        params=params,
                        json=json_data,
                        content=content,
                        timeout=request_timeout,
                    )
                elif method.upper() == "PATCH":
                    response = await client.patch(
                        url,
                        headers=headers,
                        params=params,
                        json=json_data,
                        content=content,
                        timeout=request_timeout,
                    )
                elif method.upper() == "DELETE":
                    response = await client.delete(
                        url, headers=headers, params=params, timeout=request_timeout
                    )
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                # Success
                if response.status_code < 400:
                    with suppress(Exception):
                        from src.infrastructure.observability.metrics import (
                            connector_api_duration_seconds,
                            connector_api_requests_total,
                        )

                        connector_api_requests_total.labels(
                            connector_type=connector_type_value,
                            operation=_conn_op,
                            status="success",
                        ).inc()
                        connector_api_duration_seconds.labels(
                            connector_type=connector_type_value, operation=_conn_op
                        ).observe(_time.perf_counter() - _conn_start)
                    return answer(response)

                # Rate limited - retry with hook-based delay
                if response.status_code == 429:
                    wait_time = self._get_retry_delay(response, attempt)
                    logger.warning(
                        "api_rate_limited_retrying",
                        user_id=str(self.user_id),
                        connector_type=connector_type_value,
                        attempt=attempt + 1,
                        wait_time=wait_time,
                    )
                    if attempt < max_retries - 1:  # never a wait after the last attempt
                        await asyncio.sleep(wait_time)
                    continue

                # Server error - retry with backoff
                if response.status_code >= 500:
                    wait_time = self._get_retry_delay(response, attempt)
                    logger.warning(
                        "api_server_error_retrying",
                        user_id=str(self.user_id),
                        connector_type=connector_type_value,
                        status_code=response.status_code,
                        attempt=attempt + 1,
                        wait_time=wait_time,
                    )
                    if attempt < max_retries - 1:  # never a wait after the last attempt
                        await asyncio.sleep(wait_time)
                    continue

                # OAuth error (401) - invalidate connector and require reconnection
                if response.status_code == 401:
                    error_detail = self._parse_error_detail(response)
                    logger.error(
                        "oauth_authentication_failed",
                        user_id=str(self.user_id),
                        connector_type=connector_type_value,
                        status_code=response.status_code,
                        error=error_detail,
                        action="connector_invalidation_required",
                    )
                    await self._invalidate_connector_on_auth_failure(error_detail)
                    raise AuthenticationError(
                        detail=APIMessages.connector_auth_invalid(connector_type_value),
                        headers={"X-Requires-Reconnect": "true"},
                        connector_type=connector_type_value,
                    )

                # Other client errors - don't retry (use hook for error parsing)
                self._raise_client_error(
                    response, connector_type_value, _conn_op, expected_refusals
                )

            except httpx.RequestError as e:
                resend = attempt < max_retries - 1 and may_resend(method, e, idempotent=idempotent)
                await self._wait_before_resend_or_raise(e, attempt, resend, connector_type_value)

        # Max retries exceeded
        raise ExternalServiceError(
            service_name=connector_type_value,
            detail=f"{connector_type_value} API: max retries exceeded",
            error_type="max_retries",
        )

    def _raise_client_error(
        self,
        response: httpx.Response,
        connector_type_value: str,
        operation: str,
        expected: frozenset[int],
    ) -> NoReturn:
        """End a call on a refusal no retry changes, as the error or the answer it is.

        Args:
            response: The provider's refusal.
            connector_type_value: The connector, for the log, the metrics and the error.
            operation: The route's label.
            expected: The statuses the caller declared it reads as an answer.

        Raises:
            ConnectorAPIError: Always, with the provider's status.
        """
        error_detail = self._parse_error_detail(response)
        answered = response.status_code in expected
        with suppress(Exception):
            from src.infrastructure.observability.metrics import (
                connector_api_errors_total,
                connector_api_requests_total,
            )

            connector_api_requests_total.labels(
                connector_type=connector_type_value,
                operation=operation,
                status="success" if answered else "error",
            ).inc()
            if not answered:
                connector_api_errors_total.labels(
                    connector_type=connector_type_value,
                    error_type=f"http_{response.status_code}",
                ).inc()
        if not answered:
            logger.error(
                "api_client_error",
                user_id=str(self.user_id),
                connector_type=connector_type_value,
                status_code=response.status_code,
                error=error_detail,
            )
        raise ConnectorAPIError(
            connector_type=connector_type_value,
            status_code=response.status_code,
            detail=f"{connector_type_value} API error: {error_detail}",
        )

    async def _wait_before_resend_or_raise(
        self, error: httpx.RequestError, attempt: int, resend: bool, connector_type_value: str
    ) -> None:
        """Wait the backoff before a resend, or end the call on its transport failure.

        Args:
            error: The transport failure of this attempt.
            attempt: The attempt that failed (0-indexed).
            resend: Whether the policy and the attempt budget allow another one.
            connector_type_value: The connector, for the log and the error.

        Raises:
            ExternalServiceError: When the request is not sent again.
        """
        if not resend:
            raise ExternalServiceError(
                service_name=connector_type_value,
                detail=f"{connector_type_value} API unavailable: {type(error).__name__}",
                error_type="connection_error",
            ) from error
        wait_time = self._calculate_backoff(attempt)
        logger.warning(
            "api_request_error_retrying",
            user_id=str(self.user_id),
            connector_type=connector_type_value,
            error_type=type(error).__name__,
            attempt=attempt + 1,
            wait_time=wait_time,
        )
        await asyncio.sleep(wait_time)

    # =========================================================================
    # CONNECTOR INVALIDATION (on auth failure)
    # =========================================================================

    async def _invalidate_connector_on_auth_failure(self, error_detail: str | None = None) -> None:
        """
        Invalidate connector in database after OAuth authentication failure.

        Called when a 401 Unauthorized response is received from the API.
        The connector is marked as ERROR status to prevent further API calls
        and prompt the user to reconnect.

        Args:
            error_detail: Optional diagnostic, kept at DEBUG only; never persisted.
        """
        connector_type_value = (
            self.connector_type.value
            if hasattr(self.connector_type, "value")
            else str(self.connector_type)
        )

        try:
            from src.domains.connectors.models import ConnectorStatus
            from src.domains.connectors.repository import ConnectorRepository

            # The unit of work's session is used, never entered: entering an
            # AsyncSession closes it and expunges the caller's rows (ADR-304).
            async with connector_unit_of_work(self.connector_service) as service:
                db = service.db
                connector = await ConnectorRepository(db).get_by_user_and_type(
                    self.user_id, self.connector_type
                )

                if not connector:
                    logger.warning(
                        "connector_not_found_for_invalidation",
                        user_id=str(self.user_id),
                        connector_type=connector_type_value,
                    )
                    return

                connector.status = ConnectorStatus.ERROR
                error_info = {
                    "last_error": "OAuth authentication failed",
                    "error_at": datetime.now(UTC).isoformat(),
                    "error_type": "oauth_authentication_failed",
                }
                # New-dict reassignment — in-place JSONB mutation is
                # silently dropped by SQLAlchemy
                connector.connector_metadata = {
                    **(connector.connector_metadata or {}),
                    **error_info,
                }

                await db.flush()
                await db.commit()

                logger.warning(
                    "connector_invalidated_auth_failure",
                    user_id=str(self.user_id),
                    connector_id=str(connector.id),
                    connector_type=connector_type_value,
                )
                logger.debug("connector_auth_failure_details", error_detail=error_detail)

                await service._invalidate_user_connectors_cache(self.user_id)

        except Exception as e:
            logger.error(
                "connector_invalidation_failed",
                user_id=str(self.user_id),
                connector_type=connector_type_value,
                error_type=type(e).__name__,
            )
