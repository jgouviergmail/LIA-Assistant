"""What the model reads of an executed draft that returned an answer.

The person reads the report whole, under the result card. The model reads it
too — on the turn that composes an answer from several acts, and on every
later turn through the archived message — as external content, under the
budget ONE tool result may take in its window, the cut stated (ADR-286).
Measured on a production instance: without it the next turn's model answered
that nothing had come back from a task that had returned eleven thousand
characters.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.core.access_levels import AccessLevel
from src.core.constants import EXTERNAL_CONTENT_CLOSE_TAG, EXTERNAL_CONTENT_OPEN_TAG
from src.core.i18n_api_messages import APIMessages
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.drafts.card_html import CardSurface
from src.domains.agents.drafts.result_renderer import render_execution_result
from src.domains.agents.nodes import draft_results_summary
from src.domains.agents.nodes.draft_results_summary import (
    card_answer_message,
    execution_account,
    summary_with_drafts,
)
from src.domains.agents.utils.message_filters import filter_for_llm_context
from src.infrastructure.llm.message_view import model_view_content

pytestmark = pytest.mark.unit


def _operations_record(report: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": "Action exécutée avec succès",
        "draft_id": "draft_ops_1",
        "draft_type": "devops_task",
        "action": "confirm",
        "data": {
            "success": True,
            "output": report,
            "server": "prod",
            "_draft_content": {
                "server": "prod",
                "task": "Check that every container is healthy",
                "user_language": "fr",
                "user_timezone": "Europe/Paris",
            },
        },
    }


def _email_record() -> dict[str, Any]:
    return {
        "status": "success",
        "message": "E-mail envoyé",
        "draft_id": "draft_mail_1",
        "draft_type": "email",
        "action": "confirm",
        "data": {
            "_draft_content": {
                "to": "paul@example.org",
                "subject": "Point de lundi",
                "user_language": "fr",
                "user_timezone": "Europe/Paris",
            }
        },
    }


class TestTheAccountTheModelReads:
    """The act in plain words, then what it returned, marked as data."""

    def test_the_report_is_read_as_external_content(self) -> None:
        account = execution_account(_operations_record("api: healthy, web: healthy"))

        assert "Action exécutée avec succès" in account
        assert "Check that every container is healthy" in account
        opening = account.index(EXTERNAL_CONTENT_OPEN_TAG)
        closing = account.index(EXTERNAL_CONTENT_CLOSE_TAG)
        assert opening < account.index("api: healthy, web: healthy") < closing

    def test_a_report_within_the_budget_is_read_whole_and_says_so(self) -> None:
        report = "disk at 37 %, nothing to clean"

        account = execution_account(_operations_record(report))

        assert report in account
        assert f"characters 0-{len(report)} of {len(report)}" in account

    def test_a_report_over_the_budget_is_cut_and_the_cut_is_stated(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The budget is the slot's, read at call time — never a constant of this module."""
        monkeypatch.setattr(draft_results_summary, "read_window_budget", lambda: 60)
        report = "\n".join(f"container {index} restarted twice today" for index in range(500))

        account = execution_account(_operations_record(report))

        assert "container 0 restarted twice today" in account
        assert "container 499 restarted twice today" not in account
        assert f"of {len(report)}" in account, "the model is told how long the whole report is"
        assert "the person" in account, "and that the person saw all of it"

    def test_an_act_that_returned_nothing_is_its_plain_account(self) -> None:
        account = execution_account(_email_record())

        assert EXTERNAL_CONTENT_OPEN_TAG not in account
        assert "E-mail envoyé" in account


class TestTheArchivedAnswer:
    """The message the turn ends on: the person's view, and the model's."""

    def test_the_person_reads_the_summary_and_the_model_the_account(self) -> None:
        record = _operations_record("api: healthy, web: healthy")
        summary = '<div class="lia-card lia-draft-result">…</div>\n\napi: healthy, web: healthy'

        message = card_answer_message(summary, record)

        assert isinstance(message, AIMessage) and message.content == summary
        assert model_view_content(message) == execution_account(record)

    def test_the_next_turn_reads_what_the_task_returned(self) -> None:
        """The incident, at its reader: the history a later turn's model is given."""
        record = _operations_record("api: healthy, web: healthy")
        message = card_answer_message("<card/>\n\napi: healthy, web: healthy", record)

        history = filter_for_llm_context(
            [HumanMessage(content="check the production containers"), message]
        )

        assert "api: healthy, web: healthy" in str(history[-1].content)
        assert "Check that every container is healthy" in str(history[-1].content)

    def test_an_act_keeps_its_historical_reading(self) -> None:
        """No view is attached where the card already says everything."""
        message = card_answer_message("<card/>", _email_record())

        assert model_view_content(message) is None

    @pytest.mark.parametrize("record", [None, {}])
    def test_a_cancelled_or_absent_record_is_a_plain_message(
        self, record: dict[str, Any] | None
    ) -> None:
        message = card_answer_message("C'est annulé.", record)

        assert message.content == "C'est annulé." and model_view_content(message) is None


@contextmanager
def _concise_device() -> Iterator[None]:
    """A turn a device started, with a key that asks for concise answers."""
    surface = answer_surface_ctx.set(AnswerSurface.EXTERNAL)
    access = external_access_ctx.set(
        ExternalAccessContext(uuid4(), "personal_key", AccessLevel.FULL, True)
    )
    try:
        yield
    finally:
        external_access_ctx.reset(access)
        answer_surface_ctx.reset(surface)


class TestADeviceAskingForConciseAnswers:
    """External access (ADR-420): the device hears one line, the model keeps the whole account."""

    async def test_the_act_answers_in_one_line(self) -> None:
        with _concise_device():
            summary, judged = await summary_with_drafts(
                {}, "", AsyncMock(return_value=_email_record())
            )

        assert summary == render_execution_result(_email_record(), surface=CardSurface.CONCISE)
        assert "\n" not in summary and "Point de lundi" not in summary
        assert judged == _email_record()

    def test_the_next_turn_reads_the_whole_account(self) -> None:
        record = _email_record()
        line = render_execution_result(record, surface=CardSurface.CONCISE)

        with _concise_device():
            message = card_answer_message(line, record)

        assert message.content == line
        assert model_view_content(message) == execution_account(record)
        assert "Point de lundi" in execution_account(record)

    def test_what_learns_from_lias_answers_reads_the_line(self) -> None:
        record = _email_record()
        line = render_execution_result(record, surface=CardSurface.CONCISE)

        with _concise_device():
            said = draft_results_summary.own_words(line, record)

        assert said == line


class TestWhatACardAnsweredTurnSays:
    """The decision's card, or the one fixed sentence when there is no card to show."""

    def test_a_confirmed_decision_says_its_card(self) -> None:
        for action in ("confirm", "confirm_batch"):
            assert draft_results_summary.card_answer_text(action, "<card/>", {}, "fr") == "<card/>"

    def test_a_confirmed_decision_with_no_card_says_it_is_done(self) -> None:
        said = draft_results_summary.card_answer_text("confirm", "", None, "fr")

        assert said == APIMessages.draft_action_completed("fr")

    def test_a_cancellation_says_it_is_cancelled(self) -> None:
        said = draft_results_summary.card_answer_text("cancel", "<stale summary/>", None, "fr")

        assert said == APIMessages.draft_cancelled("fr")

    def test_a_cancellation_that_could_not_withdraw_says_so_with_its_card(self) -> None:
        said = draft_results_summary.card_answer_text(
            "cancel", "<error card/>", {"status": "error"}, "fr"
        )

        assert said == "<error card/>"


class TestWhatLearnsFromLiasAnswers:
    """The journal's extraction reads LIA's own words: a report is none of them."""

    def test_a_returned_report_is_not_a_word_of_lias(self) -> None:
        record = _operations_record("user 4f2a failed to sign in 3 times")
        summary = draft_results_summary.render_execution_result(
            record, surface=draft_results_summary.card_surface()
        )

        said = draft_results_summary.own_words(summary, record)

        assert "failed to sign in" in summary, "the person does read the report"
        assert "failed to sign in" not in said
        assert "Check that every container is healthy" in said, "the act is LIA's statement"

    def test_an_act_is_said_whole(self) -> None:
        assert draft_results_summary.own_words("<card/>", _email_record()) == "<card/>"

    def test_nothing_executed_is_the_summary(self) -> None:
        assert draft_results_summary.own_words("C'est annulé.", None) == "C'est annulé."


class TestTheSummaryTheResponseAnswersFrom:
    """One renderer per reader: the person's card, the model's account."""

    async def test_without_a_resume_the_person_reads_the_report_under_the_card(self) -> None:
        record = _operations_record("api: healthy, web: healthy")

        summary, judged = await summary_with_drafts({}, "", AsyncMock(return_value=record))

        assert summary.endswith("api: healthy, web: healthy")
        assert judged == record

    async def test_after_a_resume_the_model_reads_accounts_never_the_persons_view(self) -> None:
        executed = _operations_record("api: healthy, web: healthy")
        state = {
            "executed_drafts": {"draft_ops_1": executed},
            "held_plan": {"resumed": ["s2"], "held": {}, "not_run": {}},
        }

        summary, _ = await summary_with_drafts(state, "Step s2 done.", AsyncMock(return_value=None))

        assert summary == "\n\n".join([execution_account(executed), "Step s2 done."])
