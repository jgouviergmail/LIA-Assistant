"""A page that freezes its host with it ends its run on time, as a stuck page.

A browser that runs a sandboxed frame in its host's process (Playwright's headless shell
does) has one thread for both: a handler that loops leaves the host answering nothing
(measured on Chromium 156: no answer in ten seconds, where full Chromium, which isolates the
frame, answered in two milliseconds). Every call into the host is bounded by the grace a
frozen page is given, so the run says « stuck » instead of running into its wall clock and
reporting the browser unavailable. The engine itself is held by the real-browser suite
(``test_page_run_real_browser.py``, « a control that freezes the page »).
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.infrastructure.browser import framed_run
from src.infrastructure.browser.framed_run import FramedRun, run_framed

pytestmark = pytest.mark.unit

#: The grace a frozen page is given, shortened for the suite.
GRACE_SECONDS = 0.05
#: Far below the run's own budget: a bounded run ends well within it.
WITHIN_SECONDS = 2.0
#: The run's budget, as the caller gives it.
RUN_SECONDS = 30.0


async def _frozen(*_args: object, **_kwargs: object) -> Any:
    """A call into a page frozen with its frame: it never answers."""
    await asyncio.Event().wait()


async def _everything_seen(_text: str) -> bool:
    return True


@pytest.fixture(autouse=True)
def _short_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(framed_run, "_FROZEN_GRACE_SECONDS", GRACE_SECONDS)
    monkeypatch.setattr(framed_run, "_SETTLE_SECONDS", 0.0)


def _context(*, heard: list[dict[str, Any] | None], first_view_frozen: bool = False) -> MagicMock:
    """A lent context whose host answers what it heard in turn, None for a frozen host."""
    answers = iter(heard)

    async def host_evaluate(script: str, *_arguments: object) -> Any:
        if script != framed_run._HEARD:
            return None  # The frame given its document.
        answer = next(answers)
        if answer is None:
            return await _frozen()
        return answer

    async def presser_evaluate(expression: str, _limits: dict[str, int]) -> dict[str, Any]:
        if "first" in expression:
            return {"texts": ["Four documents"], "drawn": False}
        return {"texts": [], "pressed": 0, "controls": 0, "cut": False}

    presser = MagicMock()
    presser.evaluate = AsyncMock(side_effect=presser_evaluate)
    frame = MagicMock()
    frame.evaluate_handle = (
        AsyncMock(side_effect=_frozen) if first_view_frozen else AsyncMock(return_value=presser)
    )
    page = MagicMock()
    page.set_content = AsyncMock()
    page.evaluate = AsyncMock(side_effect=host_evaluate)
    page.main_frame = MagicMock()
    page.frames = [page.main_frame, frame]
    context = MagicMock()
    context.new_page = AsyncMock(return_value=page)
    return context


async def _run(context: MagicMock) -> FramedRun:
    async with asyncio.timeout(WITHIN_SECONDS):
        return await run_framed(context, "<p>page</p>", _everything_seen, seconds=RUN_SECONDS)


async def test_a_host_frozen_after_the_presses_is_a_stuck_page_with_no_failure_invented() -> None:
    found = await _run(_context(heard=[{"faults": 1, "blocked": []}, None]))

    assert found.loaded is True
    assert (found.explored.stuck, found.explored.settled) == (True, False)
    # What it told after its load was never heard: no failure of pressing is counted.
    assert (found.faults_at_load, found.faults, found.blocked) == (1, 1, ())


async def test_a_host_frozen_as_the_page_loaded_is_a_stuck_page() -> None:
    found = await _run(_context(heard=[None]))

    assert found == FramedRun(loaded=False)


async def test_a_frame_frozen_before_its_first_view_is_a_stuck_page() -> None:
    found = await _run(_context(heard=[{"faults": 0, "blocked": []}], first_view_frozen=True))

    assert found == FramedRun(loaded=False)


async def test_a_host_that_answers_is_heard_as_before() -> None:
    found = await _run(
        _context(heard=[{"faults": 0, "blocked": []}, {"faults": 2, "blocked": ["img-src"]}])
    )

    assert (found.loaded, found.rendered, found.explored.stuck) == (True, True, False)
    assert (found.faults, found.blocked) == (2, ("img-src",))
