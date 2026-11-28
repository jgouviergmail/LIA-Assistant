"""A part of a paid answer outside its bound leaves it; the answer, and its schema, stay."""

import json
from collections.abc import MutableMapping
from typing import Annotated, Any

import pytest
import structlog
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from src.domains.training.tolerant import items_within, optional_part, prose_within

pytestmark = pytest.mark.unit

_Short = Annotated[str, StringConstraints(max_length=5)]


class _Item(BaseModel):
    word: _Short


class _Answer(BaseModel):
    required: _Short
    items: Annotated[list[_Item], items_within(_Item, "items", 2)] = Field(
        default_factory=list, max_length=2
    )
    note: Annotated[_Item | None, optional_part("note", None)] = None
    remark: Annotated[_Short, optional_part("remark", "")] = ""


def _dropped(logs: list[MutableMapping[str, Any]]) -> list[MutableMapping[str, Any]]:
    return [log for log in logs if log["event"] == "training_answer_parts_dropped"]


def test_an_item_outside_its_bound_leaves_the_list_and_the_list_keeps_its_bound() -> None:
    raw = {
        "required": "ok",
        "items": [{"word": "a"}, {"word": "WORDS-TOO-LONG"}, {"word": "b"}, {"word": "c"}],
    }
    with structlog.testing.capture_logs() as logs:
        answer = _Answer.model_validate_json(json.dumps(raw))
    assert [item.word for item in answer.items] == ["a", "b"]
    (entry,) = _dropped(logs)
    assert entry["answer_field"] == "items" and entry["invalid_count"] == 1
    assert entry["cut_count"] == 1 and entry["error_types"] == ["string_too_long"]
    assert "WORDS-TOO-LONG" not in json.dumps(logs, default=str)


def test_an_optional_part_outside_its_bound_reads_as_absent() -> None:
    raw = {"required": "ok", "note": {"word": "SECRET-WORDS"}, "remark": "SECRET-REMARK"}
    with structlog.testing.capture_logs() as logs:
        answer = _Answer.model_validate_json(json.dumps(raw))
    assert answer.note is None and answer.remark == ""
    assert {entry["answer_field"] for entry in _dropped(logs)} == {"note", "remark"}
    assert "SECRET" not in json.dumps(logs, default=str)


def test_a_required_field_outside_its_bound_still_refuses_the_answer() -> None:
    with pytest.raises(ValidationError):
        _Answer.model_validate_json(json.dumps({"required": "far too long"}))


class _Nested(BaseModel):
    words: Annotated[list[_Short], items_within(_Short, "words", 1)] = Field(max_length=1)


class _Outer(BaseModel):
    groups: Annotated[list[_Nested], items_within(_Nested, "groups", 3)] = Field(max_length=3)


def test_a_part_dropped_inside_a_kept_item_is_said_once() -> None:
    raw = {"groups": [{"words": ["a", "b", "c"]}]}
    with structlog.testing.capture_logs() as logs:
        answer = _Outer.model_validate_json(json.dumps(raw))
    assert answer.groups[0].words == ["a"]
    assert [(entry["answer_field"], entry["cut_count"]) for entry in _dropped(logs)] == [
        ("words", 2)
    ]


def test_nothing_dropped_is_said_as_nothing() -> None:
    with structlog.testing.capture_logs() as logs:
        _Answer.model_validate_json(json.dumps({"required": "ok", "items": [{"word": "a"}]}))
    assert _dropped(logs) == []


def test_the_published_schema_keeps_every_bound() -> None:
    properties = _Answer.model_json_schema()["properties"]
    assert properties["items"]["maxItems"] == 2
    assert properties["remark"]["maxLength"] == 5


class _Prose(BaseModel):
    """A required prose field of 100 characters, cut at a sentence when it overruns a little."""

    text: Annotated[str, prose_within("text", 100)] = Field(max_length=100)


def _sentences(count: int, length: int = 30) -> str:
    return " ".join("x" * (length - 2) + "." for _ in range(count))


def test_a_prose_within_its_bound_is_kept_as_written() -> None:
    text = _sentences(3)
    assert _Prose(text=text).text == text


def test_a_prose_a_little_past_its_bound_is_cut_at_its_last_whole_sentence() -> None:
    # Owner decision 25 Nov 2026: a required text up to 25 % past its bound is cut at its last
    # whole sentence within the bound; the paid answer stays, the cut is said.
    text = _sentences(4)  # 119 characters: 19 % past 100
    with structlog.testing.capture_logs() as logs:
        kept = _Prose(text=text).text
    assert kept == _sentences(3)
    assert len(kept) <= 100
    (entry,) = [log for log in logs if log["event"] == "training_answer_parts_cut"]
    assert entry == {
        "event": "training_answer_parts_cut",
        "log_level": "info",
        "answer_field": "text",
        "written_chars": 119,
        "kept_chars": len(kept),
    }


@pytest.mark.parametrize(
    "text",
    [
        _sentences(5),  # 149 characters: 49 % past the bound
        "x" * 110,  # no sentence ends within the bound
        "x" * 40 + "." + "y" * 70,  # the cut would keep less than half
    ],
)
def test_a_prose_far_past_its_bound_or_with_no_clean_cut_still_refuses(text: str) -> None:
    with pytest.raises(ValidationError):
        _Prose(text=text)


def test_a_cut_reads_the_full_stops_of_every_language() -> None:
    chinese = "我们在广场上喝咖啡。" * 12  # 120 characters, ten per sentence
    kept = _Prose(text=chinese).text
    assert kept == "我们在广场上喝咖啡。" * 10


def test_the_margins_of_a_prose_are_no_part_of_its_bound() -> None:
    # A text that fits once its surrounding whitespace is stripped keeps every word: its last
    # words carry no full stop, so a cut would have lost them.
    words = _sentences(3) + " and so on"  # 99 characters
    assert _Prose(text=f"  {words}\n\n").text == words


@pytest.mark.parametrize(
    "closed", ['"Yes."', "« Oui. »", "« Oui.\u202f»", "„Ja.“", "(see below.)", "Fin…"]
)
def test_a_cut_keeps_the_quote_or_bracket_that_closes_its_sentence(closed: str) -> None:
    text = "x" * 60 + " " + closed + " " + "y" * 40 + "."
    assert _Prose(text=text).text == "x" * 60 + " " + closed


def test_a_full_width_cut_keeps_the_quote_that_closes_its_sentence() -> None:
    sentence = "他说：“我们在广场上喝咖啡。”"  # 15 characters
    assert _Prose(text=sentence * 8).text == sentence * 6


def test_an_opening_quote_after_a_full_stop_is_left_to_the_next_sentence() -> None:
    text = "x" * 60 + '. "Wait," she said, ' + "y" * 40 + "."
    assert _Prose(text=text).text == "x" * 60 + "."


def test_a_cut_never_ends_inside_a_number_the_bound_splits() -> None:
    # The bound falls just after the full stop of "3.14": that stop ends no sentence.
    text = "x" * 59 + ". " + "y" * 36 + " 3.14 " + "z" * 10 + "."
    assert text[99] == "." and text[100] == "1"
    assert _Prose(text=text).text == "x" * 59 + "."
