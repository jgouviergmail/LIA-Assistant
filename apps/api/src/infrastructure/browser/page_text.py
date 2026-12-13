"""The text a person reads on a page: its main content, bounded (ADR-059).

Read by ``browser_read_text_tool`` through the session: the first landmark holding text
(``main``, ``[role=main]``, ``article``), else the body. A page that stops answering ends the
read at once; an element that vanishes between two calls yields to the next candidate.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from src.core.constants import BROWSER_MAIN_TEXT_MIN_CHARS
from src.infrastructure.browser.bounds import action_timeout_ms, bounded

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = structlog.get_logger(__name__)

#: Where a page keeps what it is about, in the order they are tried.
_CANDIDATES = ("main", "[role='main']", "article", "body")


async def main_text(page: Page) -> str:
    """The page's main content as a person reads it: the first landmark holding text, else the body.

    Args:
        page: The page to read.

    Returns:
        Its main text ("" when none holds any).

    Raises:
        playwright.async_api.TimeoutError: The page stopped answering.
    """
    from playwright.async_api import Error as PlaywrightError
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    text = ""
    for selector in _CANDIDATES:
        locator = page.locator(selector).first
        try:
            if await bounded(locator.count()) == 0:
                continue
            text = await locator.inner_text(timeout=action_timeout_ms())
        except PlaywrightTimeoutError:
            raise  # the page stopped answering: no other selector will read it
        except PlaywrightError:
            # The element went away between the two calls: the next selector reads.
            logger.debug("browser_main_text_candidate_gone", selector=selector)
            continue
        if len(text.strip()) > BROWSER_MAIN_TEXT_MIN_CHARS:
            break
    return text


__all__ = ["main_text"]
