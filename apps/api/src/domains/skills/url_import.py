"""URL-sourced skill fetching (UXR Lot 10, B12).

Downloads a skill package (``.zip`` or ``SKILL.md``) from a user-supplied
https URL and returns raw bytes + an inferred filename for the untouched
hardened import pipeline (``SkillImportService.import_upload`` — S1–S4 and
409 conflicts apply verbatim; this module never writes to disk).

Hardening layers, in order:
    1. Strict https-only pre-check (no http→https upgrade for code imports).
    2. Reused SSRF validator (``agents/web_fetch/url_validator.validate_url``):
       hostname blacklist, DNS resolution, blocked ranges (RFC 1918, loopback,
       link-local/metadata, CGNAT, ULA, IPv4-mapped IPv6 …).
    3. ``follow_redirects=False`` — a 3xx answer is a REFUSAL, not a hop
       (a skill package is fetched from the URL the person gave, nowhere else).
    4. Streamed read bounded by ``settings.skills_url_import_max_bytes``
       (aborts mid-transfer, never buffers an unbounded body).
    5. Content sniffing: zip magic / markdown frontmatter — anything else
       is rejected before touching the import pipeline.

DNS rebinding is closed: the request connects to the address the validator
resolved (``pinned_stream``, ADR-326) — the name travels in ``Host`` and the
SNI, never through a second resolution at connect time. https-only still means
the certificate must match the hostname.
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import httpx
import structlog

from src.core.config import settings
from src.domains.agents.web_fetch.url_validator import (
    UrlValidationResult,
    pinned_stream,
    validate_url,
)
from src.domains.skills.exceptions import (
    raise_url_import_blocked,
    raise_url_import_fetch_failed,
    raise_url_import_not_https,
    raise_url_import_not_skill_content,
    raise_url_import_too_large,
)
from src.infrastructure.utils.bounded_read import BodyTooLargeError, read_bounded
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient

logger = structlog.get_logger(__name__)

_ZIP_MAGIC = b"PK\x03\x04"


def _infer_filename(url: str, content: bytes) -> str:
    """Infer the pipeline filename from the URL basename, else magic bytes.

    Args:
        url: The (validated) source URL.
        content: The downloaded body.

    Returns:
        A ``*.zip`` or ``*.md`` filename for ``import_upload``.

    Raises:
        HTTPException: 422 via raiser when the content is neither format.
    """
    basename = urlparse(url).path.rsplit("/", 1)[-1]
    lowered = basename.lower()
    if lowered.endswith((".zip", ".md")):
        return basename
    if content.startswith(_ZIP_MAGIC):
        return "skill.zip"
    if content.lstrip()[:3] == b"---":
        return "SKILL.md"
    raise_url_import_not_skill_content()


async def _fetch_bytes(active: PinnedAsyncClient, verdict: UrlValidationResult) -> bytes:
    """Perform the bounded GET under the TOTAL transfer deadline.

    httpx's timeout is PER PHASE (connect/read/write) — a server dripping
    one byte per read window would never trip it. The ``asyncio.timeout``
    is the total deadline for the whole transfer. The request connects to the
    address the verdict validated (``pinned_stream``, ADR-326), so a name that
    answers differently at connect time cannot steer it elsewhere.

    Args:
        active: The client to use (caller owns its lifecycle).
        verdict: The validated https URL, with the addresses it resolved to.

    Returns:
        The body bytes.

    Raises:
        HTTPException: Via the blocked / fetch-failed / too-large raisers.
        TimeoutError: When the total deadline expires (mapped by the caller).
        httpx.HTTPError: Transport errors (mapped by the caller).
    """
    timeout = settings.skills_url_import_timeout_seconds
    async with asyncio.timeout(timeout):
        async with pinned_stream(active, "GET", verdict, timeout=timeout) as response:
            if 300 <= response.status_code < 400:
                raise_url_import_blocked("redirects are not followed for skill imports")
            if response.status_code != 200:
                raise_url_import_fetch_failed(f"HTTP {response.status_code}")
            try:
                return await read_bounded(response, settings.skills_url_import_max_bytes)
            except BodyTooLargeError as exc:
                raise_url_import_too_large(exc.max_bytes)


async def fetch_skill_from_url(
    url: str,
    *,
    client: PinnedAsyncClient | None = None,
) -> tuple[bytes, str]:
    """Fetch a skill package from an https URL under the hardening contract.

    Args:
        url: User-supplied source URL.
        client: Optional pre-built AsyncClient (tests inject a MockTransport).
            The caller keeps ownership of an injected client; an internally
            created one is closed here.

    Returns:
        ``(content_bytes, inferred_filename)`` ready for ``import_upload``.

    Raises:
        HTTPException: Via the stable-coded raisers (``url_not_https``,
            ``url_blocked``, ``url_fetch_failed``, ``url_too_large``,
            ``url_not_skill_content``).
    """
    stripped = (url or "").strip()
    scheme = urlparse(stripped).scheme.lower()
    if scheme != "https":
        raise_url_import_not_https(scheme or "none")

    validation = await validate_url(stripped)
    if not validation.valid:
        raise_url_import_blocked(validation.error or "validation failed")

    own_client = client is None
    active = client or PinnedAsyncClient()
    try:
        content = await _fetch_bytes(active, validation)
    except TimeoutError:
        raise_url_import_fetch_failed("TotalDeadlineExceeded")
    except httpx.HTTPError as exc:
        raise_url_import_fetch_failed(type(exc).__name__)
    finally:
        if own_client:
            await active.aclose()

    filename = _infer_filename(validation.url, content)
    logger.info(
        "skill_url_import_fetched",
        content_bytes=len(content),
    )
    return content, filename
