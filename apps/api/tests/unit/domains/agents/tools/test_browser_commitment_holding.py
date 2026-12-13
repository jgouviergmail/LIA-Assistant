"""An act that commits is held, never performed; the task hands it up as a draft (ADR-059, Q1).

A click on a form's submit control, Enter in one of its fields, and a field filled with
``submit`` all reach the page through the page tools; when what they send commits, the tool
keeps the act on the session and tells the agent — whether the act was read before it
or the post net stopped what it posted — and the browser task hands one
``browser_commitment`` draft per held act to the confirmation queue.

In a run nobody watches (a routine) there is nobody to hand a card to: the act is refused and
said, nothing is kept, and the task goes on (amendment (k)). The task tells the browser whom
it serves, so that it knows what an act carries of them.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool, StructuredTool
from prometheus_client import REGISTRY

from src.core.config import settings
from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.browser.address_provenance import records_in_reach
from src.domains.agents.orchestration.step_results import PENDING_DRAFTS_KEY, drafts_of
from src.domains.agents.tools import browser_page_tools, browser_tool_support, browser_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import ReactSubAgentResult
from src.infrastructure.browser.commitments import Commitment, CommitmentHeld
from src.infrastructure.browser.stakes import Owner, Stake, address_key
from src.infrastructure.owner_identity import OwnerIdentity
from tests.helpers.runtime_context import make_runtime_context

pytestmark = pytest.mark.unit


def _pending(*, enter: bool, reasons: tuple[Stake, ...] = ("contact",)) -> Commitment:
    return Commitment(
        url="https://shop.example/panier",
        label="Payer la commande",
        method="post",
        action="https://shop.example/commande",
        fields=(("E-mail", "jean@example.test"),),
        enter=enter,
        fingerprint="f" * 64,
        reasons=reasons,
    )


def _held_count(stake: str, outcome: str) -> float:
    """The counter as the registry exports it (0 while that series never fired)."""
    labels = {"stake": stake, "outcome": outcome}
    return REGISTRY.get_sample_value("browser_acts_held_total", labels) or 0.0


def _session(pending: Commitment | None) -> MagicMock:
    session = MagicMock(action_lock=asyncio.Lock(), task_lock=asyncio.Lock(), lost=False)
    session.commitments = []
    session.awaits_an_answer_of = MagicMock(return_value=False)  # no act awaits its person
    session.handed_over = None  # and it handed its page to nobody
    session.sign_in_asked = None  # nor asked LIA to sign in (ADR-419)
    session.commitment = AsyncMock(return_value=pending)
    session.click = AsyncMock()
    session.press_key = AsyncMock()
    session.fill = AsyncMock(return_value=MagicMock(title="Panier"))
    return session


async def _call(tool: BaseTool, arguments: dict[str, Any], session: MagicMock) -> UnifiedToolOutput:
    config = SimpleNamespace(user_id=str(uuid4()), session_id="hold")
    assert isinstance(tool, StructuredTool) and tool.coroutine is not None
    with (
        patch.object(browser_tool_support, "validate_runtime_config", return_value=config),
        patch.object(
            browser_tool_support,
            "get_browser_session",
            AsyncMock(return_value=(MagicMock(), session)),
        ),
    ):
        result = await tool.coroutine(**arguments)
    assert isinstance(result, UnifiedToolOutput)
    return result


@pytest.mark.parametrize(
    "tool,arguments,ref,enter",
    [
        (browser_page_tools.browser_click_tool, {"ref": "e12"}, "e12", False),
        (
            browser_page_tools.browser_fill_tool,
            {"ref": "e7", "value": "jean@example.test", "submit": True},
            "e7",
            True,
        ),
        (browser_page_tools.browser_press_key_tool, {"key": "Enter"}, None, True),
    ],
    ids=["click", "fill-submit", "enter"],
)
async def test_an_act_that_commits_is_held_never_performed(
    tool: BaseTool, arguments: dict[str, Any], ref: str | None, enter: bool
) -> None:
    pending = _pending(enter=enter)
    session = _session(pending)

    result = await _call(tool, arguments, session)

    assert result.success is True
    assert result.message.startswith("Not performed")
    assert session.commitments == [(ref, pending)]
    session.commitment.assert_awaited_once_with(ref, enter=enter)
    session.click.assert_not_awaited()
    session.press_key.assert_not_awaited()


async def test_a_retried_held_act_is_still_one_card() -> None:
    pending = _pending(enter=False)
    session = _session(pending)
    asked = _held_count("contact", "asked")

    for _attempt in range(2):
        await _call(browser_page_tools.browser_click_tool, {"ref": "e12"}, session)

    assert session.commitments == [("e12", pending)]
    assert _held_count("contact", "asked") == asked + 1


@pytest.mark.parametrize(
    ("reasons", "said"),
    [
        (("contact",), "a way to reach or name the person"),
        (("account",), "under the person's account on this site"),
        (("contact", "account"), "a way to reach or name the person and it acts under"),
    ],
)
async def test_the_agent_is_told_why_the_act_waits(reasons: tuple[Stake, ...], said: str) -> None:
    session = _session(_pending(enter=False, reasons=reasons))

    result = await _call(browser_page_tools.browser_click_tool, {"ref": "e12"}, session)

    assert said in result.message
    assert result.structured_data["held_for_confirmation"] is True


async def test_in_a_run_nobody_watches_the_act_is_refused_said_and_nothing_is_kept() -> None:
    """A routine has nobody to hand a card to: no draft may wait, the page stays free."""
    session = _session(_pending(enter=False, reasons=("account",)))
    refused = _held_count("account", "refused_unattended")

    with patch.object(browser_tool_support, "turn_has_nobody_to_ask", return_value=True):
        result = await _call(browser_page_tools.browser_click_tool, {"ref": "e12"}, session)

    assert result.success is True  # the call broke nothing: it was not performed, and says so
    assert result.message.startswith("Not performed")
    assert "nobody to confirm" in result.message and "needs the person" in result.message
    assert result.structured_data["held_for_confirmation"] is False
    assert session.commitments == []  # nothing waits: the task hands up no draft
    session.click.assert_not_awaited()
    assert _held_count("account", "refused_unattended") == refused + 1


async def test_what_the_net_held_in_a_run_nobody_watches_is_refused_the_same() -> None:
    session = _session(None)
    session.click = AsyncMock(side_effect=CommitmentHeld("e12", _pending(enter=False)))

    with patch.object(browser_tool_support, "turn_has_nobody_to_ask", return_value=True):
        result = await _call(browser_page_tools.browser_click_tool, {"ref": "e12"}, session)

    assert "nobody to confirm" in result.message
    assert session.commitments == []


async def test_a_form_the_net_held_during_the_act_waits_for_the_person() -> None:
    """The act detector saw nothing; the post net stopped what the click posted."""
    pending = _pending(enter=False)
    session = _session(None)
    session.click = AsyncMock(side_effect=CommitmentHeld("e12", pending))

    result = await _call(browser_page_tools.browser_click_tool, {"ref": "e12"}, session)

    assert result.success is True
    assert result.message.startswith("Not performed")
    assert session.commitments == [("e12", pending)]


async def test_the_task_hands_up_one_draft_per_held_act() -> None:
    session = _session(None)
    session.commitments = [("e12", _pending(enter=False))]
    session.where = AsyncMock(return_value=("https://shop.example/panier", "Panier"))
    pool = MagicMock(update_session_redis=AsyncMock())
    answered = ReactSubAgentResult(final_message="Cart ready; payment awaits.", messages=[])
    runner = MagicMock(run=AsyncMock(return_value=answered))
    config = SimpleNamespace(user_id=str(uuid4()), session_id="thread-1")
    task = browser_tools.browser_task_tool
    assert isinstance(task, StructuredTool) and task.coroutine is not None
    with (
        patch.object(browser_tools, "validate_runtime_config", return_value=config),
        patch.object(browser_tools, "get_browser_session", AsyncMock(return_value=(pool, session))),
        patch.object(browser_tools, "get_effective_context_window_for_slot", return_value=200_000),
        patch("src.domains.agents.tools.react_runner.ReactSubAgentRunner", return_value=runner),
    ):
        output = await task.coroutine(task="Pay the cart")

    assert isinstance(output, UnifiedToolOutput)
    assert output.tool_metadata["requires_confirmation"] is True
    (draft,) = output.tool_metadata[PENDING_DRAFTS_KEY]
    assert draft["draft_type"] == "browser_commitment"
    assert draft["draft_content"]["label"] == "Payer la commande"
    assert draft["draft_content"]["site"] == "shop.example"
    assert draft["draft_id"] in output.registry_updates
    assert session.commitments == []  # handed up: the confirmed act may run on the page
    session.await_person.assert_called_once_with(
        settings.browser_commitment_hold_seconds, asked_by=None
    )
    assert draft["draft_content"]["reasons"] == ["contact"]
    # Both modes read it through the one reader: the pipeline's queue and ReAct's dispatch.
    assert [entry["draft_id"] for entry in drafts_of(output, "browser_task_tool", None)] == [
        draft["draft_id"]
    ]


@pytest.mark.parametrize("stake", get_args(Stake))
def test_every_stake_has_its_words_for_the_agent_and_on_the_card_in_six_languages(
    stake: Stake,
) -> None:
    assert browser_tool_support._STAKE_WORDS[stake]
    for language in SUPPORTED_LANGUAGES:
        assert get_draft_preview_labels(language)[f"commits_{stake}"]


def test_the_task_tells_the_browser_whom_it_serves_and_where_their_records_sent_it() -> None:
    """Their name, where their numbers are read, and the link their mail gave: nothing more."""
    link = "https://lists.example.org/confirm?token=9f2c"
    identity = OwnerIdentity.build(
        full_name="Ada Lovelace",
        login_email="ada@example.org",
        account_addresses=(),
        phone_number="+442079460958",
        phone_verified=True,
    )
    context = make_runtime_context(
        user_id=uuid4(),
        thread_id="thread-1",
        timezone="Europe/Paris",
        owner_identity=identity,
        user_message="Confirm my subscription to the list.",
    )
    runtime = SimpleNamespace(context=context)
    mail = {"type": "EMAIL", "payload": {"body": f"Confirm here: {link}"}}

    with records_in_reach({"mail": mail}):
        owner, private = browser_tools._served(runtime, f"Open {link} and confirm.")  # type: ignore[arg-type]

    assert owner == Owner(names=("Ada Lovelace",), regions=("GB", "FR"))
    assert private == {address_key(link)}


def test_a_run_with_no_context_serves_nobody_in_particular() -> None:
    assert browser_tools._served(None, "Open https://example.org/") == (Owner(), frozenset())
