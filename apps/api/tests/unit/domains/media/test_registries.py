"""The countries and guides the section serves are complete, and an operator override is checked."""

from __future__ import annotations

import pytest

from src.core.config.media import parse_tv_source_overrides
from src.core.constants import SUPPORTED_LANGUAGES
from src.domains.media import tv_sources
from src.domains.media.countries import (
    DEFAULT_COUNTRY_BY_LANGUAGE,
    MEDIA_COUNTRIES,
    assert_countries_complete,
    default_country_for,
)
from src.domains.media.tv_sources import (
    TimestampPolicy,
    TvSource,
    assert_tv_sources_complete,
    declared_countries,
    tv_source,
)
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_every_language_opens_on_a_declared_country_and_every_country_is_servable() -> None:
    assert_countries_complete()
    assert_tv_sources_complete()
    assert set(DEFAULT_COUNTRY_BY_LANGUAGE) == set(SUPPORTED_LANGUAGES)
    assert set(declared_countries()) == set(MEDIA_COUNTRIES)


def test_the_owner_defaults_q3_and_any_spelling_of_a_language() -> None:
    assert default_country_for("en") == "GB"
    assert default_country_for("zh") == "CN"
    assert default_country_for("fr-CA") == "FR"


def _source(code: str) -> TvSource:
    source = tv_source(code)
    assert source is not None, code
    return source


def test_only_epg_pw_is_read_as_local_time() -> None:
    naive = [
        code
        for code in declared_countries()
        if _source(code).timestamp_policy is TimestampPolicy.NAIVE_LOCAL
    ]
    assert naive == ["CN"]
    assert "epg.pw" in _source("CN").url


def test_an_operator_override_replaces_the_address_and_keeps_the_declaration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tv_sources.settings, "media_tv_source_urls", "fr=https://mirror.example/tnt.xml.gz"
    )
    source = _source("FR")
    assert source.url == "https://mirror.example/tnt.xml.gz"
    assert source.timestamp_policy is TimestampPolicy.DECLARED
    assert "epgshare01" in _source("GB").url


def test_an_override_for_an_undeclared_country_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tv_sources.settings, "media_tv_source_urls", "BR=https://example.org/br.xml"
    )
    with pytest.raises(StartupCompletenessError):
        assert_tv_sources_complete()


@pytest.mark.parametrize(
    "raw",
    [
        "FR",
        "FR=http://plain.example/x",
        "FRA=https://x.example",
        "FR=https://a;FR=https://b",
        "1R=https://x",
    ],
)
def test_a_malformed_override_is_refused_at_load(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_tv_source_overrides(raw)


def test_an_empty_override_list_is_no_override() -> None:
    assert parse_tv_source_overrides("") == {}
    assert parse_tv_source_overrides(" ; ") == {}
    assert parse_tv_source_overrides("GB=https://a.example/x;IT=https://b.example/y") == {
        "GB": "https://a.example/x",
        "IT": "https://b.example/y",
    }
