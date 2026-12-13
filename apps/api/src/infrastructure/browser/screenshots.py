"""What the person sees of the agent's page: a screenshot and its overlay thumbnail (ADR-059).

One Playwright capture gives both: the full image (1280×720 JPEG, quality 80) for the
persistent card, and a reduced one for the ephemeral SSE overlay. Pillow runs off the event
loop: 13 ms median, 23 ms p95 per action measured on the dev container (2026-12-06).
"""

from __future__ import annotations

import asyncio
from io import BytesIO
from typing import TYPE_CHECKING

import structlog

from src.core.constants import (
    BROWSER_SCREENSHOT_THUMBNAIL_QUALITY,
    BROWSER_SCREENSHOT_THUMBNAIL_WIDTH,
)

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = structlog.get_logger(__name__)


def _thumbnail(full_res: bytes) -> bytes:
    """The SSE overlay's thumbnail of a screenshot: smaller, aspect ratio kept (CPU work)."""
    # Lazy import: Pillow is heavy and only needed for thumbnails
    from PIL import Image

    image = Image.open(BytesIO(full_res))
    image.thumbnail(
        (BROWSER_SCREENSHOT_THUMBNAIL_WIDTH, BROWSER_SCREENSHOT_THUMBNAIL_WIDTH),
        Image.Resampling.LANCZOS,
    )
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=BROWSER_SCREENSHOT_THUMBNAIL_QUALITY)
    return buffer.getvalue()


async def capture(page: Page | None) -> tuple[bytes | None, bytes | None]:
    """The page's screenshot and its thumbnail, or nothing: an image never fails a step.

    Args:
        page: The page to capture; None or closed gives nothing.

    Returns:
        The full image and its thumbnail; both None when the page cannot be captured.
    """
    if page is None or page.is_closed():
        return None, None
    try:
        full_res = await page.screenshot(type="jpeg", quality=80, full_page=False)
        return full_res, await asyncio.to_thread(_thumbnail, full_res)
    except Exception as exc:
        # The screenshot is a courtesy of the step: a page gone or a bad image skips it.
        logger.debug("browser_screenshot_skipped", error_type=type(exc).__name__)
        return None, None


__all__ = ["capture"]
