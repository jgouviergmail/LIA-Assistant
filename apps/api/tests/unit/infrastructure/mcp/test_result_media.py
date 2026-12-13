"""What an MCP result shows: the media its data names and the pictures it sends (2026-12-11).

MCP's own way to return a picture is a content block — ``image`` bytes, an embedded image
``resource``, a ``resource_link`` — and LIA kept the words alone. A picture sent as bytes is
shown re-encoded, never as received; one that cannot be shown is counted, never dropped in
silence.
"""

from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

from src.core.constants import (
    ANSWER_MEDIA_MAX,
    MEDIA_PICTURE_EDGE,
    MEDIA_PICTURES_MAX_PER_CALL,
)
from src.domains.agents.data_registry.models import RegistryItemType
from src.infrastructure.mcp.result_media import media_carrier, result_media
from src.infrastructure.mcp.utils import MCPResultText

pytestmark = pytest.mark.unit


def _png(width: int = 4, height: int = 3) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "teal").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _picture(data: str, mime: str = "image/png") -> dict[str, object]:
    return {"type": "image", "data": data, "mimeType": mime}


def _decoded(src: str) -> Image.Image:
    prefix = "data:image/webp;base64,"
    assert src.startswith(prefix)
    return Image.open(io.BytesIO(base64.b64decode(src[len(prefix) :])))


async def test_a_picture_sent_as_bytes_is_shown_re_encoded() -> None:
    raw = MCPResultText(
        "Here is the chart.", blocks=({"type": "text", "text": "x"}, _picture(_png()))
    )

    media = await result_media(raw)

    (picture,) = media.items
    assert picture.kind == "image"
    with _decoded(picture.src or "") as shown:
        assert shown.format == "WEBP"
        assert shown.size == (4, 3)


async def test_a_large_picture_is_shown_at_the_bounded_size() -> None:
    raw = MCPResultText("", blocks=(_picture(_png(3000, 1500)),))

    (picture,) = (await result_media(raw)).items

    with _decoded(picture.src or "") as shown:
        assert max(shown.size) == MEDIA_PICTURE_EDGE


async def test_an_embedded_image_resource_is_a_picture_too() -> None:
    block = {
        "type": "resource",
        "resource": {"uri": "file:///chart.png", "mimeType": "image/png", "blob": _png()},
    }

    media = await result_media(MCPResultText("", blocks=(block,)))

    assert [m.kind for m in media.items] == ["image"]


async def test_a_linked_picture_is_shown_by_its_address() -> None:
    block = {
        "type": "resource_link",
        "uri": "https://cdn.example.test/map.png",
        "name": "map",
        "title": "Route map",
        "mimeType": "image/png",
    }

    (picture,) = (await result_media(MCPResultText("", blocks=(block,)))).items

    assert (picture.src, picture.caption) == ("https://cdn.example.test/map.png", "Route map")


@pytest.mark.parametrize(
    "block",
    [
        _picture(base64.b64encode(b"not a picture at all").decode("ascii")),
        _picture("%%% not base64 %%%"),
        _picture(base64.b64encode(b"<svg onload=alert(1)>").decode("ascii"), "image/svg+xml"),
    ],
)
async def test_a_picture_that_cannot_be_shown_is_counted_never_dropped_in_silence(
    block: dict[str, object],
) -> None:
    media = await result_media(MCPResultText("", blocks=(block,)))

    assert media.items == []
    assert media.omitted == 1


async def test_past_the_bound_of_one_call_the_pictures_are_counted() -> None:
    blocks = tuple(_picture(_png(4 + index, 3)) for index in range(MEDIA_PICTURES_MAX_PER_CALL + 2))

    media = await result_media(MCPResultText("", blocks=blocks))

    assert len(media.items) == MEDIA_PICTURES_MAX_PER_CALL
    assert media.omitted == 2


async def test_the_same_picture_sent_twice_is_shown_once() -> None:
    media = await result_media(MCPResultText("", blocks=(_picture(_png()), _picture(_png()))))

    assert len(media.items) == 1
    assert media.omitted == 0


async def test_the_words_media_and_the_sent_pictures_are_one_set() -> None:
    raw = MCPResultText(
        '{"title": "Trail", "photo": "https://images.example.test/t.jpg"}',
        blocks=(_picture(_png()),),
    )

    media = await result_media(raw)

    assert [m.src[:5] if m.src else None for m in media.items] == ["https", "data:"]


async def test_plain_words_naming_nothing_hold_no_media() -> None:
    media = await result_media("A plain answer.")

    assert media.items == [] and media.omitted == 0


async def test_a_whole_result_shows_up_to_the_answer_s_bound() -> None:
    photos = [f"https://p.example.test/{index}.jpg" for index in range(ANSWER_MEDIA_MAX + 1)]

    media = await result_media(str({"photos": photos}).replace("'", '"'))

    assert len(media.items) == ANSWER_MEDIA_MAX
    assert media.omitted == 1


class TestCarrier:
    async def test_media_with_no_item_to_carry_them_get_a_carrier_the_model_barely_sees(
        self,
    ) -> None:
        media = await result_media(MCPResultText("", blocks=(_picture(_png()),)))

        carrier = media_carrier(
            media,
            server_name="Charts",
            tool_name="draw_chart",
            server_url="https://charts.example.test/mcp?token=secret",
            source_label="charts",
            adapter_name="mcp_charts_draw_chart",
            unique_key="charts_draw_chart_1",
        )

        (item,) = carrier.values()
        assert item.type == RegistryItemType.MCP_RESULT
        # What a model could read is the identity alone; the media are display-only.
        assert item.payload == {"tool_name": "draw_chart", "server_name": "Charts"}
        assert item.meta.display["_media"]["items"][0]["kind"] == "image"
        assert item.meta.display["_mcp_source"]["server_url"] == "https://charts.example.test"

    async def test_nothing_to_show_carries_nothing(self) -> None:
        media = await result_media("words")

        assert (
            media_carrier(
                media,
                server_name="S",
                tool_name="t",
                server_url="",
                source_label="s",
                adapter_name="a",
                unique_key="k",
            )
            == {}
        )
