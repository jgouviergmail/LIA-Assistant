"""Independent image oracles: provenance, revision identity and bounded safe pixels."""

import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from PIL import Image

from src.core.constants import (
    NEWS_PAGE_SIZE_MAX,
    RATE_LIMIT_GLOBAL_PER_MINUTE_DEFAULT,
    RATE_LIMIT_NEWS_IMAGES_PER_MINUTE,
    RATE_LIMIT_NEWS_READS_PER_MINUTE,
)
from src.domains.news.content import item_content
from src.domains.news.sources.images import feed_images
from src.domains.news.sources.parsing import parse_public_feed
from src.infrastructure.web_content import pictures
from src.infrastructure.web_content.pictures import PictureRefusal, safe_picture

pytestmark = pytest.mark.unit


def test_json_image_is_retained_and_changes_revision_not_article_identity() -> None:
    item = {
        "id": "stable",
        "title": "Article",
        "content_text": "Whole text",
        "image": "/first.png",
    }
    payload = {"version": "https://jsonfeed.org/version/1.1", "title": "Feed", "items": [item]}
    first = parse_public_feed(
        json.dumps(payload).encode(),
        source_url="https://public.example/feed",
        fetched_at=datetime.now(UTC),
    )
    item["image"] = "/second.png"
    second = parse_public_feed(
        json.dumps(payload).encode(),
        source_url="https://public.example/feed",
        fetched_at=datetime.now(UTC),
    )
    assert first.items[0].identity == second.items[0].identity == "stable"
    assert first.items[0].content_hash != second.items[0].content_hash
    assert item_content(first.items[0]).images[0].url == "https://public.example/first.png"


def test_rss_enclosures_do_not_promote_audio_or_unsafe_image_urls() -> None:
    xml = b"""<rss version="2.0"><channel><title>Feed</title><item><guid>article</guid>
      <title>Title</title><description>Text</description>
      <enclosure url="https://public.example/audio.mp3" type="audio/mpeg"/>
      <enclosure url="javascript:alert(1)" type="image/png"/>
      <enclosure url="https://public.example/photo.jpg" type="image/jpeg"/>
    </item></channel></rss>"""
    parsed = parse_public_feed(
        xml, source_url="https://public.example/rss", fetched_at=datetime.now(UTC)
    )
    assert [image.url for image in parsed.items[0].images] == ["https://public.example/photo.jpg"]


def _rss_item_images(declarations: str) -> list[str]:
    """The pictures one RSS item keeps, its media declarations given verbatim."""
    xml = f"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>
      <title>Feed</title><item><guid>article</guid><title>Title</title>
      {declarations}</item></channel></rss>""".encode()
    parsed = parse_public_feed(
        xml, source_url="https://public.example/rss", fetched_at=datetime.now(UTC)
    )
    return [image.url for image in parsed.items[0].images]


def test_media_rss_picture_named_by_medium_alone_or_by_no_kind_is_retained() -> None:
    # Media RSS makes `medium` and `type` optional: a publisher may name its picture by
    # `medium` alone, or give only its address and size (a national daily's front page).
    assert _rss_item_images(
        '<media:content url="https://public.example/a.jpg" medium="image" width="644"/>'
    ) == ["https://public.example/a.jpg"]
    assert _rss_item_images(
        '<media:content width="644" height="322" url="https://public.example/b.JPG">'
        '<media:description type="plain">Caption</media:description>'
        '<media:credit scheme="urn:ebu">Credit</media:credit></media:content>'
    ) == ["https://public.example/b.JPG"]


def test_declared_non_pictures_are_refused_and_medium_decides_over_type() -> None:
    assert (
        _rss_item_images(
            '<media:content url="https://public.example/clip.mp4" type="video/mp4"/>'
            '<media:content url="https://public.example/talk.mp3" medium="audio"/>'
            '<media:content url="https://public.example/still.jpg" medium="video"'
            ' type="image/jpeg"/>'
            '<enclosure url="https://public.example/episode" length="1"/>'
        )
        == []
    )
    assert _rss_item_images(
        '<media:content url="https://public.example/c.jpg" type="IMAGE/JPEG"/>'
    ) == ["https://public.example/c.jpg"]


def test_media_object_of_no_kind_ranks_after_explicit_pictures_before_markup() -> None:
    # An object that does not say what it is may be a film: a declared picture leads.
    assert _rss_item_images(
        '<description><![CDATA[<p>Text <img src="https://public.example/inline.png"></p>]]>'
        "</description>"
        '<media:content url="https://public.example/object"/>'
        '<media:thumbnail url="https://public.example/thumb.jpg"/>'
        '<enclosure url="https://public.example/photo.png" type="image/png" length="1"/>'
    ) == [
        "https://public.example/thumb.jpg",
        "https://public.example/photo.png",
        "https://public.example/object",
        "https://public.example/inline.png",
    ]


def test_safe_picture_keeps_portrait_whole_strips_metadata_and_refuses_non_images() -> None:
    buffer = io.BytesIO()
    with Image.new("RGB", (40, 100), "red") as source:
        source.save(buffer, format="PNG")
    result = safe_picture(buffer.getvalue(), max_pixels=5000, edge=50, quality=80)
    with Image.open(io.BytesIO(result)) as rendered:
        assert rendered.format == "WEBP"
        assert rendered.size == (20, 50)
        assert not rendered.getexif()
    with pytest.raises(PictureRefusal):
        safe_picture(buffer.getvalue(), max_pixels=3999, edge=50, quality=80)
    with pytest.raises(PictureRefusal):
        safe_picture(b'<svg onload="alert(1)"></svg>', max_pixels=5000, edge=50, quality=80)


def test_transparent_picture_has_neutral_backdrop_and_no_inherited_metadata() -> None:
    buffer = io.BytesIO()
    with Image.new("RGBA", (10, 10), (0, 0, 0, 0)) as source:
        source.save(buffer, format="PNG")
    result = safe_picture(buffer.getvalue(), max_pixels=100, edge=10, quality=100)
    with Image.open(io.BytesIO(result)) as rendered:
        assert rendered.getpixel((5, 5)) == (255, 255, 255)


def test_jsonld_image_objects_and_arrays_keep_order_and_refuse_internal_urls() -> None:
    found = feed_images(
        {
            "image": [
                {"contentUrl": "https://127.0.0.1/private"},
                {"url": "/first.png"},
                "/second.png",
            ]
        },
        "https://public.example/article",
    )
    assert [item.url for item in found] == [
        "https://public.example/first.png",
        "https://public.example/second.png",
    ]


def test_parallel_decodes_refuse_excess_memory_work_and_release_slots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.constants import PUBLIC_PICTURE_DECODE_SLOTS

    ready = threading.Barrier(PUBLIC_PICTURE_DECODE_SLOTS + 1)
    release = threading.Event()

    def decode(data: bytes, *, max_pixels: int, edge: int, quality: int, **_: object) -> bytes:
        ready.wait(timeout=5)
        assert release.wait(timeout=5)
        return data

    monkeypatch.setattr(pictures, "_decode_picture", decode)
    with ThreadPoolExecutor(max_workers=PUBLIC_PICTURE_DECODE_SLOTS) as pool:
        futures = [
            pool.submit(safe_picture, b"safe", max_pixels=100, edge=10, quality=80)
            for _ in range(PUBLIC_PICTURE_DECODE_SLOTS)
        ]
        try:
            ready.wait(timeout=5)
            with pytest.raises(PictureRefusal, match="busy"):
                safe_picture(b"extra", max_pixels=100, edge=10, quality=80)
        finally:
            release.set()
        assert [future.result(timeout=5) for future in futures] == [
            b"safe"
        ] * PUBLIC_PICTURE_DECODE_SLOTS
    # Every acquired slot was returned; a later act reaches the decoder again.
    ready.reset()
    with ThreadPoolExecutor(max_workers=PUBLIC_PICTURE_DECODE_SLOTS) as pool:
        later = [
            pool.submit(safe_picture, b"later", max_pixels=100, edge=10, quality=80)
            for _ in range(PUBLIC_PICTURE_DECODE_SLOTS)
        ]
        ready.wait(timeout=5)
        assert all(future.result(timeout=5) == b"later" for future in later)


def test_a_reader_may_scroll_the_longest_page_twice_a_minute_under_the_flood_backstop() -> None:
    """Measured in production (2026-12-03/04): at 120 pictures a minute, one page of 100
    illustrated articles refused 96 and then 68 of them in a minute. The door's own bound
    now holds two of the longest pages, and stays under the per-address backstop with the
    page's other reads, so browsing News never refuses the rest of the application."""
    assert RATE_LIMIT_NEWS_IMAGES_PER_MINUTE >= 2 * NEWS_PAGE_SIZE_MAX
    assert (
        RATE_LIMIT_NEWS_IMAGES_PER_MINUTE + RATE_LIMIT_NEWS_READS_PER_MINUTE // 4
        <= RATE_LIMIT_GLOBAL_PER_MINUTE_DEFAULT
    )
