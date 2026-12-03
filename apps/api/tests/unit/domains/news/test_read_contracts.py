"""User-selected narrowing terms cannot silently become an unfiltered query."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.domains.news.api_schemas import NewsUncertainReplacement
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.schemas import NewsTopicRules

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("term", ["\u0301", "\u0301\u0300", "\ud800"])
def test_unmatchable_topic_term_is_rejected(term: str) -> None:
    with pytest.raises(ValidationError):
        NewsTopicRules(label="Rule", include=(term,))


def test_erased_nonblank_search_is_rejected_instead_of_showing_everything() -> None:
    with pytest.raises(ValidationError):
        NewsQuery(search="\u0301")
    assert NewsQuery(search="  ").search is None
    assert NewsQuery(search=" Électricité  工业 ").search == "electricite 工业"


@pytest.mark.parametrize("value", ["private text", "private", "en%", "en--US", "\ud800"])
def test_source_language_filter_refuses_words_and_sql_patterns(value: str) -> None:
    with pytest.raises(ValidationError):
        NewsQuery(source_language=value)


def test_source_language_filter_canonicalizes_selector() -> None:
    assert NewsQuery(source_language=" EN_us ").source_language == "en-us"


@pytest.mark.parametrize("value", [None, False, "true", 1])
def test_uncertain_replacement_requires_explicit_boolean_acknowledgement(value: object) -> None:
    with pytest.raises(ValidationError):
        NewsUncertainReplacement.model_validate(
            {"job_id": uuid4(), "acknowledge_extra_cost": value}
        )
