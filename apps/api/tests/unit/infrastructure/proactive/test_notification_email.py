"""A notification, sent as an e-mail from LIA's own mailbox (spec 2026-12-23).

One door for every delivery chain: the notification's words leave as an e-mail a mail
client renders — its cards stay in the app —, under its title, with what its run cost
when it has one. The door never raises: an e-mail that did not leave is said, and the
notification keeps its other channels.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.constants import ASSISTANT_NAME, LIA_MAILBOX_NOTIFICATION_SUBJECT_MAX_CHARS
from src.core.llm_usage import LLMBillingRecord, LLMUsage
from src.domains.lia_mailbox.models import SentKind
from src.domains.lia_mailbox.sending import SendRefusal, SentMail
from src.domains.lia_mailbox.usage_footer import UsageSentence
from src.infrastructure.proactive import notification_email
from src.infrastructure.proactive.base import ProactiveTaskResult
from src.infrastructure.proactive.notification_email import (
    deliver_notification_email,
    subject_from,
    usage_stamped_on,
)
from src.infrastructure.proactive.runner import ProactiveTaskRunner

pytestmark = pytest.mark.unit

OWNER = uuid4()
_LEFT = SentMail(
    sent_id=uuid4(),
    gmail_message_id="gm-1",
    gmail_thread_id="gt-1",
    rfc_message_id="<x.lia@example.org>",
)
_CARDS = '<div class="lia-response-wrapper"><div class="lia-card">Paris 12 °C</div></div>'


@pytest.fixture
def door(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """The mailbox's one send door, recorded; a run's cost row reads as a fixed sentence."""
    send = AsyncMock(return_value=_LEFT)
    monkeypatch.setattr(notification_email, "send_to_owner", send)
    monkeypatch.setattr(
        notification_email, "footer_of_run", AsyncMock(return_value="Coût : 0,0042 €.")
    )
    return send


async def _deliver(**overrides: Any) -> bool:
    said: dict[str, Any] = {
        "title": "Rappel",
        "body": "Appeler **Zoé** à 15 h.",
        "run_id": None,
        "language": "fr",
    }
    said.update(overrides)
    return await deliver_notification_email(OWNER, **said)


async def test_a_notification_leaves_as_an_email_under_its_title(door: AsyncMock) -> None:
    assert await _deliver() is True

    door.assert_awaited_once_with(
        OWNER,
        kind=SentKind.NOTIFICATION,
        subject="Rappel",
        markdown="Appeler **Zoé** à 15 h.",
        footer=None,
        run_id=None,
    )


async def test_a_notification_of_a_run_states_what_the_run_cost(door: AsyncMock) -> None:
    await _deliver(run_id="run-7")

    sent = door.await_args.kwargs
    assert (sent["footer"], sent["run_id"]) == ("Coût : 0,0042 €.", "run-7")
    # The run's own cost row, said of a message: nobody asked a question.
    notification_email.footer_of_run.assert_awaited_once_with(
        OWNER, "run-7", language="fr", sentence=UsageSentence.MESSAGE
    )


async def test_a_notification_sent_before_its_run_s_accounts_closed_states_what_it_holds(
    door: AsyncMock,
) -> None:
    """A proactive notification leaves BEFORE its run's cost row is written: read then, the
    row is not there and the e-mail would state no cost at all. Its chain hands the
    figures it holds, and the e-mail says they are the figures at the sending."""
    held = LLMUsage(tokens_in=1_200, tokens_out=300, cost_eur=0.0042)

    await _deliver(run_id="run-7", usage_at_send=held)

    sent = door.await_args.kwargs
    assert sent["footer"] == (
        "Consommation à l'envoi\u00a0: 1\u00a0200 tokens en entrée, 300 en sortie, 0,0042\u00a0€. "
        "Le décompte n'était pas clos quand cet e-mail est parti\u00a0: le total final, "
        "visible dans l'application, peut être plus élevé."
    )
    assert sent["run_id"] == "run-7"
    # The row that is not written yet is not what the e-mail waits on.
    notification_email.footer_of_run.assert_not_awaited()


async def test_figures_held_at_the_sending_that_state_nothing_give_no_footer(
    door: AsyncMock,
) -> None:
    await _deliver(run_id="run-7", usage_at_send=LLMUsage())

    assert door.await_args.kwargs["footer"] is None
    notification_email.footer_of_run.assert_not_awaited()


@pytest.mark.parametrize(
    ("stamped", "held"),
    [
        (
            {"tokens_in": 1_200, "tokens_out": 300, "tokens_cache": 50, "cost_eur": 0.0042},
            LLMUsage(tokens_in=1_200, tokens_out=300, cost_eur=0.0042),
        ),
        ({"tokens_in": 10, "tokens_out": 2}, LLMUsage(tokens_in=10, tokens_out=2)),
        ({"cost_eur": 0.002}, LLMUsage(cost_eur=0.002)),
        ({"tokens_in": 5, "tokens_out": None, "cost_eur": 1}, LLMUsage(tokens_in=5, cost_eur=1.0)),
    ],
)
def test_the_figures_a_notification_s_message_states_are_what_it_holds(
    stamped: dict[str, Any], held: LLMUsage
) -> None:
    assert usage_stamped_on({"run_id": "run-7", **stamped}) == held


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"run_id": "run-7", "model_name": "any"},
        {"tokens_in": None, "tokens_out": None, "cost_eur": None},
        {"tokens_in": "1200", "tokens_out": 3},
        {"tokens_in": 12.5, "tokens_out": 3},
        {"tokens_in": -4, "tokens_out": 3},
        {"tokens_in": 4, "tokens_out": -3},
        {"tokens_in": 4, "tokens_out": 3, "cost_eur": float("nan")},
        {"tokens_in": 4, "tokens_out": 3, "cost_eur": float("inf")},
        {"tokens_in": 4, "tokens_out": 3, "cost_eur": -0.01},
        {"tokens_in": 4, "tokens_out": 3, "cost_eur": "0.01"},
        {"tokens_in": True, "tokens_out": 3},
        {"tokens_in": 4, "tokens_out": 3, "cost_eur": True},
    ],
)
def test_a_message_that_states_no_readable_figure_holds_none(metadata: dict[str, Any]) -> None:
    # A figure is exact or absent: the run's own row is read instead, when there is one.
    assert usage_stamped_on(metadata) is None


def test_what_the_proactive_runner_stamps_is_what_the_email_reads() -> None:
    """One fact, its writer and its reader: the runner stamps the figures on the message it
    archives BEFORE it writes the run's cost row, and the e-mail reads them there."""
    attempt = LLMBillingRecord(
        model_name="any-model",
        started_at=1.0,
        tokens_in=1_200,
        tokens_out=300,
        tokens_cache=0,
        cost_usd=0.02,
        cost_eur=0.018,
        usd_to_eur_rate=0.9,
    )
    result = ProactiveTaskResult(
        success=True,
        content="Un article sur la voile.",
        tokens_in=1_200,
        tokens_out=300,
        model_name="any-model",
        billing_records=(attempt,),
    )

    ProactiveTaskRunner(SimpleNamespace(task_type="interest"))._stamp_cost_metadata(
        result, "run-7", user_id="u"
    )

    assert usage_stamped_on(result.metadata) == LLMUsage(
        tokens_in=1_200, tokens_out=300, cost_eur=0.018
    )


async def test_the_cards_of_a_notification_stay_in_the_app(door: AsyncMock) -> None:
    await _deliver(body=f"Demain, pluie.\n\n{_CARDS}")

    assert door.await_args.kwargs["markdown"] == "Demain, pluie."


async def test_a_notification_that_is_only_cards_sends_nothing(door: AsyncMock) -> None:
    assert await _deliver(body=_CARDS) is False

    door.assert_not_awaited()


@pytest.mark.parametrize("refusal", list(SendRefusal))
async def test_an_email_that_did_not_leave_is_said(door: AsyncMock, refusal: SendRefusal) -> None:
    door.return_value = refusal

    assert await _deliver() is False


async def test_a_door_that_breaks_never_breaks_the_notification(door: AsyncMock) -> None:
    door.side_effect = RuntimeError("the door broke")

    assert await _deliver() is False


# --- a notification that has no title of its own ----------------------------------------------


def test_a_notification_with_no_title_is_named_by_its_first_words() -> None:
    assert subject_from("Shall we talk about your **trip**?") == "Shall we talk about your trip?"


def test_its_subject_is_one_line_within_what_a_mail_client_shows() -> None:
    subject = subject_from("Bonjour Paul,\n\n" + "un mot " * 40)

    assert "\n" not in subject and subject.startswith("Bonjour Paul, un mot")
    assert subject.endswith("…")
    assert len(subject) <= LIA_MAILBOX_NOTIFICATION_SUBJECT_MAX_CHARS + len("…")


def test_the_cards_of_a_notification_never_name_its_email() -> None:
    assert subject_from(f"Demain, pluie.\n\n{_CARDS}") == "Demain, pluie."


def test_a_notification_that_says_nothing_is_named_after_lia() -> None:
    assert subject_from(_CARDS) == ASSISTANT_NAME


async def test_a_cost_that_cannot_be_read_never_breaks_the_notification(
    door: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        notification_email, "footer_of_run", AsyncMock(side_effect=RuntimeError("database"))
    )

    # Said undelivered rather than sent without the figures it owes.
    assert await _deliver(run_id="run-7") is False
    door.assert_not_awaited()
