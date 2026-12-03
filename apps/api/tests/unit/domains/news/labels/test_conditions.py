"""The conditions asked of an article are the qualified ones, and each has one judge."""

import json
from pathlib import Path

import pytest

from src.domains.llm_config.jev_gates import JEV_GATES
from src.domains.news.categories import JUDGED_CATEGORIES, NewsCategory
from src.domains.news.labels import conditions
from src.domains.news.labels.conditions import (
    COMMERCIAL_CONDITION,
    CONDITIONS_PROMPT,
    NEWS_CONDITIONS,
    RULES_PROMPT,
    article_state,
)
from src.domains.news.labels.verdict import CATEGORY_GATE, COMMERCIAL_GATE, USAGE

pytestmark = pytest.mark.unit

_QUALIFIED = Path(__file__).parents[4] / "fixtures" / "news_categories" / "qualified_questions.json"


def test_the_questions_are_the_ones_qualified_words_and_order() -> None:
    """A condition or a rule that changes, or moves, is a condition nobody measured."""
    qualified = json.loads(_QUALIFIED.read_text(encoding="utf-8"))
    asked = {key: question.model_dump(mode="json") for key, question in NEWS_CONDITIONS.items()}

    assert list(asked) == list(qualified)
    assert asked == qualified


def test_every_category_but_the_remainder_is_judged_and_advertising_is_no_category() -> None:
    assert set(NEWS_CONDITIONS) == {category.value for category in JUDGED_CATEGORIES} | {
        COMMERCIAL_CONDITION
    }
    assert COMMERCIAL_CONDITION not in {category.value for category in NewsCategory}


def test_each_condition_answers_to_exactly_one_declared_gate() -> None:
    """An answer no gate judges would be counted in no distribution and decided by nobody."""
    gates = JEV_GATES[USAGE]
    for key in NEWS_CONDITIONS:
        judges = [gate.key for gate in gates if gate.judges(key, None)]
        expected = COMMERCIAL_GATE if key == COMMERCIAL_CONDITION else CATEGORY_GATE
        assert judges == [expected], key


def test_a_condition_names_the_one_article_of_the_state() -> None:
    state = article_state("A title", "A lead", "fr")
    assert state == {"article": {"title": "A title", "lead": "A lead", "language": "fr"}}
    for key, question in NEWS_CONDITIONS.items():
        instructions = question.instructions
        assert isinstance(instructions, dict), key
        asked = instructions["question"]
        assert isinstance(asked, str) and "`article`" in asked, key
        assert question.criteria.true != question.criteria.false, key


def _lines(*keys: str) -> str:
    return "".join(f"{key}|c|h|f\n" for key in keys)


_EVERY = tuple(category.value for category in JUDGED_CATEGORIES)


@pytest.mark.parametrize(
    "lines",
    [
        # A category nobody judges.
        _lines("politics", COMMERCIAL_CONDITION),
        # A condition no category reads.
        _lines(*_EVERY, COMMERCIAL_CONDITION, "weather"),
        # The same condition twice.
        _lines(*_EVERY, COMMERCIAL_CONDITION, COMMERCIAL_CONDITION),
        # No advertising condition: curation would read nothing.
        _lines(*_EVERY),
    ],
)
def test_a_conditions_file_that_disagrees_with_the_vocabulary_stops_the_import(
    monkeypatch: pytest.MonkeyPatch, lines: str
) -> None:
    rules = conditions.read_prompt_file(RULES_PROMPT)
    served = {RULES_PROMPT: rules, CONDITIONS_PROMPT: lines}
    monkeypatch.setattr(conditions, "read_prompt_file", lambda name: served[name])

    with pytest.raises(RuntimeError, match="news_conditions_incomplete"):
        conditions._read_questions()
