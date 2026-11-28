"""The Media section's images, served from the API's own origin (design 2026-11-26).

Why a proxy at all: the application is cross-origin isolated (COEP ``require-corp``)
and neither TMDB's CDN nor the guides' image hosts send a
``Cross-Origin-Resource-Policy``, so the browser would refuse them; and a person's
browser then tells no third party what they look at.

What it fetches is decided HERE, never by the client:

- a reference is opaque: ``tmdb-<size>-<file>`` names a declared size and a CDN file
  on TMDB's one host; ``tv-<country>-<address>.<signature>`` carries a guide image's
  address SIGNED with the instance secret over (country, address) — the server wrote
  it when it served the guide, so no address a client wrote is ever fetched, and the
  reference stays the same from one generation to the next (a browser cache keeps
  serving it after every refresh);
- the address is fetched only on a host its source declares (TMDB's, or the guide's
  ``image_hosts``), checked again here, through the public fetch (``validate_url`` +
  ``pinned_stream``, no redirect), bounded in time and in size;
- what leaves is typed by what its first bytes ARE (JPEG, PNG, WebP), never by what
  the host declared: anything else is refused;
- a frame named by the page (``variant``) is drawn here, off the event loop: the picture
  composed for that frame (``image_variants``), far lighter than its source.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    MEDIA_IMAGE_MAX_BYTES,
    MEDIA_IMAGE_TIMEOUT_SECONDS,
    MEDIA_TV_URL_MAX_CHARS,
    TMDB_IMAGE_BASE_URL,
    TMDB_IMAGE_SIZES,
)
from src.domains.connectors.clients.contact_photos import photo_type
from src.domains.media.cinema import image_path
from src.domains.media.image_variants import (
    VARIANT_CONTENT_TYPE,
    UnreadablePicture,
    compose_variant,
)
from src.domains.media.tv_sources import tv_source
from src.infrastructure.observability.metrics_media import media_image_fetches_total
from src.infrastructure.utils.bounded_read import BodyTooLargeError, read_bounded
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import pinned_stream, validate_url

logger = structlog.get_logger(__name__)

_TMDB_REFERENCE: Final = re.compile(r"^tmdb-(w\d{2,4})-([A-Za-z0-9]{1,64}\.(?:jpg|png))$")
#: The longest address a reference carries: a 2048-character ASCII address is 2731
#: characters of base64url; a longer one is issued no reference (it would be refused).
_ADDRESS_MAX_CHARS: Final = 2800
_TV_REFERENCE: Final = re.compile(
    rf"^tv-([A-Z]{{2}})-([A-Za-z0-9_-]{{1,{_ADDRESS_MAX_CHARS}}})\.([0-9a-f]{{24}})$"
)
_TMDB_HOST: Final = urlsplit(TMDB_IMAGE_BASE_URL).hostname or ""
#: Domain separation: this HMAC is never mistaken for another use of the secret.
_SIGNATURE_DOMAIN: Final = b"lia-media-image\x00"
_SIGNATURE_LENGTH: Final = 24
#: The longest reference this module issues (the route's bound on what it reads).
IMAGE_REFERENCE_MAX_CHARS: Final = len("tv-XX-") + _ADDRESS_MAX_CHARS + 1 + _SIGNATURE_LENGTH

#: Bounded reasons an image is not served (a metric label and the router's mapping).
REFUSED_REFERENCE: Final = "refused"
NOT_FOUND: Final = "not_found"
TOO_LARGE: Final = "too_large"
NOT_AN_IMAGE: Final = "not_an_image"
FETCH_FAILED: Final = "failed"


class ImageRefused(Exception):
    """The reference is served no image; ``reason`` is one of the bounded reasons."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class MediaImage:
    """An image and the type its first bytes say."""

    content: bytes
    content_type: str


def _signature(country: str, url: str) -> str:
    material = _SIGNATURE_DOMAIN + country.encode() + b"\x00" + url.encode("utf-8")
    digest = hmac.new(settings.secret_key.encode("utf-8"), material, hashlib.sha256)
    return digest.hexdigest()[:_SIGNATURE_LENGTH]


def tmdb_image_reference(size: str, path: str | None) -> str | None:
    """The reference of a TMDB image at a declared size, or ``None`` for no image."""
    file = image_path(path)
    if file is None or size not in TMDB_IMAGE_SIZES:
        return None
    return f"tmdb-{size}-{file[1:]}"


def guide_image_reference(country: str, url: str | None) -> str | None:
    """The signed reference of a guide image the server serves, or ``None`` for no image."""
    if not url or len(url) > MEDIA_TV_URL_MAX_CHARS:
        return None
    address = base64.urlsafe_b64encode(url.encode("utf-8")).decode("ascii").rstrip("=")
    if len(address) > _ADDRESS_MAX_CHARS:
        return None
    return f"tv-{country}-{address}.{_signature(country, url)}"


@dataclass(frozen=True, slots=True)
class _Target:
    kind: str
    url: str
    hosts: frozenset[str]


def _tmdb_target(reference: str) -> _Target | None:
    match = _TMDB_REFERENCE.fullmatch(reference)
    if match is None or match.group(1) not in TMDB_IMAGE_SIZES:
        return None
    size, file = match.groups()
    return _Target("tmdb", f"{TMDB_IMAGE_BASE_URL}/{size}/{file}", frozenset({_TMDB_HOST}))


def _guide_target(reference: str) -> _Target | None:
    match = _TV_REFERENCE.fullmatch(reference)
    if match is None:
        return None
    country, address, signature = match.groups()
    source = tv_source(country)
    try:
        url = base64.urlsafe_b64decode(address + "=" * (-len(address) % 4)).decode("utf-8")
    except binascii.Error, UnicodeDecodeError:
        return None
    if source is None or not hmac.compare_digest(signature, _signature(country, url)):
        return None
    return _Target("tv", url, source.image_hosts)


def _target(reference: str) -> _Target:
    target = _tmdb_target(reference) or _guide_target(reference)
    if target is None:
        media_image_fetches_total.labels(kind="unknown", outcome=REFUSED_REFERENCE).inc()
        raise ImageRefused(REFUSED_REFERENCE)
    return target


def _image_type(data: bytes) -> str | None:
    """JPEG and PNG as a contact photo reads them, and WebP; nothing else."""
    kind = photo_type(data)
    if kind is not None:
        return kind
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None


async def read_media_image(reference: str, variant: str | None = None) -> MediaImage:
    """The image a reference names, fetched on its declared host.

    Args:
        reference: A reference this module issued.
        variant: The frame to draw it for (a key of ``MEDIA_IMAGE_VARIANTS``), or ``None``
            for the image as its host serves it.

    Returns:
        The image.

    Raises:
        ImageRefused: The reference names nothing this server issued, or the image is
            missing, too large, not an image, or could not be fetched.
    """
    target = _target(reference)
    try:
        image = await _fetch(target)
        if variant is not None:
            image = await _framed(image, variant)
    except ImageRefused as refused:
        media_image_fetches_total.labels(kind=target.kind, outcome=refused.reason).inc()
        raise
    media_image_fetches_total.labels(kind=target.kind, outcome="ok").inc()
    return image


async def _framed(image: MediaImage, variant: str) -> MediaImage:
    """The image drawn for a named frame; a picture that cannot be read is no image."""
    try:
        content = await asyncio.to_thread(compose_variant, image.content, variant)
    except UnreadablePicture as exc:
        raise ImageRefused(NOT_AN_IMAGE) from exc
    return MediaImage(content=content, content_type=VARIANT_CONTENT_TYPE)


async def _fetch(target: _Target) -> MediaImage:
    parts = urlsplit(target.url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in target.hosts:
        raise ImageRefused(REFUSED_REFERENCE)
    verdict = await validate_url(target.url)
    if not verdict.valid:
        raise ImageRefused(REFUSED_REFERENCE)
    try:
        async with (
            asyncio.timeout(MEDIA_IMAGE_TIMEOUT_SECONDS),
            PinnedAsyncClient(follow_redirects=False) as http,
            pinned_stream(http, "GET", verdict, timeout=MEDIA_IMAGE_TIMEOUT_SECONDS) as response,
        ):
            if response.status_code in (404, 410):
                raise ImageRefused(NOT_FOUND)
            if not response.is_success:
                raise ImageRefused(FETCH_FAILED)
            content = await read_bounded(response, MEDIA_IMAGE_MAX_BYTES)
    except BodyTooLargeError as exc:
        raise ImageRefused(TOO_LARGE) from exc
    except (TimeoutError, httpx.HTTPError) as exc:
        logger.info("media_image_fetch_failed", kind=target.kind, error_type=type(exc).__name__)
        raise ImageRefused(FETCH_FAILED) from exc
    kind = _image_type(content)
    if kind is None:
        raise ImageRefused(NOT_AN_IMAGE)
    return MediaImage(content=content, content_type=kind)
