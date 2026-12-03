"""A translation plan proves its exact correspondence to the immutable source before spending."""

from src.domains.news.job_state import NewsCallPlan
from src.domains.news.translation.evidence import source_blocks
from src.domains.news.translation.schemas import TranslationPublication, TranslationSpan
from src.infrastructure.web_content.html import NewsBlock


def _block_end(block: NewsBlock, spans: list[TranslationSpan], cursor: int) -> int:
    """Consume exactly the contiguous source characters for one original block."""
    offset = 0
    while cursor < len(spans) and spans[cursor].block_id == block.id:
        span = spans[cursor]
        if span.offset != offset or span.kind != block.kind or not span.text:
            raise ValueError("news_translation_source_span")
        if block.text[offset : offset + len(span.text)] != span.text:
            raise ValueError("news_translation_source_changed")
        offset += len(span.text)
        cursor += 1
    if offset != len(block.text):
        raise ValueError("news_translation_source_missing")
    return cursor


def _translated_blocks(publication: TranslationPublication) -> tuple[NewsBlock, ...]:
    """Subtract only original blocks whose identity, kind, words and order match exactly."""
    expected = source_blocks(
        publication.source, publication.part, preview_limit=publication.preview_limit
    )
    preserved = {block.id: block for block in publication.preserved_blocks}
    if (
        len(preserved) != len(publication.preserved_blocks)
        or tuple(block for block in expected if block.id in preserved)
        != publication.preserved_blocks
    ):
        raise ValueError("news_preserved_source_changed")
    return tuple(block for block in expected if block.id not in preserved)


def validate_plan_coverage(plan: NewsCallPlan) -> None:
    """Reject dropped, repeated, changed, reordered or misattributed source characters."""
    publication = plan.publication
    if publication is None:
        raise ValueError("news_publication_identity")
    expected = _translated_blocks(publication)
    spans: list[TranslationSpan] = []
    for unit in plan.units:
        if unit.translation is None or unit.translation.language != publication.language:
            raise ValueError("news_translation_target")
        spans.extend(unit.translation.spans)
    if len({span.id for span in spans}) != len(spans):
        raise ValueError("news_translation_duplicate_span")
    cursor = 0
    for block in expected:
        cursor = _block_end(block, spans, cursor)
    if cursor != len(spans):
        raise ValueError("news_translation_source_extra")
