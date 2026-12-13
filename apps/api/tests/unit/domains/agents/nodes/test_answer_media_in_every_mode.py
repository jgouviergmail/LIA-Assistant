"""The media the model places are drawn where it placed them, whatever the display mode.

The owner's report (2026-12-11): « MCP servers that return pictures, videos or maps: they
are not shown, whatever the display mode », then the rules: « they are integrated directly
in the answer, never in a "see more" fold nor apart from its content », and « the response
model has what it needs to drive its layout ». The answer's HTML is assembled in one place;
this holds it to drawing each placed medium once, at its marker, before any card the chat
folds — in each of the four modes.
"""

from __future__ import annotations

import pytest

from src.domains.agents.data_registry.mcp_metadata import mcp_item_payload
from src.domains.agents.data_registry.models import RegistryItem, RegistryItemMeta, RegistryItemType
from src.domains.agents.display.answer_media import media_section, turn_media
from src.domains.agents.nodes.response_node import _render_response_html

pytestmark = pytest.mark.unit

VIDEO_ID = "dQw4w9WgXcQ"
WATCH = f"https://www.youtube.com/watch?v={VIDEO_ID}"


def _registry() -> dict[str, RegistryItem]:
    item = {
        "id": {"kind": "youtube#video", "videoId": VIDEO_ID},
        "snippet": {"title": "Tour du Mont-Blanc"},
    }
    return {
        "mcp_1": RegistryItem(
            id="mcp_1",
            type=RegistryItemType.MCP_RESULT,
            payload=mcp_item_payload(item, "YouTube", "search_videos"),
            meta=RegistryItemMeta(source="mcp_user_abcd"),
        )
    }


HTML_ANSWER = (
    '<div class="lia-response"><p>Voici une vidéo.</p><h2>Tour du Mont-Blanc</h2>'
    '<div class="lia-media" data-media="m1"></div><p>Cinq jours.</p></div>'
)
MARKDOWN_ANSWER = "Voici une vidéo.\n\n## Tour du Mont-Blanc\n![](media:m1)\nCinq jours."
ANSWERS = {
    "html": HTML_ANSWER,
    "html_cards": HTML_ANSWER,
    "markdown": MARKDOWN_ANSWER,
    "cards": MARKDOWN_ANSWER,
}


def _render(display_mode: str) -> str:
    registry = _registry()
    return _render_response_html(
        final_content=ANSWERS[display_mode],
        current_turn_registry=registry,
        resolved_context_for_html=None,
        user_display_mode=display_mode,
        user_viewport="desktop",
        user_language="fr",
        user_timezone="Europe/Paris",
        run_id="test-run",
        answer_media=turn_media(registry),
    )


@pytest.mark.parametrize("display_mode", ["cards", "html_cards", "html", "markdown"])
def test_the_video_is_drawn_once_where_the_model_placed_it(display_mode: str) -> None:
    rendered = _render(display_mode)

    assert rendered.count('class="lia-media lia-media--') == 1
    assert WATCH in rendered
    assert rendered.index("Tour du Mont-Blanc") < rendered.index('class="lia-media lia-media--')
    assert rendered.index('class="lia-media lia-media--') < rendered.index("Cinq jours.")
    assert "media:m1" not in rendered and 'data-media="m1"' not in rendered


@pytest.mark.parametrize("display_mode", ["cards", "html_cards"])
def test_with_cards_the_media_stay_out_of_the_folded_cards(display_mode: str) -> None:
    rendered = _render(display_mode)

    assert rendered.index('class="lia-media lia-media--') < rendered.index("lia-response-wrapper")
    assert "lia-media" not in rendered.split("lia-response-wrapper", 1)[1]


@pytest.mark.parametrize("display_mode", ["html", "markdown"])
def test_the_model_is_shown_the_media_and_how_to_place_them(display_mode: str) -> None:
    section = media_section(turn_media(_registry()), display_mode=display_mode)

    assert "m1: video, opened on its site by a click — Tour du Mont-Blanc (item mcp_1)" in section
