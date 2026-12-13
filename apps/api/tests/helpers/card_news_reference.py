"""A fictional news article through the news tools' own registry projection."""

from datetime import UTC, datetime
from uuid import UUID

from src.domains.agents.data_registry.card_payload import card_payload
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.news.projection import NewsArticleItem, registry_items
from src.domains.agents.news.references import encode_ref
from src.domains.news.contracts import NewsContentKind
from src.domains.news.translation.schemas import NewsContentRef


def news_reference_domains(language: str) -> dict[str, dict[str, object]]:
    """Return a persisted news card without calling a tool, a database or a feed.

    ``search_news_tool`` projects each prepared article into its registry with
    ``registry_items``; this mirrors that payload, prepared in the reading's own
    language (a title is shown only then), then crosses the JSON boundary.
    """
    item = NewsArticleItem(
        id=encode_ref(NewsContentRef(saved_id=UUID(int=91))),
        owner_id=UUID(int=92),
        language=language,
        title="Lyon ouvre une nouvelle ligne de tramway vers le Grand Parc",
        preview="La ligne relie la gare à la rive gauche en vingt minutes.",
        source_label="Journal de la Presqu'île",
        published_at=datetime(2026, 11, 7, 9, 30, tzinfo=UTC),
        source_language="fr",
        translation="ready",
        content_kind=NewsContentKind.EXCERPT,
        subscription_id=None,
    )
    restored = [
        RegistryItem.model_validate_json(registry_item.model_dump_json())
        for registry_item in registry_items((item,), "search_news_tool").values()
    ]
    return {"news_articles": {"news_articles": [card_payload(entry) for entry in restored]}}
