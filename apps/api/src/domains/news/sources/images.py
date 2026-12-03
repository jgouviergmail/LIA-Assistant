"""Declared article illustrations only; no fetch, page probing or feed-level logo substitution."""

from collections.abc import Iterator

from src.core.constants import NEWS_IMAGE_CANDIDATES_MAX
from src.domains.news.sources.normalization import text_value
from src.infrastructure.web_content.html import ImageCandidate, image_candidates, visible_tree
from src.infrastructure.web_content.metadata import json_array, json_object
from src.infrastructure.web_content.urls import public_reference


def feed_images(entry: dict[str, object], base: str) -> tuple[ImageCandidate, ...]:
    """Normalize JSON Feed, Media RSS and typed enclosures through the common URL boundary."""
    found: dict[str, ImageCandidate] = {}
    for raw in _declared_images(entry):
        _add(found, raw, base)
    for raw in _attachment_images(entry):
        _add(found, raw, base)
    markup = "".join(
        [
            text_value(entry.get("content_html")) or text_value(entry.get("summary")) or "",
            *(
                text_value(json_object(part).get("value")) or ""
                for part in json_array(entry.get("content"))
            ),
        ]
    )
    tree = visible_tree(markup) if markup else None
    if tree is not None:
        for candidate in image_candidates(tree, base):
            _add(found, candidate.url, base)
    return tuple(found.values())


def _declared_images(entry: dict[str, object]) -> Iterator[str | None]:
    """JSON Feed strings and JSON-LD ImageObject declarations share one ordered reader."""
    for key in ("image", "banner_image"):
        value = entry.get(key)
        for candidate in json_array(value) if isinstance(value, list) else [value]:
            item = json_object(candidate)
            yield text_value(candidate) or text_value(item.get("url")) or text_value(
                item.get("contentUrl")
            )


def _attachment_images(entry: dict[str, object]) -> Iterator[str | None]:
    """Explicit picture declarations first, then Media RSS objects that declare no kind.

    A declared audio, video or document object is never promoted, nor is a link, an
    enclosure or an attachment that declares no type.
    """
    kindless: list[str | None] = []
    for key in ("media_content", "media_thumbnail", "links", "attachments"):
        for value in json_array(entry.get(key)):
            item = json_object(value)
            url = text_value(item.get("url")) or text_value(item.get("href"))
            verdict = _declares_picture(key, item)
            if verdict:
                yield url
            elif verdict is None:
                kindless.append(url)
    yield from kindless


def _declares_picture(key: str, item: dict[str, object]) -> bool | None:
    """What the publisher said the object is; None for a Media RSS object that said nothing.

    Media RSS makes ``medium`` and ``type`` both optional, and ``medium`` exists to settle
    what a MIME type leaves ambiguous, so it decides first. An object declaring neither is
    still the item's own media: it ranks after every explicit picture, and the image door
    decodes its bytes before anything is shown.
    """
    if key == "media_thumbnail":
        return True
    medium = (text_value(item.get("medium")) or "").lower()
    if medium:
        return medium == "image"
    mime = (text_value(item.get("type")) or text_value(item.get("mime_type")) or "").lower()
    if mime:
        return mime.startswith("image/")
    return None if key == "media_content" else False


def _add(found: dict[str, ImageCandidate], raw: str | None, base: str) -> None:
    """Preserve source order and limit without treating an unsafe reference as a relative URL."""
    if raw is None or len(found) >= NEWS_IMAGE_CANDIDATES_MAX:
        return
    url = public_reference(raw, base)
    if url is not None:
        found.setdefault(url, ImageCandidate(url, ""))
