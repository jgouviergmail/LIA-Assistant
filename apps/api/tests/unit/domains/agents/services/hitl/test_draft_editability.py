"""A draft is edited only where something of it is editable.

Most draft types show what stands elsewhere — a page's own form, the hosts a script asks
for, a record about to be deleted. No instruction can change them: the modifier declares
no field of theirs (``CONTENT_FIELDS``). ONE predicate says so (``is_editable``), and two
readers hold to it: the card offers « edit » exactly where the draft is editable, and an
edit asked of any other draft is answered — the card cannot be changed here — without a
model being asked (it used to spend a call that changed nothing and show the same card
again without a word).
"""

from __future__ import annotations

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.services.hitl.action_requests import draft_available_actions
from src.domains.agents.services.hitl.draft_modifier import CONTENT_FIELDS, is_editable
from src.domains.agents.services.hitl.interactions.draft_critique import (
    DraftCritiqueInteraction,
)

pytestmark = pytest.mark.unit


def test_a_draft_is_editable_where_the_modifier_declares_a_field() -> None:
    assert is_editable("email") and is_editable(DraftType.EVENT.value)
    assert not is_editable(DraftType.BROWSER_COMMITMENT.value)
    assert not is_editable(DraftType.SANDBOX_EGRESS.value)
    assert not is_editable("no_such_draft_type"), "what nobody declared is never edited"


def test_the_predicate_is_the_modifier_s_own_declaration() -> None:
    """No second list: a type that gains a field becomes editable everywhere at once."""
    declared = {kind for kind, fields in CONTENT_FIELDS.items() if fields}

    assert {kind.value for kind in DraftType if is_editable(kind.value)} == declared
    assert declared, "anti-vacuity: some drafts are editable"
    assert len(declared) < len(DraftType), "anti-vacuity: some are not"


@pytest.mark.parametrize("kind", list(DraftType), ids=lambda kind: kind.value)
def test_a_card_offers_edit_exactly_where_its_draft_is_editable(kind: DraftType) -> None:
    """A button that promises a change no instruction can make is a false promise."""
    offered = [action["action"] for action in draft_available_actions(kind.value, {})]

    assert ("edit" in offered) is is_editable(kind.value)


@pytest.mark.parametrize("kind", list(DraftType), ids=lambda kind: kind.value)
def test_the_question_asked_without_a_model_promises_an_edit_only_where_one_exists(
    kind: DraftType,
) -> None:
    """« Confirm, edit or cancel? » under a card nothing of which is editable is false."""
    question = DraftCritiqueInteraction._fallback_question(kind.value, "en")

    assert question.rstrip().endswith("?")
    assert "edit" not in question.lower() or is_editable(kind.value)


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_the_answer_to_an_impossible_edit_is_said_in_the_person_s_language(
    language: str,
) -> None:
    said = HitlMessages.get_draft_not_editable(language)

    assert said.strip()
    if language != "en":
        assert said != HitlMessages.get_draft_not_editable("en"), "translated, never copied"
    assert said.rstrip().endswith(("?", "？")), "it leaves the person with a question"
