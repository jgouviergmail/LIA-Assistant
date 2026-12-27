"""A written page is run before it is shown (ADR-370 amendment 2026-12-24).

A page LIA wrote used to be shown on trust: four real pages out of nine did not show all
the data they were built on, and one threw at every click (measured 2026-12-23). It is now
run first, the way the chat frames it and with no network, in the worker's own browser:
its controls are pressed, what its views show is held to what the page says it shows of
its data, and the verdict says what is at fault (``verdict``).

A run that cannot happen fails no page. Switched off, or with the browser away, the page
is shown as written and the verdict says the run did not happen: a page is never lost to
its own check, and a silence is never read as « clean ».

What a run costs (ADR-414): no provider call. One context of the worker's browser, opened
and closed. Measured on the production hardware (2026-12-24, fictional pages): 0.5 to 1.1 s
for 4 documents, 1 to 1.8 s for 13 documents of 40 records (925 values), 3.6 to 6.6 s for 50
documents of 60 records (435 KB, 4 019 values), a third of it comparing. A page that shows a
part its code chooses is pressed to its end as well: 0 to 2 s more on eight pages of ten, 14 s
at worst, with twenty-six controls (2026-12-25). A page that freezes costs its budget.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence

from src.core.config import settings
from src.core.constants import (
    INTERACTIVE_PAGE_RUN_VIEWPORT_HEIGHT,
    INTERACTIVE_PAGE_RUN_VIEWPORT_WIDTH,
)
from src.domains.interactive_pages.data_slot import declared
from src.domains.interactive_pages.document import page_frame
from src.domains.interactive_pages.run_check import Held, Seen, held_to_show
from src.domains.interactive_pages.verdict import NotRun, PageVerdict, judged
from src.domains.shared.artefact_fields import Entry
from src.infrastructure.browser.framed_run import FramedRun, run_framed
from src.infrastructure.browser.pool import get_browser_pool
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_interactive_pages import (
    interactive_page_run_duration_seconds,
)

logger = get_logger(__name__)


async def _run(document: str, seen: Seen, seconds: float) -> FramedRun:
    """Run a frame document in the worker's browser. Module-level seam, patched in unit tests.

    Args:
        document: What the frame runs (``document.page_frame``).
        seen: Told every view's rendered text. Comparing is CPU-bound on a page of
            thousands of values: it leaves the event loop.
        seconds: Budget of the run.

    Returns:
        What the run found.

    Raises:
        Exception: Whatever the browser could not do (down, gone). A run that waits for
            its place is the caller's to give up (``run_page``).
    """

    async def saw(text: str) -> bool:
        return await asyncio.to_thread(seen.add, text)

    pool = await get_browser_pool()
    async with pool.offline_context(
        width=INTERACTIVE_PAGE_RUN_VIEWPORT_WIDTH,
        height=INTERACTIVE_PAGE_RUN_VIEWPORT_HEIGHT,
        run_seconds=seconds,
    ) as context:
        return await run_framed(context, document, saw, seconds=seconds)


def _looked_for(source: str, data: Sequence[Entry] | None) -> tuple[Held | None, Seen]:
    """What a page is held to show, and what will count it. CPU-bound on a large dataset."""
    held = held_to_show(data, declared(source)) if data is not None else None
    return held, Seen(held)


async def run_page(source: str, data: Sequence[Entry] | None) -> PageVerdict:
    """Run a page as it will be shown, and say what its run established.

    Args:
        source: The page as written, its data in its data element.
        data: The data it is built on, one entry per document; None for a page built on
            no data, which is held to work and to nothing else.

    Returns:
        The verdict. ``ran`` is False, with the reason, when the check is switched off or
        the browser could not run the page: nothing is then judged.
    """
    # The run needs the deployment's browser: where the operator switched it off
    # (``BROWSER_ENABLED``), a page is never the reason one starts.
    if not (settings.interactive_page_run_check_enabled and settings.browser_enabled):
        return PageVerdict.not_run(NotRun.DISABLED)
    held, seen = await asyncio.to_thread(_looked_for, source, data)
    started = time.monotonic()
    try:
        # The wall clock of the whole run, its wait for a place in the browser included:
        # the step of the page tool waits exactly that long for it.
        async with asyncio.timeout(settings.interactive_page_run_wall_seconds):
            found = await _run(
                page_frame(source).document, seen, settings.interactive_page_run_check_seconds
            )
    except Exception as error:
        # The browser's failure, not the page's: the page is shown as written.
        logger.warning("interactive_page_run_unavailable", error_type=type(error).__name__)
        return PageVerdict.not_run(NotRun.UNAVAILABLE)
    seconds = time.monotonic() - started
    interactive_page_run_duration_seconds.observe(seconds)
    return judged(found, held, seen, seconds=seconds)
