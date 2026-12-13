"""Write the answer-media journey's fixture from the server's own code (ADR-421).

``apps/web/e2e/fixtures/answer-media.ts`` holds answers the response node really writes once
a model placed and laid out its media: the turn's registry is built here (trails of an MCP
server, a video, a chart a tool sent), the markers are written as a model would, and the
server's own code replaces them (``display/answer_media.with_placed_media``, and
``_render_response_html`` for the mode with cards). The pictures are drawn here,
deterministically, so the journey serves them itself: nothing leaves the machine.

The answers exercise every layout word the page honours: a figure, galleries, blocks beside
words in a rows list, a plain list and a Markdown list — markers written before and after
the words they stand beside —, a group shown whole, and a block beside a paragraph that a
list follows. Run from ``apps/api`` with the test settings, never a live environment, then
let the web's formatter write it as the repository does::

    .venv/Scripts/python -m scripts.e2e.answer_media_fixture
    cd ../web && pnpm exec prettier --write e2e/fixtures/answer-media.ts
"""

from __future__ import annotations

import base64
import io
import json
import math
from pathlib import Path

from dotenv import load_dotenv

API_DIR = Path(__file__).resolve().parents[2]
load_dotenv(API_DIR / ".env.test")

from PIL import Image, ImageDraw  # noqa: E402

from src.domains.agents.data_registry.mcp_metadata import mcp_item_payload  # noqa: E402
from src.domains.agents.data_registry.media import MediaSet, Medium  # noqa: E402
from src.domains.agents.data_registry.models import (  # noqa: E402
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.display.answer_media import (  # noqa: E402
    TurnMedia,
    turn_media,
    with_placed_media,
)
from src.domains.agents.nodes.response_node import _render_response_html  # noqa: E402
from src.infrastructure.mcp.result_media import media_carrier  # noqa: E402

FIXTURE = API_DIR.parent / "web" / "e2e" / "fixtures" / "answer-media.ts"
PICTURES = "https://images.example.test"
LANDSCAPE = (480, 360)
PORTRAIT = (360, 540)
CHART = (960, 400)


def _scene(size: tuple[int, int], sky: tuple[int, int, int], ground: tuple[int, int, int]) -> bytes:
    """A small JPEG scene with a marker in each corner: a crop cuts one of them away."""
    width, height = size
    image = Image.new("RGB", size, sky)
    draw = ImageDraw.Draw(image)
    for row in range(height):
        shade = int(row / height * 60)
        draw.line([(0, row), (width, row)], fill=tuple(max(0, c - shade) for c in sky))
    peak = height // 4
    draw.polygon(
        [
            (0, height),
            (int(width * 0.29), peak),
            (int(width * 0.54), int(height * 0.64)),
            (int(width * 0.75), peak + height // 9),
            (width, height),
        ],
        fill=ground,
    )
    for x, y in ((8, 8), (width - 24, 8), (8, height - 24), (width - 24, height - 24)):
        draw.rectangle([x, y, x + 16, y + 16], fill=(250, 250, 250))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    return buffer.getvalue()


def _chart() -> str:
    """An elevation profile as a tool sends it once re-encoded: a WebP ``data:`` address."""
    width, height = CHART
    image = Image.new("RGB", CHART, (250, 250, 250))
    draw = ImageDraw.Draw(image)
    for y in range(50, height, 50):
        draw.line([(0, y), (width, y)], fill=(222, 222, 222), width=1)
    points = [
        (x, int(300 - 190 * math.sin(x / width * math.pi) * (0.72 + 0.28 * math.cos(x / 41))))
        for x in range(0, width + 1, 6)
    ]
    draw.polygon([(0, height), *points, (width, height)], fill=(140, 190, 140))
    draw.line(points, fill=(40, 110, 60), width=4)
    for x in (6, width - 30):
        draw.rectangle([x, height - 30, x + 24, height - 6], fill=(200, 60, 60))
    buffer = io.BytesIO()
    image.save(buffer, format="WEBP", quality=72)
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _trail(index: int, name: str, photos: list[str]) -> RegistryItem:
    """A trail as an MCP server returns it: its photos are found by the server's own code."""
    item: dict[str, object] = {
        "id": 1000 + index,
        "name": name,
        "profile_photo_url": f"{PICTURES}/{photos[0]}.jpg",
        "alltrails_web_url": f"https://www.example.test/trail/{index}",
    }
    if len(photos) > 1:
        item["photos"] = [f"{PICTURES}/{photo}.jpg" for photo in photos[1:]]
    return RegistryItem(
        id=f"mcp_result_{index}",
        type=RegistryItemType.MCP_RESULT,
        payload=mcp_item_payload(
            item, "AllTrails", "find_trails_near_location", "https://trails.example.test/mcp"
        ),
        meta=RegistryItemMeta(source="mcp_user_abcd"),
    )


def _registry(chart: str) -> dict[str, RegistryItem]:
    registry = {
        "mcp_result_1": _trail(1, "Sentier des Ardennes", ["ardennes", "ardennes-2", "ardennes-3"]),
        "mcp_result_2": _trail(2, "Arboretum - Butte aux Canons", ["arboretum"]),
        "mcp_result_4": _trail(4, "Bois de Boulogne", ["boulogne", "boulogne-portrait"]),
        "mcp_result_5": _trail(5, "Lac Daumesnil", ["daumesnil"]),
        "mcp_result_3": RegistryItem(
            id="mcp_result_3",
            type=RegistryItemType.MCP_RESULT,
            payload=mcp_item_payload(
                {
                    "id": {"kind": "youtube#video", "videoId": "dQw4w9WgXcQ"},
                    "snippet": {"title": "Le Bois de Vincennes en vidéo"},
                },
                "YouTube",
                "search_videos",
            ),
            meta=RegistryItemMeta(source="mcp_user_efgh"),
        ),
    }
    registry.update(
        media_carrier(
            MediaSet(items=[Medium(kind="image", src=chart, caption="Profil altimétrique")]),
            server_name="Charts",
            tool_name="elevation_profile",
            server_url="",
            source_label="charts",
            adapter_name="mcp_charts_elevation_profile",
            unique_key="fixture",
        )
    )
    return registry


def _ids(media: TurnMedia) -> dict[str, str]:
    """Each medium's ID in the catalogue, by the address that names it."""
    return {
        address: entry.id
        for entry in media.entries
        for address in (entry.medium.src, entry.medium.link)
        if address
    }


def _marker(media_ids: str, layout: str = "") -> str:
    laid = f' data-layout="{layout}"' if layout else ""
    return f'<div class="lia-media" data-media="{media_ids}"{laid}></div>'


def _answers(chart: str) -> dict[str, str]:
    registry = _registry(chart)
    media = turn_media(registry)
    ids = _ids(media)

    def m(name: str) -> str:
        return ids[f"{PICTURES}/{name}.jpg"]

    video = ids["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]
    chart_id = ids[chart]
    ardennes = " ".join(m(name) for name in ("ardennes", "ardennes-2", "ardennes-3"))
    boulogne = f"{m('boulogne')} {m('boulogne-portrait')}"
    chip = '<span class="lia-chip lia-chip--{tone}"><span class="material-symbols-outlined">{icon}</span>{label}</span>'
    html = (
        '<div class="lia-response">'
        '<div class="lia-lead"><p>Le plus proche est le <strong>Sentier des Ardennes</strong>. '
        "Voici le profil du plus long, puis les sorties.</p></div>"
        + _marker(chart_id, "large")
        + '<h2><span class="material-symbols-outlined">route</span>Les 3 randonnées</h2>'
        '<ul class="lia-rows">'
        '<li><strong>1. Sentier des Ardennes</strong> <span class="lia-rows__meta">17,9 km, environ 3 h 35</span> '
        + chip.format(tone="amber", icon="speed", label="Modéré")
        + _marker(ardennes, "small")
        + "</li>"
        '<li><strong>2. Arboretum - Butte aux Canons</strong> <span class="lia-rows__meta">Boucle, 8,0 km, environ 1 h 33</span> '
        + chip.format(tone="amber", icon="speed", label="Modéré")
        + _marker(m("arboretum"), "small end crop bare")
        + "</li>"
        "<li>"
        + _marker(video, "small end bare")
        + '<strong>3. Le Bois de Vincennes en vidéo</strong> <span class="lia-rows__meta">Boucle, 9,7 km, environ 1 h 47</span> '
        + chip.format(tone="green", icon="check_circle", label="Facile")
        + "</li></ul>"
        "<h2>Plus loin</h2>"
        "<ul><li><strong>Bois de Boulogne</strong> — 12 km de boucles entre lacs et cascades, "
        "accessible en métro, très fréquenté le dimanche."
        + _marker(boulogne, "medium start crop")
        + "</li></ul>"
        '<div class="lia-callout lia-callout-info"><p class="lia-callout__title">Source</p>'
        "<p>Données AllTrails.</p></div></div>"
    )
    markdown = (
        "Le plus proche est le **Sentier des Ardennes**. Voici le profil du plus long.\n\n"
        f'![](media:{chart_id} "full")\n\n'
        "## Les 3 randonnées\n\n"
        f'1. ![](media:{m("ardennes")} "medium start crop") **Sentier des Ardennes** — 17,9 km, '
        "environ 3 h 35, le long de la Marne, avec deux belvédères et une forêt de chênes.\n"
        f'   ![](media:{m("ardennes-2")} "small") ![](media:{m("ardennes-3")})\n'
        "2. **Arboretum - Butte aux Canons** — boucle de 8,0 km, facile, avec des arbres "
        "remarquables et une cascade.\n"
        f'   ![](media:{m("arboretum")} "large end")\n'
        "3. **Le Bois de Vincennes en vidéo** — boucle de 9,7 km\n"
        f"   ![](media:{video})\n\n"
        "## Bois de Boulogne\n\n"
        f'![](media:{m("boulogne")} "medium whole") ![](media:{m("boulogne-portrait")})\n\n'
        "## Lac Daumesnil\n\n"
        f'![](media:{m("daumesnil")} "small end bare") **Lac Daumesnil** — une petite boucle.\n\n'
        "- Location de barques.\n"
        "- Un temple sur l'île.\n\n"
        "Bonne marche !"
    )
    cards = _render_response_html(
        final_content=html,
        current_turn_registry=registry,
        resolved_context_for_html=None,
        user_display_mode="html_cards",
        user_viewport="desktop",
        user_language="fr",
        user_timezone="Europe/Paris",
        run_id="fixture",
        answer_media=media,
    )
    return {
        "html": with_placed_media(html, media),
        "markdown": with_placed_media(markdown, media),
        "html_cards": cards,
    }


def _source(answers: dict[str, str]) -> str:
    def jpeg(size: tuple[int, int], sky: tuple[int, int, int], ground: tuple[int, int, int]) -> str:
        return json.dumps(base64.b64encode(_scene(size, sky, ground)).decode("ascii"))

    return f"""/**
 * The media an answer places (ADR-421): the server's own answers and their pictures.
 *
 * GENERATED by ``apps/api/scripts/e2e/answer_media_fixture.py`` — never edit it by hand: run
 * ``.venv/Scripts/python -m scripts.e2e.answer_media_fixture`` from ``apps/api``, then
 * ``pnpm exec prettier --write e2e/fixtures/answer-media.ts`` from ``apps/web``. The
 * answers are what the response node writes once the model placed and laid out its media;
 * the pictures are served by the journey itself: nothing leaves the machine.
 */

/** An HTML answer (`html` mode): a figure, a gallery and blocks beside rows and entries. */
export const MEDIA_HTML_ANSWER = {json.dumps(answers["html"], ensure_ascii=False)};

/** The same media in Markdown (`markdown` mode). */
export const MEDIA_MARKDOWN_ANSWER = {json.dumps(answers["markdown"], ensure_ascii=False)};

/** The `html_cards` answer: the media in the words, the result cards appended after them. */
export const MEDIA_CARDS_ANSWER = {json.dumps(answers["html_cards"], ensure_ascii=False)};

/** The hosts the answers name; the journey answers them. */
export const PICTURE_HOSTS = ['{PICTURES}/**', 'https://i.ytimg.com/**'] as const;

/** Two landscapes and a portrait (JPEG), a marker in each corner. */
export const MOUNTAIN_JPEG = Buffer.from({jpeg(LANDSCAPE, (120, 170, 220), (70, 110, 80))}, 'base64');
export const DUSK_JPEG = Buffer.from({jpeg(LANDSCAPE, (230, 150, 110), (90, 80, 120))}, 'base64');
export const PORTRAIT_JPEG = Buffer.from({jpeg(PORTRAIT, (150, 190, 160), (60, 90, 70))}, 'base64');
/** The pictures' own proportions. */
export const LANDSCAPE_SIZE = {{ width: {LANDSCAPE[0]}, height: {LANDSCAPE[1]} }} as const;
export const PORTRAIT_SIZE = {{ width: {PORTRAIT[0]}, height: {PORTRAIT[1]} }} as const;
/** The inline chart's own proportions (an elevation profile the server re-encoded). */
export const CHART_SIZE = {{ width: {CHART[0]}, height: {CHART[1]} }} as const;
"""


def main() -> None:
    """Write the fixture."""
    FIXTURE.write_text(_source(_answers(_chart())), encoding="utf-8", newline="\n")
    print(f"written {FIXTURE.relative_to(API_DIR.parent.parent)}")


if __name__ == "__main__":
    main()
