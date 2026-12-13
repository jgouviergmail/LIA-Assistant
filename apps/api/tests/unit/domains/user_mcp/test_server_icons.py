"""A server's product icon, found once when it is registered — best effort, bounded, safe.

The order is fixed: a platform's own logo (a managed server), else the icons the product's
own site declares, else — for a server hosted on a generic platform, whose site is not the
product's — the site the instance's web search finds for the server's name. A known
server's icon ships with the page: nothing is fetched for it. Whatever is fetched is
decoded off the loop into a small WebP that keeps its transparency.
"""

from __future__ import annotations

import io
from typing import Any

import pytest
from PIL import Image

from src.domains.connectors.instance_search import WebLink
from src.domains.user_mcp import icons
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult

pytestmark = pytest.mark.unit


def _png(colour: tuple[int, int, int, int] = (30, 120, 200, 255)) -> bytes:
    buffer = io.BytesIO()
    with Image.new("RGBA", (32, 32), colour) as image:
        image.save(buffer, format="PNG")
    return buffer.getvalue()


class _Web:
    """The public web as the resolver reads it: by URL, everything else a 404."""

    def __init__(self, pages: dict[str, bytes], links: list[str] | None = None) -> None:
        self.pages = pages
        self.links = links or []
        self.fetched: list[str] = []

    async def fetch(self, client: Any, url: str, **_: Any) -> FetchResult:
        self.fetched.append(url)
        if url in self.pages:
            return FetchResult(FetchOutcome.OK, url, 200, self.pages[url])
        return FetchResult(FetchOutcome.HTTP_ERROR, url, 404)

    async def search(self, query: str, **_: Any) -> list[WebLink]:
        return [
            WebLink(title=query, url=url, snippet="", note="", published=None) for url in self.links
        ]


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> _Web:
    world = _Web({})
    monkeypatch.setattr(icons, "fetch_public", world.fetch)
    monkeypatch.setattr(icons, "search_instance", world.search)

    async def available() -> bool:
        return True

    monkeypatch.setattr(icons, "instance_search_available", available)
    return world


async def test_a_managed_server_takes_its_platform_s_logo(web: _Web) -> None:
    web.pages = {"https://logos.example/gmail": _png()}

    icon = await icons.resolve_server_icon(
        "https://backend.example/tool_router/trs_1/mcp",
        "Gmail",
        logo_url="https://logos.example/gmail",
    )

    assert icon is not None and icon.startswith(icons.ICON_DATA_URI_PREFIX)
    assert web.fetched == ["https://logos.example/gmail"]


async def test_the_product_s_own_site_names_its_icon(web: _Web) -> None:
    web.pages = {
        "https://acmenotes.example/": b'<html><head><link rel="icon" href="/favicon.ico">'
        b'<link rel="apple-touch-icon" sizes="180x180" href="/apple.png"></head></html>',
        "https://acmenotes.example/apple.png": _png(),
    }

    icon = await icons.resolve_server_icon("https://mcp.acmenotes.example/mcp", "Acme Notes")

    assert icon is not None
    assert web.fetched[:2] == ["https://acmenotes.example/", "https://acmenotes.example/apple.png"]


async def test_a_site_that_declares_nothing_falls_back_to_its_favicon(web: _Web) -> None:
    ico = io.BytesIO()
    with Image.new("RGBA", (32, 32), (200, 0, 0, 255)) as image:
        image.save(ico, format="ICO")
    web.pages = {
        "https://acme.example/": b"<html></html>",
        "https://acme.example/favicon.ico": ico.getvalue(),
    }

    assert await icons.resolve_server_icon("https://acme.example/mcp", "Acme") is not None


async def test_a_generic_host_is_not_the_product_the_web_search_finds_its_site(web: _Web) -> None:
    web.links = ["https://crm-mcp.vercel.app/docs", "https://acme-crm.example/home"]
    web.pages = {
        "https://acme-crm.example/": b'<link rel="icon" href="https://cdn.acme-crm.example/i.png">',
        "https://cdn.acme-crm.example/i.png": _png(),
    }

    icon = await icons.resolve_server_icon("https://crm-mcp.vercel.app/mcp", "Acme CRM")

    assert icon is not None
    assert not any("vercel.app" in url for url in web.fetched)


async def test_a_known_server_ships_its_icon_nothing_is_fetched(web: _Web) -> None:
    from src.infrastructure.mcp.known_servers import KNOWN_MCP_SERVERS

    known = KNOWN_MCP_SERVERS[0]

    assert await icons.resolve_server_icon(known.url + "/", known.name) is None
    assert web.fetched == []


async def test_nothing_found_is_no_icon(web: _Web) -> None:
    assert await icons.resolve_server_icon("https://silent.example/mcp", "Silent") is None


async def test_an_svg_or_a_non_image_is_never_kept(web: _Web) -> None:
    web.pages = {
        "https://svg.example/": b'<link rel="icon" href="/i.svg">',
        "https://svg.example/i.svg": b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',
        "https://svg.example/favicon.ico": b"not an image",
    }

    assert await icons.resolve_server_icon("https://svg.example/mcp", "Svg") is None


async def test_a_page_full_of_unusable_icons_still_leaves_the_favicon_tried(web: _Web) -> None:
    links = b"".join(
        f'<link rel="icon" sizes="{n}x{n}" href="/i{n}.png">'.encode() for n in (16, 24, 32, 48, 64)
    )
    web.pages = {
        "https://many.example/": links + b'<link rel="icon" type="image/svg+xml" href="/v.svg">',
        "https://many.example/favicon.ico": _png(),
    }

    assert await icons.resolve_server_icon("https://many.example/mcp", "Many") is not None
    assert "https://many.example/v.svg" not in web.fetched


async def test_a_page_in_an_unknown_charset_is_still_read(
    web: _Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fetch(client: Any, url: str, **_: Any) -> FetchResult:
        web.fetched.append(url)
        if url == "https://odd.example/":
            return FetchResult(
                FetchOutcome.OK, url, 200, b'<link rel="icon" href="/i.png">', charset="x-unknown"
            )
        if url == "https://odd.example/i.png":
            return FetchResult(FetchOutcome.OK, url, 200, _png())
        return FetchResult(FetchOutcome.HTTP_ERROR, url, 404)

    monkeypatch.setattr(icons, "fetch_public", fetch)

    assert await icons.resolve_server_icon("https://odd.example/mcp", "Odd") is not None
    assert "https://odd.example/i.png" in web.fetched
