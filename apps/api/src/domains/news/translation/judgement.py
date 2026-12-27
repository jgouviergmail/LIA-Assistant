"""What a finished translation cannot vouch for, block by block, and what that costs it.

Two checks, neither a claim that the translation is right: a figure whose value is in doubt
(`figures.py`) and words left in another language than the reader's. Their verdict is rendered
once the whole answer is known, by what was asked:

- a title and its lead are shown with their doubt about a figure, which every list says
  (`evidence.listed_doubts`). Left in another language they are refused, and the automatic
  pass offers them again (`retry_policy`): a list is read in the reader's own;
- a whole article is shown, each doubt said beside the block it concerns. Words the article
  quotes in a language that is not its own are kept and named, never counted against it. The
  article is refused only when more than ``NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE`` of its
  own words were left untranslated.
"""

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from src.core.constants import NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE
from src.core.i18n_types import canonical_language
from src.domains.news.translation.figures import figure_in_doubt
from src.domains.news.translation.schemas import (
    NewsFigureMark,
    NewsLanguageMark,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
    TranslationSpan,
    TranslationUnitSpec,
)
from src.infrastructure.web_content.language import identify_language

#: The one rule that refuses a whole answer here, by the code a log may carry (ADR-317).
REFUSED_LANGUAGE = "news_translation_language"


@dataclass(frozen=True, slots=True)
class TranslationJudgement:
    """The verdict on one whole answer, and the facts it was rendered on.

    Attributes:
        refusal: The rule that refuses the answer, by its code; None when it is published.
        marks: What the page says beside a shown block; meaningful when published.
        spans: The translated spans judged.
        figure_doubts: Spans holding a figure in doubt.
        foreign: Spans identified in another language than the reader's.
        quoted: Of those, the spans kept as the article quotes them.
        untranslated_share: The share of the article's own words left untranslated.
    """

    refusal: str | None
    marks: tuple[NewsFigureMark | NewsLanguageMark, ...]
    spans: int
    figure_doubts: int
    foreign: int
    quoted: int
    untranslated_share: float


@dataclass(frozen=True, slots=True)
class _Judged:
    """One span and what the two checks found in its answer.

    Attributes:
        span: The source span.
        answer: What the model answered for it.
        figure_doubt: A figure of the span is in doubt in the answer.
        language: The language the answer was identified in, when it is not the reader's.
        quoted: The answer keeps words the article quotes in a language that is not its own.
    """

    span: TranslationSpan
    answer: str
    figure_doubt: bool
    language: str | None
    quoted: bool = False


def _letters(text: str) -> int:
    return sum(char.isalpha() for char in text)


def _named(code: str) -> str:
    """One spelling per language, whoever named it: the application's code where it has one."""
    return canonical_language(code) or code.lower()


def _figure_doubts(answers: Sequence[tuple[TranslationSpan, str]]) -> list[bool]:
    """Which answers leave a figure of their span in doubt."""
    return [figure_in_doubt(span.text, answer) for span, answer in answers]


async def _judge_span(
    span: TranslationSpan, answer: str, reader: str, *, figure_doubt: bool
) -> _Judged:
    """Add the language check to the figures'; an unsettled one is no evidence against the answer."""
    evidence = await identify_language(answer)
    foreign = evidence.language is not None and canonical_language(evidence.language) != reader
    return _Judged(
        span=span,
        answer=answer,
        figure_doubt=figure_doubt,
        language=evidence.language if foreign else None,
    )


def _kept_as_written(item: _Judged) -> bool:
    """Whether an answer left in another language is its source's own words, spacing aside."""
    return item.language is not None and item.span.text.split() == item.answer.split()


def _left_in(item: _Judged) -> str | None:
    """The language an answer was left in, spelled as the article's languages are."""
    return _named(item.language) if item.language is not None else None


async def _article_language(publication: TranslationPublication, judged: Sequence[_Judged]) -> str:
    """The language most of the article's letters are written in.

    Blocks already in the reader's language were kept out of the plan: they count as that
    language. A span is counted where its own words settle a language.

    Args:
        publication: The publication being judged.
        judged: Its translated spans.

    Returns:
        That language; the reader's own when no word of the article settles one.
    """
    letters: Counter[str] = Counter()
    letters[publication.language] = sum(
        _letters(block.text) for block in publication.preserved_blocks
    )
    for item in judged:
        evidence = await identify_language(item.span.text)
        if evidence.language is not None:
            letters[_named(evidence.language)] += _letters(item.span.text)
    return letters.most_common(1)[0][0]


async def _with_quotes(publication: TranslationPublication, judged: list[_Judged]) -> list[_Judged]:
    """Tell the words an article quotes from the words its translation left untranslated.

    A quotation is kept as the source wrote it, in a language that is not the article's own.
    The same words in the article's own language are a part nobody translated.
    """
    if not any(map(_kept_as_written, judged)):
        return judged
    article = await _article_language(publication, judged)
    return [
        (
            replace(item, quoted=True)
            if _kept_as_written(item) and _left_in(item) != article
            else item
        )
        for item in judged
    ]


def _untranslated_share(publication: TranslationPublication, judged: Sequence[_Judged]) -> float:
    """The share of the article's own words left untranslated, counted in the source's letters."""
    own = sum(_letters(block.text) for block in publication.preserved_blocks) + sum(
        _letters(item.span.text) for item in judged if not item.quoted
    )
    left = sum(
        _letters(item.span.text) for item in judged if item.language is not None and not item.quoted
    )
    return left / own if own else 0.0


def _marks(judged: Sequence[_Judged]) -> tuple[NewsFigureMark | NewsLanguageMark, ...]:
    """One mark per block and per kind, in the article's order; a block is its spans together."""
    originals: dict[str, list[str]] = {}
    doubtful: set[str] = set()
    left: dict[str, str] = {}
    for item in judged:
        block = item.span.block_id
        originals.setdefault(block, []).append(item.span.text)
        if item.figure_doubt:
            doubtful.add(block)
        if item.language is not None:
            left.setdefault(block, item.language)
    marks: list[NewsFigureMark | NewsLanguageMark] = []
    for block, words in originals.items():
        if block in doubtful:
            marks.append(NewsFigureMark(block_id=block, original="".join(words)))
        if block in left:
            marks.append(NewsLanguageMark(block_id=block, language=left[block]))
    return tuple(marks)


def _refusal(part: TranslationPart, judged: Sequence[_Judged], share: float) -> str | None:
    """Which rule refuses the whole answer, if one does; a figure in doubt never does."""
    left = (
        any(item.language is not None for item in judged)
        if part == TranslationPart.METADATA
        else share > NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE
    )
    return REFUSED_LANGUAGE if left else None


async def judge_translation(
    publication: TranslationPublication,
    units: Sequence[tuple[TranslationUnitSpec, TranslatedUnit]],
) -> TranslationJudgement:
    """Judge one whole answer, whose structure was already validated (`validation.py`).

    Args:
        publication: What was asked: the part, the reader's language and the source.
        units: Every unit of the plan with its answer, in order.

    Returns:
        The verdict: the rule that refuses the answer, or the marks its page shows.
    """
    answers = [
        (span, block.text)
        for spec, result in units
        for span, block in zip(spec.spans, result.blocks, strict=True)
    ]
    # Off the event loop: a third party's text sets how long reading its figures takes.
    doubts = await asyncio.to_thread(_figure_doubts, answers)
    judged = [
        await _judge_span(span, answer, publication.language, figure_doubt=doubt)
        for (span, answer), doubt in zip(answers, doubts, strict=True)
    ]
    if publication.part == TranslationPart.BODY:
        judged = await _with_quotes(publication, judged)
    share = _untranslated_share(publication, judged)
    return TranslationJudgement(
        refusal=_refusal(publication.part, judged, share),
        marks=_marks(judged),
        spans=len(judged),
        figure_doubts=sum(item.figure_doubt for item in judged),
        foreign=sum(item.language is not None for item in judged),
        quoted=sum(item.quoted for item in judged),
        untranslated_share=share,
    )
