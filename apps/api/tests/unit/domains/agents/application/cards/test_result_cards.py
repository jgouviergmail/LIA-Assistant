"""What a person reads once an application operation was confirmed, refused or failed.

The outcome card used to state one generic sentence for 146 operations
(« Réglages de l'application enregistrés ») over an empty sheet. It is now
headed by the operation's own sentence — the effect register's, for a done act —
over the facts the person approved, whatever the outcome.
"""

from __future__ import annotations

import pytest

from src.core.i18n import language_scope
from src.core.i18n_application import APPLICATION_NOOP_MESSAGES
from src.core.i18n_drafts import label_separator
from src.domains.agents.application.outcomes import ApplicationExecutionOutcome, ApplicationPhase
from src.domains.agents.application.reminder_update_schemas import ReminderUpdateChanges
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_html import CardSurface
from src.domains.agents.drafts.card_spec import Note, ResultItem, ResultSpec, Row
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.drafts.result_renderer import (
    describe_execution_result,
    render_execution_result,
)
from src.domains.agents.services.draft_execution_result import DraftExecutionResult
from tests.unit.domains.agents.application.cards.corpus import memory_import
from tests.unit.domains.agents.application.cards.drafts import (
    recorded,
    reminder_creation,
    reminder_removal,
    reminder_update,
)

pytestmark = pytest.mark.unit

BELL = "\N{BELL}"
APPLICATION = "application_action"
WHAT = Row("Rappel", "Appeler le dentiste", icon=Icons.TEXT)
WHEN = Row("Prochain rappel", "jeudi 15 janvier 2099 à 04:03", icon=Icons.CALENDAR)
#: The register's sentence for signing every other device out.
OTHERS_SIGNED_OUT = "Tous les autres appareils déconnectés"


def _outcome(*, no_op: bool = False) -> dict[str, object]:
    outcome = ApplicationExecutionOutcome(
        success=True, phase=ApplicationPhase.COMMITTED, committed=True, no_op=no_op
    )
    return outcome.model_dump(mode="json")


def _confirmed(content: dict[str, object], *, no_op: bool = False) -> DraftExecutionResult:
    return DraftExecutionResult(
        True,
        "draft-1",
        APPLICATION,
        DraftAction.CONFIRM.value,
        result_data=_outcome(no_op=no_op),
        user_language="fr",
        draft_content=content,
    )


def _refused(content: dict[str, object]) -> DraftExecutionResult:
    """As the executor builds a cancellation: what was cancelled travels with it."""
    return DraftExecutionResult(
        True,
        "draft-1",
        APPLICATION,
        DraftAction.CANCEL.value,
        result_data={"_draft_content": content},
        user_language="fr",
    )


def _described(result: DraftExecutionResult) -> ResultSpec:
    with language_scope("fr"):
        spec = describe_execution_result(result.to_agent_result())
    assert spec is not None
    return spec


class TestConfirmed:
    def test_a_created_reminder_is_headed_by_the_registers_words_over_what_was_approved(
        self,
    ) -> None:
        spec = _described(_confirmed(reminder_creation()))
        assert (spec.emoji, spec.mark, spec.headline) == (BELL, "✅", "Rappel créé")
        assert spec.lines == (WHAT, WHEN)

    def test_what_the_executor_returned_stays_the_strict_outcome(self) -> None:
        content = reminder_creation()
        result = _confirmed(content)
        record = result.to_agent_result()
        ApplicationExecutionOutcome.model_validate(result.result_data)
        assert "_draft_content" not in result.to_dict()["result_data"]
        assert record["data"]["_draft_content"] == content
        assert {key: value for key, value in record["data"].items() if key != "_draft_content"} == (
            result.result_data
        )

    def test_a_change_that_changed_nothing_keeps_its_own_sentence(self) -> None:
        spec = _described(_confirmed(reminder_creation(), no_op=True))
        assert (spec.mark, spec.headline) == ("✅", APPLICATION_NOOP_MESSAGES["fr"])
        assert spec.lines == (WHAT, WHEN)

    def test_a_saved_memory_lists_what_was_approved_and_never_what_was_warned_of(self) -> None:
        content = memory_import(new=8, already_present=2, duplicates=1, invalid=1)
        spec = _described(_confirmed(content))
        assert (spec.emoji, spec.mark) == ("\N{BRAIN}", "✅")
        assert [(line.label, line.value) for line in spec.lines if isinstance(line, Row)] == [
            ("Fichier", "souvenirs.csv"),
            ("Nouveaux souvenirs", "8"),
            ("Déjà présents", "2"),
            ("Doublons du fichier", "1"),
            ("Entrées refusées", "1"),
        ]
        assert not [line for line in spec.lines if isinstance(line, Note)]

    def test_a_result_with_no_approved_content_keeps_the_family_sentence(self) -> None:
        bare = DraftExecutionResult(
            True, "draft-1", APPLICATION, "confirm", result_data=_outcome(), user_language="fr"
        )
        spec = _described(bare)
        assert (spec.headline, spec.lines) == ("Réglages de l’application enregistrés", ())


class TestRefused:
    @pytest.mark.parametrize(
        ("content", "headline"),
        [
            (reminder_creation(), "Création annulée"),
            (
                reminder_update(ReminderUpdateChanges(content="Appeler le médecin")),
                "Modification annulée",
            ),
            (reminder_removal(), "Suppression annulée"),
        ],
        ids=["creation", "update", "removal"],
    )
    def test_a_refusal_is_named_by_what_was_not_done(
        self, content: dict[str, object], headline: str
    ) -> None:
        spec = _described(_refused(content))
        assert (spec.mark, spec.headline) == ("🚫", headline)
        assert spec.lines and all(isinstance(line, Row) for line in spec.lines)

    def test_a_refused_creation_lists_what_was_not_created(self) -> None:
        assert _described(_refused(reminder_creation())).lines == (WHAT, WHEN)


class TestFailed:
    def test_a_failure_keeps_its_sentence_over_what_was_attempted(self) -> None:
        failed = DraftExecutionResult(
            False,
            "draft-1",
            APPLICATION,
            DraftAction.CONFIRM.value,
            result_data={"success": False, "error_code": "CONFLICT"},
            error="Ce rappel a changé entre-temps.",
            user_language="fr",
            draft_content=reminder_creation(),
        )
        spec = _described(failed)
        assert (spec.emoji, spec.mark, spec.headline) == (
            BELL,
            "❌",
            "Ce rappel a changé entre-temps.",
        )
        assert spec.lines == (WHAT, WHEN)


class TestNothingIsClaimedThatDidNotHappen:
    """A consequence is a warning for the approval: an outcome states facts alone."""

    @pytest.mark.parametrize("decided", ["refused", "failed", "done"])
    def test_an_outcome_never_repeats_what_the_approval_warned_of(self, decided: str) -> None:
        series = reminder_removal(weekly=True)
        result = {
            "refused": _refused(series),
            "done": _confirmed(series),
            "failed": DraftExecutionResult(
                False,
                "draft-1",
                APPLICATION,
                DraftAction.CONFIRM.value,
                result_data={"success": False, "error_code": "CONFLICT"},
                error="Ce rappel a changé entre-temps.",
                user_language="fr",
                draft_content=series,
            ),
        }[decided]
        spec = _described(result)
        assert [type(line) for line in spec.lines] == [Row, Row, Row]
        assert "supprimées" not in " ".join(str(line) for line in spec.lines)


class TestDrawn:
    def test_the_chat_card_lists_the_rows_under_the_outcome(self) -> None:
        with language_scope("fr"):
            html = render_execution_result(
                _confirmed(reminder_creation()).to_agent_result(), CardSurface.CHAT
            )
        assert "lia-draft-result" in html and "Rappel créé" in html
        assert "<strong>Rappel</strong>" in html and "Appeler le dentiste" in html
        assert "{" not in html

    def test_an_outcome_with_nothing_to_list_holds_its_outcome_alone(self) -> None:
        with language_scope("fr"):
            html = render_execution_result(
                _confirmed(recorded("device_sessions.revoke_others")).to_agent_result(),
                CardSurface.CHAT,
            )
        sheet = html.split('<div class="lia-draft__paper">', 1)[1]
        assert sheet.count('<div class="lia-d-row') == 1 and OTHERS_SIGNED_OUT in sheet

    def test_the_plain_form_is_the_draft_s_card_closed_by_its_outcome(self) -> None:
        with language_scope("fr"):
            text = render_execution_result(_confirmed(reminder_creation()).to_agent_result())
        colon = label_separator("fr")
        assert text.splitlines() == [
            f"{BELL} **Créer un rappel**",
            "",
            f"- **Rappel**{colon}Appeler le dentiste",
            f"- **Prochain rappel**{colon}jeudi 15 janvier 2099 à 04:03",
            "- ✅ **Rappel créé**",
        ]


class TestSeveralDecisions:
    def test_each_entry_of_a_sequence_is_named_and_keeps_its_own_outcome(self) -> None:
        """One created, one refused, one failed: three rows a person can tell apart."""
        failed = DraftExecutionResult(
            False,
            "draft-3",
            APPLICATION,
            DraftAction.CONFIRM.value,
            result_data={"success": False, "error_code": "CONFLICT"},
            error="Ce rappel a changé entre-temps.",
            user_language="fr",
            draft_content=reminder_removal(),
        )
        entries = [
            _confirmed(reminder_creation()).to_agent_result(),
            {
                "status": "cancelled",
                "draft_id": "draft-2",
                "draft_type": APPLICATION,
                "data": {"_draft_content": reminder_removal()},
                "message": "",
            },
            failed.to_agent_result(),
        ]
        batch = DraftExecutionResult(
            False,
            "batch",
            APPLICATION,
            DraftAction.CONFIRM_BATCH.value,
            result_data={
                "batch_results": entries,
                "success_count": 1,
                "error_count": 1,
                "cancelled_count": 1,
                "total_count": 2,
            },
            user_language="fr",
        )
        spec = _described(batch)
        # A lot mixes creations and removals: its count says « executed », never « changed ».
        assert spec.headline == "1/2 actions exécutées"
        assert spec.items == (
            ResultItem("✅", "Créer un rappel", "", (WHAT, WHEN), None),
            ResultItem("🚫", "Supprimer un rappel", "", (WHAT, WHEN), None),
            ResultItem(
                "❌", "Supprimer un rappel", "Ce rappel a changé entre-temps.", (WHAT, WHEN), None
            ),
        )
