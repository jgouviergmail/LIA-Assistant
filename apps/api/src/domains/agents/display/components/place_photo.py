"""Pure photo markup: the images, and the credit each one carries with it.

The card names no source under its images (owner request 2026-11-25, ADR-332):
a photo's authors and source travel in ``data-place-photos`` and are drawn in the
full-screen view. A card without a photo keeps its source line.
"""

import json

from src.domains.agents.display.components.base import escape_html, safe_url
from src.domains.agents.display.components.source_attribution import (
    GOOGLE_MAPS_ATTRIBUTION as GOOGLE_MAPS_ATTRIBUTION,
)
from src.domains.agents.display.urls import safe_image_url
from src.domains.agents.display.values import list_values, scalar_text


def place_source_without_photo(photo_html: str) -> str:
    """The provider attribution of a card no photo stands in."""
    return "" if photo_html else f'<div class="lia-place-source">{GOOGLE_MAPS_ATTRIBUTION}</div>'


def _authors(value: object) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    for record in list_values(value):
        if not isinstance(record, dict):
            continue
        name = scalar_text(record.get("name"))
        if not name:
            continue
        url = scalar_text(record.get("url"))
        author = {"name": name, "url": url if safe_image_url(url) else ""}
        avatar = scalar_text(record.get("avatar_url"))
        if avatar and safe_image_url(avatar):
            author["avatar_url"] = avatar
        result.append(author)
    return result


def render_place_photo(data: dict[str, object], name: str) -> str:
    """Draw a place's photos, each carrying its credit for the full-screen view.

    Args:
        data: The place payload.
        name: The place's name, the images' alternative text.

    Returns:
        The photo frame, or an empty string when the place has no usable photo.
    """
    gallery: list[dict[str, object]] = []
    for photo in list_values(data.get("photo_gallery")):
        if isinstance(photo, dict):
            url = scalar_text(photo.get("url"))
            if url and safe_image_url(url):
                gallery.append(
                    {
                        "url": url,
                        "authors": _authors(photo.get("authors")),
                        "source_url": (
                            scalar_text(photo.get("source_url"))
                            if safe_image_url(scalar_text(photo.get("source_url")))
                            else ""
                        ),
                    }
                )
    if not gallery:
        urls = list_values(data.get("photo_urls")) or [data.get("photo_url")]
        gallery = [
            {"url": url, "authors": []}
            for value in urls
            if (url := scalar_text(value)) and safe_image_url(url)
        ]
    if not gallery:
        return ""
    source = safe_url(scalar_text(gallery[0]["url"]))
    encoded = escape_html(json.dumps(gallery, ensure_ascii=False))
    return (
        f'<div class="lia-place__photo lia-card-hero" data-place-photos="{encoded}" data-place-name="{escape_html(name)}">'
        f'<img src="{source}" alt="{escape_html(name)}" loading="lazy"></div>'
    )
