"""A figure in doubt is said by every surface that shows the words holding it (ADR-402 (t)).

A paid title is shown with its doubt instead of being refused: that is only honest if whoever
shows it says so. Here, what is proven without a database: the list's projection, the chat's
reference, text and card, and the feed's card. The surfaces that read PostgreSQL are proven in
``tests/integration/domains/news/test_figures_to_check_pg.py``; that no surface is forgotten, by
``test_figure_doubt_is_said_guard.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_news import news_label
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.news_article_card import NewsArticleCard
from src.domains.agents.news.projection import NewsArticleItem, page_item
from src.domains.agents.news.reading import prepared_text, publisher_words
from src.domains.agents.news.references import encode_ref
from src.domains.agents.tools.text_window import window_of
from src.domains.feed.sources.news import news_card
from src.domains.news.contracts import NewsContentKind
from src.domains.news.read_schemas import NewsItem
from src.domains.news.translation.evidence import PREVIEW_BLOCK, TITLE_BLOCK
from src.domains.news.translation.schemas import (
    NewsBlockMark,
    NewsContentRef,
    NewsFigureMark,
    NewsLanguageMark,
    NewsListedPart,
    NewsLocaleView,
    NewsReadContext,
)
from src.infrastructure.web_content.html import NewsBlock
from tests.helpers.news_lists import listed_article

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 25, 3, tzinfo=UTC)
TITLE = "Une enquête auprès de 12 000 personnes"
JA_TITLE = "千二百人を対象とした調査"


def _listed(*parts: NewsListedPart) -> NewsItem:
    """An article of the lists whose translation is in doubt over these parts."""
    return listed_article(TITLE, figures_to_check=parts)


def _view(*marks: NewsBlockMark, blocks: tuple[NewsBlock, ...] = ()) -> NewsLocaleView:
    return NewsLocaleView(
        language="fr",
        title=TITLE,
        preview="Un chapô.",
        preview_truncated=False,
        blocks=blocks,
        content_kind=NewsContentKind.FULL,
        translated_at=NOW,
        marks=marks,
    )


def _card(language: str, **changes: object) -> str:
    data = {
        "id": encode_ref(NewsContentRef(saved_id=uuid4())),
        "title": TITLE,
        "preview": "Un chapô.",
        "source_label": "Le Journal",
        "translation": "ready",
        "language": language,
        "figures_to_check": ["title"],
    } | changes
    return NewsArticleCard().render(data, RenderContext(language=language))


# --- The lists -------------------------------------------------------------------------------


def test_a_list_is_told_which_of_the_parts_it_shows_holds_the_doubt() -> None:
    assert _listed("title", "preview").figures_to_check == ("title", "preview")
    assert _listed("preview").figures_to_check == ("preview",)
    assert _listed().figures_to_check == ()


def test_an_article_with_no_words_to_show_has_no_doubt_to_say() -> None:
    waiting = listed_article(TITLE, translation="pending")

    assert (waiting.title, waiting.figures_to_check) == (None, ())


# --- The chat --------------------------------------------------------------------------------


def test_the_chat_s_reference_carries_the_doubt_and_says_nothing_when_there_is_none() -> None:
    context = NewsReadContext(uuid4(), "fr")

    told = page_item(_listed("title"), context).model_dump(mode="json")
    plain = page_item(_listed(), context).model_dump(mode="json")

    assert told["figures_to_check"] == ["title"]
    # Nothing is paid, nor kept in a discussion, for the usual article: the field is absent.
    assert "figures_to_check" not in plain


def test_a_reference_kept_by_a_discussion_before_the_doubts_existed_still_validates() -> None:
    kept = page_item(_listed(), NewsReadContext(uuid4(), "fr")).model_dump(mode="json")

    assert NewsArticleItem.model_validate(kept).figures_to_check == ()


def test_the_text_the_chat_reads_gives_the_publisher_s_words_before_a_figure_in_doubt() -> None:
    blocks = (
        NewsBlock("method", "paragraph", "Une méthode nouvelle."),
        NewsBlock("survey", "paragraph", "12 000 personnes ont répondu."),
        NewsBlock("end", "paragraph", "La suite en mars."),
    )
    body = _view(
        NewsFigureMark(block_id="survey", original="千二百人が回答した。"),
        # A paragraph left in its own language is no figure to check.
        NewsLanguageMark(block_id="end", language="en"),
        blocks=blocks,
    )

    text = prepared_text(body)

    before, note, survey, after = text.split("\n\n")
    assert (before, survey, after) == tuple(block.text for block in blocks)
    assert "千二百人が回答した。" in note and note.startswith("[") and note.endswith("]")
    assert prepared_text(_view(blocks=blocks)) == "\n\n".join(block.text for block in blocks)


@pytest.mark.parametrize("budget", [8, 20, 40, 80])
def test_no_window_of_the_text_gives_the_figure_before_its_doubt(budget: int) -> None:
    """The text is read by windows: the doubt comes first, so a cut never separates them wrongly."""
    survey = "Au total, 12 000 personnes ont répondu à cette enquête."
    body = _view(
        NewsFigureMark(block_id="survey", original="千二百人が回答した。"),
        blocks=(
            NewsBlock("method", "paragraph", "Une méthode nouvelle est décrite par l'équipe."),
            NewsBlock("survey", "paragraph", survey),
        ),
    )
    text = prepared_text(body)

    read = ""
    offset: int | None = 0
    while offset is not None:
        window = window_of(text, offset, budget)
        read += window.content
        if "12 000" in read:
            assert "千二百人が回答した。" in read
        offset = window.next_offset
    assert read == text


def test_the_title_and_the_lead_in_doubt_come_with_the_publisher_s_own_words() -> None:
    metadata = _view(
        NewsFigureMark(block_id=PREVIEW_BLOCK, original="要約"),
        NewsFigureMark(block_id=TITLE_BLOCK, original=JA_TITLE),
    )

    assert publisher_words(metadata) == {"publisher_words": {"title": JA_TITLE, "preview": "要約"}}
    assert publisher_words(_view()) == {}
    assert publisher_words(None) == {}


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_the_chat_s_card_says_the_doubt_in_the_reader_s_language(language: str) -> None:
    sign = news_label("figures_to_check", language)

    assert sign in _card(language)
    assert sign not in _card(language, figures_to_check=[])
    # A card with no words to show has no figure to doubt.
    assert sign not in _card(language, translation="pending")


def test_the_card_of_a_discussion_older_than_the_doubts_is_drawn_as_before() -> None:
    sign = news_label("figures_to_check", "fr")

    assert sign not in _card("fr", figures_to_check=None)


# --- The feed --------------------------------------------------------------------------------


def test_the_feed_s_card_carries_the_doubt_as_a_fact_and_only_then() -> None:
    (doubtful,) = news_card(_listed("preview")).facts
    (plain,) = news_card(_listed()).facts

    assert doubtful.values["figures_to_check"] is True
    assert "figures_to_check" not in plain.values
