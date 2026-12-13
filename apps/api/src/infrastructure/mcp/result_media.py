"""What an MCP result shows: the media its data names and the pictures it sends (2026-12-11).

MCP's own way to return a picture is a content block: ``image`` bytes, an embedded
``resource`` whose blob is an image, or a ``resource_link`` to one. LIA kept the words of a
result alone, so a chart or a screenshot never reached the person (owner request
2026-12-11). Both pools (admin and personal servers) read a result's media here:

- the media its data names (``data_registry/media.find_media``): addresses the browser
  loads, like a place's photo;
- the pictures it sends as bytes, shown re-encoded, never as received: decoded under
  bounds off the event loop in one of the shared decoder slots (``safe_picture``), their
  metadata dropped, carried as a small WebP ``data:`` address. A picture that cannot be
  shown is counted (``omitted``), never dropped in silence.

The media are display-only: a result whose items cannot carry them (a structured result's
items each carry their own; the call's sent pictures belong to no item, and an admin
server's result has no item at all) gets a carrier whose payload is the call's identity
alone. The response model is shown them as a catalogue and places them itself
(``display/answer_media``).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import time
from collections.abc import Mapping, Sequence

import structlog

from src.core.constants import (
    ANSWER_MEDIA_MAX,
    MEDIA_PICTURE_EDGE,
    MEDIA_PICTURE_ENCODED_MAX_BYTES,
    MEDIA_PICTURE_MAX_BYTES,
    MEDIA_PICTURE_MAX_PIXELS,
    MEDIA_PICTURE_QUALITY,
    MEDIA_PICTURES_MAX_PER_CALL,
    PUBLIC_PICTURE_WAIT_SECONDS,
)
from src.domains.agents.constants import CONTEXT_DOMAIN_MCP
from src.domains.agents.data_registry.mcp_metadata import mcp_source_display
from src.domains.agents.data_registry.media import (
    MediaSet,
    Medium,
    find_media,
    https_address,
    merge_media,
    one_line_caption,
)
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
    generate_registry_id,
)
from src.infrastructure.mcp.utils import decode_mcp_result, result_blocks
from src.infrastructure.web_content.pictures import (
    PICTURE_FORMATS,
    PictureBusy,
    PictureRefusal,
    safe_picture,
)

logger = structlog.get_logger(__name__)

#: The rasters a server may send: a chart or a screenshot, an animation's first frame.
_SENT_PICTURE_FORMATS = PICTURE_FORMATS | {"GIF"}
_WEBP_PREFIX = "data:image/webp;base64,"
#: The longest base64 a picture within the byte bound may take.
_MAX_BASE64_CHARS = (MEDIA_PICTURE_MAX_BYTES * 4) // 3 + 4


def _sent_bytes(block: Mapping[str, object]) -> str | None:
    """The base64 of a picture a block carries: an ``image`` block or an image resource."""
    if block.get("type") == "image":
        data = block.get("data")
        return data if isinstance(data, str) else None
    resource = block.get("resource")
    if block.get("type") == "resource" and isinstance(resource, Mapping):
        mime = resource.get("mimeType")
        blob = resource.get("blob")
        if isinstance(mime, str) and mime.lower().startswith("image/") and isinstance(blob, str):
            return blob
    return None


def _linked(block: Mapping[str, object]) -> Medium | None:
    """A picture or video a ``resource_link`` names by its https address."""
    if block.get("type") != "resource_link":
        return None
    address = https_address(block.get("uri"))
    mime = block.get("mimeType")
    if address is None or not isinstance(mime, str):
        return None
    caption = one_line_caption(block.get("title")) or one_line_caption(block.get("name"))
    if mime.lower().startswith("image/"):
        return Medium(kind="image", src=address, caption=caption)
    if mime.lower().startswith("video/"):
        return Medium(kind="video", link=address, caption=caption)
    return None


def _reencoded(data: str) -> bytes:
    """A sent picture's base64 decoded and re-encoded under bounds (off the event loop: a
    picture within the byte bound is megabytes of text to decode)."""
    return safe_picture(
        base64.b64decode(data, validate=True),
        max_pixels=MEDIA_PICTURE_MAX_PIXELS,
        edge=MEDIA_PICTURE_EDGE,
        quality=MEDIA_PICTURE_QUALITY,
        wait_seconds=PUBLIC_PICTURE_WAIT_SECONDS,
        formats=_SENT_PICTURE_FORMATS,
    )


async def _shown_picture(data: str) -> str | None:
    """A sent picture as a page may show it (a small WebP ``data:`` address), or None."""
    if len(data) > _MAX_BASE64_CHARS:
        return None
    try:
        picture = await asyncio.to_thread(_reencoded, data)
    except (binascii.Error, ValueError) as exc:
        # PictureRefusal (and PictureBusy) are ValueErrors; the line carries facts alone.
        reason = (
            "busy"
            if isinstance(exc, PictureBusy)
            else "refused" if isinstance(exc, PictureRefusal) else "base64"
        )
        logger.info("mcp_picture_not_shown", reason=reason, size_chars=len(data))
        return None
    if len(picture) > MEDIA_PICTURE_ENCODED_MAX_BYTES:
        logger.info("mcp_picture_not_shown", reason="encoded_size", size_bytes=len(picture))
        return None
    return _WEBP_PREFIX + base64.b64encode(picture).decode("ascii")


async def sent_pictures(blocks: Sequence[Mapping[str, object]]) -> MediaSet:
    """The pictures a result's content blocks send or link, as a page may show them.

    Args:
        blocks: The result's content blocks, in their wire form.

    Returns:
        The pictures shown, the ones that could not be counted as omitted.
    """
    media: list[Medium] = []
    omitted = 0
    decoded = 0
    for block in blocks:
        if (linked := _linked(block)) is not None:
            media.append(linked)
            continue
        data = _sent_bytes(block)
        if data is None:
            continue
        if decoded >= MEDIA_PICTURES_MAX_PER_CALL:
            omitted += 1
            continue
        decoded += 1
        src = await _shown_picture(data)
        if src is None:
            omitted += 1
        else:
            media.append(Medium(kind="image", src=src))
    return merge_media([MediaSet(items=[], omitted=omitted), _as_set(media)])


def _as_set(media: list[Medium]) -> MediaSet:
    """Media gathered one by one, as a set within the answer's bound."""
    return MediaSet(
        items=media[:ANSWER_MEDIA_MAX],
        omitted=max(0, len(media) - ANSWER_MEDIA_MAX),
    )


async def result_media(raw_result: str) -> MediaSet:
    """Everything a whole result shows: the media its data names, then the pictures it sends.

    Args:
        raw_result: What a pool answered (an ``MCPResultText`` when it sent blocks).

    Returns:
        One set, bounded by what one answer shows.
    """
    named = find_media(decode_mcp_result(raw_result), limit=ANSWER_MEDIA_MAX)
    sent = await sent_pictures(result_blocks(raw_result))
    return merge_media([named, sent], limit=ANSWER_MEDIA_MAX)


def media_carrier(
    media: MediaSet,
    *,
    server_name: str,
    tool_name: str,
    server_url: str,
    source_label: str,
    adapter_name: str,
    unique_key: str,
) -> dict[str, RegistryItem]:
    """An item carrying a call's media when nothing else can, its payload the identity alone.

    Args:
        media: The call's media.
        server_name: The server's display name.
        tool_name: The tool called.
        server_url: The server's address (only its public origin is kept).
        source_label: The server's label in registry sources (``mcp_{label}``).
        adapter_name: The LangChain tool's name, for tracing.
        unique_key: What makes the item's id unique (the call).

    Returns:
        ``{id: item}``, empty when the call shows and omits nothing.
    """
    if not media.items and not media.omitted:
        return {}
    item_id = generate_registry_id(RegistryItemType.MCP_RESULT, f"{unique_key}_{time.time_ns()}")
    return {
        item_id: RegistryItem(
            id=item_id,
            type=RegistryItemType.MCP_RESULT,
            payload={"tool_name": tool_name, "server_name": server_name},
            meta=RegistryItemMeta(
                source=f"mcp_{source_label}",
                domain=CONTEXT_DOMAIN_MCP,
                tool_name=adapter_name,
                display=mcp_source_display(server_name, tool_name, server_url, media=media),
            ),
        )
    }
