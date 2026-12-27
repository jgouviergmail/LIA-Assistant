"""Native tool projections over the same passive News selection and reader as the UI."""

import asyncio

import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.core.exceptions import BaseAPIException
from src.domains.agents.news.authority import require_language, require_references
from src.domains.agents.news.projection import detail_item, page_item, registry_items
from src.domains.agents.news.references import NewsReferenceError, decode_ref
from src.domains.agents.tools.common import ToolErrorCode, http_status_to_error_code
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.text_window import read_window_budget, window_fields, window_of
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.news.article_service import read_news_article
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.snapshot import news_snapshot
from src.domains.news.translation.evidence import figure_marks, listed_doubts
from src.domains.news.translation.schemas import (
    NewsListedPart,
    NewsLocaleView,
    NewsReadContext,
    TranslationPart,
)

logger = structlog.get_logger(__name__)

_SEARCHED = "Owned News selection. Counts cover local records; unprepared words are absent."
_OPENED = (
    "Prepared News text only. If next_offset is present, read on or state the partial coverage."
)
# Said with the result, never in the tool's description: the pipeline's answer and the voice read
# no description, and a turn that meets no figure in doubt pays nothing for the rule.
LISTED_DOUBT = (
    " figures_to_check names the parts of an article holding a figure their translation could not "
    "vouch for: never state that figure as it stands. The opened article gives the publisher's own "
    "words for it."
)
OPENED_DOUBT = (
    " A figure its translation could not vouch for comes with the publisher's own words: "
    "publisher_words for the title or the preview, a bracketed line before its paragraph. State "
    "that figure from those words alone."
)
_FIGURE_TO_CHECK = (
    "[Figure to check in the next paragraph. The publisher's own words for it: {words}]"
)


def prepared_text(body: NewsLocaleView) -> str:
    """A whole prepared article as its windows cut it, a figure in doubt said before its paragraph.

    Before, never after: a window that ends between the two would give the figure alone.

    Args:
        body: The admitted article.

    Returns:
        Its paragraphs, each one in doubt preceded by the publisher's own words.
    """
    words = {mark.block_id: mark.original for mark in figure_marks(body, body.blocks)}
    parts: list[str] = []
    for block in body.blocks:
        if block.id in words:
            parts.append(_FIGURE_TO_CHECK.format(words=words[block.id]))
        parts.append(block.text)
    return "\n\n".join(parts)


def publisher_words(metadata: NewsLocaleView | None) -> dict[str, dict[NewsListedPart, str]]:
    """The publisher's own words for a title or a lead whose figure is in doubt.

    Args:
        metadata: The admitted title and lead, if prepared.

    Returns:
        One field holding them by part; nothing when no figure of theirs is in doubt.
    """
    doubts = listed_doubts(metadata) if metadata else {}
    return {"publisher_words": doubts} if doubts else {}


def _failure(error: Exception) -> UnifiedToolOutput:
    """Keep diagnostic text and private selectors out of model-facing errors."""
    code = ToolErrorCode.INTERNAL_ERROR
    if isinstance(error, NewsReferenceError):
        code = ToolErrorCode.INVALID_INPUT
    elif isinstance(error, BaseAPIException):
        code = (
            ToolErrorCode.STALE_STATE
            if error.status_code == 409
            else http_status_to_error_code(error.status_code)
        )
    logger.warning("news_tool_read_refused", error_code=code.value, error_type=type(error).__name__)
    return UnifiedToolOutput.failure(
        message="News could not be read. Do not treat this failure as an empty selection.",
        error_code=code.value,
    )


async def _disabled() -> UnifiedToolOutput | None:
    if await is_capability_enabled(PlatformCapability.NEWS):
        return None
    return UnifiedToolOutput.failure(
        message="News is switched off; nothing was read.", error_code=ToolErrorCode.FORBIDDEN.value
    )


async def search_articles(context: NewsReadContext, request: NewsQuery) -> UnifiedToolOutput:
    """Read exact local totals and prepared metadata; never fetch or prepare words here."""
    try:
        if disabled := await _disabled():
            return disabled
        async with news_snapshot() as db:
            await require_language(db, context)
            page = await read_news_page(db, context.owner, request, language=context.language)
        items = tuple(page_item(item, context) for item in page.items)
        in_doubt = any(item.figures_to_check for item in items)
        return UnifiedToolOutput.data_success(
            message=_SEARCHED + (LISTED_DOUBT if in_doubt else ""),
            structured_data={
                **page.model_dump(mode="json", exclude={"items"}),
                "news_articles": [item.model_dump(mode="json") for item in items],
            },
            registry_updates=registry_items(items, "search_news_tool"),
        )
    except (BaseAPIException, ValueError, SQLAlchemyError, OSError, TimeoutError) as error:
        return _failure(error)


async def read_article(context: NewsReadContext, reference: str, offset: int) -> UnifiedToolOutput:
    """Read one prepared body's stated window; an unavailable body remains explicitly absent."""
    try:
        if disabled := await _disabled():
            return disabled
        ref = decode_ref(reference)
        async with news_snapshot() as db:
            await require_references(db, context, (ref,))
            view = await read_news_article(db, context, ref)
        item = detail_item(view, context)
        preparation = view.preparations[TranslationPart.BODY]
        data: dict[str, object] = {
            "news_articles": [item.model_dump(mode="json")],
            "content": None,
            "body_status": "ready" if view.body else preparation.state or "not_requested",
            "content_kind": view.content_kind.value,
            **publisher_words(view.metadata),
        }
        in_doubt = bool(item.figures_to_check)
        if view.body is not None:
            in_doubt = in_doubt or bool(figure_marks(view.body, view.body.blocks))
            text = prepared_text(view.body)
            window = await asyncio.to_thread(window_of, text, offset, read_window_budget())
            data.update(content=window.content, **window_fields(window))
        return UnifiedToolOutput.data_success(
            message=_OPENED + (OPENED_DOUBT if in_doubt else ""),
            structured_data=data,
            registry_updates=registry_items((item,), "get_news_article_tool"),
        )
    except (BaseAPIException, ValueError, SQLAlchemyError, OSError, TimeoutError) as error:
        return _failure(error)
