"""The page an act stands on waits for its person: nothing else drives it (ADR-059 (k)).

A browsing task that holds an act hands it up with the page as the person is shown it. A
second task of the same run, started before they answered — the next item of a lot, a step
the plan did not order — would navigate that one page elsewhere, and the act they then
confirm would no longer be there to send. Such a task does not start, and says so. The wait
ends with the person's answer, whichever it is: the confirmed act's executor ends it, and a
refusal releases the page through the door every decided draft takes.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.domains.agents.tools import browser_commitments, browser_tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import ReactSubAgentResult
from src.infrastructure.browser.commitments import Commitment
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import open_guard
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.unit


def _page() -> BrowserSession:
    """A session of the product, its browser replaced by doubles: only its waiting is read."""
    return BrowserSession(browser_scope("owner"), MagicMock(), MagicMock(), open_guard())


class TestThePageKnowsWhoseAnswerItAwaits:
    def test_a_task_of_the_run_that_asked_finds_the_page_waiting(self) -> None:
        page = _page()

        page.await_person(60, asked_by="run-1")

        assert page.awaits_an_answer_of("run-1")
        assert not page.awaits_an_answer_of("run-2"), "a new request abandons the old card"
        assert not page.awaits_an_answer_of(None), "nobody to name: nothing is refused"

    def test_the_answer_ends_the_wait(self) -> None:
        page = _page()
        page.await_person(60, asked_by="run-1")

        page.await_person(0)

        assert not page.awaits_an_answer_of("run-1") and page.awaiting_run is None

    def test_a_wait_that_expired_holds_nothing(self) -> None:
        page = _page()
        page.await_person(60, asked_by="run-1")
        page.awaiting_until = time.monotonic() - 1

        assert not page.awaits_an_answer_of("run-1")

    def test_a_run_nobody_named_is_no_run(self) -> None:
        """Two calls that name no run are not « the same run »: neither refuses the other."""
        page = _page()

        page.await_person(60, asked_by=browser_tools._run_of(SimpleNamespace(config={})))  # type: ignore[arg-type]

        assert browser_tools._run_of(SimpleNamespace(config={})) is None  # type: ignore[arg-type]
        assert page.awaiting_run is None
        assert not page.awaits_an_answer_of("") and not page.awaits_an_answer_of(None)

    def test_a_wait_nobody_asked_for_an_act_refuses_no_task(self) -> None:
        """The person driving the page themself (a takeover) is another wait."""
        page = _page()

        page.await_person(60)

        assert not page.awaits_an_answer_of("run-1")


def _commitment() -> Commitment:
    return Commitment(
        url="https://shop.example/panier",
        label="Commander",
        method="post",
        action="https://shop.example/commande",
        fields=(("E-mail", "jean@example.test"),),
        enter=False,
        fingerprint="b" * 64,
        reasons=("contact",),
    )


async def _task(session: MagicMock, runner: MagicMock) -> UnifiedToolOutput:
    pool = MagicMock(update_session_redis=AsyncMock())
    config = SimpleNamespace(user_id=str(uuid4()), session_id="thread-1")
    task = browser_tools.browser_task_tool
    assert isinstance(task, StructuredTool) and task.coroutine is not None
    with (
        patch.object(browser_tools, "validate_runtime_config", return_value=config),
        patch.object(browser_tools, "get_browser_session", AsyncMock(return_value=(pool, session))),
        patch.object(browser_tools, "get_effective_context_window_for_slot", return_value=200_000),
        patch.object(browser_tools, "_run_of", return_value="run-1"),
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner", return_value=runner),
    ):
        output = await task.coroutine(task="Order the notebook")
    assert isinstance(output, UnifiedToolOutput)
    return output


def _session(*, waiting: bool) -> MagicMock:
    session = MagicMock(action_lock=asyncio.Lock(), task_lock=asyncio.Lock(), lost=False)
    session.commitments = []
    session.handed_over = None
    session.where = AsyncMock(return_value=("https://shop.example/panier", "Panier"))
    session.awaits_an_answer_of = MagicMock(return_value=waiting)
    return session


def _runner() -> MagicMock:
    answered = ReactSubAgentResult(final_message="Cart ready.", messages=[])
    return MagicMock(run=AsyncMock(return_value=answered))


class TestATaskOfTheSameRunDoesNotStartOnAWaitingPage:
    async def test_it_does_not_start_and_says_why(self) -> None:
        session, runner = _session(waiting=True), _runner()

        output = await _task(session, runner)

        runner.run.assert_not_awaited()
        session.begin_task.assert_not_called()
        session.awaits_an_answer_of.assert_called_once_with("run-1")
        assert output.success is False and output.error_code == ToolErrorCode.CONFLICT.value
        assert "No other browsing task starts in this turn" in output.message
        assert "new message" in output.message, "what was not done can be asked again, later"

    async def test_a_page_that_waits_for_nobody_is_browsed(self) -> None:
        session, runner = _session(waiting=False), _runner()

        output = await _task(session, runner)

        runner.run.assert_awaited_once()
        assert output.success is True

    async def test_the_act_it_hands_up_names_the_run_that_asked(self) -> None:
        session, runner = _session(waiting=False), _runner()
        session.commitments = [("e12", _commitment())]

        await _task(session, runner)

        session.await_person.assert_called_once_with(
            settings.browser_commitment_hold_seconds, asked_by="run-1"
        )


class TestARefusalReleasesThePage:
    """The executor ends the wait of an act that ran; a refusal ends it too."""

    _CONTENT = {"url": "https://shop.example/panier", "label": "Commander"}

    async def test_the_page_waits_no_more_once_the_person_declined(self) -> None:
        context = make_runtime_context(user_id=uuid4(), thread_id="t", runtime_id=uuid4())
        assert context.runtime_id is not None
        scope = BrowserScope(context.user_id, context.runtime_id)
        page = _page()
        page.await_person(60, asked_by="run-1")
        pool = BrowserPool()
        pool._sessions[scope] = page
        with (
            installed_runtime_context(context),
            patch("src.infrastructure.browser.pool.running_browser_pool", return_value=pool),
        ):
            await browser_commitments.release_browser_commitment_draft(dict(self._CONTENT))

        assert not page.awaits_an_answer_of("run-1") and page.awaiting_until == 0

    async def test_through_the_door_every_decided_draft_takes(self) -> None:
        """The wiring, whole: the refusal reaches the page through the drafts' own door."""
        from src.domains.agents.services.draft_executor import execute_draft_if_confirmed

        context = make_runtime_context(user_id=uuid4(), thread_id="t", runtime_id=uuid4())
        assert context.runtime_id is not None
        page = _page()
        page.await_person(60, asked_by="run-1")
        pool = BrowserPool()
        pool._sessions[BrowserScope(context.user_id, context.runtime_id)] = page
        refusal = {
            "action": "cancel",
            "draft_id": "d1",
            "draft_type": "browser_commitment",
            "draft_content": dict(self._CONTENT),
        }
        with (
            installed_runtime_context(context),
            patch("src.infrastructure.browser.pool.running_browser_pool", return_value=pool),
        ):
            result = await execute_draft_if_confirmed(refusal, {}, "run-1", "en")

        assert result is not None and result.action == "cancel"
        assert not page.awaits_an_answer_of("run-1")

    async def test_a_worker_that_holds_no_session_opens_none(self) -> None:
        """The answer may come to another worker: nothing is opened to tell it nothing."""
        context = make_runtime_context(user_id=uuid4(), thread_id="t", runtime_id=uuid4())
        pool = BrowserPool()
        with (
            installed_runtime_context(context),
            patch("src.infrastructure.browser.pool.running_browser_pool", return_value=pool),
            patch.object(pool, "acquire_session", AsyncMock(side_effect=AssertionError("opened"))),
        ):
            await browser_commitments.release_browser_commitment_draft(dict(self._CONTENT))

        assert pool._sessions == {}

    async def test_a_worker_that_never_browsed_starts_no_browser(self) -> None:
        from src.infrastructure.browser import pool as pool_module

        context = make_runtime_context(user_id=uuid4(), thread_id="t", runtime_id=uuid4())
        with (
            installed_runtime_context(context),
            patch.object(pool_module, "_browser_pool", None),
            patch.object(
                pool_module, "get_browser_pool", AsyncMock(side_effect=AssertionError("started"))
            ),
        ):
            assert pool_module.running_browser_pool() is None
            await browser_commitments.release_browser_commitment_draft(dict(self._CONTENT))

            assert pool_module._browser_pool is None


def test_the_draft_of_an_act_carries_nothing_that_changes_between_two_runs() -> None:
    """Its content is its identity where an approval is matched again (``drafts_digest``)."""
    from src.domains.agents.effects.digest import drafts_digest

    first, _ = browser_commitments.drafts_for([("e12", _commitment())], "fr")
    again, _ = browser_commitments.drafts_for([("e12", _commitment())], "fr")

    assert drafts_digest([first[0]["draft_content"]]) == drafts_digest([again[0]["draft_content"]])
