"""What a person may ask of News explicitly, and how many articles each act reads."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.constants import (
    NEWS_AI_COMPARISON_MAX,
    NEWS_AI_POINT_ARTICLES_MAX,
    NEWS_AI_SELECTION_MAX,
    NEWS_PAGE_SIZE_MAX,
)
from src.domains.news.ai.planning import assist_slot
from src.domains.news.ai.requests import MANUAL_ASSISTS, NewsAssistCommand, NewsAssistHistoryQuery
from src.domains.news.ai.schemas import NewsAssistKind

pytestmark = pytest.mark.unit


def _refs(count: int) -> list[dict[str, str]]:
    return [{"article_id": str(uuid4()), "revision_id": str(uuid4())} for _ in range(count)]


def _command(action: str, count: int, **own: object) -> NewsAssistCommand:
    return NewsAssistCommand.model_validate(
        {"command_id": str(uuid4()), "action": action, "refs": _refs(count), **own}
    )


def test_the_scheduled_only_acts_are_never_asked_by_hand() -> None:
    assert set(NewsAssistKind) - set(MANUAL_ASSISTS) == {
        NewsAssistKind.CLASSIFY,
        NewsAssistKind.GROUP,
    }
    for action in ("classify", "group"):
        with pytest.raises(ValidationError, match="news_ai_manual_action"):
            _command(action, 2, scope="preview")


@pytest.mark.parametrize("action", ["summarize", "explain"])
def test_an_article_act_reads_exactly_one_prepared_body(action: str) -> None:
    assert _command(action, 1).scope == "body"
    with pytest.raises(ValidationError, match="news_ai_selection_size"):
        _command(action, 2)
    with pytest.raises(ValidationError, match="news_ai_preview_selection_only"):
        _command(action, 1, scope="preview")


def test_a_question_needs_its_words_and_no_other_act_takes_any() -> None:
    assert _command("question", 1, question="Who signed?").question == "Who signed?"
    with pytest.raises(ValidationError, match="news_ai_question_required"):
        _command("question", 1)
    with pytest.raises(ValidationError, match="news_ai_question_required"):
        _command("summarize", 1, question="Who signed?")


def test_a_comparison_reads_two_to_its_published_ceiling() -> None:
    assert len(_command("compare", NEWS_AI_COMPARISON_MAX, scope="preview").refs) == (
        NEWS_AI_COMPARISON_MAX
    )
    assert _command("compare", 2).scope == "body"
    for count in (1, NEWS_AI_COMPARISON_MAX + 1):
        with pytest.raises(ValidationError, match="news_ai_selection_size"):
            _command("compare", count, scope="preview")


def test_a_digest_of_a_selection_reads_previews_only_and_as_many_articles_as_a_page_shows() -> None:
    # « A point on what I see » reads the articles the page shows, at any of its lengths
    # (owner, 2026-12-02): its ceiling is the longest page, not a scheduled reading's.
    assert NEWS_AI_POINT_ARTICLES_MAX == NEWS_PAGE_SIZE_MAX > NEWS_AI_SELECTION_MAX
    whole = _command("digest", NEWS_AI_POINT_ARTICLES_MAX, scope="preview")
    assert len(whole.refs) == NEWS_AI_POINT_ARTICLES_MAX and whole.scope == "preview"
    # One article is a summary's work; a digest speaks of several.
    with pytest.raises(ValidationError, match="news_ai_selection_size"):
        _command("digest", 1, scope="preview")
    with pytest.raises(ValidationError):
        _command("digest", NEWS_AI_POINT_ARTICLES_MAX + 1, scope="preview")
    # It never opens a body: the default scope is refused, not silently narrowed.
    with pytest.raises(ValidationError, match="news_ai_digest_reads_previews"):
        _command("digest", 3)
    # A wider command field widens no other act: each keeps its own ceiling.
    with pytest.raises(ValidationError, match="news_ai_selection_size"):
        _command("compare", NEWS_AI_SELECTION_MAX, scope="preview")
    with pytest.raises(ValidationError, match="news_ai_selection_size"):
        _command("summarize", NEWS_AI_SELECTION_MAX)


def test_a_selection_cannot_name_an_article_twice() -> None:
    twice = _refs(1) * 2
    with pytest.raises(ValidationError, match="news_ai_duplicate_reference"):
        NewsAssistCommand.model_validate(
            {"command_id": str(uuid4()), "action": "digest", "refs": twice, "scope": "preview"}
        )


def test_the_history_of_a_selection_is_readable_at_the_same_ceiling() -> None:
    query = NewsAssistHistoryQuery.model_validate({"refs": _refs(NEWS_AI_POINT_ARTICLES_MAX)})
    assert len(query.refs) == NEWS_AI_POINT_ARTICLES_MAX
    with pytest.raises(ValidationError):
        NewsAssistHistoryQuery.model_validate({"refs": _refs(NEWS_AI_POINT_ARTICLES_MAX + 1)})


def test_a_digest_runs_on_the_curator_slot_whoever_asks() -> None:
    assert assist_slot(NewsAssistKind.DIGEST) == "news_curator"
    assert assist_slot(NewsAssistKind.SUMMARIZE) == "news_article"
