"""The block that draws the pictures and videos an answer places (owner rule 2026-12-11).

The response model places media by marker (``display/answer_media``); each marker becomes
this block. It is a sentinel the page upgrades (``MarkdownAnswerMedia``: tiles, a
lightbox, a video opened where it lives); its static children read without it and never
carry an address a page could not load (an inline picture is the page's alone).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

from src.core.constants import (
    ANSWER_MEDIA_BARE,
    ANSWER_MEDIA_DEFAULT_SIZE,
    ANSWER_MEDIA_FITS,
    ANSWER_MEDIA_SIDES,
    ANSWER_MEDIA_SIZES,
)
from src.domains.agents.data_registry.media import MediaSet, Medium
from src.domains.agents.display.escaping import escape_html
from src.domains.agents.display.urls import safe_url


def loadable_picture(src: str | None) -> str | None:
    """A picture a static page may name: an https address, never an inline one."""
    return src if src is not None and src.startswith("https://") else None


def _fallback_entry(medium: Medium) -> str:
    caption = escape_html(medium.caption or "")
    picture_src = loadable_picture(medium.src)
    picture = f'<img src="{escape_html(picture_src)}" alt="{caption}">' if picture_src else ""
    target = safe_url(medium.link or picture_src)
    if target:
        return (
            f'<li><a href="{target}" target="_blank" rel="noopener noreferrer">'
            f"{picture}{caption}</a></li>"
        )
    return f"<li>{picture}{caption}</li>"


@dataclass(frozen=True, slots=True)
class MediaLayout:
    """How the response model laid a block out: its words, each a class the page draws.

    ``size`` is the block's share of the width it stands in (``ANSWER_MEDIA_SIZES``),
    ``side`` sets it beside the words that follow it (``ANSWER_MEDIA_SIDES``), ``fit`` shows
    its pictures whole or cropped to one frame (``ANSWER_MEDIA_FITS``; unsaid, the page
    shows one medium whole and a group cropped), ``bare`` drops the captions.
    """

    size: str = ANSWER_MEDIA_DEFAULT_SIZE
    side: str | None = None
    fit: str | None = None
    bare: bool = False

    @classmethod
    def from_words(cls, words: Iterable[str]) -> MediaLayout:
        """The layout the model's words say: the first word of each kind, any case; an
        unknown word is ignored."""
        size: str | None = None
        side: str | None = None
        fit: str | None = None
        bare = False
        for word in (raw.strip().lower() for raw in words):
            if word in ANSWER_MEDIA_SIZES:
                size = size or word
            elif word in ANSWER_MEDIA_SIDES:
                side = side or word
            elif word in ANSWER_MEDIA_FITS:
                fit = fit or word
            elif word == ANSWER_MEDIA_BARE:
                bare = True
        return cls(size=size or ANSWER_MEDIA_DEFAULT_SIZE, side=side, fit=fit, bare=bare)


def _block_classes(media: MediaSet, layout: MediaLayout) -> str:
    """The block's classes: the model's layout words, and what the block holds.

    That it shows one medium (and a video) is a fact the page reads for its defaults (one
    medium whole, a group cropped; a video framed as a player), never a layout of its own.
    """
    classes = ["lia-media", f"lia-media--{layout.size}"]
    classes += [f"lia-media--{word}" for word in (layout.side, layout.fit) if word]
    if layout.bare:
        classes.append(f"lia-media--{ANSWER_MEDIA_BARE}")
    if len(media.items) == 1 and not media.omitted:
        classes.append("lia-media--single")
        if media.items[0].kind == "video":
            classes.append("lia-media--video")
    return " ".join(classes)


def render_media_block(media: MediaSet, *, layout: MediaLayout | None = None) -> str:
    """The block a marker becomes: the set for the page, its layout classes, a static fallback.

    Args:
        media: The media to draw.
        layout: How the response model laid the block out; unsaid, the defaults.

    Returns:
        The block's HTML, empty when the set shows and omits nothing.
    """
    if not media.items and not media.omitted:
        return ""
    wire = json.dumps(media.model_dump(mode="json"), ensure_ascii=True, separators=(",", ":"))
    fallback = "".join(_fallback_entry(medium) for medium in media.items)
    return (
        f'<div class="{_block_classes(media, layout or MediaLayout())}" '
        f'data-media-set="{escape_html(wire)}">'
        f'<ul class="lia-media__fallback">{fallback}</ul></div>'
    )
