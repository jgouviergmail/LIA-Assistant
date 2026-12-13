"""A personal MCP server's product icon, found once when it is registered.

Best effort, bounded, safe. The order is fixed: a managed platform's own logo; else the
icons the product's own site declares (``<link rel="icon">`` / ``apple-touch-icon`` on its
home page, then ``/favicon.ico``); else — a server hosted on a generic platform, whose site
is not the product's — the site the instance's web search finds for the server's name. A
known server's icon ships with the page (``public/mcp-icons``): nothing is fetched for it.

Every request goes through the public reader (SSRF checks at every hop, a byte ceiling);
every picture is decoded off the loop by the shared decoder into a small WebP that keeps
its transparency, so the page draws an image the server re-encoded, never a publisher's
bytes — and never an SVG, which is markup.
"""

from __future__ import annotations

import asyncio
import base64
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from uuid import UUID

import structlog

from src.core.constants import (
    MCP_ICON_USER_AGENT,
    MCP_SERVER_ICON_CANDIDATES_MAX,
    MCP_SERVER_ICON_EDGE,
    MCP_SERVER_ICON_GENERIC_HOSTS,
    MCP_SERVER_ICON_HTTP_TIMEOUT_SECONDS,
    MCP_SERVER_ICON_IMAGE_MAX_BYTES,
    MCP_SERVER_ICON_MAX_CHARS,
    MCP_SERVER_ICON_MAX_PIXELS,
    MCP_SERVER_ICON_PAGE_MAX_BYTES,
    MCP_SERVER_ICON_QUALITY,
    MCP_SERVER_ICON_RESOLVE_SECONDS,
    MCP_SERVER_ICON_SEARCH_RESULTS,
    MCP_SERVER_ICON_SECOND_LEVEL_SUFFIXES,
    PUBLIC_PICTURE_WAIT_SECONDS,
)
from src.domains.connectors.instance_search import instance_search_available, search_instance
from src.infrastructure.mcp.known_servers import known_server_at
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public
from src.infrastructure.web_content.pictures import ICON_FORMATS, PictureRefusal, safe_picture

logger = structlog.get_logger(__name__)

#: What a stored icon starts with — the only shape the page draws.
ICON_DATA_URI_PREFIX = "data:image/webp;base64,"

_SIZE = re.compile(r"(\d+)x(\d+)", re.IGNORECASE)


class _IconLinks(HTMLParser):
    """The icons a page's ``<link>`` elements declare, with how large they say they are."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link":
            return
        values = {name.lower(): value or "" for name, value in attrs}
        rel = values.get("rel", "").lower().split()
        href = values.get("href", "").strip()
        if not href or not (
            {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"} & set(rel)
        ):
            return
        # An SVG is markup, never drawn: not worth one of the few fetches a site gets.
        if values.get("type", "").lower() == "image/svg+xml" or _is_svg(href):
            return
        self.found.append((_rank(rel, values.get("sizes", "")), href))


def _is_svg(href: str) -> bool:
    return urlsplit(href).path.lower().endswith(".svg")


def _page_text(content: bytes, charset: str | None) -> str:
    """A page's text in its declared charset, UTF-8 when the declaration is unknown."""
    try:
        return content.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


def _rank(rel: list[str], sizes: str) -> int:
    """Larger first, an Apple touch icon (180 px, made for a home screen) first of all."""
    declared = [int(width) for width, _ in _SIZE.findall(sizes)]
    largest = max(declared, default=32 if "icon" in rel else 0)
    return largest + (1000 if any(r.startswith("apple-touch-icon") for r in rel) else 0)


def _generic(host: str) -> bool:
    return any(
        host == suffix or host.endswith(f".{suffix}") for suffix in MCP_SERVER_ICON_GENERIC_HOSTS
    )


def _product_domain(host: str) -> str:
    """The registrable domain a host belongs to (``mcp.notion.com`` → ``notion.com``)."""
    labels = host.split(".")
    keep = 3 if ".".join(labels[-2:]) in MCP_SERVER_ICON_SECOND_LEVEL_SUFFIXES else 2
    return ".".join(labels[-keep:])


def _sites_of(host: str) -> list[str]:
    """The sites worth asking for this host's product: its domain, then the host itself."""
    return list(dict.fromkeys([_product_domain(host), host]))


async def _searched_sites(name: str, user_id: UUID | None) -> list[str]:
    """The sites the instance's web search finds for the server's name (generic hosts out)."""
    if not await instance_search_available():
        return []
    try:
        links = await search_instance(
            name, user_id=user_id, language=None, count=MCP_SERVER_ICON_SEARCH_RESULTS
        )
    except Exception as error:  # A failed search leaves the default icon.
        logger.info("mcp_icon_search_failed", error_type=type(error).__name__)
        return []
    hosts = [urlsplit(link.url).hostname or "" for link in links]
    return list(dict.fromkeys(_product_domain(h) for h in hosts if h and not _generic(h)))[:2]


async def _picture(client: PinnedAsyncClient, url: str) -> str | None:
    """One icon file, fetched and re-encoded, or None."""
    fetched = await fetch_public(
        client, url, max_bytes=MCP_SERVER_ICON_IMAGE_MAX_BYTES, user_agent=MCP_ICON_USER_AGENT
    )
    if fetched.outcome != FetchOutcome.OK:
        return None
    try:
        data = await asyncio.to_thread(
            safe_picture,
            fetched.content,
            max_pixels=MCP_SERVER_ICON_MAX_PIXELS,
            edge=MCP_SERVER_ICON_EDGE,
            quality=MCP_SERVER_ICON_QUALITY,
            formats=ICON_FORMATS,
            backdrop=None,
            # Wait a little for the decoder the illustrations share, rather than give up.
            wait_seconds=PUBLIC_PICTURE_WAIT_SECONDS,
        )
    except PictureRefusal:
        return None
    icon = ICON_DATA_URI_PREFIX + base64.b64encode(data).decode("ascii")
    return icon if len(icon) <= MCP_SERVER_ICON_MAX_CHARS else None


async def _site_icon(client: PinnedAsyncClient, site: str) -> str | None:
    """The best icon a site declares on its home page, else its ``/favicon.ico``."""
    home = f"https://{site}/"
    page = await fetch_public(
        client, home, max_bytes=MCP_SERVER_ICON_PAGE_MAX_BYTES, user_agent=MCP_ICON_USER_AGENT
    )
    declared: list[str] = []
    if page.outcome == FetchOutcome.OK:
        links = _IconLinks()
        links.feed(_page_text(page.content, page.charset))
        ranked = sorted(links.found, key=lambda found: -found[0])
        declared = [urljoin(page.final_url, href) for _, href in ranked]
    favicon = urljoin(home, "/favicon.ico")
    # The favicon is the last resort whatever the page declares: never cut by the bound.
    best = [url for url in dict.fromkeys(declared) if url != favicon]
    for url in [*best[: MCP_SERVER_ICON_CANDIDATES_MAX - 1], favicon]:
        if icon := await _picture(client, url):
            return icon
    return None


async def _resolve(url: str, name: str, logo_url: str | None, user_id: UUID | None) -> str | None:
    async with PinnedAsyncClient(timeout=MCP_SERVER_ICON_HTTP_TIMEOUT_SECONDS) as client:
        if logo_url:
            return await _picture(client, logo_url)
        host = (urlsplit(url).hostname or "").lower()
        sites = await _searched_sites(name, user_id) if _generic(host) else _sites_of(host)
        for site in sites:
            if icon := await _site_icon(client, site):
                return icon
    return None


async def resolve_server_icon(
    url: str, name: str, *, logo_url: str | None = None, user_id: UUID | None = None
) -> str | None:
    """Find a server's product icon, as a small WebP data URI, or None.

    Never raises for what the web answers: a refusal, a timeout or a page with no icon all
    leave the default icon, and the reason is logged by its type.

    Args:
        url: The server's address.
        name: Its name, searched for when its host is a generic platform.
        logo_url: A managed platform's own logo for it, tried alone when given.
        user_id: Whose search (logging, read budget).

    Returns:
        ``data:image/webp;base64,…`` within ``MCP_SERVER_ICON_MAX_CHARS``, or None — None
        too for a known server, whose icon ships with the page.
    """
    if logo_url is None and known_server_at(url) is not None:
        return None
    try:
        async with asyncio.timeout(MCP_SERVER_ICON_RESOLVE_SECONDS):
            return await _resolve(url, name, logo_url, user_id)
    except Exception as error:  # An icon is decoration, never a failure.
        logger.info("mcp_icon_resolution_failed", error_type=type(error).__name__)
        return None
