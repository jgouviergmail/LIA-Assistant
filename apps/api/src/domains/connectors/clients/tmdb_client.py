"""TMDB, the cinema of the Media section — a keyless instance connector (ADR-307).

The instance's ``TMDB_API_KEY`` serves every account; nothing is asked of a person.
TMDB is free for non-commercial use with its logo and notice shown (FAQ, measured
2026-11-26), and documents an upper limit « around 40 requests per second » that may
change, so:

- **one shaper for the instance** (``wait_for_slot``, ADR-254): every account's
  request leaves from the same key, smoothed on one Redis key — a shaper, never a
  gate, and a Redis outage shapes nothing;
- **a 429 is backpressure** (ADR-108 amendment): answered by its ``Retry-After``
  (bounded), at most ``TMDB_RATE_LIMITED_ATTEMPTS`` times; a 5xx is asked again once,
  a GET repeating no act;
- **a failure RAISES** a typed :class:`TmdbError` with a bounded reason, never read as
  « nothing found » (ADR-303), and the key never appears in a log: it travels as the
  ``api_key`` query parameter, which the log filter redacts (``pii_filter``);
- **an answer is read within a bound** (``TMDB_RESPONSE_MAX_BYTES``, streamed through
  ``read_bounded``): a body past it is unreadable, never held whole.

One client per use (``async with TmdbClient(key) as tmdb``): it owns its connection
pool and closes it on exit.
"""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Final, Self

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    TMDB_API_BASE_URL,
    TMDB_RATE_LIMITED_ATTEMPTS,
    TMDB_RATE_PER_SECOND,
    TMDB_RESPONSE_MAX_BYTES,
    TMDB_RETRY_AFTER_MAX_SECONDS,
    TMDB_SLOT_WAIT_SECONDS,
    TMDB_TIMEOUT_SECONDS,
)
from src.domains.connectors.clients.tmdb_admission import AttemptAdmission
from src.infrastructure.observability.metrics_media import media_tmdb_requests_total
from src.infrastructure.rate_limiting.slot_waiter import wait_for_slot
from src.infrastructure.utils.bounded_read import (
    ACCEPT_ENCODING_HEADER,
    BodyTooLargeError,
    read_bounded,
)
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

_RATE_KEY: Final = "keyless:instance:tmdb"
_SLOT_WINDOW_SECONDS: Final = 1
_SERVER_ERROR: Final = 500
_RATE_LIMITED: Final = 429
_UNAUTHORIZED: Final = frozenset({401, 403})
_NOT_FOUND: Final = 404

#: Bounded failure reasons (a log label and a metric label).
REASON_UNAUTHORIZED: Final = "unauthorized"
REASON_NOT_FOUND: Final = "not_found"
REASON_RATE_LIMITED: Final = "rate_limited"
REASON_UNAVAILABLE: Final = "unavailable"
REASON_REFUSED: Final = "refused"
REASON_UNREADABLE: Final = "unreadable"
REASON_TRANSPORT: Final = "transport"


class TmdbError(Exception):
    """TMDB did not answer what was asked; ``reason`` is a bounded label."""

    def __init__(self, reason: str, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


@dataclass(frozen=True, slots=True)
class TmdbRead:
    """One decoded answer and the start of the HTTP attempt that produced it."""

    payload: dict[str, object]
    observed_at: datetime


def _retry_after(response: httpx.Response) -> float:
    """The wait a 429 asks for, bounded (an absent or unreadable header waits one second;
    ``nan`` reads as a float and compares false with everything, so it is unreadable too)."""
    try:
        asked = float(response.headers.get("retry-after", "1"))
    except ValueError:
        asked = 1.0
    if math.isnan(asked):
        asked = 1.0
    return min(max(asked, 0.0), TMDB_RETRY_AFTER_MAX_SECONDS)


def _reason_for(status: int) -> str:
    if status in _UNAUTHORIZED:
        return REASON_UNAUTHORIZED
    if status == _NOT_FOUND:
        return REASON_NOT_FOUND
    if status == _RATE_LIMITED:
        return REASON_RATE_LIMITED
    return REASON_UNAVAILABLE if status >= _SERVER_ERROR else REASON_REFUSED


class TmdbClient:
    """The instance's TMDB reader, opened for one use."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        admission: AttemptAdmission | None = None,
    ) -> None:
        """Bind the client to the instance key.

        Args:
            api_key: The key; ``settings.tmdb_api_key`` when omitted.
            transport: An HTTP transport (a test passes a mock one).
            admission: Optional background authority called immediately before every attempt.
        """
        self._api_key = (settings.tmdb_api_key if api_key is None else api_key).strip()
        self._admission = admission
        self._http = httpx.AsyncClient(
            verify=shared_http1_tls_context(),
            base_url=TMDB_API_BASE_URL,
            timeout=TMDB_TIMEOUT_SECONDS,
            transport=transport,
            # The codings the bounded reader decodes, and nothing it could not bound.
            headers={"Accept": "application/json", "Accept-Encoding": ACCEPT_ENCODING_HEADER},
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.aclose()

    async def get(self, path: str, params: Mapping[str, str | int]) -> dict[str, Any]:
        """One GET on TMDB's v3 API.

        Args:
            path: The endpoint (``/movie/now_playing``); it names the metric's endpoint.
            params: Its query parameters (the key is added here).

        Returns:
            The decoded JSON object.

        Raises:
            TmdbError: No key, a refused or failed request, or an answer that is not JSON.
        """
        return (await self.get_observed(path, params)).payload

    async def get_observed(self, path: str, params: Mapping[str, str | int]) -> TmdbRead:
        """Read an answer with its own attempt's timestamp, without client-global state.

        Args:
            path: TMDB endpoint, shared with the existing JSON-only door.
            params: Public query parameters; credentials are added by the transport.

        Returns:
            The successful response and its immutable observation instant.

        Raises:
            TmdbError: A refused, failed, oversized or unreadable response.
        """
        if not self._api_key:
            raise TmdbError(REASON_UNAUTHORIZED)
        endpoint = path.strip("/").split("/")[0] or "root"
        try:
            body, observed_at = await self._send(path, params)
            payload = json.loads(body)
        except TmdbError as exc:
            self._count(endpoint, exc.reason)
            raise
        except ValueError as exc:  # not JSON, or not UTF-8 (UnicodeDecodeError)
            self._count(endpoint, REASON_UNREADABLE)
            raise TmdbError(REASON_UNREADABLE) from exc
        if not isinstance(payload, dict):
            self._count(endpoint, REASON_UNREADABLE)
            raise TmdbError(REASON_UNREADABLE)
        self._count(endpoint, "ok")
        return TmdbRead(payload=payload, observed_at=observed_at)

    async def _send(self, path: str, params: Mapping[str, str | int]) -> tuple[bytes, datetime]:
        """The body of the first success, read within ``TMDB_RESPONSE_MAX_BYTES``."""
        query = {**params, "api_key": self._api_key}
        rate_limited = 0
        server_failed = False
        while True:
            await self._shape()
            try:
                body, status, wait, observed_at = await self._attempt(path, query)
                if body is not None:
                    return body, observed_at
            except (BodyTooLargeError, httpx.DecodingError) as exc:
                raise TmdbError(REASON_UNREADABLE) from exc
            except (TimeoutError, httpx.HTTPError) as exc:
                raise TmdbError(REASON_TRANSPORT) from exc
            if status == _RATE_LIMITED and rate_limited < TMDB_RATE_LIMITED_ATTEMPTS:
                rate_limited += 1
                await asyncio.sleep(wait)
                continue
            if status >= _SERVER_ERROR and not server_failed:
                server_failed = True
                continue
            raise TmdbError(_reason_for(status), status)

    async def _attempt(
        self, path: str, query: Mapping[str, str | int]
    ) -> tuple[bytes | None, int, float, datetime]:
        """Admit after shaping, bound the whole body, and acknowledge actual closure."""
        context = self._admission() if self._admission is not None else nullcontext(None)
        async with context as permit:
            if permit is not None:
                permit.check()
            observed_at = datetime.now(UTC)
            response: httpx.Response | None = None
            try:
                # HTTPX's timeout bounds inactivity, not the entire response body.
                async with (
                    asyncio.timeout(TMDB_TIMEOUT_SECONDS),
                    self._http.stream("GET", path, params=query) as response,
                ):
                    body = (
                        await read_bounded(response, TMDB_RESPONSE_MAX_BYTES)
                        if response.is_success
                        else None
                    )
                    return body, response.status_code, _retry_after(response), observed_at
            finally:
                if permit is not None and response is not None:
                    permit.closed = response.is_closed

    @staticmethod
    async def _shape() -> None:
        """Smooth the instance's burst; never refuse (ADR-254)."""
        if not settings.rate_limit_enabled:
            return
        await wait_for_slot(
            _RATE_KEY,
            TMDB_RATE_PER_SECOND * _SLOT_WINDOW_SECONDS,
            _SLOT_WINDOW_SECONDS,
            timeout_seconds=TMDB_SLOT_WAIT_SECONDS,
        )

    @staticmethod
    def _count(endpoint: str, outcome: str) -> None:
        media_tmdb_requests_total.labels(endpoint=endpoint, outcome=outcome).inc()
        if outcome == REASON_NOT_FOUND:
            # An answer (no such film), not a failure: counted, said quietly.
            logger.debug("media_tmdb_not_found", endpoint=endpoint)
        elif outcome != "ok":
            logger.warning("media_tmdb_request_failed", endpoint=endpoint, reason=outcome)
