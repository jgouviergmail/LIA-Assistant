"""The run of a written page, on a real Chromium (ADR-370 amendment 2026-12-24).

A page LIA writes is run before it is shown. What the run establishes is proved here on
the engine itself, against a table of fictional pages that each carry ONE known fault
(``scripts.rag_bench.page_run_corpus``): a control that throws, a view that leaves
documents out, a field shown but not declared, a page that leaves its frame. The same
table is played by a bench in the development container
(``scripts.rag_bench.measure_page_runs``).

The context a run is lent reaches nothing: asserted on the server that would have been
reached, never on the page's own word.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from scripts.rag_bench.page_run_corpus import CASES, PageCase, mismatches, sheets
from src.core.config import settings
from src.core.constants import BROWSER_OFFLINE_MARK_COOKIE, BROWSER_SCOPE_MARK_DOMAIN
from src.domains.interactive_pages import page_run
from src.infrastructure.browser.pool import BrowserPool
from tests.helpers.browser_harness import CorpusServer

pytestmark = pytest.mark.integration

#: Long enough for a fire-and-forget request (an image, a fetch) to leave.
SETTLE_SECONDS = 1.0
#: The budget of a run in this suite: a page one of its controls freezes costs all of it.
RUN_SECONDS = 6.0


@pytest.fixture(autouse=True)
def _run_on_the_suite_s_browser(real_pool: BrowserPool, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run asks the worker's pool for its context: here, the suite's own."""
    monkeypatch.setattr(page_run, "get_browser_pool", AsyncMock(return_value=real_pool))
    monkeypatch.setattr(settings, "interactive_page_run_check_enabled", True)
    monkeypatch.setattr(settings, "interactive_page_run_check_seconds", RUN_SECONDS)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_the_run_of_a_page_establishes_what_the_table_says(case: PageCase) -> None:
    data = sheets()

    verdict = await page_run.run_page(case.page(data), data)

    assert mismatches(case, verdict) == []


async def test_a_run_leaves_no_context_open_behind_it(real_pool: BrowserPool) -> None:
    assert real_pool._browser is not None
    before = len(real_pool._browser.contexts)
    data = sheets()

    await page_run.run_page(CASES[0].page(data), data)

    assert len(real_pool._browser.contexts) == before
    assert real_pool._offline_runs == 0


async def test_nothing_leaves_the_context_a_run_is_lent(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    # A page with no policy of its own, asking the public site for an image and a
    # document: the context itself is what refuses them.
    reached = corpus.public_url("/catalogue")
    async with real_pool.offline_context(width=390, height=844, run_seconds=RUN_SECONDS) as lent:
        page = await lent.new_page()
        await page.set_content(
            f"<img src='{reached}'><script>fetch('{reached}').catch(function(){{}});"
            f"new WebSocket('{reached.replace('http', 'ws', 1)}');</script>"
        )
        await asyncio.sleep(SETTLE_SECONDS)
        marks = await lent.cookies(f"http://{BROWSER_SCOPE_MARK_DOMAIN}/")

    assert corpus.public_hits == []
    # It says until when its run may last: a worker killed mid-run leaves it to a sweep.
    assert [mark["name"] for mark in marks] == [BROWSER_OFFLINE_MARK_COOKIE]


async def test_a_sweep_closes_a_lent_context_only_once_its_run_cannot_be_alive(
    real_pool: BrowserPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.infrastructure.browser import handover

    assert real_pool._browser is not None
    async with real_pool.offline_context(width=390, height=844, run_seconds=RUN_SECONDS) as lent:
        await real_pool._close_orphans()
        still_open = lent in real_pool._browser.contexts

        # The same context, seen an hour later by any worker's sweep.
        an_hour_later = handover._now() + 3600
        monkeypatch.setattr(handover, "_now", lambda: an_hour_later)
        await real_pool._close_orphans()
        closed = lent not in real_pool._browser.contexts

    assert still_open, "a run that may be alive is never closed under itself"
    assert closed
