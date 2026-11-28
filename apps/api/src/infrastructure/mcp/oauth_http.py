"""OAuth HTTP requests pinned to a validated address, with cookies scoped to logical origins."""

from collections.abc import Callable, Mapping
from typing import Literal

import httpx

from src.core.config import settings
from src.core.constants import MCP_OAUTH_MAX_RESPONSE_BYTES
from src.infrastructure.utils.bounded_read import BodyTooLargeError, read_bounded
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import pinned_stream, validate_url


class PinnedOAuthClient:
    """Own one checked HTTP client and bound decoded OAuth responses before returning."""

    def __init__(
        self, *, transport_factory: Callable[[], httpx.AsyncBaseTransport] | None = None
    ) -> None:
        self._client = PinnedAsyncClient(
            transport=transport_factory() if transport_factory else None,
            timeout=settings.mcp_oauth_http_timeout_seconds,
            follow_redirects=False,
        )

    async def __aenter__(self) -> PinnedOAuthClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the owned client and its origin pools on their owning loop."""
        await self._client.aclose()

    async def get(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        follow_redirects: Literal[False] = False,
    ) -> httpx.Response:
        """Read one checked hop; redirect policy remains in oauth_transport."""
        return await self._request(httpx.Request("GET", url, params=params))

    async def post(
        self,
        url: str,
        *,
        data: Mapping[str, str] | None = None,
        json: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Send one form or JSON request with HTTPX's native encoding, without replay."""
        request = httpx.Request("POST", url, data=data, json=json, headers=headers)
        return await self._request(request, timeout=timeout)

    async def _request(
        self,
        request: httpx.Request,
        *,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Resolve once at the sending boundary, preserve TLS identity and logical cookies.

        Raises:
            httpx.RequestError: Unsafe endpoint or oversized decoded response.
            httpx.HTTPError: Transport or decoding failure; no automatic retry.
        """
        if request.url.scheme != "https":
            raise httpx.RequestError("MCP OAuth requires HTTPS", request=request)
        verdict = await validate_url(str(request.url))
        if not verdict.valid or not verdict.resolved_ips:
            raise httpx.RequestError("Unsafe MCP OAuth endpoint", request=request)
        headers = dict(request.headers)
        try:
            async with pinned_stream(
                self._client,
                request.method,
                verdict,
                headers=headers,
                content=request.content,
                timeout=timeout,
            ) as response:
                body = await read_bounded(response, MCP_OAUTH_MAX_RESPONSE_BYTES)
                logical_headers = httpx.Headers(response.headers)
                # read_bounded has already decoded; constructing the detached
                # response must neither decode twice nor advertise the wire size.
                logical_headers.pop("content-encoding", None)
                logical_headers.pop("content-length", None)
                result = httpx.Response(
                    response.status_code,
                    headers=logical_headers,
                    content=body,
                    request=request,
                )
        except BodyTooLargeError as error:
            raise httpx.RequestError(
                "MCP OAuth response exceeds its limit", request=request
            ) from error
        return result
