"""The exercise's language is the counterpart's alone: the coach keeps the person's own."""

import json
import re

import pytest
from pydantic import ValidationError

from src.core.exceptions import BaseAPIException
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.service import TrainingService
from src.domains.training.theatre import exchange_language, live_prompt, messages_for
from tests.helpers.training_calls import read_by

pytestmark = pytest.mark.unit


def _content(exchange: str | None) -> AttemptContent:
    return AttemptContent(
        preparation=Preparation.model_validate(
            {"title": "Rehearse", "goal": "Refuse politely", "exchange_language": exchange}
        )
    )


def _context(text: str) -> dict[str, object]:
    """The private JSON a prompt carries, read back from its wrapped block."""
    found = re.search(r'\{"language".*\}', text, flags=re.DOTALL)
    assert found is not None
    payload = json.loads(found.group(0))
    assert isinstance(payload, dict)
    return payload


def _private_input(purpose: str, content: AttemptContent, language: str) -> dict[str, object]:
    """What a written call read, its scene and its conversation together."""
    return read_by(str(message.content) for message in messages_for(purpose, content, language))


def test_the_counterpart_speaks_the_exercise_language_in_writing_and_aloud() -> None:
    content = _content("en")

    assert exchange_language(content, "fr") == "en"
    assert _private_input("actor", content, "fr")["language"] == "en"
    assert _context(live_prompt(content, "fr"))["language"] == "en"


@pytest.mark.parametrize("purpose", ["feedback", "research_before", "research_during"])
def test_the_coach_and_the_search_keep_the_persons_own_language(purpose: str) -> None:
    payload = _private_input(purpose, _content("en"), "fr")

    assert payload["language"] == "fr"
    # The coach still reads which language the exchange was held in.
    preparation = payload["preparation"]
    assert isinstance(preparation, dict) and preparation["exchange_language"] == "en"


def test_an_exercise_naming_no_language_follows_the_person() -> None:
    content = _content(None)

    assert exchange_language(content, "de") == "de"
    assert _private_input("actor", content, "de")["language"] == "de"
    assert _context(live_prompt(content, "de"))["language"] == "de"


def test_a_stored_preparation_older_than_the_field_reads_as_no_language() -> None:
    stored = {"title": "Rehearse", "goal": "Refuse politely"}

    assert Preparation.model_validate(stored).exchange_language is None


def test_chinese_is_named_by_the_backend_canonical_code() -> None:
    assert _content("zh-CN").preparation.exchange_language == "zh-CN"


@pytest.mark.parametrize("unknown", ["zh", "EN", "english", "pt", ""])
def test_a_language_outside_the_six_is_refused(unknown: str) -> None:
    with pytest.raises(ValidationError):
        _content(unknown)


def test_a_retried_passage_keeps_the_language_its_dialogue_was_held_in() -> None:
    inherited = _content("en")

    TrainingService._inherited_preparation(inherited, inherited.preparation, None)
    with pytest.raises(BaseAPIException):
        TrainingService._inherited_preparation(inherited, _content("es").preparation, None)
    with pytest.raises(BaseAPIException):
        TrainingService._inherited_preparation(inherited, _content(None).preparation, None)
