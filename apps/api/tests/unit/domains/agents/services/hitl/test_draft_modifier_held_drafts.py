"""The modifier and the drafts held to their own tool's rules (ADR-132, 2026-12-10).

Eight card types became editable. This file holds the modifier's side of it: which cards
are edited and which stay without the button, what the model is told and shown, and what
becomes of its answer — merged when the draft's rule accepts it, refused (and never guessed)
when the rule does not, when the provider did not finish the answer, or when a draft that
is no e-mail was answered with something that is no JSON.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage

from src.core.config import settings
from src.core.recurrence import describe, recurrence_from_parameters
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.services.hitl.action_requests import draft_available_actions
from src.domains.agents.services.hitl.draft_edit_rules import (
    EDIT_CONTRACTS,
    DraftEditRefused,
    EditRefusal,
)
from src.domains.agents.services.hitl.draft_modifier import (
    CONTENT_FIELDS,
    DraftModificationService,
    is_editable,
)
from src.domains.agents.services.hitl.interactions.draft_critique import (
    DraftCritiqueInteraction,
)
from tests.helpers.model_answers import NO_ANSWER, cut, in_blocks

pytestmark = pytest.mark.unit

_MODIFIER = "src.domains.agents.services.hitl.draft_modifier"

#: The cards an instruction can change since this lot, by what changes on each.
_HELD = {
    "sms": ["body"],
    "phone_call": ["objective"],
    "scheduled_action": ["title", "action_prompt", "schedule"],
    "vacation_responder": ["subject", "body", "start_date", "end_date"],
    "email_filter": ["criteria", "archive", "mark_as_read"],
    "document_append": ["text"],
    "document_replace": ["text"],
    "spreadsheet_write": ["values"],
}

#: The cards that show what stands elsewhere — a record about to be deleted, a page's own
#: form, the hosts a script asks for, a tool's own call, exact commands — or that no tool
#: drafts any more (a message to a peer is sent directly): confirmed or cancelled, never edited.
_NEVER_EDITED = {
    "email_delete",
    "file_delete",
    "label_delete",
    "reminder_delete",
    "ticket_delete",
    "email_filter_delete",
    "browser_commitment",
    "browser_takeover",
    # ADR-419: confirmed or cancelled; the login itself is changed in the vault.
    "browser_sign_in",
    "sandbox_egress",
    "tool_call",
    "devops_task",
    "peer_message",
}


def _sms() -> dict[str, Any]:
    return {
        "recipients": [{"name": "Alice", "line": "+33612345678"}],
        "body": "Je serai là à 18 h.",
        "in_reply_to_id": None,
        "nonce": "ab" * 16,
        "user_language": "fr",
    }


def _routine() -> dict[str, Any]:
    spec = recurrence_from_parameters(
        repeat="weekly", weekdays=[1, 2, 3, 4, 5], times=["07:00"], today=date(2026, 12, 10)
    )
    return {
        "title": "Revue de presse",
        "action_prompt": "Fais-moi une revue de presse IA.",
        "recurrence": spec.model_dump(mode="json"),
        "user_timezone": "Europe/Paris",
        "schedule_human": describe(spec, "fr"),
    }


def _vacation() -> dict[str, Any]:
    return {
        "enable": True,
        "subject": "Absent",
        "body": "Je reviens lundi.",
        "start_date": "2026-12-20",
        "end_date": "2026-12-27",
        "user_timezone": "Europe/Paris",
        "source_target": {
            "provider": "google_gmail",
            "source_binding": "a" * 64,
            "container_id": None,
        },
        "user_language": "fr",
    }


@pytest.fixture
def service() -> DraftModificationService:
    """The service, no model involved."""
    with patch(f"{_MODIFIER}.get_llm"):
        return DraftModificationService()


async def _modified(
    draft_type: str,
    original: dict[str, Any],
    answer: str | AIMessage,
) -> dict[str, Any]:
    """Run ``modify`` with a model that answers ``answer``."""
    message = answer if isinstance(answer, AIMessage) else AIMessage(answer)
    with (
        patch(f"{_MODIFIER}.get_llm") as get_llm,
        patch(f"{_MODIFIER}.create_instrumented_config", return_value={}),
        patch(f"{_MODIFIER}.enrich_config_with_node_metadata", return_value={}),
    ):
        get_llm.return_value = MagicMock(ainvoke=AsyncMock(return_value=message))
        return await DraftModificationService().modify(
            original_draft=original,
            instructions="change-le",
            draft_type=draft_type,
            user_language="fr",
            run_id="run",
        )


class TestWhichCardsAreEdited:
    """One declaration: a contract's fields are the modifier's, and the cards follow."""

    @pytest.mark.parametrize(("kind", "fields"), sorted(_HELD.items()))
    def test_each_card_of_this_lot_declares_what_an_instruction_changes(
        self, kind: str, fields: list[str]
    ) -> None:
        assert CONTENT_FIELDS[kind] == fields
        assert list(EDIT_CONTRACTS[kind].fields) == fields, "the contract IS the declaration"
        assert is_editable(kind)

    def test_no_contract_is_left_out_of_the_declaration(self) -> None:
        assert set(EDIT_CONTRACTS) == set(_HELD)

    @pytest.mark.parametrize("kind", sorted(_NEVER_EDITED))
    def test_a_card_that_shows_what_stands_elsewhere_is_never_edited(self, kind: str) -> None:
        assert not is_editable(kind)
        assert "edit" not in [action["action"] for action in draft_available_actions(kind, {})]

    def test_every_card_is_either_edited_or_never_edited(self) -> None:
        """A new draft type must be decided, not left to a default."""
        edited = {kind.value for kind in DraftType if is_editable(kind.value)}

        assert edited | _NEVER_EDITED == {kind.value for kind in DraftType}
        assert not edited & _NEVER_EDITED

    def test_a_responder_being_turned_off_offers_no_edit(self) -> None:
        """Its card is one sentence: « edit » would promise a change nothing can make."""
        turned_off = {**_vacation(), "enable": False}

        assert not is_editable("vacation_responder", turned_off)
        assert is_editable("vacation_responder", _vacation())
        offered = draft_available_actions("vacation_responder", turned_off)
        assert [action["action"] for action in offered] == ["confirm", "cancel"]
        assert "edit" in [
            action["action"]
            for action in draft_available_actions("vacation_responder", _vacation())
        ]

    def test_the_question_asked_without_a_model_follows_the_card_not_only_its_type(self) -> None:
        turned_off = {**_vacation(), "enable": False}
        ask = DraftCritiqueInteraction._fallback_question

        assert "edit" not in ask("vacation_responder", "en", turned_off).lower()
        assert "edit" in ask("vacation_responder", "en", _vacation()).lower()


class TestWhatTheModelIsToldAndShown:
    def test_an_sms_s_editor_reads_its_words_their_bound_and_whom_it_goes_to(
        self, service: DraftModificationService
    ) -> None:
        prompt = service._build_modification_prompt(
            original_draft=_sms(),
            instructions="plus court",
            draft_type="sms",
            content_fields=CONTENT_FIELDS["sms"],
            user_language="fr",
        )

        system = prompt[0]["content"]
        assert "Je serai là à 18 h." in system
        assert str(settings.sms_send_max_body_chars) in system and "Alice" in system
        assert '"body": "modified content"' in system
        assert "nonce" not in system and "+33612345678" not in system, "only what can change"
        assert "{context_info}" not in system and "Generic draft" not in system

    def test_a_routine_s_editor_reads_its_schedule_in_the_spoken_vocabulary(
        self, service: DraftModificationService
    ) -> None:
        prompt = service._build_modification_prompt(
            original_draft=_routine(),
            instructions="plutôt à 8 h",
            draft_type="scheduled_action",
            content_fields=CONTENT_FIELDS["scheduled_action"],
            user_language="fr",
        )

        system = prompt[0]["content"]
        shown = json.loads(system.split("```json")[1].split("```")[0])
        assert shown["schedule"] == {
            "repeat": "weekly",
            "starting_on": "2026-12-10",
            "weekdays": [1, 2, 3, 4, 5],
            "times": ["07:00"],
        }
        assert "- every_minutes:" in system, "the vocabulary it must answer in"
        assert '"schedule": "modified content"' in system

    def test_the_drafts_it_already_edited_are_told_as_before(
        self, service: DraftModificationService
    ) -> None:
        told = service._build_context_info({"to": "a@example.com", "subject": "Bonjour"}, "email")

        assert "a@example.com" in told and "Bonjour" in told


class TestWhatBecomesOfTheAnswer:
    async def test_an_sms_keeps_whom_it_goes_to_and_takes_the_new_words(self) -> None:
        modified = await _modified("sms", _sms(), '{"body": "Je serai là à 18 h 30."}')

        assert modified == {**_sms(), "body": "Je serai là à 18 h 30."}

    async def test_an_edit_the_draft_cannot_hold_is_refused_not_merged(self) -> None:
        too_long = json.dumps({"body": "x" * (settings.sms_send_max_body_chars + 1)})

        with pytest.raises(DraftEditRefused) as refusal:
            await _modified("sms", _sms(), too_long)

        assert refusal.value.reason is EditRefusal.TOO_LONG
        assert refusal.value.limit == settings.sms_send_max_body_chars

    @pytest.mark.parametrize(
        ("draft_type", "original", "answer"),
        [
            ("sms", _sms(), '{"body": "Je serai là à 18 h 3'),
            (
                "email",
                {"to": "a@example.com", "subject": "s", "body": "b"},
                '{"body": "Bonjour, je',
            ),
        ],
        ids=["held_draft", "e_mail"],
    )
    async def test_an_answer_the_provider_cut_at_its_budget_is_never_an_answer(
        self, draft_type: str, original: dict[str, Any], answer: str
    ) -> None:
        """A half-written JSON used to be parsed, or taken whole as an e-mail's body."""
        with pytest.raises(DraftEditRefused) as refusal:
            await _modified(draft_type, original, cut(answer))

        assert refusal.value.reason is EditRefusal.NOT_APPLIED

    @pytest.mark.parametrize("reply", NO_ANSWER)
    @pytest.mark.parametrize(
        ("draft_type", "original"),
        [("sms", _sms()), ("email", {"to": "a@example.com", "subject": "s", "body": "b"})],
        ids=["held_draft", "e_mail"],
    )
    async def test_an_answer_that_was_not_finished_leaves_the_card_and_says_so(
        self, draft_type: str, original: dict[str, Any], reply: AIMessage
    ) -> None:
        """The e-mail's rescue takes an answer that is no JSON as the new body: here, the
        first half of what the provider then declined to write."""
        with pytest.raises(DraftEditRefused) as refusal:
            await _modified(draft_type, original, reply)

        assert refusal.value.reason is EditRefusal.NOT_APPLIED

    async def test_the_words_of_a_model_that_thinks_first_are_the_edit(self) -> None:
        reply = in_blocks('{"body": "Je serai là à 18 h 30."}')

        assert await _modified("sms", _sms(), reply) == {
            **_sms(),
            "body": "Je serai là à 18 h 30.",
        }

    async def test_words_that_are_no_json_change_nothing_of_a_held_draft(self) -> None:
        """The « the answer is the body » rescue is an e-mail's: an SMS never leaves as prose."""
        prose = "Voici le SMS modifié : Je serai là à 18 h 30."

        assert await _modified("sms", _sms(), prose) == _sms()

    @pytest.mark.parametrize("answer", ['"body"', "[1, 2]", "42", "null"])
    async def test_json_that_is_no_object_changes_nothing(self, answer: str) -> None:
        """A bare string used to be searched as text, then indexed: the edit crashed."""
        assert await _modified("sms", _sms(), answer) == _sms()

    async def test_the_e_mail_rescue_stays_an_e_mail_s(self) -> None:
        original = {"to": "a@example.com", "subject": "s", "body": "b"}
        prose = "Bonjour, je serai en retard."

        assert (await _modified("email", original, prose))["body"] == prose

    async def test_an_empty_date_removes_it_where_the_contract_says_so(self) -> None:
        modified = await _modified("vacation_responder", _vacation(), '{"end_date": ""}')

        assert modified["end_date"] == "" and modified["start_date"] == "2026-12-20"

    async def test_a_date_left_null_is_a_date_left_as_it_was(self) -> None:
        """Only an EMPTY STRING removes a date: null is a model saying nothing of the field."""
        answer = '{"body": "Je reviens lundi 28.", "end_date": null, "start_date": null}'

        modified = await _modified("vacation_responder", _vacation(), answer)

        assert modified["body"] == "Je reviens lundi 28."
        assert (modified["start_date"], modified["end_date"]) == ("2026-12-20", "2026-12-27")

    async def test_a_copy_line_left_null_is_still_dropped_as_before(self) -> None:
        """Unchanged for e-mails: a falsy ``cc`` removes the copy line."""
        original = {"to": "a@example.com", "cc": "b@example.com", "subject": "s", "body": "b"}

        modified = await _modified("email", original, '{"cc": null, "body": "Bonjour"}')

        assert modified["cc"] == "" and modified["body"] == "Bonjour"

    async def test_a_new_schedule_is_stored_as_the_rule_and_its_sentence(self) -> None:
        answer = json.dumps(
            {
                "schedule": {
                    "repeat": "weekly",
                    "starting_on": "2026-12-10",
                    "weekdays": [1, 2, 3, 4, 5],
                    "times": ["08:00"],
                }
            }
        )

        modified = await _modified("scheduled_action", _routine(), answer)

        assert "schedule" not in modified, "the spoken form is never stored"
        assert modified["recurrence"] != _routine()["recurrence"]
        assert modified["schedule_human"] != _routine()["schedule_human"]
        assert modified["title"] == "Revue de presse"
