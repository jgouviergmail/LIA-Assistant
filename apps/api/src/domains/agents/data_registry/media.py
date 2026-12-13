"""The pictures and videos a tool result names, whatever its source (owner rule 2026-12-11).

A result — an MCP server's, a web read's — answers with data, and the pictures and videos
it names are part of the answer: a YouTube search names its videos, AllTrails a trail's
photo. This module finds them, once per result, in whatever shape the source chose:

- a picture is an https address held by a field named for one (``image``, ``photo``,
  ``thumbnail``…) or ending like a picture file, never a decoration (an avatar, an icon, a
  logo); the sizes of one picture (YouTube's ``thumbnails``, a cover's ``images``) are one
  picture;
- a video is a YouTube one, shown by its thumbnail and opened on YouTube (never embedded),
  or a video file a field named for one holds, its picture taken from beside it;
- a caption and a link come from the object that names the medium, or from its parents.

Nothing is fetched here: the browser loads what the source named, the way it loads a
place's photo, and hides a picture that does not load. The walk is bounded (nodes, depth,
text) and a cut is stated (``omitted``, ``cut``), never silent (ADR-185). A producer keeps
the set on its registry item as a display-only field (``_media``, ``media_display``): the
response model is shown a catalogue of it and decides where each medium goes
(``display/answer_media``); no model ever reads an address.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal, Self
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.core.constants import (
    ANSWER_MEDIA_MAX,
    MEDIA_CAPTION_MAX_CHARS,
    MEDIA_MAX_PER_ITEM,
    MEDIA_PICTURE_ENCODED_MAX_BYTES,
    MEDIA_TEXT_MAX_CHARS,
    MEDIA_URL_MAX_CHARS,
    MEDIA_WALK_MAX_DEPTH,
    MEDIA_WALK_MAX_NODES,
)

#: The display-only field a result's media travel under (``RegistryItemMeta.display``).
MEDIA_DISPLAY_FIELD: Final = "_media"

#: A picture's ``src`` may be an inline WebP: its base64 and the ``data:`` prefix.
_SRC_MAX_CHARS: Final = (MEDIA_PICTURE_ENCODED_MAX_BYTES * 4) // 3 + 64

#: The width a picture is chosen at among its sizes: sharp in a tile on a dense screen.
_TARGET_WIDTH: Final = 480

_PICTURE_WORDS: Final = frozenset(
    {
        "image",
        "img",
        "photo",
        "picture",
        "pic",
        "thumbnail",
        "thumb",
        "poster",
        "cover",
        "screenshot",
        "artwork",
        "banner",
        "illustration",
    }
)
#: A picture named so, beside a video, is that video's picture.
_POSTER_WORDS: Final = frozenset({"thumbnail", "thumb", "poster", "cover", "preview"})
_DECORATION_WORDS: Final = frozenset(
    {"avatar", "icon", "logo", "favicon", "emoji", "badge", "sprite", "flag"}
)
_VIDEO_WORDS: Final = frozenset({"video", "clip", "trailer", "movie"})
_LINK_WORDS: Final = frozenset({"url", "link", "href", "permalink", "website", "page", "web"})
#: Words that name an address and nothing else: the container's name says what it is.
_ADDRESS_WORDS: Final = frozenset({"url", "uri", "link", "href", "src", "source", "file"})
_CAPTION_KEYS: Final = (
    "title",
    "name",
    "caption",
    "alt",
    "label",
    "headline",
    "display_name",
    "displayName",
)
_PICTURE_EXTENSIONS: Final = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".avif",
    ".bmp",
    ".svg",
)
_VIDEO_EXTENSIONS: Final = (".mp4", ".webm", ".mov", ".m4v", ".ogv")
_YOUTUBE_HOSTS: Final = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "youtu.be",
    }
)
_YOUTUBE_PICTURE_HOSTS: Final = frozenset({"i.ytimg.com", "i9.ytimg.com", "img.youtube.com"})
_YOUTUBE_PATH_KINDS: Final = frozenset({"shorts", "embed", "live", "v"})
_YOUTUBE_ID: Final = re.compile(r"[A-Za-z0-9_-]{11}")
_WORD_SPLIT: Final = re.compile(r"[^0-9A-Za-z]+|(?<=[a-z0-9])(?=[A-Z])")
_FORBIDDEN_URL_CHARS: Final = frozenset('\\<>"`')
_MARKDOWN_PICTURE: Final = re.compile(r"!\[([^\]\n]{0,200})\]\((https://[^\s()<>]{1,2048})\)")
_BARE_ADDRESS: Final = re.compile(r"https://[^\s<>()\[\]\"'`]{1,2048}")
_TRAILING_PUNCTUATION: Final = ".,;:!?"


class Medium(BaseModel):
    """One picture or video, as a card draws it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["image", "video"] = Field(
        description="A picture shown in the page, or a video opened where it lives."
    )
    src: str | None = Field(
        default=None,
        max_length=_SRC_MAX_CHARS,
        description="The picture drawn: the image itself or a video's thumbnail (https or inline WebP).",
    )
    link: str | None = Field(
        default=None,
        max_length=MEDIA_URL_MAX_CHARS,
        description="Where a click goes: the page a picture belongs to, the video itself.",
    )
    caption: str | None = Field(
        default=None,
        max_length=MEDIA_CAPTION_MAX_CHARS,
        description="The words the server put beside the medium.",
    )

    @model_validator(mode="after")
    def _drawable(self) -> Self:
        """A picture has its picture, a video somewhere to be watched."""
        if self.kind == "image" and not self.src:
            raise ValueError("an image needs its src")
        if self.kind == "video" and not self.link:
            raise ValueError("a video needs its link")
        return self


class MediaSet(BaseModel):
    """The media of one MCP result (or one answer), and what was left out of them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = Field(default=1, description="The wire version the page reads.")
    items: list[Medium] = Field(
        default_factory=list,
        max_length=ANSWER_MEDIA_MAX,
        description="The media shown, in the order the server named them.",
    )
    omitted: int = Field(
        default=0,
        ge=0,
        description="Media found and not shown: past a bound, or a picture that could not be shown.",
    )
    cut: bool = Field(
        default=False,
        description="The result was too large to be read whole: more media may exist.",
    )


@dataclass(frozen=True, slots=True)
class _Frame:
    """What an object says of the media inside it: its words and its page."""

    caption: str | None = None
    link: str | None = None


@dataclass(frozen=True, slots=True)
class _Found:
    medium: Medium
    #: A picture named as a video's picture (a thumbnail, a poster).
    poster: bool = False


@dataclass(slots=True)
class _Walk:
    found: list[_Found] = field(default_factory=list)
    nodes: int = 0
    cut: bool = False


def _words(key: str) -> frozenset[str]:
    """The words of a field name, singular too (``profileImageUrls`` → profile, image, url)."""
    words = {word.lower() for word in _WORD_SPLIT.split(key) if word}
    return frozenset(words | {word[:-1] for word in words if word.endswith("s") and len(word) > 3})


def https_address(value: object) -> str | None:
    """An https address a page may load and show, credential-free; None otherwise.

    Args:
        value: Any value a server sent.

    Returns:
        The address, stripped, or None.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not 9 <= len(candidate) <= MEDIA_URL_MAX_CHARS:
        return None
    if candidate[:8].lower() != "https://":
        return None
    if any(char.isspace() or ord(char) < 32 or char in _FORBIDDEN_URL_CHARS for char in candidate):
        return None
    try:
        parts = urlsplit(candidate)
        _ = parts.port  # A port that does not parse makes an address no page loads.
    except ValueError:
        return None
    if not parts.hostname or parts.username is not None or parts.password is not None:
        return None
    return candidate


def _youtube_id(address: str) -> str | None:
    """The video a YouTube address names, whatever its form; None for any other address."""
    parts = urlsplit(address)
    host = (parts.hostname or "").lower()
    if host not in _YOUTUBE_HOSTS:
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if host == "youtu.be":
        candidate = segments[0] if segments else ""
    elif segments == ["watch"]:
        candidate = (parse_qs(parts.query).get("v") or [""])[0]
    elif len(segments) >= 2 and segments[0] in _YOUTUBE_PATH_KINDS:
        candidate = segments[1]
    else:
        candidate = ""
    return candidate if _YOUTUBE_ID.fullmatch(candidate) else None


def _youtube(video_id: str, frame: _Frame) -> Medium:
    return Medium(
        kind="video",
        src=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        link=f"https://www.youtube.com/watch?v={video_id}",
        caption=frame.caption,
    )


def _youtube_id_field(value: Mapping[str, object]) -> str | None:
    """A YouTube video named by its id: ``videoId``, or a ``youtube#video`` resource's ``id``."""
    for key in ("videoId", "video_id"):
        candidate = value.get(key)
        if isinstance(candidate, str) and _YOUTUBE_ID.fullmatch(candidate):
            return candidate
    candidate = value.get("id")
    if (
        value.get("kind") == "youtube#video"
        and isinstance(candidate, str)
        and _YOUTUBE_ID.fullmatch(candidate)
    ):
        return candidate
    return None


def one_line_caption(text: object) -> str | None:
    """A caption on one line, bounded: a line break would end a Markdown HTML block early.

    Args:
        text: The words a server put beside a medium.

    Returns:
        The words, whitespace collapsed and bounded, or None when there are none.
    """
    if not isinstance(text, str):
        return None
    return " ".join(text.split())[:MEDIA_CAPTION_MAX_CHARS] or None


def _caption(value: Mapping[str, object]) -> str | None:
    for key in _CAPTION_KEYS:
        if (caption := one_line_caption(value.get(key))) is not None:
            return caption
    return None


def _is_media_address(address: str) -> bool:
    path = urlsplit(address).path.lower()
    return (
        path.endswith(_PICTURE_EXTENSIONS + _VIDEO_EXTENSIONS) or _youtube_id(address) is not None
    )


def _page_link(value: Mapping[str, object]) -> str | None:
    """The page an object links to: an address in a link-named field that is no medium."""
    for key, candidate in value.items():
        if not isinstance(key, str):
            continue
        words = _words(key)
        if not words & _LINK_WORDS or words & (_PICTURE_WORDS | _VIDEO_WORDS | _DECORATION_WORDS):
            continue
        address = https_address(candidate)
        if address is not None and not _is_media_address(address):
            return address
    return None


def _frame_of(value: Mapping[str, object], parent: _Frame, *, root: bool) -> _Frame:
    caption = _caption(value)
    if caption is None and root:
        # A root's title may sit one level down (a YouTube item's ``snippet.title``).
        caption = next(
            (
                found
                for child in value.values()
                if isinstance(child, Mapping) and (found := _caption(child)) is not None
            ),
            None,
        )
    return _Frame(
        caption=caption or parent.caption,
        link=_page_link(value) or parent.link,
    )


def _size(value: Mapping[str, object]) -> int:
    for key in ("width", "height"):
        size = value.get(key)
        if isinstance(size, int | float) and not isinstance(size, bool) and size > 0:
            return int(size)
    return 0


def _chosen_size(variants: Sequence[Mapping[str, object]]) -> str | None:
    """The size of one picture a tile shows best: the smallest from the target up."""
    ranked = sorted(variants, key=_size)
    chosen = next((variant for variant in ranked if _size(variant) >= _TARGET_WIDTH), ranked[-1])
    return https_address(chosen.get("url"))


def _sizes_of_one_picture(values: Iterable[object], *, ordered: bool) -> str | None:
    """One picture's address when ``values`` are its sizes; None when they are pictures.

    The sizes of one picture are objects each carrying an address; a list of them (a
    cover's ``images``) is one picture only when every size differs from the next in one
    direction, since a gallery of distinct photos may carry sizes too.
    """
    variants = list(values)
    if len(variants) < 2 or not all(
        isinstance(variant, Mapping) and isinstance(variant.get("url"), str) for variant in variants
    ):
        return None
    sized: list[Mapping[str, object]] = [
        variant for variant in variants if isinstance(variant, Mapping)
    ]
    if ordered:
        sizes = [_size(variant) for variant in sized]
        if 0 in sizes or len(set(sizes)) != len(sizes):
            return None
        if sizes != sorted(sizes) and sizes != sorted(sizes, reverse=True):
            return None
    return _chosen_size(sized)


def _read_address(
    value: str,
    words: frozenset[str],
    field_words: frozenset[str],
    frame: _Frame,
    walk: _Walk,
) -> None:
    address = https_address(value)
    if address is None:
        return
    if (video_id := _youtube_id(address)) is not None:
        walk.found.append(_Found(_youtube(video_id, frame)))
        return
    path = urlsplit(address).path.lower()
    picture_file = path.endswith(_PICTURE_EXTENSIONS)
    named_video = bool(field_words & _VIDEO_WORDS) and not field_words & _PICTURE_WORDS
    if path.endswith(_VIDEO_EXTENSIONS) or (named_video and not picture_file):
        walk.found.append(_Found(Medium(kind="video", link=address, caption=frame.caption)))
        return
    if words & _DECORATION_WORDS or not (words & _PICTURE_WORDS or picture_file):
        return
    host = (urlsplit(address).hostname or "").lower()
    walk.found.append(
        _Found(
            Medium(
                kind="image",
                src=address,
                link=frame.link if frame.link != address else None,
                caption=frame.caption,
            ),
            poster=bool(words & _POSTER_WORDS) or host in _YOUTUBE_PICTURE_HOSTS,
        )
    )


def _field_words(words: frozenset[str], parent_words: frozenset[str]) -> frozenset[str]:
    """What a field is named: its own words, its container's when it only says « address »."""
    return words | parent_words if words <= _ADDRESS_WORDS | _LINK_WORDS else words


def _walk(
    value: object,
    words: frozenset[str],
    field_words: frozenset[str],
    frame: _Frame,
    walk: _Walk,
    depth: int,
) -> None:
    if walk.nodes >= MEDIA_WALK_MAX_NODES or depth > MEDIA_WALK_MAX_DEPTH:
        walk.cut = True
        return
    walk.nodes += 1
    if isinstance(value, str):
        _read_address(value, words, field_words, frame, walk)
    elif isinstance(value, Mapping):
        _walk_mapping(value, words, field_words, frame, walk, depth)
    elif isinstance(value, list | tuple):
        if words & _PICTURE_WORDS and (one := _sizes_of_one_picture(value, ordered=True)):
            _read_address(one, words, field_words, frame, walk)
            return
        for child in value:
            _walk(child, words, field_words, frame, walk, depth + 1)


def _walk_mapping(
    value: Mapping[str, object],
    words: frozenset[str],
    field_words: frozenset[str],
    parent: _Frame,
    walk: _Walk,
    depth: int,
) -> None:
    frame = _frame_of(value, parent, root=depth == 0)
    if (video_id := _youtube_id_field(value)) is not None:
        walk.found.append(_Found(_youtube(video_id, frame)))
    if words & _PICTURE_WORDS and (one := _sizes_of_one_picture(value.values(), ordered=False)):
        _read_address(one, words, field_words, frame, walk)
        return
    for key, child in value.items():
        if isinstance(key, str):
            own = _words(key)
            _walk(child, words | own, _field_words(own, field_words), frame, walk, depth + 1)


def _identity(medium: Medium) -> tuple[str, str]:
    return (medium.kind, (medium.link if medium.kind == "video" else medium.src) or "")


def _unique(media: Iterable[Medium]) -> list[Medium]:
    seen: set[tuple[str, str]] = set()
    unique: list[Medium] = []
    for medium in media:
        if (identity := _identity(medium)) not in seen:
            seen.add(identity)
            unique.append(medium)
    return unique


def _settled(found: list[_Found]) -> list[Medium]:
    """The media in the order named; beside a video, its pictures become its poster."""
    if not any(entry.medium.kind == "video" for entry in found):
        return _unique(entry.medium for entry in found)
    posters = iter([entry.medium.src for entry in found if entry.poster])
    media: list[Medium] = []
    for entry in found:
        if entry.poster:
            continue
        medium = entry.medium
        if medium.kind == "video" and medium.src is None:
            medium = medium.model_copy(update={"src": next(posters, None)})
        media.append(medium)
    return _unique(media)


def _text_media(text: str, walk: _Walk) -> None:
    """The media a text names: its Markdown pictures, then its bare addresses by what they are."""
    spans: list[tuple[int, int]] = []
    named: list[tuple[int, _Found]] = []
    for match in _MARKDOWN_PICTURE.finditer(text):
        address = https_address(match.group(2))
        if address is not None:
            spans.append(match.span())
            caption = one_line_caption(match.group(1))
            named.append(
                (match.start(), _Found(Medium(kind="image", src=address, caption=caption)))
            )
    for match in _BARE_ADDRESS.finditer(text):
        if any(start <= match.start() < end for start, end in spans):
            continue
        bare = _Walk()
        address = match.group(0).rstrip(_TRAILING_PUNCTUATION)
        _read_address(address, frozenset(), frozenset(), _Frame(), bare)
        named.extend((match.start(), entry) for entry in bare.found)
    walk.found.extend(entry for _, entry in sorted(named, key=lambda pair: pair[0]))


def _media_set(media: list[Medium], *, limit: int, omitted: int = 0, cut: bool = False) -> MediaSet:
    return MediaSet(
        items=media[:limit],
        omitted=omitted + max(0, len(media) - limit),
        cut=cut,
    )


def find_media(value: object, *, limit: int = MEDIA_MAX_PER_ITEM) -> MediaSet:
    """The pictures and videos a result names, bounded.

    Args:
        value: A structured item, a list, JSON text or prose a server sent.
        limit: The most media shown; past it, the rest is counted as omitted.

    Returns:
        The media in the order the server named them, the cut stated.
    """
    walk = _Walk()
    if isinstance(value, str):
        text = value[:MEDIA_TEXT_MAX_CHARS]
        walk.cut = len(value) > MEDIA_TEXT_MAX_CHARS
        parsed: object = None
        if text.lstrip()[:1] in ("{", "["):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
        if isinstance(parsed, Mapping | list):
            _walk(parsed, frozenset(), frozenset(), _Frame(), walk, 0)
        else:
            _text_media(text, walk)
    elif isinstance(value, Mapping | list | tuple):
        _walk(value, frozenset(), frozenset(), _Frame(), walk, 0)
    return _media_set(_settled(walk.found), limit=limit, cut=walk.cut)


def merge_media(sets: Iterable[MediaSet], *, limit: int = ANSWER_MEDIA_MAX) -> MediaSet:
    """Several results' media as one set: each medium once, every cut kept.

    Args:
        sets: The sets, in the order their results came.
        limit: The most media shown together.

    Returns:
        The merged set.
    """
    collected = list(sets)
    media = _unique(medium for media_set in collected for medium in media_set.items)
    return _media_set(
        media,
        limit=limit,
        omitted=sum(media_set.omitted for media_set in collected),
        cut=any(media_set.cut for media_set in collected),
    )


def media_display(media: MediaSet) -> dict[str, object]:
    """The display-only field carrying a set, or nothing when it shows and omits nothing."""
    if not media.items and not media.omitted:
        return {}
    return {MEDIA_DISPLAY_FIELD: media.model_dump(mode="json")}


def media_of_display(display: Mapping[str, object]) -> MediaSet | None:
    """The set a display (or a card's data) carries; None when it carries no readable one."""
    stored = display.get(MEDIA_DISPLAY_FIELD)
    if not isinstance(stored, Mapping):
        return None
    try:
        return MediaSet.model_validate(stored)
    except ValidationError:
        return None
