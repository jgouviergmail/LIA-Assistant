"""A doubt travels with the view it concerns; a view without one keeps the form it always had."""

import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from src.domains.news.contracts import NewsContentKind
from src.domains.news.translation.evidence import (
    PREVIEW_BLOCK,
    TITLE_BLOCK,
    assemble_view,
    figure_marks,
    listed_doubts,
    listed_words,
)
from src.domains.news.translation.judgement import judge_translation
from src.domains.news.translation.schemas import (
    NewsFigureMark,
    NewsLanguageMark,
    NewsLocaleView,
)
from src.infrastructure.web_content.html import NewsBlock
from tests.unit.domains.news.test_translation_judgement import (
    FR_METHOD,
    FR_SURVEY_WRONG,
    JA_METHOD,
    JA_SURVEY,
    answered,
    by_block,
    publication_of,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 24, 20, tzinfo=UTC)


def _view(*marks: NewsFigureMark | NewsLanguageMark) -> NewsLocaleView:
    return NewsLocaleView(
        language="fr",
        title="Un titre",
        preview="Un chapô.",
        preview_truncated=False,
        blocks=(NewsBlock("one", "paragraph", "Un paragraphe."),),
        content_kind=NewsContentKind.FULL,
        translated_at=NOW,
        marks=marks,
    )


async def test_the_assembled_view_shows_the_translation_and_carries_its_marks() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD), NewsBlock("survey", "paragraph", JA_SURVEY)
    )
    pairs = answered(publication, by_block({"method": FR_METHOD, "survey": FR_SURVEY_WRONG}))
    judgement = await judge_translation(publication, pairs)

    view = assemble_view(publication, pairs, marks=judgement.marks, now=NOW)

    # The translation is what is shown; the publisher's words stand beside it, never in its place.
    assert [block.text for block in view.blocks] == [FR_METHOD, FR_SURVEY_WRONG]
    assert view.marks == (NewsFigureMark(block_id="survey", original=JA_SURVEY),)


def test_a_view_without_a_mark_is_stored_as_it_always_was() -> None:
    """A build from before the marks refuses a field it does not know: none is written."""
    stored = json.loads(_view().model_dump_json())

    assert sorted(stored) == [
        "blocks",
        "content_kind",
        "language",
        "preview",
        "preview_truncated",
        "title",
        "translated_at",
        "treatment",
    ]
    assert NewsLocaleView.model_validate(stored) == _view()


def test_a_marked_view_reads_back_with_each_mark_as_its_kind() -> None:
    view = _view(
        NewsFigureMark(block_id="one", original="原文の段落。"),
        NewsLanguageMark(block_id="one", language="en"),
    )

    stored = json.loads(view.model_dump_json())

    assert stored["marks"] == [
        {"kind": "figures", "block_id": "one", "original": "原文の段落。"},
        {"kind": "language", "block_id": "one", "language": "en"},
    ]
    assert NewsLocaleView.model_validate(stored) == view


def test_a_mark_of_an_unknown_kind_is_refused() -> None:
    stored = json.loads(_view().model_dump_json())
    stored["marks"] = [{"kind": "tone", "block_id": "one"}]

    with pytest.raises(ValidationError):
        NewsLocaleView.model_validate(stored)


def test_the_listed_parts_in_doubt_are_named_title_first_with_the_publishers_words() -> None:
    """A list shows a title and its lead: a doubt in the body, or about a language, is no figure
    of theirs."""
    view = _view(
        NewsFigureMark(block_id="one", original="段落"),
        NewsFigureMark(block_id=PREVIEW_BLOCK, original="要約"),
        NewsLanguageMark(block_id=TITLE_BLOCK, language="en"),
        NewsFigureMark(block_id=TITLE_BLOCK, original="見出し"),
    )

    assert list(listed_doubts(view).items()) == [("title", "見出し"), ("preview", "要約")]
    assert listed_doubts(_view(NewsFigureMark(block_id="one", original="段落"))) == {}
    assert listed_doubts(_view()) == {}


def test_a_list_is_given_a_figure_in_doubt_and_never_words_in_another_language() -> None:
    """A list is read in the reader's language; a doubt of a part it is not given is not told."""
    doubtful = listed_words(_view(NewsFigureMark(block_id=TITLE_BLOCK, original="見出し")))
    foreign = listed_words(
        _view(
            NewsLanguageMark(block_id=TITLE_BLOCK, language="en"),
            NewsFigureMark(block_id=TITLE_BLOCK, original="見出し"),
            NewsFigureMark(block_id=PREVIEW_BLOCK, original="要約"),
        )
    )

    assert (doubtful.title, doubtful.preview) == ("Un titre", "Un chapô.")
    assert doubtful.figures_to_check == ("title",)
    assert (foreign.title, foreign.preview) == (None, "Un chapô.")
    assert foreign.figures_to_check == ("preview",)

    lead = listed_words(
        _view(
            NewsLanguageMark(block_id=PREVIEW_BLOCK, language="en"),
            NewsFigureMark(block_id=PREVIEW_BLOCK, original="要約"),
        )
    )

    assert (lead.title, lead.preview, lead.figures_to_check) == ("Un titre", None, ())


def test_only_the_figures_of_the_blocks_given_away_travel_with_them() -> None:
    kept = NewsFigureMark(block_id="one", original="段落")
    view = _view(
        kept,
        NewsLanguageMark(block_id="one", language="en"),
        NewsFigureMark(block_id=TITLE_BLOCK, original="見出し"),
    )

    assert figure_marks(view, view.blocks) == (kept,)
    assert figure_marks(view, ()) == ()
