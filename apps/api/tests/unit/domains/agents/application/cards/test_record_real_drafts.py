"""What the corpus of real drafts keeps, and that the kept file is the recorder's own.

A declared card is only as true as the envelopes it is held to. The recorder
decides which ones stay: these tests hold its two decisions — what makes two
envelopes teach a card the same thing, and which few are kept — and that the
committed corpus is exactly what it would write again (never a hand edit).
"""

from __future__ import annotations

import json

import pytest

from tests.unit.domains.agents.application.cards.record_real_drafts import (
    CORPUS,
    ENVELOPE_MAX_CHARS,
    SHAPES_PER_OPERATION,
    kept,
    shape_of,
    written,
)

pytestmark = pytest.mark.unit


def _envelope(before: object, after: object) -> dict[str, object]:
    return {"operation_id": "thing.update", "before": before, "after": after}


def _recorded(*envelopes: dict[str, object]) -> dict[str, dict[str, str]]:
    return {
        "thing.update": {
            shape_of(envelope): json.dumps(envelope, sort_keys=True) for envelope in envelopes
        }
    }


class TestShape:
    def test_another_free_text_teaches_a_card_nothing_new(self) -> None:
        one = _envelope({"thing": {"text": "Call the dentist"}}, {"thing": {"text": "Call Ada"}})
        other = _envelope({"thing": {"text": "Buy some bread"}}, {"thing": {"text": "Buy milk"}})
        assert shape_of(one) == shape_of(other)

    def test_another_closed_value_is_another_shape(self) -> None:
        """A card says « blocked » and « active » differently, and warns of one alone."""
        blocked = _envelope({"thing": {"status": "blocked"}}, {"thing": None})
        active = _envelope({"thing": {"status": "active"}}, {"thing": None})
        assert shape_of(blocked) != shape_of(active)

    def test_a_switch_and_the_sign_of_a_count_are_part_of_the_shape(self) -> None:
        shapes = {
            shape_of(_envelope({"thing": {"kept": kept_, "count": count}}, {"thing": None}))
            for kept_ in (True, False)
            for count in (0, 3, 7)
        }
        assert len(shapes) == 4

    def test_a_side_that_names_a_leaf_to_say_nothing_is_there_is_a_shape_of_its_own(self) -> None:
        """A card may read the absence (« nothing learned yet »): it needs such a draft."""
        learned = _envelope({"learning": {"replaces": {"mails": 12}}}, {"learning": None})
        nothing = _envelope({"learning": {"replaces": None}}, {"learning": None})
        assert shape_of(learned) != shape_of(nothing)
        assert len(kept(_recorded(learned, nothing))["thing.update"]) == 2

    def test_what_the_command_holds_is_part_of_the_shape(self) -> None:
        """A card reads the command too (the passage a person highlighted, the value asked)."""
        plain = {**_envelope({"thing": {"text": "A b"}}, {"thing": None}), "intent": {"note": None}}
        noted = {
            **_envelope({"thing": {"text": "A b"}}, {"thing": None}),
            "intent": {"note": "C d"},
        }
        assert shape_of(plain) != shape_of(noted)

    def test_a_value_that_changes_is_part_of_the_shape(self) -> None:
        same = _envelope({"thing": {"text": "A b"}}, {"thing": {"text": "A b"}})
        changed = _envelope({"thing": {"text": "A b"}}, {"thing": {"text": "C d"}})
        assert shape_of(same) != shape_of(changed)


class TestWhatIsKept:
    def test_the_fewest_envelopes_that_say_everything_are_kept(self) -> None:
        both = _envelope({"thing": {"text": "A b", "note": "C d"}}, {"thing": None})
        text_only = _envelope({"thing": {"text": "A b"}}, {"thing": None})
        note_only = _envelope({"thing": {"note": "C d"}}, {"thing": None})
        assert kept(_recorded(both, text_only, note_only))["thing.update"] == [
            json.dumps(both, sort_keys=True)
        ]

    def test_an_envelope_that_says_something_new_is_kept_beside_it(self) -> None:
        text_only = _envelope({"thing": {"text": "A b"}}, {"thing": None})
        note_only = _envelope({"thing": {"note": "C d"}}, {"thing": None})
        corpus = kept(_recorded(text_only, note_only))["thing.update"]
        assert sorted(corpus) == sorted(
            json.dumps(envelope, sort_keys=True) for envelope in (text_only, note_only)
        )

    def test_an_operation_keeps_a_bounded_number_of_envelopes(self) -> None:
        many = [_envelope({"thing": {f"field_{n}": "A b"}}, {"thing": None}) for n in range(20)]
        assert len(kept(_recorded(*many))["thing.update"]) == SHAPES_PER_OPERATION

    def test_an_oversized_envelope_is_kept_only_when_it_is_the_only_one(self) -> None:
        huge = _envelope({"thing": {"text": "A " * ENVELOPE_MAX_CHARS}}, {"thing": None})
        small = _envelope({"thing": {"note": "C d"}}, {"thing": None})
        assert kept(_recorded(huge, small))["thing.update"] == [json.dumps(small, sort_keys=True)]
        assert kept(_recorded(huge))["thing.update"] == [json.dumps(huge, sort_keys=True)]


def test_the_committed_corpus_is_exactly_what_the_recorder_writes() -> None:
    """A hand edit, a reordering or a stale selection rule would not survive a recording."""
    text = CORPUS.read_text(encoding="utf-8")
    corpus: dict[str, list[dict[str, object]]] = json.loads(text)
    recorded = {
        operation: {
            shape_of(envelope): json.dumps(envelope, ensure_ascii=False, sort_keys=True)
            for envelope in envelopes
        }
        for operation, envelopes in corpus.items()
    }
    assert written(kept(recorded)) == text
