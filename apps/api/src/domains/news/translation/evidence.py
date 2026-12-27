"""One authorized source read and an explicitly bounded metadata preview."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_METADATA_PREVIEW_CHARS
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.boundaries import complete_boundary
from src.domains.news.translation.schemas import (
    NewsBlockMark,
    NewsContentRef,
    NewsFigureMark,
    NewsLanguageMark,
    NewsListedPart,
    NewsLocaleView,
    NewsReadContext,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
    TranslationUnitSpec,
)
from src.infrastructure.web_content.html import NewsBlock

TITLE_BLOCK = "news_title"
PREVIEW_BLOCK = "news_preview"
#: What a list shows of an article, and the block a mark names each part by.
_LISTED: tuple[tuple[NewsListedPart, str], ...] = (
    ("title", TITLE_BLOCK),
    ("preview", PREVIEW_BLOCK),
)


async def read_source(
    db: AsyncSession, context: NewsReadContext, ref: NewsContentRef
) -> NewsStoredContent:
    """Reuse the same ownership door as saving and reading the source article."""
    if ref.saved_id is not None:
        return await NewsLibrary(db).read_saved(context.owner, ref.saved_id)
    assert ref.article_id is not None and ref.revision_id is not None
    return await NewsRepository(db).read_article(
        context.owner, NewsArticleRef(ref.article_id, ref.revision_id), lock_content=True
    )


def source_blocks(
    source: NewsStoredContent,
    part: TranslationPart,
    *,
    preview_limit: int = NEWS_METADATA_PREVIEW_CHARS,
) -> tuple[NewsBlock, ...]:
    """Select only the preview's visible evidence; a requested body retains every block."""
    blocks: list[NewsBlock] = []
    if source.title:
        blocks.append(NewsBlock(TITLE_BLOCK, "heading", source.title))
    preview = source.summary[: complete_boundary(source.summary, preview_limit)]
    if preview:
        blocks.append(NewsBlock(PREVIEW_BLOCK, "paragraph", preview))
    if part == TranslationPart.BODY:
        blocks.extend(source.blocks)
    return tuple(blocks)


def figure_marks(view: NewsLocaleView, blocks: Sequence[NewsBlock]) -> tuple[NewsFigureMark, ...]:
    """The figures in doubt among the blocks a surface gives away from the article's page.

    Args:
        view: The admitted view the blocks come from.
        blocks: What the surface gives away.

    Returns:
        Their marks, each with the publisher's own words, in the article's order.
    """
    given = {block.id for block in blocks}
    return tuple(
        mark for mark in view.marks if isinstance(mark, NewsFigureMark) and mark.block_id in given
    )


def listed_doubts(view: NewsLocaleView) -> dict[NewsListedPart, str]:
    """The parts a list shows whose figure is in doubt, each with the publisher's own words.

    Args:
        view: An admitted view.

    Returns:
        The words by part, the title first; empty when no figure of theirs is in doubt.
    """
    words = {
        mark.block_id: mark.original for mark in view.marks if isinstance(mark, NewsFigureMark)
    }
    return {part: words[block] for part, block in _LISTED if block in words}


@dataclass(frozen=True, slots=True)
class NewsListedWords:
    """What a list is given of an article, and which of it holds a figure in doubt."""

    title: str | None
    preview: str | None
    figures_to_check: tuple[NewsListedPart, ...]


def listed_words(view: NewsLocaleView) -> NewsListedWords:
    """The one rule for what leaves an article's page for the lists.

    A part left in another language is not given: a list is read in the reader's own, and the
    article's page alone names that language. A figure in doubt is given with its doubt.

    Args:
        view: An admitted view.

    Returns:
        The title and the lead a list may show, and the parts among them to say in doubt.
    """
    foreign = {mark.block_id for mark in view.marks if isinstance(mark, NewsLanguageMark)}
    title = None if TITLE_BLOCK in foreign else view.title
    preview = None if PREVIEW_BLOCK in foreign else view.preview
    given = {"title": title, "preview": preview}
    return NewsListedWords(
        title=title,
        preview=preview,
        figures_to_check=tuple(part for part in listed_doubts(view) if given[part] is not None),
    )


def assemble_view(
    publication: TranslationPublication,
    units: Sequence[tuple[TranslationUnitSpec, TranslatedUnit]],
    *,
    marks: tuple[NewsBlockMark, ...],
    now: datetime,
) -> NewsLocaleView:
    """Reconstruct the validated spans in source order; never show an individual chunk.

    Args:
        publication: What was asked, with the blocks kept in the reader's language.
        units: Every unit of the plan with its validated answer, in order.
        marks: What the judgement could not vouch for, said beside the blocks concerned.
        now: The publication instant.

    Returns:
        The whole view: the translation is what is shown, a mark never replaces it.

    Raises:
        ValueError: An answer does not cover its unit.
    """
    texts: dict[str, list[str]] = {}
    for spec, result in units:
        if [span.id for span in spec.spans] != [block.id for block in result.blocks]:
            raise ValueError("news_translation_coverage")
        for span, translated in zip(spec.spans, result.blocks, strict=True):
            texts.setdefault(span.block_id, []).append(translated.text)
    joined = {
        **{block.id: block.text for block in publication.preserved_blocks},
        **{key: " ".join(values) for key, values in texts.items()},
    }
    source = publication.source
    blocks = (
        tuple(NewsBlock(block.id, block.kind, joined[block.id]) for block in source.blocks)
        if publication.part == TranslationPart.BODY
        else ()
    )
    return NewsLocaleView(
        language=publication.language,
        title=joined.get(TITLE_BLOCK),
        preview=joined.get(PREVIEW_BLOCK, ""),
        preview_truncated=len(source.summary) > publication.preview_limit,
        blocks=blocks,
        content_kind=source.content_kind,
        translated_at=now,
        treatment=(
            "original" if not units else "mixed" if publication.preserved_blocks else "translated"
        ),
        marks=marks,
    )
