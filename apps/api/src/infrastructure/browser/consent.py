"""The cookie step after a navigation: refuse a consent banner, never accept one.

The owner's decision (2026-12-06, Q2): the browser refuses cookies by default. A consent banner is
recognised by its container — the consent frameworks' names in its attributes (cookie, consent,
gdpr, didomi, onetrust, cmp), or a modal whose text mentions cookies — never by a word on a button,
and inside it a button is clicked only when its WHOLE label is a refusal (``BROWSER_CONSENT_REFUSAL_LABELS``).
Measured on 9 real sites: 3 banners closed this way and no wrong click. Where no exact refusal
exists, nothing is clicked: the banner stays in the agent's view and its prompt tells it to refuse.

The step it replaces clicked 26 substring selectors, « accept » first: « OK » matched « Book now ».
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.core.constants import BROWSER_CONSENT_REFUSAL_LABELS
from src.infrastructure.browser.bounds import action_timeout_ms
from src.infrastructure.browser.completion import run_to_completion

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = structlog.get_logger(__name__)

#: Containers the consent frameworks name; a modal counts only when its text mentions cookies.
_CONTAINERS = (
    '[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], '
    '[id*="gdpr" i], [class*="gdpr" i], [id*="didomi" i], [id*="onetrust" i], '
    '[id*="cmp" i], [aria-label*="cookie" i]'
)
_MARK = "data-lia-consent-refusal"

#: Marks the first visible refusal of a visible consent container; answers its label or null.
_PICK_REFUSAL = """([containers, labels, mark]) => {
  const norm = (text) => (text || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const visible = (element) => {
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return box.width > 0 && box.height > 0 && style.visibility !== 'hidden' && style.display !== 'none';
  };
  const modals = [...document.querySelectorAll('[aria-modal="true"]')]
    .filter((modal) => norm(modal.innerText).includes('cookie'));
  const boxes = [...document.querySelectorAll(containers), ...modals].filter(visible);
  for (const box of boxes) {
    for (const button of box.querySelectorAll('button, [role=button], input[type=submit]')) {
      const label = norm(button.innerText || button.value || button.getAttribute('aria-label'));
      if (visible(button) && labels.includes(label)) {
        button.setAttribute(mark, '');
        return label;
      }
    }
  }
  return null;
}"""


async def find_refusal(page: Page) -> str | None:
    """Mark the refusal button of a visible consent banner.

    Args:
        page: The page just loaded.

    Returns:
        The refusal's label, the button marked for :data:`REFUSAL_SELECTOR`; None when the
        page shows no consent banner with an exact refusal.
    """
    label: str | None = await page.evaluate(
        _PICK_REFUSAL, [_CONTAINERS, sorted(BROWSER_CONSENT_REFUSAL_LABELS), _MARK]
    )
    return label


#: The refusal :func:`find_refusal` marked.
REFUSAL_SELECTOR = f"[{_MARK}]"

__all__ = ["REFUSAL_SELECTOR", "find_refusal"]


async def settle_consent(page: Page) -> None:
    """The cookie step, bounded: refuse a consent banner, never accept one.

    A page that stops answering never holds a navigation in it, and a banner that
    changes under the click is left to the agent, who sees what remains.

    Args:
        page: The page a navigation just loaded.
    """
    from playwright.async_api import Error as PlaywrightError

    try:
        await asyncio.wait_for(_refuse(page), timeout=settings.browser_action_timeout_seconds)
    except TimeoutError:
        logger.info("browser_consent_step_abandoned")
    except PlaywrightError as exc:
        logger.debug("browser_consent_step_failed", error_type=type(exc).__name__)


async def _refuse(page: Page) -> None:
    """Click the banner's exact refusal, when the page shows one."""
    if await find_refusal(page) is None:
        return
    refusal = page.locator(REFUSAL_SELECTOR).first
    await run_to_completion(page, lambda: refusal.click(timeout=action_timeout_ms()))
    logger.info("browser_consent_refused")
