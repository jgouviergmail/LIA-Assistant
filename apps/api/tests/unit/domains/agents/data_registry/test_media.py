"""The pictures and videos an MCP result names, found in its data (owner request 2026-12-11).

An MCP server answers with data; a YouTube search names its videos, AllTrails names a
trail's photo. The finder reads them out of whatever shape the server chose — bounded, the
cut stated — and never mistakes a decoration (an avatar, an icon) or a page for a picture.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.core.constants import MEDIA_MAX_PER_ITEM, MEDIA_WALK_MAX_NODES
from src.domains.agents.data_registry.media import (
    MediaSet,
    Medium,
    find_media,
    media_of_display,
    merge_media,
)

pytestmark = pytest.mark.unit

VIDEO_ID = "dQw4w9WgXcQ"


def _youtube_search_item(video_id: str = VIDEO_ID, title: str = "Tour du Mont-Blanc") -> dict:
    """One item of a YouTube Data API search, as YouTube MCP servers relay it."""
    return {
        "kind": "youtube#searchResult",
        "id": {"kind": "youtube#video", "videoId": video_id},
        "snippet": {
            "title": title,
            "description": "Five days around the massif.",
            "thumbnails": {
                "default": {"url": f"https://i.ytimg.com/vi/{video_id}/default.jpg", "width": 120},
                "medium": {"url": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg", "width": 320},
                "high": {"url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg", "width": 480},
            },
            "channelTitle": "Hiking",
        },
    }


class TestVideos:
    def test_a_youtube_search_item_is_one_video_shown_by_its_thumbnail(self) -> None:
        found = find_media(_youtube_search_item())

        assert found.items == [
            Medium(
                kind="video",
                src=f"https://i.ytimg.com/vi/{VIDEO_ID}/hqdefault.jpg",
                link=f"https://www.youtube.com/watch?v={VIDEO_ID}",
                caption="Tour du Mont-Blanc",
            )
        ]
        assert found.omitted == 0

    @pytest.mark.parametrize(
        "url",
        [
            f"https://www.youtube.com/watch?v={VIDEO_ID}&t=42s",
            f"https://youtu.be/{VIDEO_ID}",
            f"https://m.youtube.com/watch?v={VIDEO_ID}",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/embed/{VIDEO_ID}",
            f"https://www.youtube-nocookie.com/embed/{VIDEO_ID}",
        ],
    )
    def test_every_youtube_address_names_the_same_video(self, url: str) -> None:
        found = find_media({"title": "A video", "url": url})

        assert [(m.kind, m.link) for m in found.items] == [
            ("video", f"https://www.youtube.com/watch?v={VIDEO_ID}")
        ]

    def test_a_videos_list_resource_names_its_videos_by_id(self) -> None:
        found = find_media({"kind": "youtube#video", "id": VIDEO_ID, "snippet": {"title": "T"}})

        assert [m.link for m in found.items] == [f"https://www.youtube.com/watch?v={VIDEO_ID}"]

    def test_an_id_that_is_no_youtube_id_names_nothing(self) -> None:
        assert find_media({"videoId": "12345"}).items == []
        assert find_media({"kind": "youtube#channel", "id": VIDEO_ID}).items == []

    def test_a_video_file_is_a_video_and_its_thumbnail_its_poster(self) -> None:
        found = find_media(
            {
                "title": "Sunrise",
                "video_url": "https://cdn.example.test/sunrise.mp4",
                "thumbnail_url": "https://cdn.example.test/sunrise.jpg",
            }
        )

        assert found.items == [
            Medium(
                kind="video",
                src="https://cdn.example.test/sunrise.jpg",
                link="https://cdn.example.test/sunrise.mp4",
                caption="Sunrise",
            )
        ]


class TestPictures:
    def test_a_trail_photo_opens_its_trail_page(self) -> None:
        found = find_media(
            {
                "id": 10445054,
                "name": "Tour du Mont Blanc",
                "profile_photo_url": "https://images.alltrails.com/eyJidWNrZXQiOi4uLn0=",
                "alltrails_web_url": "https://www.alltrails.com/trail/france/tour-du-mont-blanc",
            }
        )

        assert found.items == [
            Medium(
                kind="image",
                src="https://images.alltrails.com/eyJidWNrZXQiOi4uLn0=",
                link="https://www.alltrails.com/trail/france/tour-du-mont-blanc",
                caption="Tour du Mont Blanc",
            )
        ]

    def test_an_address_ending_like_a_picture_is_one_whatever_its_field(self) -> None:
        found = find_media({"result": "https://example.test/chart.PNG?v=2"})

        assert [m.src for m in found.items] == ["https://example.test/chart.PNG?v=2"]

    def test_a_decoration_is_never_a_picture(self) -> None:
        found = find_media(
            {
                "owner": {"login": "octo", "avatar_url": "https://avatars.example.test/u/1.png"},
                "icon": "https://example.test/icon.png",
                "logo_url": "https://example.test/logo.jpg",
                "favicon": "https://example.test/favicon.png",
            }
        )

        assert found.items == []

    def test_a_field_named_for_a_picture_is_read_as_one_without_an_extension(self) -> None:
        # Picture hosts rarely end their addresses like a file (AllTrails above does not):
        # the field's name decides, and the page hides a tile whose picture does not load.
        found = find_media({"name": "Shop", "image_page": "https://example.test/products/42"})

        assert [m.src for m in found.items] == ["https://example.test/products/42"]

    def test_a_link_beside_a_picture_never_becomes_a_picture(self) -> None:
        found = find_media({"title": "Article", "url": "https://example.test/read/42"})

        assert found.items == []

    def test_thumbnail_sizes_of_one_picture_are_one_picture(self) -> None:
        found = find_media(
            {
                "name": "Album",
                "images": [
                    {"url": "https://i.example.test/640.jpg", "width": 640, "height": 640},
                    {"url": "https://i.example.test/300.jpg", "width": 300, "height": 300},
                    {"url": "https://i.example.test/64.jpg", "width": 64, "height": 64},
                ],
            }
        )

        assert [m.src for m in found.items] == ["https://i.example.test/640.jpg"]

    def test_a_gallery_keeps_each_of_its_pictures(self) -> None:
        found = find_media(
            {
                "photos": [
                    "https://p.example.test/a.jpg",
                    "https://p.example.test/b.jpg",
                ]
            }
        )

        assert [m.src for m in found.items] == [
            "https://p.example.test/a.jpg",
            "https://p.example.test/b.jpg",
        ]

    def test_the_same_picture_named_twice_is_shown_once(self) -> None:
        found = find_media(
            {"image": "https://p.example.test/a.jpg", "photo": "https://p.example.test/a.jpg"}
        )

        assert len(found.items) == 1

    @pytest.mark.parametrize(
        "url",
        [
            "http://p.example.test/a.jpg",  # mixed content: the page would refuse it
            "javascript:alert(1)//a.jpg",
            "https://user:secret@p.example.test/a.jpg",  # never a credential in a page
            "https://p.example.test/a b.jpg",
            "https:///a.jpg",
            "https://p.example.test/" + "a" * 2100 + ".jpg",
        ],
    )
    def test_an_address_a_page_cannot_safely_load_is_never_shown(self, url: str) -> None:
        assert find_media({"image": url}).items == []


class TestText:
    def test_a_markdown_picture_in_text_is_shown_with_its_words(self) -> None:
        text = "Here is the map: ![Route map](https://maps.example.test/route.png) enjoy."

        found = find_media(text)

        assert found.items == [
            Medium(
                kind="image",
                src="https://maps.example.test/route.png",
                link=None,
                caption="Route map",
            )
        ]

    def test_bare_addresses_in_text_are_read_by_what_they_are(self) -> None:
        text = (
            f"Watch https://youtu.be/{VIDEO_ID} or read https://example.test/article "
            "and see https://example.test/photo.webp."
        )

        found = find_media(text)

        assert [(m.kind, m.link or m.src) for m in found.items] == [
            ("video", f"https://www.youtube.com/watch?v={VIDEO_ID}"),
            ("image", "https://example.test/photo.webp"),
        ]

    def test_json_text_is_read_as_its_data(self) -> None:
        found = find_media(json.dumps({"items": [_youtube_search_item()]}))

        assert [m.kind for m in found.items] == ["video"]


class TestBounds:
    def test_past_the_item_bound_the_cut_is_stated(self) -> None:
        photos = [f"https://p.example.test/{index}.jpg" for index in range(MEDIA_MAX_PER_ITEM + 3)]

        found = find_media({"photos": photos})

        assert len(found.items) == MEDIA_MAX_PER_ITEM
        assert found.omitted == 3

    def test_a_walk_past_its_node_bound_stops_and_says_so(self) -> None:
        wide: dict[str, Any] = {f"k{index}": {"x": 1} for index in range(MEDIA_WALK_MAX_NODES)}
        wide["zz_image"] = "https://p.example.test/late.jpg"

        found = find_media(wide)

        assert found.items == []
        assert found.cut is True

    def test_a_deep_structure_is_walked_to_its_bound_and_no_further(self) -> None:
        deep: dict[str, Any] = {"image": "https://p.example.test/deep.jpg"}
        for _ in range(50):
            deep = {"child": deep}

        found = find_media(deep)

        assert found.items == []
        assert found.cut is True

    def test_nothing_named_is_an_empty_set(self) -> None:
        assert find_media({"name": "x", "count": 3}) == MediaSet(items=[], omitted=0)
        assert find_media(None) == MediaSet(items=[], omitted=0)
        assert find_media(42) == MediaSet(items=[], omitted=0)


class TestDisplayRoundTrip:
    def test_a_set_reads_back_from_its_display_form(self) -> None:
        found = find_media(_youtube_search_item())

        assert media_of_display({"_media": found.model_dump(mode="json")}) == found

    @pytest.mark.parametrize(
        "display",
        [
            {},
            {"_media": "not a set"},
            {"_media": {"version": 2, "items": [], "omitted": 0}},
            {"_media": {"version": 1, "items": [{"kind": "audio"}], "omitted": 0}},
        ],
    )
    def test_a_display_without_a_readable_set_holds_none(self, display: dict) -> None:
        assert media_of_display(display) is None

    def test_sets_merge_without_repeating_a_medium_and_keep_their_cuts(self) -> None:
        first = find_media(_youtube_search_item())
        second = find_media(
            {"items": [_youtube_search_item(), _youtube_search_item("abcdefghijk")]}
        )

        merged = merge_media([first, second], limit=10)

        assert [m.link for m in merged.items] == [
            f"https://www.youtube.com/watch?v={VIDEO_ID}",
            "https://www.youtube.com/watch?v=abcdefghijk",
        ]
        assert merged.omitted == 0

    def test_a_merge_past_its_bound_states_the_cut(self) -> None:
        sets = [find_media({"image": f"https://p.example.test/{index}.jpg"}) for index in range(5)]

        merged = merge_media(sets, limit=3)

        assert len(merged.items) == 3
        assert merged.omitted == 2
