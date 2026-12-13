"""A result read on a device whose key asks for concise answers: one line, never the card.

External access (ADR-420): a person's own device may read its answer aloud. With « concise
answers », the result of an act is what became of it and the act's own one-line summary — never
the card's rows, its body or its links. The card a person CONFIRMS stays whole: it is read in
the app, where the confirmation happens. The surface is decided by the run, never by a caller.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.core.i18n_drafts import DRAFT_CONCISE_OUTCOMES
from src.core.i18n_types import LANGUAGE_NAMES
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.drafts.card_html import CardSurface, card_surface
from src.domains.agents.drafts.models import Draft, DraftAction, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card
from src.domains.agents.drafts.result_renderer import render_execution_result

pytestmark = pytest.mark.unit

EMAIL = {
    "to": "paul@example.org",
    "subject": "Réunion de lundi",
    "body": "Bonjour Paul, je serai là à 18 h.",
    "user_language": "fr",
    "user_timezone": "Europe/Paris",
}
#: Every outcome a single act's result can say, as the renderer marks them.
OUTCOMES = ("success", "error", "cancelled", "waiting", "partial_error")


@contextmanager
def _device(*, concise: bool) -> Iterator[None]:
    surface = answer_surface_ctx.set(AnswerSurface.EXTERNAL)
    access = external_access_ctx.set(
        ExternalAccessContext(uuid4(), "personal_key", AccessLevel.FULL, concise)
    )
    try:
        yield
    finally:
        external_access_ctx.reset(access)
        answer_surface_ctx.reset(surface)


def _single(status: str, content: dict[str, Any], *, draft_type: str = "email") -> dict[str, Any]:
    return {
        "status": status,
        "message": "Envoyé avec succès" if status == "success" else "Le serveur a refusé",
        "draft_type": draft_type,
        "action": DraftAction.CONFIRM.value,
        "data": {"_draft_content": content},
    }


def _concise(result: dict[str, Any]) -> str:
    return render_execution_result(result, surface=CardSurface.CONCISE)


class TestTheSurface:
    def test_a_device_asking_for_concise_answers_gets_the_concise_form(self) -> None:
        with _device(concise=True):
            assert card_surface() is CardSurface.CONCISE

    def test_a_device_without_it_keeps_the_markdown(self) -> None:
        with _device(concise=False):
            assert card_surface() is CardSurface.PLAIN

    def test_the_chat_keeps_its_card(self) -> None:
        assert card_surface() is CardSurface.CHAT

    def test_the_card_a_person_confirms_stays_whole(self) -> None:
        """It is read in the app, where the confirmation happens; the device hears its line."""
        draft = Draft(type=DraftType.EMAIL, content=EMAIL)

        concise = render_confirmation_card(draft, "fr", "Europe/Paris", surface=CardSurface.CONCISE)

        assert concise == render_confirmation_card(
            draft, "fr", "Europe/Paris", surface=CardSurface.PLAIN
        )
        assert "Bonjour Paul" in concise


class TestTheConciseResult:
    def test_a_done_act_is_its_outcome_and_its_summary(self) -> None:
        line = _concise(_single("success", EMAIL))

        assert markdown_to_plain_text(line) == "Fait\xa0: Email à paul@example.org"

    def test_it_says_none_of_the_card(self) -> None:
        line = _concise(_single("success", EMAIL))

        assert "\n" not in line
        assert "Bonjour Paul" not in line and "Réunion" not in line and "📧" not in line
        assert "✅" not in line

    @pytest.mark.parametrize(
        ("status", "said"),
        [("error", "Échec"), ("cancelled", "Annulé"), ("waiting", "En attente")],
    )
    def test_an_act_that_was_not_done_says_so(self, status: str, said: str) -> None:
        line = _concise(_single(status, EMAIL))

        assert markdown_to_plain_text(line) == f"{said}\xa0: Email à paul@example.org"
        assert "Le serveur a refusé" not in line

    def test_it_speaks_the_language_of_the_card_it_closes(self) -> None:
        line = _concise(_single("success", {**EMAIL, "user_language": "zh-CN"}))

        assert markdown_to_plain_text(line) == "已完成：发送邮件给 paul@example.org"

    def test_the_acts_own_values_are_drawn_as_themselves(self) -> None:
        task = {"title": "*urgent* <lundi> [x](y)", "user_language": "fr"}

        line = _concise(_single("success", task, draft_type="task"))

        assert "<lundi>" not in line
        assert markdown_to_plain_text(line) == "Fait\xa0: Tâche\xa0: *urgent* <lundi> [x](y)"

    def test_a_lot_is_its_headline_alone(self) -> None:
        lot = {
            "status": "success",
            "message": "ok",
            "draft_type": "email",
            "action": DraftAction.CONFIRM_BATCH.value,
            "data": {
                "batch_results": [
                    {"status": "success", "message": "ok", "data": {"_draft_content": EMAIL}},
                    {"status": "success", "message": "ok", "data": {"_draft_content": EMAIL}},
                ],
                "success_count": 2,
                "total_count": 2,
            },
        }

        line = _concise(lot)

        assert markdown_to_plain_text(line) == "2 emails envoyés"

    def test_an_outcome_with_no_act_to_name_is_its_sentence(self) -> None:
        result = {"status": "success", "message": "Action exécutée avec succès", "data": {}}

        assert _concise(result) == "Action exécutée avec succès"

    def test_what_an_act_returned_follows_its_line(self) -> None:
        report = {
            "status": "success",
            "message": "Action exécutée avec succès",
            "draft_type": "devops_task",
            "action": DraftAction.CONFIRM.value,
            "data": {
                "success": True,
                "output": "api: healthy",
                "server": "prod",
                "_draft_content": {"server": "prod", "task": "Check", "user_language": "fr"},
            },
        }

        line = _concise(report)

        assert line.startswith("Fait\xa0:") and line.endswith("api: healthy")
        assert render_execution_result(report, surface=CardSurface.CONCISE, with_body=False) == (
            line.split("\n\n", 1)[0]
        )


def test_every_language_says_every_outcome() -> None:
    assert set(DRAFT_CONCISE_OUTCOMES) == set(LANGUAGE_NAMES)
    for words in DRAFT_CONCISE_OUTCOMES.values():
        assert set(words) == set(OUTCOMES)
        assert all(word and word == word.strip() for word in words.values())
