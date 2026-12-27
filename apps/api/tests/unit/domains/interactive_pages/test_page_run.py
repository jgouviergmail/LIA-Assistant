"""A page is run before it is shown, and a run that cannot happen fails no page.

The run needs the worker's browser. When the check is switched off, or the browser is
away, the page is shown as written and the verdict says the run did not happen: never a
page lost to its own check, never a silence read as « clean ».
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from prometheus_client import REGISTRY

from src.core.config import document_generation as document_generation_settings
from src.core.config import settings
from src.core.constants import BROWSER_OFFLINE_RUN_GRACE_SECONDS
from src.domains.interactive_pages import page_run as mod
from src.domains.interactive_pages.data_slot import (
    DATA_ELEMENT,
    SHOWS_ELEMENT_ID,
    encoded,
    with_data,
)
from src.domains.interactive_pages.document import page_frame
from src.domains.interactive_pages.run_check import Seen
from src.domains.interactive_pages.verdict import NotRun, PageDefect
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.framed_run import Exploration, FramedRun

pytestmark = pytest.mark.unit

DATA: list[dict[str, Any]] = [
    {
        "file": "t1.pdf",
        "document": {"period": "Trimestre 1"},
        "records": [{"discipline": "Nage libre", "score": "16,28"}],
        "remarks": [],
    }
]
PAGE = f"<!doctype html><html><body><main></main>{DATA_ELEMENT}<script>(function(){{}})();</script></body></html>"
FILLED = with_data(PAGE, encoded(DATA)) or ""
CLEAN = FramedRun(
    loaded=True, rendered=True, explored=Exploration(controls=1, pressed=2, settled=True)
)


class FakeRun:
    """The browser's side of a run: shows scripted views, or fails."""

    def __init__(self, *views: str, found: FramedRun = CLEAN, failure: Exception | None = None):
        self._views = views
        self._found = found
        self._failure = failure
        self.documents: list[str] = []
        self.budgets: list[float] = []

    async def __call__(self, document: str, seen: Seen, seconds: float) -> FramedRun:
        self.documents.append(document)
        self.budgets.append(seconds)
        if self._failure is not None:
            raise self._failure
        for view in self._views:
            seen.add(view)
        return self._found


@pytest.fixture(autouse=True)
def _enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "interactive_page_run_check_enabled", True)
    monkeypatch.setattr(settings, "interactive_page_run_check_seconds", 12.0)
    monkeypatch.setattr(settings, "browser_enabled", True)


async def test_the_page_is_run_as_the_chat_frames_it_within_its_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = FakeRun("Nage libre 16,28")
    monkeypatch.setattr(mod, "_run", run)

    verdict = await mod.run_page(FILLED, DATA)

    assert run.documents == [page_frame(FILLED).document]
    assert run.budgets == [12.0]
    assert verdict.ran is True
    assert verdict.defects == ()
    assert (verdict.values, verdict.values_shown) == (2, 2)
    assert verdict.seconds >= 0.0


async def test_what_its_views_do_not_show_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun("Nage libre"))

    verdict = await mod.run_page(FILLED, DATA)

    assert verdict.defects == (PageDefect.MISSING,)
    assert (verdict.values, verdict.values_shown) == (2, 1)


async def test_the_page_is_held_to_what_it_declares(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun("Nage libre"))
    declaring = FILLED.replace(
        "<main>", f'<script type="text/plain" id="{SHOWS_ELEMENT_ID}">{{discipline}}</script><main>'
    )

    verdict = await mod.run_page(declaring, DATA)

    assert verdict.defects == ()
    assert verdict.shows == "fields"
    assert (verdict.values, verdict.values_shown) == (1, 1)


async def test_a_page_built_on_no_data_is_run_all_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    faulty = FramedRun(loaded=True, rendered=True, faults=1, explored=CLEAN.explored)
    monkeypatch.setattr(mod, "_run", FakeRun("Bonjour", found=faulty))

    verdict = await mod.run_page("<!doctype html><html><body><p>Bonjour</p></body></html>", None)

    assert verdict.defects == (PageDefect.PRESS_FAULT,)
    assert verdict.shows == ""


async def test_a_check_switched_off_runs_nothing_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = FakeRun("Nage libre 16,28")
    monkeypatch.setattr(mod, "_run", run)
    monkeypatch.setattr(settings, "interactive_page_run_check_enabled", False)

    verdict = await mod.run_page(FILLED, DATA)

    assert run.documents == []
    assert (verdict.ran, verdict.why_not) == (False, NotRun.DISABLED.value)


async def test_a_deployment_that_switched_its_browser_off_starts_none_for_a_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The run needs the deployment's browser: where the operator said there is none, a
    # page is never the reason one starts.
    run = FakeRun("Nage libre 16,28")
    monkeypatch.setattr(mod, "_run", run)
    monkeypatch.setattr(settings, "browser_enabled", False)

    verdict = await mod.run_page(FILLED, DATA)

    assert run.documents == []
    assert (verdict.ran, verdict.why_not) == (False, NotRun.DISABLED.value)


@pytest.mark.parametrize(
    "failure",
    [
        BrowserRefusal(BrowserRefusalReason.UNHEALTHY),
        TimeoutError(),
        OSError("the browser service published no address"),
        RuntimeError("Target page, context or browser has been closed"),
    ],
)
async def test_a_browser_that_cannot_run_the_page_fails_no_page(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun(failure=failure))

    verdict = await mod.run_page(FILLED, DATA)

    assert (verdict.ran, verdict.why_not) == (False, NotRun.UNAVAILABLE.value)
    assert verdict.needs_repair is False


def test_the_wall_clock_of_a_run_is_its_budget_and_the_grace_to_get_its_place() -> None:
    # ONE figure for the run and for the step that waits for it.
    assert settings.interactive_page_run_wall_seconds == 12.0 + BROWSER_OFFLINE_RUN_GRACE_SECONDS


async def test_a_run_that_outlasts_its_wall_clock_is_given_up_and_fails_no_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Waiting for its place in the worker's browser counts: a page is never held behind
    # its own check longer than its step waits for it.
    async def never(_document: str, _seen: Seen, _seconds: float) -> FramedRun:
        await asyncio.Event().wait()
        return CLEAN

    monkeypatch.setattr(mod, "_run", never)
    monkeypatch.setattr(document_generation_settings, "BROWSER_OFFLINE_RUN_GRACE_SECONDS", 0.0)
    monkeypatch.setattr(settings, "interactive_page_run_check_seconds", 0.05)

    verdict = await asyncio.wait_for(mod.run_page(FILLED, DATA), 5)

    assert (verdict.ran, verdict.why_not) == (False, NotRun.UNAVAILABLE.value)


async def test_a_cancelled_turn_is_not_read_as_a_browser_that_is_away(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun(failure=asyncio.CancelledError()))

    with pytest.raises(asyncio.CancelledError):
        await mod.run_page(FILLED, DATA)


def _runs_timed() -> float:
    return REGISTRY.get_sample_value("interactive_page_run_duration_seconds_count") or 0.0


async def test_the_duration_of_a_run_is_observed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun("Nage libre 16,28"))
    before = _runs_timed()

    await mod.run_page(FILLED, DATA)

    assert _runs_timed() == before + 1


async def test_a_run_that_did_not_happen_has_no_duration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_run", FakeRun(failure=OSError()))
    before = _runs_timed()

    await mod.run_page(FILLED, DATA)

    assert _runs_timed() == before
