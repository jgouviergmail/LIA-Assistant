"""One literal search spelling for publication, queries and explicit topic terms."""

from src.domains.shared.text_normalization import normalize_search_text


def news_search_text(value: str) -> str:
    """Normalize displayed typography and collapse whitespace without inventing synonyms."""
    return " ".join(normalize_search_text(value).split())


def translated_search_text(title: str | None, preview: str | None) -> str:
    """Only admitted translated words enter the searchable projection."""
    return news_search_text(f"{title or ''}\n{preview or ''}")
