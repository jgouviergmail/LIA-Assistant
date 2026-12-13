"""A key with « concise answers » hears which acts wait for a confirmation, never their card.

The card a person confirms is read in the app, whole; a device that may read its answer aloud is
told, in one line, what waits there to be confirmed: no card, no body, no link (the view keeps
the link). The settled run and the recorded facts say the same line, and every other question —
a clarification — is said whole, as before.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from src.core.constants import EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED
from src.core.conversation_target import ConversationKind
from src.core.hitl_question import AskedDraft
from src.core.i18n_external_access import external_access_sentence
from src.core.i18n_types import LANGUAGE_NAMES
from src.domains.external_access.concise import concise_confirmation
from src.domains.external_access.handles import RequestHandle
from src.domains.external_access.observation import (
    RowFacts,
    TurnFacts,
    confirm_url,
    derive_turn_status,
    question_pending_view,
    view_from_result,
)
from src.domains.external_access.views import DiscussionView, TurnStatus
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult, TurnInterrupt

pytestmark = pytest.mark.unit

RUN = "run-1"
DISCUSSION = DiscussionView(id=uuid4(), kind=ConversationKind.MAIN, title=None)
HANDLE = RequestHandle(
    user_id=uuid4(),
    grant_id=uuid4(),
    conversation_id=DISCUSSION.id,
    revision=2,
    run_id=RUN,
    issued_at=datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
)
EMAIL = {
    "to": "paul@example.org",
    "subject": "Réunion",
    "body": "Bonjour Paul, je serai là à 18 h.",
    "user_language": "fr",
    "user_timezone": "Europe/Paris",
}
SMS = {"recipients": [{"name": "Marie"}], "body": "J'arrive", "user_language": "fr"}
#: What the question row archives for the app: the card, then the model's question.
CARD = "📧 **Email à paul@example.org**\n\n- **Message** : Bonjour Paul\n\n---\n\nJe l'envoie ?"


def _drafted(**request: Any) -> dict[str, Any]:
    first = {"type": "draft_critique", "draft_type": "email", "draft_content": EMAIL, **request}
    return {"run_id": RUN, "action_requests": [first]}


def _facts(**overrides: Any) -> TurnFacts:
    base = TurnFacts(
        discussion=DISCUSSION,
        revision_now=2,
        active=None,
        latest_closed=False,
        latest_end=None,
        pending=None,
        row=None,
    )
    return replace(base, **overrides)


def _question_row(content: str = CARD) -> RowFacts:
    return RowFacts(content=content, is_question=True, interrupted=False)


class TestTheLineSaid:
    def test_one_act_is_named_by_its_summary_with_no_card_no_body_and_no_link(self) -> None:
        text = concise_confirmation((AskedDraft("email", EMAIL),), "fr")

        assert text == "À confirmer dans LIA : Email à paul@example.org"

    def test_several_acts_are_named_in_their_order(self) -> None:
        text = concise_confirmation((AskedDraft("email", EMAIL), AskedDraft("sms", SMS)), "fr")

        assert text == "À confirmer dans LIA : Email à paul@example.org ; SMS à Marie\xa0: J'arrive"

    def test_past_the_bound_the_acts_are_counted(self) -> None:
        drafts = (AskedDraft("email", EMAIL),) * (EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED + 1)

        text = concise_confirmation(drafts, "en")

        assert text == external_access_sentence("confirm_concise_many", "en", count=len(drafts))
        assert str(len(drafts)) in text and "paul@example.org" not in text

    def test_a_question_that_names_no_act_says_a_confirmation_waits(self) -> None:
        assert concise_confirmation((), "de") == external_access_sentence("question_pending", "de")

    def test_an_act_of_a_type_nobody_declared_is_never_guessed(self) -> None:
        drafts = (AskedDraft("email", EMAIL), AskedDraft("brand_new_type", {}))

        assert concise_confirmation(drafts, "fr") == external_access_sentence(
            "question_pending", "fr"
        )

    @pytest.mark.parametrize("language", sorted(LANGUAGE_NAMES))
    def test_every_language_says_it(self, language: str) -> None:
        text = concise_confirmation((AskedDraft("email", EMAIL),), language)

        assert "paul@example.org" in text and "Bonjour" not in text and "http" not in text
        many = external_access_sentence("confirm_concise_many", language, count=7)
        assert "7" in many


class TestWhatTheDeviceHears:
    def test_a_concise_key_hears_the_act_and_the_view_keeps_the_link(self) -> None:
        view = derive_turn_status(
            _facts(pending=_drafted(), row=_question_row()),
            HANDLE,
            request="h",
            language="fr",
            concise=True,
        )

        assert view.status is TurnStatus.QUESTION
        assert view.text == "À confirmer dans LIA : Email à paul@example.org"
        assert view.confirm_url == confirm_url(DISCUSSION, "fr")

    def test_without_concise_answers_the_device_still_reads_the_card_and_the_link(self) -> None:
        view = derive_turn_status(
            _facts(pending=_drafted(), row=_question_row()), HANDLE, request="h", language="fr"
        )

        url = confirm_url(DISCUSSION, "fr")
        assert view.text.startswith("📧 Email à paul@example.org") and url in view.text
        assert "Bonjour Paul" in view.text

    def test_a_clarification_is_said_whole_to_a_concise_key(self) -> None:
        pending = {"run_id": RUN, "action_requests": [{"type": "clarification"}]}

        view = derive_turn_status(
            _facts(pending=pending, row=_question_row("Quel Paul ?")),
            HANDLE,
            request="h",
            language="fr",
            concise=True,
        )

        assert (view.status, view.text, view.confirm_url) == (
            TurnStatus.QUESTION,
            "Quel Paul ?",
            None,
        )

    def test_the_settled_run_and_its_records_say_the_same_line(self) -> None:
        sequence = [
            {"draft_type": "email", "draft_content": EMAIL},
            {"draft_type": "sms", "draft_content": SMS},
        ]
        pending = _drafted(sequence_index=1, sequence_total=2, sequence_drafts=sequence)
        interrupt = TurnInterrupt(
            kind="draft_critique",
            question=CARD,
            drafts=(AskedDraft("email", EMAIL), AskedDraft("sms", SMS)),
        )

        settled = view_from_result(
            RunResult(outcome=RunOutcome.WAITING, attempts=1, interrupt=interrupt),
            request="h",
            discussion=DISCUSSION,
            language="fr",
            concise=True,
        )
        recorded = derive_turn_status(
            _facts(pending=pending, row=_question_row()),
            HANDLE,
            request="h",
            language="fr",
            concise=True,
        )

        assert settled.status is recorded.status is TurnStatus.QUESTION
        assert settled.text == recorded.text
        assert recorded.text == (
            "À confirmer dans LIA : Email à paul@example.org ; SMS à Marie\xa0: J'arrive"
        )

    def test_a_confirmation_already_waiting_is_said_in_one_line_too(self) -> None:
        view = question_pending_view(
            question=CARD,
            discussion=DISCUSSION,
            language="fr",
            concise=True,
            drafts=(AskedDraft("email", EMAIL),),
        )

        assert view.status is TurnStatus.QUESTION_PENDING
        assert view.text == "À confirmer dans LIA : Email à paul@example.org"
        assert view.confirm_url == confirm_url(DISCUSSION, "fr")

    def test_a_confirmation_waiting_that_names_no_act_says_one_waits(self) -> None:
        view = view_from_result(
            RunResult(outcome=RunOutcome.PENDING_QUESTION, attempts=0),
            request=None,
            discussion=DISCUSSION,
            language="fr",
            concise=True,
        )

        assert view.status is TurnStatus.QUESTION_PENDING
        assert view.text == external_access_sentence("question_pending", "fr")
