"""A language answer keeps what holds its bounds: one broken part never refuses a paid answer.

Measured in production on 24 Nov 2026: a situation card refused whole, five times in a row, for
one overlong field. A required field still refuses; an optional part or a list item outside its
bound leaves the answer, which keeps the rest.
"""

import json
from typing import Any
from uuid import uuid4

import pytest

from src.core.constants import (
    LANGUAGE_CARD_BRIEF_MAX_CHARS,
    LANGUAGE_CARD_VOCABULARY_MAX,
    LANGUAGE_DEBRIEF_CORRECTIONS_MAX,
    LANGUAGE_DRILL_ANSWERS_MAX,
    LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS,
    LANGUAGE_HELP_ANSWER_MAX_CHARS,
    LANGUAGE_HELP_EXAMPLES_MAX,
    LANGUAGE_LINE_MAX_CHARS,
    LANGUAGE_NOTE_MAX_CHARS,
    TRAINING_ACTOR_REPLY_MAX_CHARS,
)
from src.domains.training.language_outputs import (
    PARTNER_ONLY,
    CardView,
    DrillSet,
    LanguageDebrief,
    LanguageHelp,
    PartnerReply,
    SituationCard,
)
from tests.helpers.language_sessions import card, closed_items, drill, item

pytestmark = pytest.mark.unit

_OVER_LINE = "x" * (LANGUAGE_LINE_MAX_CHARS + 1)


def _debrief(**overrides: Any) -> dict[str, Any]:
    return {
        "summary": "La communication est passée.",
        "next_steps": ["Rejoue la scène au niveau B1."],
        "challenge": "right",
        **overrides,
    }


def _correction(quote: str = "vorrei cambio") -> dict[str, Any]:
    return {
        "evidence_id": str(uuid4()),
        "quote": quote,
        "corrected": "vorrei cambiare",
        "explanation": "Après vorrei, l'infinitif.",
        "category": "conjugation",
        "severity": "minor",
    }


def test_a_partner_reply_keeps_its_words_when_its_note_breaks_a_bound() -> None:
    note = {"quote": _OVER_LINE, "correction": "c", "explanation": "e"}
    reply = PartnerReply.model_validate_json(json.dumps({"text": "Certo!", "note": note}))
    assert reply.text == "Certo!" and reply.note is None


def test_a_debrief_keeps_the_rest_when_one_correction_quotes_a_whole_long_turn() -> None:
    kept = _correction()
    answer = LanguageDebrief.model_validate_json(
        json.dumps(_debrief(corrections=[_correction(_OVER_LINE), kept]))
    )
    assert [item.quote for item in answer.corrections] == [kept["quote"]]


def test_a_debrief_keeps_its_bound_of_corrections_the_first_ones() -> None:
    corrections = [
        _correction(f"word {index}") for index in range(LANGUAGE_DEBRIEF_CORRECTIONS_MAX + 2)
    ]
    answer = LanguageDebrief.model_validate_json(json.dumps(_debrief(corrections=corrections)))
    assert [item.quote for item in answer.corrections] == [
        f"word {index}" for index in range(LANGUAGE_DEBRIEF_CORRECTIONS_MAX)
    ]


def test_an_optional_grammar_point_or_culture_note_outside_its_bound_leaves_the_debrief() -> None:
    focus = {"title": "Le conditionnel", "explanation": "y" * 100_000, "examples": ["Vorrei"]}
    answer = LanguageDebrief.model_validate_json(
        json.dumps(_debrief(grammar_focus=focus, culture_note="z" * (LANGUAGE_NOTE_MAX_CHARS + 1)))
    )
    assert answer.grammar_focus is None and answer.culture_note == ""


def test_a_summary_past_its_bound_still_refuses_the_debrief() -> None:
    with pytest.raises(ValueError):
        LanguageDebrief.model_validate_json(json.dumps(_debrief(summary="s" * 100_000)))


def test_an_item_keeps_its_best_answers_and_a_broken_item_leaves_the_set() -> None:
    many = [f"risposta {index}" for index in range(LANGUAGE_DRILL_ANSWERS_MAX + 3)]
    items = [entry.model_dump(mode="json") for entry in closed_items()]
    items[0]["answers"] = many
    broken = item("cloze", "Ho ___ il treno.", ["perso"]).model_dump(mode="json")
    broken["kind"] = "essay"
    sets = drill(*closed_items()).model_dump(mode="json") | {"items": [*items, broken]}
    answer = DrillSet.model_validate_json(json.dumps(sets))
    assert answer.items[0].answers == many[:LANGUAGE_DRILL_ANSWERS_MAX]
    assert len(answer.items) == len(items)


def test_a_card_keeps_its_bound_of_words_and_drops_a_broken_one() -> None:
    words = [
        {"term": f"parola {index}", "gloss": f"mot {index}", "kind": "word"}
        for index in range(LANGUAGE_CARD_VOCABULARY_MAX + 3)
    ]
    words[0]["gloss"] = "g" * 100_000
    raw = card().model_dump(mode="json") | {"vocabulary": words}
    answer = SituationCard.model_validate_json(json.dumps(raw))
    assert [entry.term for entry in answer.vocabulary] == [
        f"parola {index}" for index in range(1, LANGUAGE_CARD_VOCABULARY_MAX + 1)
    ]


def test_help_can_translate_the_partners_longest_line_and_keeps_its_bound_of_examples() -> None:
    # A translation into a language half as long again fits, whatever the partner said.
    assert LANGUAGE_HELP_ANSWER_MAX_CHARS >= TRAINING_ACTOR_REPLY_MAX_CHARS * 3 // 2
    examples = [f"esempio {index}" for index in range(LANGUAGE_HELP_EXAMPLES_MAX + 2)]
    answer = LanguageHelp.model_validate_json(
        json.dumps({"answer": "t" * LANGUAGE_HELP_ANSWER_MAX_CHARS, "examples": examples})
    )
    assert answer.examples == examples[:LANGUAGE_HELP_EXAMPLES_MAX]


def test_the_published_schemas_keep_the_bounds_the_parts_are_held_to() -> None:
    card_schema = SituationCard.model_json_schema()["properties"]
    assert card_schema["vocabulary"]["maxItems"] == LANGUAGE_CARD_VOCABULARY_MAX
    debrief = LanguageDebrief.model_json_schema()["properties"]
    assert debrief["corrections"]["maxItems"] == LANGUAGE_DEBRIEF_CORRECTIONS_MAX
    assert debrief["culture_note"]["maxLength"] == LANGUAGE_NOTE_MAX_CHARS


def test_the_card_says_the_gender_of_the_partner_it_invents() -> None:
    # 25 Nov 2026: a partner the card named « Marta » has no gender anybody but its writer
    # knows, and a spoken session gave her whatever voice the language named.
    written = card().model_dump(mode="json") | {"partner_gender": "female"}
    assert SituationCard.model_validate(written).partner_gender == "female"
    # A card written before the field was asked reads as it was: no gender, the card whole.
    assert card().partner_gender is None
    assert "partner_gender" not in SituationCard.model_json_schema()["required"]


@pytest.mark.parametrize("word", ["woman", "F", "", 3])
def test_a_gender_outside_its_vocabulary_leaves_the_card_whole(word: Any) -> None:
    written = card().model_dump(mode="json") | {"partner_gender": word}
    kept = SituationCard.model_validate(written)
    assert kept.partner_gender is None and kept.partner_name == card().partner_name


def test_what_is_the_partners_alone_never_reaches_the_learners_card() -> None:
    assert PARTNER_ONLY == {"partner_brief", "partner_gender"}
    full = card(partner_gender="male")
    learner = CardView.model_validate(full.model_dump(exclude=set(PARTNER_ONLY)))
    assert set(learner.model_dump()) == set(full.model_dump()) - PARTNER_ONLY


def test_a_brief_a_little_past_its_bound_keeps_its_whole_sentences_and_the_card() -> None:
    # 24 Nov 2026: briefs of 1 724 to 1 904 characters refused whole paid cards. A brief now
    # running at most a quarter past its bound keeps its sentences within it (owner, 25 Nov).
    sentence = "The partner knows the 18:40 train is full and offers the 19:15 one. "
    written = (sentence * (LANGUAGE_CARD_BRIEF_MAX_CHARS // len(sentence) + 4)).strip()
    assert LANGUAGE_CARD_BRIEF_MAX_CHARS < len(written) <= LANGUAGE_CARD_BRIEF_MAX_CHARS * 1.25
    raw = card().model_dump(mode="json") | {"partner_brief": written}
    kept = SituationCard.model_validate(raw).partner_brief
    assert len(kept) <= LANGUAGE_CARD_BRIEF_MAX_CHARS and kept.endswith("offers the 19:15 one.")
    assert written.startswith(kept)


def test_a_reply_a_little_past_its_bound_keeps_its_whole_sentences() -> None:
    sentence = "Certo, il treno delle venti parte dal binario tre. "
    written = (sentence * (TRAINING_ACTOR_REPLY_MAX_CHARS // len(sentence) + 3)).strip()
    kept = PartnerReply.model_validate({"text": written}).text
    assert len(kept) <= TRAINING_ACTOR_REPLY_MAX_CHARS and kept.endswith("binario tre.")


def test_a_grammar_explanation_a_little_past_its_bound_keeps_the_grammar_point() -> None:
    sentence = "Après vorrei, le verbe reste à l'infinitif. "
    written = (sentence * (LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS // len(sentence) + 2)).strip()
    focus = {"title": "Le conditionnel", "explanation": written, "examples": ["Vorrei"]}
    answer = LanguageDebrief.model_validate_json(json.dumps(_debrief(grammar_focus=focus)))
    assert answer.grammar_focus is not None
    explanation = answer.grammar_focus.explanation
    assert len(explanation) <= LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS
    assert written.startswith(explanation) and explanation.endswith("infinitif.")
