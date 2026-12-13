"""The web brings media too: a search result's thumbnail, a page's own picture (2026-12-11).

Owner rule: the media are integrated in the answer whatever their source — « MCP servers
or the web may bring many media of many kinds » — and the response model places them. Both
web producers keep what they already received, display-only, at no extra provider call: a
Brave result's thumbnail, a fetched page's declared picture (``og:image``).
"""

from __future__ import annotations

import pytest

from src.domains.agents.data_registry.card_payload import display_fields
from src.domains.agents.data_registry.media import media_of_display
from src.domains.agents.tools.brave_tools import BraveSearchToolImpl
from src.domains.agents.tools.web_fetch_tools import _page_picture

pytestmark = pytest.mark.unit

PAGE = "https://www.example.test/hikes/arboretum"


class TestPagePicture:
    def test_the_page_s_declared_picture_is_read(self) -> None:
        html = '<head><meta property="og:image" content="https://cdn.example.test/a.jpg"></head>'

        assert _page_picture(html, PAGE) == "https://cdn.example.test/a.jpg"

    def test_attributes_in_any_order_and_a_relative_address_resolve(self) -> None:
        html = '<head><meta content="/pics/a.webp" name="twitter:image"></head>'

        assert _page_picture(html, PAGE) == "https://www.example.test/pics/a.webp"

    def test_the_open_graph_picture_wins_over_twitter_s(self) -> None:
        html = (
            '<meta name="twitter:image" content="https://cdn.example.test/t.jpg">'
            '<meta property="og:image" content="https://cdn.example.test/og.jpg">'
        )

        assert _page_picture(html, PAGE) == "https://cdn.example.test/og.jpg"

    @pytest.mark.parametrize(
        "html",
        [
            "<head><title>No picture</title></head>",
            '<meta property="og:image" content="http://cdn.example.test/plain.jpg">',
            '<meta property="og:image" content="javascript:alert(1)">',
            '<meta property="og:image" content="">',
        ],
    )
    def test_no_picture_a_page_could_load_is_none(self, html: str) -> None:
        assert _page_picture(html, PAGE) is None


def _brave_output(results: list[dict]) -> object:
    tool = BraveSearchToolImpl.__new__(BraveSearchToolImpl)
    return tool.format_registry_response(
        {
            "success": True,
            "data": {
                "query": "arboretum",
                "endpoint": "web",
                "results": results,
                "requested_count": len(results),
            },
        }
    )


def test_a_brave_result_keeps_its_thumbnail_for_the_answer_never_for_the_model() -> None:
    output = _brave_output(
        [
            {
                "title": "Arboretum de Paris",
                "url": "https://www.example.test/arboretum",
                "description": "Un jardin.",
                "thumbnail": {"src": "https://imgs.example.test/thumb.jpg"},
            }
        ]
    )

    (item,) = output.registry_updates.values()
    media = media_of_display(display_fields(item))
    assert media is not None
    assert [(m.src, m.caption) for m in media.items] == [
        ("https://imgs.example.test/thumb.jpg", "Arboretum de Paris")
    ]
    assert "thumbnail" not in item.payload


def test_a_brave_result_without_picture_carries_no_media() -> None:
    output = _brave_output(
        [{"title": "T", "url": "https://www.example.test/t", "description": "d"}]
    )

    (item,) = output.registry_updates.values()
    assert media_of_display(display_fields(item)) is None
