"""Immutable handles bind assistant references and reader links to the same evidence."""

import re
from uuid import UUID

from src.core.i18n import normalize_language
from src.core.i18n_types import frontend_language_code
from src.domains.news.translation.schemas import NewsContentRef

NEWS_REFERENCE_PATTERN = r"news_(?:article_[0-9a-f]{32}_[0-9a-f]{32}|saved_[0-9a-f]{32})"


class NewsReferenceError(ValueError):
    """An invalid caller handle, distinct from damaged stored evidence."""


def encode_ref(ref: NewsContentRef) -> str:
    """Produce one exact identity; a saved copy never inherits a source's authority."""
    if ref.saved_id is not None:
        return f"news_saved_{ref.saved_id.hex}"
    assert ref.article_id is not None and ref.revision_id is not None
    return f"news_article_{ref.article_id.hex}_{ref.revision_id.hex}"


def decode_ref(handle: str) -> NewsContentRef:
    """Refuse raw IDs, ambiguous heads, appended characters and arbitrary URLs."""
    if re.fullmatch(NEWS_REFERENCE_PATTERN, handle) is None:
        raise NewsReferenceError("news_reference_invalid")
    parts = handle.split("_")
    if parts[1] == "saved":
        return NewsContentRef(saved_id=UUID(parts[2]))
    return NewsContentRef(article_id=UUID(parts[2]), revision_id=UUID(parts[3]))


def reader_path(handle: str, language: str) -> str:
    """Build only the native same-origin reader destination from a validated handle."""
    ref = decode_ref(handle)
    root = f"/{frontend_language_code(normalize_language(language))}/dashboard/news"
    if ref.saved_id is not None:
        return f"{root}/saved/{ref.saved_id}"
    return f"{root}/{ref.article_id}?revision={ref.revision_id}"
