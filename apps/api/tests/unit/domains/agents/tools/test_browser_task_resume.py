"""A browsing task goes on once the person answered the act it held (ADR-059 amendment (k)).

The task that held an act states its call's record beside its draft. Invoked again once that
act was confirmed and performed, it goes on from the page the act led to, and its answer
restates what the earlier part found. An act refused or failed never reaches it: the engine
tells that itself and invokes nothing (``call_resume``). What a part reported quotes third
parties' pages: wherever it is handed on, it is data.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import StructuredTool

from src.core.external_content import EXTERNAL_CONTENT_CLOSE_TAG, EXTERNAL_CONTENT_OPEN_TAG
from src.domains.agents.orchestration.step_results import PENDING_DRAFTS_KEY
from src.domains.agents.tools import browser_tools
from src.domains.agents.tools.call_resume import (
    CallResume,
    Round,
    SettledAct,
    call_report_of,
    resumed_calls,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import ReactSubAgentResult, SubAgentOutcome
from src.infrastructure.browser.commitments import Commitment

pytestmark = pytest.mark.unit

_TASK = "Order the blue notebook and tell me when it ships"
_CART = "Cart ready: one blue notebook, 12 EUR. The order form awaits the person."
_ACT = {"site": "shop.example", "label": "Commander", "url": "https://shop.example/panier"}


def _act(outcome: str) -> SettledAct:
    reached = {"url": "https://shop.example/paiement", "title": "Paiement"}
    return SettledAct("browser_commitment", _ACT, outcome, reached if outcome == "done" else {})  # type: ignore[arg-type]


def _record(outcome: str) -> CallResume:
    return CallResume({"task": _TASK}, (Round(_CART, (_act(outcome),)),))


def _commitment() -> Commitment:
    return Commitment(
        url="https://shop.example/paiement",
        label="Payer",
        method="post",
        action="https://shop.example/payer",
        fields=(("E-mail", "jean@example.test"),),
        enter=False,
        fingerprint="a" * 64,
        reasons=("account",),
    )


async def _run(
    final: str,
    *,
    held: list[tuple[str | None, Commitment]] | None = None,
    outcome: SubAgentOutcome = SubAgentOutcome.ANSWERED,
) -> tuple[UnifiedToolOutput, MagicMock, MagicMock]:
    """One invocation of the task, its browser and its sub-loop replaced by doubles."""
    session = MagicMock(action_lock=asyncio.Lock(), task_lock=asyncio.Lock(), lost=False)
    session.commitments = list(held or [])
    session.awaits_an_answer_of = MagicMock(return_value=False)  # no act awaits its person
    session.handed_over = None  # and it handed its page to nobody
    session.sign_in_asked = None  # nor asked LIA to sign in (ADR-419)
    session.where = AsyncMock(return_value=("https://shop.example/merci", "Merci"))
    pool = MagicMock(update_session_redis=AsyncMock())
    runner = MagicMock(
        run=AsyncMock(
            return_value=ReactSubAgentResult(final_message=final, messages=[], outcome=outcome)
        )
    )
    config = SimpleNamespace(user_id=str(uuid4()), session_id="thread-1")
    task = browser_tools.browser_task_tool
    assert isinstance(task, StructuredTool) and task.coroutine is not None
    with (
        patch.object(browser_tools, "validate_runtime_config", return_value=config),
        patch.object(browser_tools, "get_browser_session", AsyncMock(return_value=(pool, session))),
        patch.object(browser_tools, "get_effective_context_window_for_slot", return_value=200_000),
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner", return_value=runner),
    ):
        output = await task.coroutine(task=_TASK)
    assert isinstance(output, UnifiedToolOutput)
    return output, runner, session


async def test_a_task_that_holds_an_act_states_its_calls_record() -> None:
    output, _runner, _session = await _run(_CART, held=[("e12", _commitment())])

    stated = call_report_of(output)

    assert stated is not None
    assert CallResume.from_state(stated) == CallResume({"task": _TASK}, (Round(_CART),))
    assert len(output.tool_metadata[PENDING_DRAFTS_KEY]) == 1


async def test_a_task_that_holds_nothing_ends_with_its_answer() -> None:
    output, _runner, _session = await _run("Three notebooks found.")

    assert call_report_of(output) is None
    assert not (output.tool_metadata or {}).get("requires_confirmation")


async def test_resumed_once_the_act_ran_it_goes_on_and_restates_what_it_found() -> None:
    with resumed_calls([_record("done")]):
        output, runner, session = await _run("Order placed: it ships on Monday.")

    told: str = runner.run.await_args.kwargs["task"]
    assert _TASK in told, "the part that goes on knows what was asked"
    assert _CART in told and "Commander" in told, "and what was found and confirmed before it"
    assert "https://shop.example/paiement" in told, "and where the confirmed act led"
    assert told.index(EXTERNAL_CONTENT_OPEN_TAG) < told.index(
        _CART
    ), "a page's words reach it as data"
    session.begin_task.assert_called_once()
    content: str = output.structured_data["content"]
    assert content.index(_CART) < content.index("Commander") < content.index("Order placed")
    assert content.index("before the person answered") < content.index(_CART), "each part is dated"
    assert call_report_of(output) is None, "nothing more is asked: the call ends"
    # What LIA states of the journey comes after the page's words, never inside them.
    closing = output.message.rsplit(EXTERNAL_CONTENT_CLOSE_TAG, 1)[1]
    assert "No other browsing task runs in this turn" in closing


async def test_a_resumed_part_that_holds_another_act_carries_every_round() -> None:
    with resumed_calls([_record("done")]):
        output, _runner, _session = await _run(
            "Payment page reached.", held=[("e30", _commitment())]
        )

    stated = call_report_of(output)
    assert "No other browsing task" not in output.message, "the journey is not over: it asks"

    assert stated is not None
    assert CallResume.from_state(stated) == CallResume(
        {"task": _TASK}, (Round(_CART, (_act("done"),)), Round("Payment page reached."))
    )


async def test_a_part_that_went_on_and_failed_still_says_the_act_ran_and_what_was_found() -> None:
    with resumed_calls([_record("done")]):
        output, _runner, _session = await _run("", outcome=SubAgentOutcome.ERROR)

    assert output.success is False
    assert "the act the person confirmed WAS performed" in output.message
    assert _CART in output.message and "https://shop.example/paiement" in output.message
    assert output.message.index(EXTERNAL_CONTENT_OPEN_TAG) < output.message.index(_CART)


async def test_a_record_of_another_task_changes_nothing() -> None:
    other = CallResume({"task": "Read the news"}, (Round("Front page read.", (_act("done"),)),))

    with resumed_calls([other]):
        output, runner, _session = await _run("Three notebooks found.")

    assert runner.run.await_args.kwargs["task"] == _TASK
    assert output.structured_data["content"] == "Three notebooks found."
