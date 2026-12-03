"""Bounded schema.org article metadata, shared by discovery and body admission."""

import json

from lxml.html import HtmlElement

from src.core.constants import NEWS_PARSE_MAX_NODES_DEFAULT

_ARTICLE_TYPES = frozenset({"Article", "NewsArticle", "BlogPosting"})


def json_object(value: object) -> dict[str, object]:
    """Narrow untyped publisher data without accepting non-string object keys."""
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str)}


def json_array(value: object) -> list[object]:
    """Only a JSON array is a collection of records."""
    return list(value) if isinstance(value, list) else []


def _articles(value: object) -> list[dict[str, object]]:
    """Traverse only declared graph/list/main-entity edges within the parse work ceiling."""
    pending = [value]
    articles: list[dict[str, object]] = []
    visited = 0
    while pending and visited < NEWS_PARSE_MAX_NODES_DEFAULT:
        visited += 1
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(reversed(json_array(node)))
            continue
        data = json_object(node)
        kind = data.get("@type")
        kinds = [kind] if isinstance(kind, str) else json_array(kind)
        if any(isinstance(item, str) and item in _ARTICLE_TYPES for item in kinds):
            articles.append(data)
        for edge in ("@graph", "itemListElement", "item", "mainEntity"):
            if edge in data:
                pending.append(data[edge])
    return articles if not pending else []


def article_metadata(tree: HtmlElement) -> tuple[dict[str, object], ...]:
    """Read explicit article records only; malformed metadata does not invent an article."""
    found: list[dict[str, object]] = []
    for script in tree.iter("script"):
        if (script.get("type") or "").lower() != "application/ld+json":
            continue
        try:
            data: object = json.loads(script.text or "")
        except ValueError, RecursionError:
            continue
        found.extend(_articles(data))
    return tuple(found)


def declares_restricted_article(tree: HtmlElement) -> bool:
    """An explicit publisher paywall declaration prevents a full-body claim."""
    for record in article_metadata(tree):
        free = record.get("isAccessibleForFree")
        if free is False or (isinstance(free, str) and free.casefold() == "false"):
            return True
    return False
