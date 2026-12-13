"""News handles and cards preserve identity, language and untrusted words."""

from uuid import uuid4

import pytest

from src.core.constants import (
    NEWS_PAGE_SIZE_MAX,
    NEWS_TOOL_PAGE_SIZE_MAX,
    SUPPORTED_LANGUAGES,
)
from src.domains.agents.news.references import decode_ref, encode_ref, reader_path
from src.domains.news.translation.schemas import NewsContentRef

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("saved", [False, True])
def test_reference_round_trip_and_reader_destination(saved: bool) -> None:
    ref = (
        NewsContentRef(saved_id=uuid4())
        if saved
        else NewsContentRef(article_id=uuid4(), revision_id=uuid4())
    )
    handle = encode_ref(ref)
    assert decode_ref(handle) == ref
    assert reader_path(handle, "zh-CN").startswith("/zh/dashboard/news/")
    assert str(ref.saved_id or ref.article_id) in reader_path(handle, "fr")
    if not saved:
        assert f"revision={ref.revision_id}" in reader_path(handle, "fr")


@pytest.mark.parametrize(
    "handle",
    [
        "",
        "00000000-0000-4000-8000-000000000001",
        "news_saved_bad",
        "news_article_" + "0" * 32,
        "news_saved_" + "0" * 32 + "\n",
        "//attacker.example",
        "javascript:alert(1)",
    ],
)
def test_invalid_reference_never_becomes_a_link(handle: str) -> None:
    with pytest.raises(ValueError):
        decode_ref(handle)


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_news_card_is_literal_local_and_does_not_invent_missing_facts(language: str) -> None:
    from src.domains.agents.display.components.base import RenderContext
    from src.domains.agents.display.components.news_article_card import NewsArticleCard

    ref = NewsContentRef(saved_id=uuid4())
    data = {
        "id": encode_ref(ref),
        "title": '<img src=x onerror="steal()">',
        "preview": "<script>stolen()</script>",
        "source_label": "A & B",
        "translation": "ready",
        "published_at": None,
        "url": "javascript:alert(1)",
        "language": language,
    }
    rendered = NewsArticleCard().render(data, RenderContext(language=language))
    assert "<script>" not in rendered and "<img src=x" not in rendered
    assert "&lt;script&gt;stolen()&lt;/script&gt;" in rendered
    assert "A &amp; B" in rendered
    assert reader_path(encode_ref(ref), language) in rendered
    assert "javascript:" not in rendered


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_a_feeds_excerpt_carries_no_mark_on_the_chat_card(language: str) -> None:
    """ADR-402 amendment (i): nearly every feed gives an excerpt, so its mark told nothing.

    Withdrawn from the page's cards and its reader, it is withdrawn from the chat's card too:
    one article, one way of being shown.
    """
    from src.core.i18n_cards import card_label
    from src.domains.agents.display.components.base import RenderContext
    from src.domains.agents.display.components.news_article_card import NewsArticleCard

    data = {
        "id": encode_ref(NewsContentRef(saved_id=uuid4())),
        "title": "Observations",
        "preview": "Researchers reported twelve observations.",
        "source_label": "Observatory",
        "translation": "ready",
        "content_kind": "excerpt",
        "language": language,
    }
    rendered = NewsArticleCard().render(data, RenderContext(language=language))
    assert "Observatory" in rendered
    assert card_label("excerpt", language) not in rendered


def test_public_schema_is_the_native_schema_and_every_chain_is_registered() -> None:
    from src.domains.agents.data_registry.card_keys import REGISTRY_TYPE_TO_KEY
    from src.domains.agents.data_registry.models import RegistryItemType
    from src.domains.agents.data_registry.trust import TRUST_BY_REGISTRY_TYPE, ContentTrust
    from src.domains.agents.news.catalogue_manifests import NEWS_TOOL_MANIFESTS
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.agents.registry.native_call_contracts import native_contract_errors
    from src.domains.agents.tools.news_tools import get_news_article_tool, search_news_tool

    registry = AgentRegistry()
    for manifest in NEWS_TOOL_MANIFESTS:
        registry.register_tool_manifest(manifest)
    for tool in (search_news_tool, get_news_article_tool):
        registry.register_tool_instance(tool.name, tool)
    assert not native_contract_errors(registry, NEWS_TOOL_MANIFESTS)
    assert DOMAIN_REGISTRY["news_article"].result_key == "news_articles"
    assert REGISTRY_TYPE_TO_KEY[RegistryItemType.NEWS_ARTICLE] == "news_articles"
    assert TRUST_BY_REGISTRY_TYPE[RegistryItemType.NEWS_ARTICLE] == ContentTrust.EXTERNAL


def test_query_schema_reuses_every_native_constraint_and_has_no_semantic_debt() -> None:
    from src.domains.agents.news.catalogue_manifests import NEWS_TOOL_MANIFESTS
    from src.domains.agents.news.query_schema import NewsToolQuery
    from src.domains.agents.registry.schema_projection import model_schema
    from src.domains.agents.registry.semantic_field_inventory import manifest_fields, semantic_debt
    from src.domains.news.read_schemas import NewsQuery

    native = NewsQuery.model_json_schema()
    public = model_schema(NewsToolQuery.model_json_schema())
    native.pop("title")
    public.pop("title")
    native.pop("description")
    public.pop("description")
    # One bound is the assistant's own, and never wider than the page a person may read.
    tool_page = public["properties"]["limit"].pop("maximum")
    assert tool_page == NEWS_TOOL_PAGE_SIZE_MAX
    assert tool_page <= native["properties"]["limit"].pop("maximum") == NEWS_PAGE_SIZE_MAX
    assert public == native
    assert not semantic_debt(manifest_fields(NEWS_TOOL_MANIFESTS))


def test_long_article_window_preserves_words_and_continuation_in_both_engines() -> None:
    from src.core.field_names import FIELD_TOOL_DATA
    from src.domains.agents.news.catalogue_manifests import NEWS_TOOL_MANIFESTS
    from src.domains.agents.orchestration.tool_data_projection import tool_data_fields
    from src.domains.agents.tools.output import UnifiedToolOutput
    from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
    from src.domains.agents.tools.text_window import window_fields, window_of

    text = "Une information sourcée, précise et conservée intégralement.\n" * 100
    start = 0
    parts: list[str] = []
    while start < len(text):
        window = window_of(text, start, 120)
        assert window.end > start
        parts.append(window.content)
        output = UnifiedToolOutput.data_success(
            message="Prepared window.",
            structured_data={
                "content": window.content,
                "content_kind": "excerpt",
                **window_fields(window),
            },
        )
        pipeline = tool_data_fields(
            output, manifest=NEWS_TOOL_MANIFESTS[1], tool_name="get_news_article_tool"
        )
        record = pipeline[FIELD_TOOL_DATA][0]
        react = compose_tool_message(output, tool_name="get_news_article_tool", budget_tokens=2000)
        for projected in (record["text"], react):
            assert "next_offset" in projected and "total_chars" in projected
            assert "excerpt" in projected and "information sourcée" in projected
        start = window.end
    assert "".join(parts) == text


def test_invalid_read_stays_a_declared_failure_in_both_engines() -> None:
    from src.domains.agents.news.catalogue_manifests import NEWS_TOOL_MANIFESTS
    from src.domains.agents.orchestration.tool_data_projection import tool_data_fields
    from src.domains.agents.tools.common import ToolErrorCode
    from src.domains.agents.tools.output import UnifiedToolOutput
    from src.domains.agents.tools.react_tool_wrapper import compose_tool_message

    output = UnifiedToolOutput.failure(
        message="News unavailable.", error_code=ToolErrorCode.FORBIDDEN.value
    )
    assert not tool_data_fields(
        output, manifest=NEWS_TOOL_MANIFESTS[1], tool_name="get_news_article_tool"
    )
    projected = compose_tool_message(output, tool_name="get_news_article_tool")
    assert "News unavailable." in projected
