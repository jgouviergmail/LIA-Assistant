"""One typed encryption boundary for stored and independently kept source evidence."""

import hashlib

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.sources.models import ParsedItem
from src.infrastructure.web_content.html import NewsBlock


def item_content(item: ParsedItem) -> NewsStoredContent:
    """Preserve the complete parsed body, or its explicitly labelled excerpt."""
    words = item.content or item.summary
    blocks = (
        (NewsBlock(hashlib.sha256(words.encode()).hexdigest(), "paragraph", words),)
        if words
        else ()
    )
    return NewsStoredContent(
        title=item.title,
        authors=item.authors,
        images=item.images,
        summary=item.summary,
        blocks=blocks,
        url=item.url,
        source_language=item.language,
        content_kind=NewsContentKind(item.content_kind),
        published_at=item.published_at,
        modified_at=item.modified_at,
        published_raw=item.published_raw,
        modified_raw=item.modified_raw,
    )


def seal_content(content: NewsStoredContent) -> str:
    """Persist a typed copy, never an unvalidated publisher object."""
    return encrypt_data(content.model_dump_json())


def open_content(sealed: str) -> NewsStoredContent:
    """Authenticate and validate the entire stored record; corruption is never an empty article."""
    return NewsStoredContent.model_validate_json(decrypt_data(sealed))
