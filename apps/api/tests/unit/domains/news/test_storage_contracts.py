"""Unicode, bounded choices and complete encrypted evidence survive the persistence boundary."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import (
    NEWS_LABEL_MAX_CHARS,
    NEWS_REFRESH_MINUTES_MAX,
    NEWS_REFRESH_MINUTES_MIN,
    NEWS_TOPIC_TERMS_MAX,
)
from src.domains.news.content import open_content, seal_content
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import (
    NewsPreferencesPatch,
    NewsStoredContent,
    NewsSubscriptionPatch,
    NewsTopicRules,
)
from src.infrastructure.web_content.html import ImageCandidate, NewsBlock

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("interval", [NEWS_REFRESH_MINUTES_MIN - 1, NEWS_REFRESH_MINUTES_MAX + 1])
def test_account_and_source_reject_the_same_out_of_range_interval(interval: int) -> None:
    with pytest.raises(ValidationError):
        NewsPreferencesPatch(frequency_minutes=interval)
    with pytest.raises(ValidationError):
        NewsSubscriptionPatch(frequency_minutes=interval)


@pytest.mark.parametrize("interval", [None, NEWS_REFRESH_MINUTES_MIN, NEWS_REFRESH_MINUTES_MAX])
def test_manual_inherited_and_boundary_intervals_preserve_explicit_intent(
    interval: int | None,
) -> None:
    account = NewsPreferencesPatch(frequency_minutes=interval)
    source = NewsSubscriptionPatch(frequency_minutes=interval)
    assert account.frequency_minutes == source.frequency_minutes == interval
    assert account.model_fields_set == source.model_fields_set == {"frequency_minutes"}
    assert NewsPreferencesPatch().model_fields_set == set()


@pytest.mark.parametrize("label", ["\ud800", "x" * (NEWS_LABEL_MAX_CHARS + 1)])
def test_labels_reject_unencodable_or_oversized_input_before_encryption(label: str) -> None:
    with pytest.raises(ValidationError):
        NewsSubscriptionPatch(label=label)
    with pytest.raises(ValidationError):
        NewsTopicRules(label=label)


@pytest.mark.parametrize(
    "terms",
    [
        ("",),
        ("\udfff",),
        ("x" * (NEWS_LABEL_MAX_CHARS + 1),),
        tuple(str(i) for i in range(NEWS_TOPIC_TERMS_MAX + 1)),
    ],
)
def test_topic_terms_bound_length_count_and_encoding(terms: tuple[str, ...]) -> None:
    with pytest.raises(ValidationError):
        NewsTopicRules(label="Science", include=terms)


def test_topic_source_selection_is_bounded_and_deduplicated() -> None:
    identities = tuple(uuid4() for _ in range(settings.news_sources_max + 1))
    with pytest.raises(ValidationError):
        NewsTopicRules(label="Science", subscription_ids=identities)
    rule = NewsTopicRules(
        label=" Science ",
        include=(" space ", "space"),
        subscription_ids=(identities[0], identities[0]),
    )
    assert rule.include == ("space",) and rule.subscription_ids == (identities[0],)
    assert rule.label == "Science"


def test_encrypted_evidence_round_trip_preserves_every_field() -> None:
    content = NewsStoredContent(
        title="Observação 日本語",
        authors=("A. Writer", "B. Writer"),
        summary="Résumé intégral.",
        blocks=(
            NewsBlock("heading", "heading", "章节"),
            NewsBlock("body", "paragraph", "Body — полный текст."),
        ),
        url="https://example.test/article",
        source_language="pt-BR",
        content_kind=NewsContentKind.FULL,
        published_at=datetime(2099, 1, 1, tzinfo=UTC),
        modified_at=None,
        published_raw="2099-01-01T00:00:00Z",
        modified_raw="not a date",
        images=(ImageCandidate("https://example.test/illustration.png", "Uma imagem"),),
    )
    encrypted = seal_content(content)
    assert content.model_fields_set == NewsStoredContent.model_fields.keys()
    assert "Observação" not in encrypted
    assert open_content(encrypted) == content
    with pytest.raises(ValueError):
        open_content("unreadable-token")
