"""Identity and dates retain evidence while refusing private link spelling."""

from datetime import UTC, datetime

import pytest

from src.domains.news.sources.normalization import canonical_url, source_date, source_language

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "value",
    [
        "",
        "file:///etc/passwd",
        "http://127.0.0.1/a",
        "http://[::1]/a",
        "https://u:pass@example.org/",
        "https://example.org:99999/a",
        "https://example.org/a\n",
        "https://example.org/feed?access_token=secret",
    ],
)
def test_private_or_invalid_address_is_not_a_source(value: str) -> None:
    assert canonical_url(value, "https://example.org") is None


def test_semantic_query_and_publisher_instant_are_preserved() -> None:
    assert (
        canonical_url("/a?at_section=art&edition=2&utm_source=x", "https://example.org")
        == "https://example.org/a?at_section=art&edition=2"
    )
    assert source_date("2026-12-05T10:00:00+09:00") == datetime(2026, 12, 5, 1, tzinfo=UTC)
    assert source_date("2026-12-05T10:00:00") is None
    assert source_date("not a date") is None


def test_source_languages_never_fall_back_to_an_application_language() -> None:
    assert source_language("pt_BR") == "pt-BR"
    assert source_language("ja") == "ja"
    assert source_language(None) is None
    assert source_language("not a language") is None
