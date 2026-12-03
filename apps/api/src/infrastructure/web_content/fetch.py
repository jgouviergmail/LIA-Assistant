"""Bounded public HTTP reading with one pinned, validated connection per hop."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urljoin

import httpx

from src.core.constants import PUBLIC_FETCH_ETAG_MAX_CHARS as ETAG_MAX_CHARS
from src.core.constants import PUBLIC_FETCH_LAST_MODIFIED_MAX_CHARS as LAST_MODIFIED_MAX_CHARS
from src.core.constants import PUBLIC_FETCH_MAX_REDIRECTS
from src.infrastructure.utils.bounded_read import BodyTooLargeError, read_bounded
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import pinned_stream, validate_url


class FetchOutcome(StrEnum):
    """What a fetch ended in — a bounded vocabulary (a metric label)."""

    OK = "ok"
    NOT_MODIFIED = "not_modified"
    BLOCKED = "blocked"
    TOO_LARGE = "too_large"
    HTTP_ERROR = "http_error"
    NETWORK_ERROR = "network_error"
    TOO_MANY_REDIRECTS = "too_many_redirects"


@dataclass(frozen=True, slots=True)
class FetchResult:
    """What came back.

    Attributes:
        outcome: How the fetch ended.
        final_url: The URL that answered (after redirects).
        status: The HTTP status, when one was received.
        content: The body (empty unless ``OK``).
        etag: The validator to send next time, when the server gave one.
        last_modified: The other validator, when the server gave one.
        charset: The body's charset as the ``Content-Type`` header declares it.
        media_type: The body's media type as that header declares it, lowercase,
            parameters dropped; ``None`` when it declares none.
    """

    outcome: FetchOutcome
    final_url: str
    status: int | None = None
    content: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    charset: str | None = None
    media_type: str | None = None
    retry_after: str | None = None


def _validator(value: str | None, max_chars: int) -> str | None:
    """A validator worth keeping: printable ASCII that its column holds, or nothing.

    It is echoed in the next request's headers, which httpx encodes as ASCII —
    a stored non-ASCII ETag would make every later fetch of the feed raise; and
    one longer than its column would make every reading of the feed fail to be
    filed. Without it, the next request is simply unconditional.
    """
    if value and len(value) <= max_chars and value.isascii() and value.isprintable():
        return value
    return None


def _conditional_headers(etag: str | None, last_modified: str | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    etag = _validator(etag, ETAG_MAX_CHARS)
    last_modified = _validator(last_modified, LAST_MODIFIED_MAX_CHARS)
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    return headers


async def public_url(url: str) -> str | None:
    """The URL as it will be requested (``https``), or None when it is not a public web address.

    The same validator every hop of :func:`fetch_public` goes through, for a
    caller that must tell « not a public address » from « did not answer »
    before anything is requested.
    """
    verdict = await validate_url(url)
    return verdict.url if verdict.valid else None


def _media_type(content_type: str | None) -> str | None:
    """A ``Content-Type`` header's media type, lowercase, parameters dropped."""
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    return media_type or None


async def fetch_public(
    client: PinnedAsyncClient,
    url: str,
    *,
    max_bytes: int,
    etag: str | None = None,
    last_modified: str | None = None,
    user_agent: str,
    may_fetch: Callable[[str], Awaitable[bool]] | None = None,
) -> FetchResult:
    """GET a public URL with SSRF checks at every hop and a byte ceiling.

    Args:
        client: The caller's client (it owns the pool and closes it).
        url: The URL to read.
        max_bytes: The largest decoded body accepted.
        etag: The previous ``ETag``, for a conditional request.
        last_modified: The previous ``Last-Modified``, for a conditional request.
        user_agent: How this reader identifies itself to the publisher.
        may_fetch: Optional caller policy, evaluated before every validated hop.

    Returns:
        The outcome, never an exception for a network or HTTP failure.
    """
    current = url
    headers = {"User-Agent": user_agent, **_conditional_headers(etag, last_modified)}
    for _ in range(PUBLIC_FETCH_MAX_REDIRECTS + 1):
        verdict = await validate_url(current)
        if not verdict.valid:
            return FetchResult(FetchOutcome.BLOCKED, current)
        current = verdict.url
        if may_fetch is not None and not await may_fetch(current):
            return FetchResult(FetchOutcome.BLOCKED, current)
        try:
            # On the address the verdict validated, the name in Host and the
            # SNI (ADR-326): a name that answers differently at connect time
            # cannot steer the request elsewhere.
            async with pinned_stream(client, "GET", verdict, headers=headers) as response:
                # 304 before the success test: not a 2xx, yet the answer hoped for.
                if response.status_code == 304:
                    return FetchResult(
                        FetchOutcome.NOT_MODIFIED,
                        current,
                        304,
                        etag=etag,
                        last_modified=last_modified,
                    )
                if response.has_redirect_location:
                    current = urljoin(current, response.headers["Location"])
                    continue
                if not response.is_success:
                    return FetchResult(
                        FetchOutcome.HTTP_ERROR,
                        current,
                        response.status_code,
                        retry_after=_validator(
                            response.headers.get("Retry-After"), LAST_MODIFIED_MAX_CHARS
                        ),
                    )
                try:
                    body = await read_bounded(response, max_bytes)
                except BodyTooLargeError:
                    return FetchResult(FetchOutcome.TOO_LARGE, current, response.status_code)
                return FetchResult(
                    FetchOutcome.OK,
                    current,
                    response.status_code,
                    content=body,
                    etag=_validator(response.headers.get("ETag"), ETAG_MAX_CHARS),
                    last_modified=_validator(
                        response.headers.get("Last-Modified"), LAST_MODIFIED_MAX_CHARS
                    ),
                    charset=response.charset_encoding,
                    media_type=_media_type(response.headers.get("Content-Type")),
                )
        except httpx.InvalidURL:
            # A URL the validator accepted but no request can carry (a control
            # character in its path, from a hostile feed or redirect).
            return FetchResult(FetchOutcome.BLOCKED, current)
        except httpx.HTTPError:
            return FetchResult(FetchOutcome.NETWORK_ERROR, current)
    return FetchResult(FetchOutcome.TOO_MANY_REDIRECTS, current)


__all__ = ["FetchOutcome", "FetchResult", "fetch_public", "public_url"]
