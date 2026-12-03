"""One authorized source read and an explicitly bounded metadata preview."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_METADATA_PREVIEW_CHARS
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.boundaries import complete_boundary
from src.domains.news.translation.schemas import (
    NewsContentRef,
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


def assemble_view(
    publication: TranslationPublication,
    units: Sequence[tuple[TranslationUnitSpec, TranslatedUnit]],
    *,
    now: datetime,
) -> NewsLocaleView:
    """Reconstruct the validated spans in source order; never show an individual chunk."""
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
    )
