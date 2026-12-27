"""What a finished translation cannot vouch for is said beside its block, never by losing the article.

Measured in production on 2026-12-24: the first whole articles of a Japanese source were paid for
three times and refused three times, each time by one rule judging one block. Their first batches
replayed (193 blocks), the figure rule refused 30 faithful blocks, and behind it the language rule
would have refused the article for three questions it quotes in English. A whole article is now
judged block by block: a doubt is a mark the page shows, and only an article left untranslated
beyond its bound is refused. A title and its lead carry their doubt the same way, and every
list that shows them says it; left in another language, they are refused: a list is read in
the reader's own.
"""

import threading
from collections.abc import Callable
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import (
    NEWS_TRANSLATION_CHUNK_MAX_CHARS,
    NEWS_TRANSLATION_POLICY,
    NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE,
)
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation import judgement as judgement_module
from src.domains.news.translation.evidence import PREVIEW_BLOCK, TITLE_BLOCK, source_blocks
from src.domains.news.translation.figures import figure_in_doubt
from src.domains.news.translation.judgement import judge_translation
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsFigureMark,
    NewsLanguageMark,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
    TranslationSpan,
    TranslationUnitSpec,
)
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

_SLOT = get_llm_config_for_agent(settings, "news_translation")

# Each sentence is long enough for the offline identifier to settle its language.
JA_METHOD = "研究チームは新しい測定方法を発表し、従来の方法よりも正確であることを実験で示しました。"
JA_STEPS = "この方法は三つの段階に分かれており、それぞれの段階で得られた結果を専門家が丁寧に確認していきます。"
JA_SURVEY = "調査には全国から1200人が参加し、そのうち3割が新しい測定方法を支持すると答えたと研究チームは説明しています。"
JA_NEXT = "結果は来年の春に改めて公表される予定で、詳しい資料も研究所のウェブサイトで合わせて公開されます。"
JA_TITLE = "研究チームが新しい測定方法を発表し、全国の1200人を対象とした調査では3割が支持すると回答しました"
FR_METHOD = (
    "L'équipe de recherche a présenté une nouvelle méthode de mesure et montré par l'expérience "
    "qu'elle est plus précise que la précédente."
)
FR_STEPS = (
    "Cette méthode se déroule en trois étapes, et les résultats sont vérifiés avec soin à "
    "chacune d'elles."
)
FR_SURVEY = (
    "L'enquête a réuni 1 200 participants de tout le pays, dont 30 % ont déclaré soutenir la "
    "nouvelle méthode, explique l'équipe."
)
FR_SURVEY_WRONG = FR_SURVEY.replace("1 200", "12 000")
FR_NEXT = (
    "Les résultats seront de nouveau publiés au printemps prochain, avec une documentation "
    "détaillée sur le site de l'institut."
)
FR_TITLE = (
    "L'équipe de recherche présente une nouvelle méthode de mesure, soutenue par 30 % des "
    "1 200 personnes interrogées"
)
EN_QUOTE = "The committee will publish its final recommendations before the end of the year."
EN_QUOTE_2 = (
    "Every member of the working group agreed that the measurements should be repeated twice."
)
EN_METHOD = (
    "The research team presented a new measurement method and showed by experiment that it is "
    "more accurate than the previous one."
)
EN_STEPS = "This method has three stages, and the results are carefully checked at each of them."
FR_NATIVE = (
    "Le conseil municipal a voté hier soir le budget de l'année prochaine après un long débat."
)
FR_NATIVE_2 = (
    "Les habitants du quartier demandent depuis longtemps la rénovation de la bibliothèque et du "
    "gymnase."
)

Pairs = list[tuple[TranslationUnitSpec, TranslatedUnit]]


def publication_of(
    *blocks: NewsBlock,
    part: TranslationPart = TranslationPart.BODY,
    title: str | None = None,
    summary: str = "",
    preserved: tuple[NewsBlock, ...] = (),
) -> TranslationPublication:
    source = NewsStoredContent(
        title=title,
        summary=summary,
        blocks=blocks,
        url=None,
        source_language=None,
        content_kind=NewsContentKind.FULL,
        published_at=None,
        modified_at=None,
        published_raw=None,
        modified_raw=None,
    )
    return TranslationPublication(
        ref=NewsContentRef(saved_id=uuid4()),
        language="fr",
        part=part,
        policy=NEWS_TRANSLATION_POLICY,
        source=source,
        preserved_blocks=preserved,
    )


def answered(publication: TranslationPublication, words: Callable[[TranslationSpan], str]) -> Pairs:
    """The whole plan of a publication, each span answered by the words given for it."""
    kept = {block.id for block in publication.preserved_blocks}
    plan = plan_translation(
        [
            block
            for block in source_blocks(publication.source, publication.part)
            if block.id not in kept
        ],
        language=publication.language,
        config=_SLOT,
        context_tokens=_SLOT.max_tokens + 16_000,
    )
    pairs: Pairs = []
    for unit in plan.units:
        spec = unit.translation
        assert spec is not None
        answer = TranslatedUnit(
            language=spec.language,
            blocks=[TranslatedBlock(id=span.id, text=words(span)) for span in spec.spans],
        )
        pairs.append((spec, answer))
    return pairs


def by_block(table: dict[str, str]) -> Callable[[TranslationSpan], str]:
    return lambda span: table[span.block_id]


async def test_a_faithful_article_is_published_without_a_mark() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD), NewsBlock("survey", "paragraph", JA_SURVEY)
    )
    pairs = answered(publication, by_block({"method": FR_METHOD, "survey": FR_SURVEY}))

    judgement = await judge_translation(publication, pairs)

    assert (judgement.refusal, judgement.marks) == (None, ())
    assert (judgement.spans, judgement.figure_doubts, judgement.foreign) == (2, 0, 0)


async def test_a_figure_in_doubt_is_said_beside_its_block_with_the_publishers_words() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD), NewsBlock("survey", "paragraph", JA_SURVEY)
    )
    pairs = answered(publication, by_block({"method": FR_METHOD, "survey": FR_SURVEY_WRONG}))

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert judgement.marks == (NewsFigureMark(block_id="survey", original=JA_SURVEY),)
    assert judgement.figure_doubts == 1


async def test_the_figures_are_read_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """A third party's text sets how long that takes, and the loop serves the conversations."""
    readers: list[int] = []

    def read(source: str, translation: str) -> bool:
        readers.append(threading.get_ident())
        return figure_in_doubt(source, translation)

    monkeypatch.setattr(judgement_module, "figure_in_doubt", read)
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD), NewsBlock("survey", "paragraph", JA_SURVEY)
    )
    pairs = answered(publication, by_block({"method": FR_METHOD, "survey": FR_SURVEY_WRONG}))

    judgement = await judge_translation(publication, pairs)

    assert [mark.block_id for mark in judgement.marks] == ["survey"]
    assert len(readers) == 2 and threading.get_ident() not in readers


async def test_a_doubt_in_one_part_of_a_long_block_carries_the_whole_block() -> None:
    long_text = JA_METHOD * (NEWS_TRANSLATION_CHUNK_MAX_CHARS // len(JA_METHOD) + 1) + JA_SURVEY
    publication = publication_of(NewsBlock("long", "paragraph", long_text))
    pairs = answered(
        publication, lambda span: FR_SURVEY_WRONG if "1200" in span.text else FR_METHOD
    )
    assert sum(len(spec.spans) for spec, _ in pairs) > 1

    judgement = await judge_translation(publication, pairs)

    assert judgement.marks == (NewsFigureMark(block_id="long", original=long_text),)


async def test_words_the_article_quotes_in_another_language_are_kept_and_named() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD),
        NewsBlock("steps", "paragraph", JA_STEPS),
        NewsBlock("quote", "quote", EN_QUOTE),
        NewsBlock("next", "paragraph", JA_NEXT),
    )
    pairs = answered(
        publication,
        by_block({"method": FR_METHOD, "steps": FR_STEPS, "quote": EN_QUOTE, "next": FR_NEXT}),
    )

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert judgement.marks == (NewsLanguageMark(block_id="quote", language="en"),)
    assert (judgement.foreign, judgement.quoted, judgement.untranslated_share) == (1, 1, 0.0)


async def test_an_article_that_quotes_a_lot_is_still_shown() -> None:
    """Quotes are no failure to translate: they are not counted toward the bound."""
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD),
        NewsBlock("first", "quote", EN_QUOTE),
        NewsBlock("steps", "paragraph", JA_STEPS),
        NewsBlock("second", "quote", EN_QUOTE_2),
        NewsBlock("survey", "paragraph", JA_SURVEY),
        NewsBlock("next", "paragraph", JA_NEXT),
    )
    pairs = answered(
        publication,
        by_block(
            {
                "method": FR_METHOD,
                "first": EN_QUOTE,
                "steps": FR_STEPS,
                "second": EN_QUOTE_2,
                "survey": FR_SURVEY,
                "next": FR_NEXT,
            }
        ),
    )

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert [mark.block_id for mark in judgement.marks] == ["first", "second"]
    assert (judgement.quoted, judgement.untranslated_share) == (2, 0.0)


async def test_an_article_left_untranslated_beyond_the_bound_is_refused() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD),
        NewsBlock("steps", "paragraph", JA_STEPS),
        NewsBlock("next", "paragraph", JA_NEXT),
    )
    pairs = answered(
        publication, by_block({"method": FR_METHOD, "steps": JA_STEPS, "next": FR_NEXT})
    )

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal == "news_translation_language"
    assert judgement.untranslated_share > NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE
    assert (judgement.foreign, judgement.quoted) == (1, 0)


async def test_a_small_part_left_untranslated_is_shown_and_named() -> None:
    translated = {
        "steps": (JA_STEPS, FR_STEPS),
        "survey": (JA_SURVEY, FR_SURVEY),
        "next": (JA_NEXT, FR_NEXT),
    }
    blocks = [
        NewsBlock(f"{name}-{round_}", "paragraph", source)
        for round_ in range(4)
        for name, (source, _) in translated.items()
    ]
    publication = publication_of(*blocks, NewsBlock("left", "paragraph", JA_METHOD))
    pairs = answered(
        publication,
        lambda span: JA_METHOD if span.block_id == "left" else translated[span.block_id[:-2]][1],
    )

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert judgement.marks == (NewsLanguageMark(block_id="left", language="ja"),)
    assert 0 < judgement.untranslated_share <= NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE


async def test_the_bound_is_measured_on_the_articles_own_words_quotes_apart() -> None:
    """Quotations neither count as untranslated nor dilute what was left untranslated.

    The article's own words hold 372 letters, 41 of them left untranslated: more than the
    bound. Counted over the 141 letters of its quotations too, the same 41 would pass.
    """
    own = [
        NewsBlock("steps-0", "paragraph", JA_STEPS),
        NewsBlock("survey-0", "paragraph", JA_SURVEY),
        NewsBlock("next-0", "paragraph", JA_NEXT),
        NewsBlock("steps-1", "paragraph", JA_STEPS),
        NewsBlock("survey-1", "paragraph", JA_SURVEY),
        NewsBlock("next-1", "paragraph", JA_NEXT),
        NewsBlock("steps-2", "paragraph", JA_STEPS),
    ]
    answers = {"steps": FR_STEPS, "survey": FR_SURVEY, "next": FR_NEXT}
    publication = publication_of(
        *own,
        NewsBlock("left", "paragraph", JA_METHOD),
        NewsBlock("first", "quote", EN_QUOTE),
        NewsBlock("second", "quote", EN_QUOTE_2),
    )
    kept = {"left": JA_METHOD, "first": EN_QUOTE, "second": EN_QUOTE_2}
    pairs = answered(
        publication,
        lambda span: kept[span.block_id] if span.block_id in kept else answers[span.block_id[:-2]],
    )

    judgement = await judge_translation(publication, pairs)

    assert (judgement.foreign, judgement.quoted) == (3, 2)
    assert judgement.untranslated_share == pytest.approx(41 / 372)
    assert 41 / (372 + 141) <= NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE < 41 / 372
    assert judgement.refusal == "news_translation_language"


async def test_a_translation_into_another_language_than_asked_is_refused() -> None:
    publication = publication_of(
        NewsBlock("method", "paragraph", JA_METHOD), NewsBlock("steps", "paragraph", JA_STEPS)
    )
    pairs = answered(publication, by_block({"method": EN_METHOD, "steps": EN_STEPS}))

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal == "news_translation_language"
    assert (judgement.foreign, judgement.quoted, judgement.untranslated_share) == (2, 0, 1.0)


async def test_words_already_in_the_readers_language_count_as_the_article() -> None:
    """A French article quoting English is French: its quotation is no untranslated part."""
    native = (
        NewsBlock("first", "paragraph", FR_NATIVE),
        NewsBlock("last", "paragraph", FR_NATIVE_2),
    )
    publication = publication_of(
        native[0], NewsBlock("quote", "quote", EN_QUOTE), native[1], preserved=native
    )
    pairs = answered(publication, by_block({"quote": EN_QUOTE}))

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert judgement.marks == (NewsLanguageMark(block_id="quote", language="en"),)
    assert (judgement.quoted, judgement.untranslated_share) == (1, 0.0)


async def test_a_faithful_title_and_lead_are_published() -> None:
    publication = publication_of(part=TranslationPart.METADATA, title=JA_TITLE, summary=JA_METHOD)
    pairs = answered(publication, by_block({TITLE_BLOCK: FR_TITLE, PREVIEW_BLOCK: FR_METHOD}))

    judgement = await judge_translation(publication, pairs)

    assert (judgement.refusal, judgement.marks) == (None, ())


async def test_a_title_with_a_figure_in_doubt_is_published_with_its_mark() -> None:
    """A paid title is shown, its doubt said beside it: refused, the article stays without words."""
    publication = publication_of(part=TranslationPart.METADATA, title=JA_TITLE, summary=JA_METHOD)
    wrong = FR_TITLE.replace("1 200", "12 000")
    pairs = answered(publication, by_block({TITLE_BLOCK: wrong, PREVIEW_BLOCK: FR_METHOD}))

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal is None
    assert judgement.marks == (NewsFigureMark(block_id=TITLE_BLOCK, original=JA_TITLE),)
    assert judgement.figure_doubts == 1


@pytest.mark.parametrize(("lead", "answer"), [(JA_METHOD, JA_METHOD), (EN_QUOTE, EN_QUOTE)])
async def test_a_lead_left_in_another_language_is_refused_whatever_it_quotes(
    lead: str, answer: str
) -> None:
    publication = publication_of(part=TranslationPart.METADATA, title=JA_TITLE, summary=lead)
    pairs = answered(publication, by_block({TITLE_BLOCK: FR_TITLE, PREVIEW_BLOCK: answer}))

    judgement = await judge_translation(publication, pairs)

    assert judgement.refusal == "news_translation_language"
