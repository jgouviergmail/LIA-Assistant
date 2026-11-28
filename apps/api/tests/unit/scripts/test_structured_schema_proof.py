"""The schema proof's reading of an answer that was not read (LS-2, ADR-306).

The proof is only worth its money if it tells a request SHAPE a provider did not follow from a
VALUE that broke a rule of the read: the first is what it looks for, the second is the fault of
its own artificial prompt. Its prompt therefore states the bounds the read enforces, and what
it files never carries a word of the answer.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field, ValidationError, field_validator

from scripts.llm.structured_schema_proof import PROMPT, prompt_for, read_verdict, stated_bounds
from src.infrastructure.llm.structured_output_errors import StructuredOutputError

pytestmark = pytest.mark.unit

SECRET = "a word of the answer"


class _Line(BaseModel):
    text: str = Field(min_length=3, max_length=80)
    weight: int = Field(ge=1, le=5)


class _Answer(BaseModel):
    title: str = Field(min_length=3)
    lines: list[_Line] = Field(min_length=1, max_length=4)
    note: str | None = Field(default=None, max_length=20)
    code: str = Field(pattern=r"^[A-Z]{2}$")
    kind: str

    @field_validator("kind")
    @classmethod
    def _known(cls, value: str) -> str:
        if value == "unknown":
            raise ValueError(f"not a kind: {value}")
        return value


class _Free(BaseModel):
    title: str
    lines: list[str]


def _refusal(payload: dict[str, object]) -> ValidationError:
    with pytest.raises(ValidationError) as raised:
        _Answer.model_validate(payload)
    return raised.value


def _failed(cause: Exception | None) -> StructuredOutputError:
    return StructuredOutputError("not read", "provider", "_Answer", original_error=cause)


def _valid() -> dict[str, object]:
    return {
        "title": "Fine",
        "lines": [{"text": "long enough", "weight": 2}],
        "note": None,
        "code": "AB",
        "kind": "plain",
    }


def test_a_value_that_broke_a_rule_is_a_content_refusal() -> None:
    """The shape came back as asked: a length, a range, a pattern and a validator refused it."""
    payload = {
        **_valid(),
        "title": "No",
        "code": "abc",
        "kind": "unknown",
        "lines": [{"text": "ok", "weight": 9}],
    }

    verdict, detail = read_verdict(_failed(_refusal(payload)))

    assert verdict == "content_refused"
    assert "string_too_short" in detail and "title" in detail
    assert "less_than_equal" in detail and "lines.0.weight" in detail
    assert "string_pattern_mismatch" in detail and "value_error" in detail


@pytest.mark.parametrize(
    "broken",
    [
        {"title": None},  # the wrong type
        {"lines": "none"},  # not a list
        {"lines": [{"text": "long enough"}]},  # a key of a nested object left out
    ],
)
def test_a_shape_that_was_not_followed_is_said_broken(broken: dict[str, object]) -> None:
    verdict, _detail = read_verdict(_failed(_refusal({**_valid(), **broken})))

    assert verdict == "shape_broken"


def test_a_missing_key_is_a_broken_shape() -> None:
    payload = _valid()
    del payload["code"]

    verdict, detail = read_verdict(_failed(_refusal(payload)))

    assert verdict == "shape_broken"
    assert "missing" in detail and "code" in detail


def test_one_broken_shape_among_content_refusals_decides() -> None:
    payload = {**_valid(), "title": "No", "lines": "none"}

    verdict, _detail = read_verdict(_failed(_refusal(payload)))

    assert verdict == "shape_broken"


def test_the_read_s_verdict_is_found_where_the_door_chained_it() -> None:
    wrapped = RuntimeError("parse failed")
    wrapped.__cause__ = _refusal({**_valid(), "title": "No"})

    verdict, _detail = read_verdict(_failed(wrapped))

    assert verdict == "content_refused"


@pytest.mark.parametrize("cause", [None, RuntimeError("no tool call")])
def test_nothing_readable_is_no_answer(cause: Exception | None) -> None:
    verdict, _detail = read_verdict(_failed(cause))

    assert verdict == "no_answer"


def test_what_is_filed_never_carries_the_answer_s_words() -> None:
    """The types and the paths of the refusals, never an input nor a message built from one."""
    payload = {**_valid(), "kind": "unknown", "code": SECRET, "lines": [SECRET]}

    _verdict, detail = read_verdict(_failed(_refusal(payload)))

    assert SECRET not in detail and "unknown" not in detail


def test_the_bounds_the_read_enforces_are_stated_by_path() -> None:
    bounds = stated_bounds(_Answer)

    assert bounds == [
        "title: minLength 3",
        "lines: minItems 1, maxItems 4",
        "lines[].text: minLength 3, maxLength 80",
        "lines[].weight: minimum 1, maximum 5",
        "note: maxLength 20",
        "code: pattern ^[A-Z]{2}$",
    ]


def test_a_schema_with_no_bound_is_asked_the_plain_prompt() -> None:
    assert stated_bounds(_Free) == []
    assert prompt_for(_Free) == PROMPT


def test_the_prompt_states_every_bound_it_must_stay_within() -> None:
    asked = prompt_for(_Answer)

    assert asked.startswith(PROMPT)
    for bound in stated_bounds(_Answer):
        assert bound in asked
