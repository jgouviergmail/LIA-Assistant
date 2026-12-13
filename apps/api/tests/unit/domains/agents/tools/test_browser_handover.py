"""A page handed to the person is a PAUSE of its task (ADR-403, ADR-059 amendment (k)).

The browsing task that meets a sign-in or a human check hands the page over and ASKS: its
call returns ONE draft — the card of the waiting request — and states its record. The person
answers by taking the page and giving it back; the same call then goes on, told what
happened. Nothing of LIA's happens meanwhile: the draft's executor ends the request and
releases the page, no effect is claimed for it, and the page's address never leaves the
browser.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import asdict
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool
from redis.exceptions import RedisError

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.external_content import EXTERNAL_CONTENT_CLOSE_TAG
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.browser import takeover
from src.domains.agents.drafts.models import DraftType, is_persons_own_act
from src.domains.agents.effects import runtime as gate_runtime
from src.domains.agents.orchestration.step_results import PENDING_DRAFTS_KEY
from src.domains.agents.services.hitl.action_requests import draft_available_actions
from src.domains.agents.tools import browser_handover, browser_tools
from src.domains.agents.tools.browser_journey import cut_short, restated, task_told
from src.domains.agents.tools.call_resume import (
    CallResume,
    Round,
    SettledAct,
    call_report_of,
    stopped_notice,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import ReactSubAgentResult, SubAgentOutcome
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import open_guard
from tests.helpers.draft_executors import real_draft_executors
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.unit

_TASK = "Read my last order on the shop"
_REPORT = "The shop asks for a sign-in before it shows the orders."
_REQUEST = takeover.TakeoverRequest(
    takeover_id="t-1",
    user_id=str(uuid4()),
    runtime_id=str(uuid4()),
    site="shop.example",
    reason="sign_in",
    expires_at="2999-01-01T00:00:00+00:00",
)
_CARD = _REQUEST.to_card()
_JOURNEY = dict(parse_prompt_sections(read_prompt_file("browser_journey_lines"), 2))
_NOTICE = dict(parse_prompt_sections(read_prompt_file("call_resume_lines"), 2))


def _hands(outcome: str) -> SettledAct:
    return SettledAct("browser_takeover", _CARD, outcome, {})  # type: ignore[arg-type]


def _record(outcome: str) -> CallResume:
    return CallResume({"task": _TASK}, (Round(_REPORT, (_hands(outcome),)),))


def _page() -> MagicMock:
    """The discussion's browser session as the task finds it: nothing held, nothing handed."""
    session = MagicMock(action_lock=asyncio.Lock(), task_lock=asyncio.Lock(), lost=False)
    session.commitments = []
    session.handed_over = None
    session.sign_in_asked = None  # and asked LIA to sign in nowhere (ADR-419)
    session.awaits_an_answer_of = MagicMock(return_value=False)
    session.where = AsyncMock(return_value=("https://shop.example/login?next=/orders", "Sign in"))
    return session


async def _run(
    handed: str | None,
    *,
    found: takeover.TakeoverRequest | None = _REQUEST,
    outcome: SubAgentOutcome = SubAgentOutcome.ANSWERED,
    session: MagicMock | None = None,
    held: list[Any] | None = None,
    raises: BaseException | None = None,
) -> Any:
    """One invocation of the task whose sub-loop handed the page over (or not).

    ``held`` is what the page tools left for the person's confirmation; ``raises`` ends the
    sub-loop on an error (or a cancellation) once the page tools have left their mark.
    """
    session = session if session is not None else _page()

    async def loop(**_: Any) -> ReactSubAgentResult:
        session.handed_over = handed  # what the page tool leaves on the session
        session.commitments = list(held or [])
        if raises is not None:
            raise raises
        return ReactSubAgentResult(final_message=_REPORT, messages=[], outcome=outcome)

    runner = MagicMock(run=AsyncMock(side_effect=loop))
    config = SimpleNamespace(user_id=str(uuid4()), session_id="thread-1")
    task = browser_tools.browser_task_tool
    assert isinstance(task, StructuredTool) and task.coroutine is not None
    with (
        patch.object(browser_tools, "validate_runtime_config", return_value=config),
        patch.object(
            browser_tools,
            "get_browser_session",
            AsyncMock(return_value=(MagicMock(update_session_redis=AsyncMock()), session)),
        ),
        patch.object(browser_tools, "get_effective_context_window_for_slot", return_value=200_000),
        patch.object(browser_tools, "_run_of", return_value="run-1"),
        patch.object(browser_tools, "request_of", AsyncMock(return_value=found)),
        patch.object(browser_tools, "close_request", AsyncMock()) as closed,
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner", return_value=runner),
    ):
        output = await task.coroutine(task=_TASK)
    assert isinstance(output, UnifiedToolOutput)
    session.closed_request = closed
    return output, session


class TestTheTaskAsksWhenItHandedThePageOver:
    async def test_it_returns_one_draft_that_is_the_waiting_card_and_states_its_record(
        self,
    ) -> None:
        output, session = await _run("t-1")

        (draft,) = output.tool_metadata[PENDING_DRAFTS_KEY]
        assert draft["draft_type"] == DraftType.BROWSER_TAKEOVER.value
        assert draft["draft_content"] == _CARD, "the site and why — never the page's address"
        stated = call_report_of(output)
        assert stated is not None
        assert CallResume.from_state(stated) == CallResume({"task": _TASK}, (Round(_REPORT),))
        assert session.handed_over is None, "handed up with the task: the next one starts clean"

    async def test_the_page_waits_for_the_person_under_the_run_that_asked(self) -> None:
        _output, session = await _run("t-1")

        session.await_person.assert_called_once_with(
            settings.browser_takeover_seconds, asked_by="run-1"
        )

    async def test_the_address_of_the_page_reaches_no_card(self) -> None:
        output, _session = await _run("t-1")

        (draft,) = output.tool_metadata[PENDING_DRAFTS_KEY]
        assert "login" not in str(draft["draft_content"]) and "next=" not in str(draft)

    async def test_a_request_that_ended_meanwhile_asks_nothing_and_leaves_no_wait(self) -> None:
        """The page waited its time, or the request was lost: the answer stands alone."""
        output, session = await _run("t-1", found=None)

        assert call_report_of(output) is None
        assert not (output.tool_metadata or {}).get("requires_confirmation")
        session.await_person.assert_called_once_with(0, asked_by="run-1")

    async def test_a_task_that_handed_nothing_ends_with_its_answer_and_leaves_no_wait(
        self,
    ) -> None:
        output, session = await _run(None)

        assert call_report_of(output) is None
        session.await_person.assert_called_once_with(0, asked_by="run-1")
        session.closed_request.assert_not_awaited()

    async def test_a_run_that_ended_without_an_answer_shows_no_card_so_nothing_waits(self) -> None:
        """A handed page nobody will be shown: its request ends, the page is released."""
        output, session = await _run("t-1", outcome=SubAgentOutcome.ERROR)

        assert output.success is False and call_report_of(output) is None
        session.closed_request.assert_awaited_once_with("t-1")
        session.await_person.assert_called_once_with(0, asked_by="run-1")


class TestATaskThatEndsWithNothingToShowLeavesNothingWaiting:
    """Raised or cancelled, the task hands no card up: nobody could ever answer one."""

    async def test_a_sub_loop_that_fails_after_handing_the_page_over_releases_it(self) -> None:
        output, session = await _run("t-1", raises=RuntimeError("the model call failed"))

        assert output.success is False
        assert session.handed_over is None, "the page is nobody's: the next task acts on it"
        session.await_person.assert_called_once_with(0)

    async def test_a_sub_loop_that_fails_after_holding_an_act_drops_it(self) -> None:
        output, session = await _run(None, held=[("e3", MagicMock())], raises=RuntimeError("x"))

        assert output.success is False
        assert session.commitments == [], "no card will ever show it"
        session.await_person.assert_called_once_with(0)

    async def test_a_cancelled_task_releases_its_page_and_stays_cancelled(self) -> None:
        """The person stopped the turn: nothing is awaited on the way out."""
        session = _page()

        with pytest.raises(asyncio.CancelledError):
            await _run("t-1", session=session, raises=asyncio.CancelledError())

        assert session.handed_over is None and session.commitments == []
        session.await_person.assert_called_once_with(0)


def test_a_new_task_starts_on_a_page_nobody_holds() -> None:
    """A task that ended badly must not leave the page handed over for ever."""
    page = BrowserSession(browser_scope("owner"), MagicMock(), MagicMock(), open_guard())
    page.handed_over = "t-left-behind"

    page.begin_task(view_budget_tokens=1_000)

    assert page.handed_over is None


class TestWhatTheResumedPartIsTold:
    def test_the_task_says_the_person_held_the_page_and_gave_it_back(self) -> None:
        told = task_told(_record("done"), _TASK)

        assert told.startswith(_JOURNEY["resume_task_hands"].format(task=_TASK))
        assert _JOURNEY["resume_task"].format(task=_TASK) not in told, "no act was confirmed"
        assert _REPORT in told
        assert _JOURNEY["resume_hands"].format(site="shop.example") in told

    def test_its_answer_follows_what_the_earlier_part_found(self) -> None:
        answer = restated(_record("done"), "Your last order: a blue notebook.")

        assert answer.index(_REPORT) < answer.index(_JOURNEY["part_after_hands"])
        assert answer.endswith("Your last order: a blue notebook.")
        assert _JOURNEY["part_after"] not in answer

    def test_a_part_cut_short_still_says_the_person_did_their_part(self) -> None:
        said = cut_short(_record("done"))

        assert _JOURNEY["resumed_cut_hands"] in said and _JOURNEY["resumed_cut"] not in said


class TestACallThePersonDidNotTake:
    @pytest.mark.parametrize("outcome", ["refused", "failed"])
    def test_it_says_so_after_what_it_had_found_and_never_speaks_of_an_act(
        self, outcome: str
    ) -> None:
        notice = stopped_notice(_record(outcome))

        assert notice.endswith(_NOTICE["not_taken"])
        assert notice.index(_REPORT) < notice.index(EXTERNAL_CONTENT_CLOSE_TAG)
        assert _NOTICE["refused"] not in notice and _NOTICE["failed"] not in notice

    def test_a_page_given_back_earlier_is_told_as_the_persons_own_doing(self) -> None:
        later = SettledAct("browser_commitment", {"label": "Pay"}, "refused", {})
        record = CallResume(
            {"task": _TASK},
            (Round(_REPORT, (_hands("done"),)), Round("The payment form awaits.", (later,))),
        )

        notice = stopped_notice(record)

        assert _NOTICE["handed_back"] in notice and _NOTICE["performed"] not in notice
        assert notice.endswith(_NOTICE["refused"])


def _held_page(context: Any) -> tuple[BrowserPool, BrowserSession]:
    page = BrowserSession(browser_scope("owner"), MagicMock(), MagicMock(), open_guard())
    page.await_person(60, asked_by="run-1")
    pool = BrowserPool()
    pool._sessions[BrowserScope(context.user_id, context.runtime_id)] = page
    return pool, page


class _SpyLedger:
    """Every claim the gate makes, by its key."""

    def __init__(self) -> None:
        self.keys: list[str] = []

    async def claim(self, request: Any) -> Any:
        self.keys.append(request.idempotency_key)
        return gate_runtime.ClaimTicket(
            effect_id=uuid.uuid4(), claim_token=uuid.uuid4(), served_result=None
        )

    async def close(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def abandon(self, *args: Any, **kwargs: Any) -> None:
        return None

    async def refuse(self, *args: Any, **kwargs: Any) -> None:
        return None


class TestTheAnswerPerformsNoActOfLias:
    @pytest.fixture(autouse=True)
    def _the_real_registration(self) -> Iterator[None]:
        """The executors as the product registers them, whatever an earlier test installed."""
        with real_draft_executors():
            yield

    async def _decide(
        self, action: str, ledger: _SpyLedger, *, given_back: bool = True, store: Any = None
    ) -> tuple[Any, BrowserSession, Any]:
        """Decide the card.

        ``given_back`` is what the live view recorded (the server's own attestation); with
        ``store``, the request is read and ended through its real doors instead.
        """
        from src.domains.agents.services.draft_executor import execute_draft_if_confirmed

        context = make_runtime_context(
            user_id=uuid4(), thread_id="t", runtime_id=uuid4(), deps=object()
        )
        pool, page = _held_page(context)
        closed = AsyncMock()
        if store is None:
            doors = [
                patch.object(browser_handover, "close_request", closed),
                patch.object(takeover, "given_back", AsyncMock(return_value=given_back)),
            ]
        else:
            doors = [patch.object(takeover, "get_redis_cache", AsyncMock(return_value=store))]
        decision = {
            "action": action,
            "draft_id": "d1",
            "draft_type": "browser_takeover",
            "draft_content": dict(_CARD),
        }
        with ExitStack() as stack:
            stack.enter_context(installed_runtime_context(context))
            stack.enter_context(patch.object(gate_runtime, "_LEDGER", ledger))
            stack.enter_context(
                patch("src.infrastructure.browser.pool.running_browser_pool", return_value=pool)
            )
            for door in doors:
                stack.enter_context(door)
            result = await execute_draft_if_confirmed(decision, {}, "run-1", "en")
        return result, page, closed

    async def test_given_back_the_request_ends_the_page_is_released_and_nothing_is_claimed(
        self,
    ) -> None:
        ledger = _SpyLedger()

        result, page, closed = await self._decide("confirm", ledger)

        assert result is not None and result.success is True and result.action == "confirm"
        closed.assert_awaited_once_with("t-1")
        assert not page.awaits_an_answer_of("run-1")
        assert ledger.keys == [], "the person acted with their own hands: no effect is LIA's"

    async def test_a_yes_that_no_live_view_backs_is_not_the_page_given_back(self) -> None:
        """Typed or spoken, « yes » attests nothing: the task is never told the person acted."""
        ledger = _SpyLedger()

        result, page, closed = await self._decide("confirm", ledger, given_back=False)

        assert result is not None and result.success is False and result.action == "confirm"
        closed.assert_awaited_once_with("t-1")
        assert not page.awaits_an_answer_of("run-1"), "nobody comes back to this page"
        assert ledger.keys == []

    async def test_declined_the_request_ends_and_the_page_is_released_too(self) -> None:
        ledger = _SpyLedger()

        result, page, closed = await self._decide("cancel", ledger)

        assert result is not None and result.action == "cancel"
        closed.assert_awaited_once_with("t-1")
        assert not page.awaits_an_answer_of("run-1")
        assert ledger.keys == []

    @pytest.mark.parametrize("action", ["confirm", "cancel"])
    async def test_a_record_that_cannot_be_ended_undoes_nothing_the_person_did(
        self, action: str
    ) -> None:
        """Ending the record is housekeeping: it expires by itself, their answer stands."""
        attested = json.dumps({**asdict(_REQUEST), "given_back": True})
        store = MagicMock(
            get=AsyncMock(return_value=attested),
            delete=AsyncMock(side_effect=RedisError("the store is away")),
        )

        result, page, _closed = await self._decide(action, _SpyLedger(), store=store)

        assert result is not None and result.success is True and result.action == action
        store.delete.assert_awaited_once_with("browser:takeover:t-1")
        assert not page.awaits_an_answer_of("run-1"), "the page is released whatever Redis says"

    def test_the_exemption_is_declared_once_and_closed(self) -> None:
        from src.domains.agents.services.draft_executor_types import (
            EXECUTORS_OF_THE_PERSONS_OWN_ACT,
            UNGATED_EXECUTORS,
        )

        assert EXECUTORS_OF_THE_PERSONS_OWN_ACT == frozenset({"browser_takeover"})
        assert UNGATED_EXECUTORS == frozenset({"tool_call", "browser_takeover"})
        assert is_persons_own_act("browser_takeover") and is_persons_own_act(
            DraftType.BROWSER_TAKEOVER
        )
        assert not is_persons_own_act("browser_commitment") and not is_persons_own_act(None)


class TestTheCardOffersOnlyWhatMakesSense:
    def test_a_handed_page_is_taken_from_its_card_or_declined(self) -> None:
        assert draft_available_actions("browser_takeover", dict(_CARD)) == [
            {"action": "cancel", "label": "cancel", "style": "secondary"}
        ]

    def test_an_act_of_the_browser_is_confirmed_or_cancelled_never_edited(self) -> None:
        """Nothing of such a draft is editable: « edit » only bought a model call."""
        actions = draft_available_actions("browser_commitment", {})

        assert [action["action"] for action in actions] == ["confirm", "cancel"]

    @pytest.mark.parametrize("language", ["fr", "en", "es", "de", "it", "zh-CN"])
    def test_asked_without_a_model_the_question_still_says_who_acts(self, language: str) -> None:
        """The generic fallback says « I prepared an action … confirm, edit or cancel »: none is true."""
        from src.core.i18n_drafts import get_draft_preview_labels
        from src.core.i18n_hitl import HitlMessages, HitlMessageType
        from src.domains.agents.services.hitl.interactions.draft_critique import (
            DraftCritiqueInteraction,
        )

        question = DraftCritiqueInteraction._fallback_question("browser_takeover", language)

        assert question == get_draft_preview_labels(language)["browser_takeover_question"]
        assert question != HitlMessages.get_fallback(HitlMessageType.DRAFT_CRITIQUE, language)

    def test_every_other_draft_keeps_its_three_answers(self) -> None:
        actions = draft_available_actions("email", {})

        assert [action["action"] for action in actions] == ["confirm", "edit", "cancel"]
