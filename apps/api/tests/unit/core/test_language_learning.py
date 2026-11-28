"""The shared vocabulary of language learning: six languages, CEFR levels, variants."""

from typing import get_args

import pytest

from src.core.constants import LANGUAGE_VARIANTS
from src.core.i18n_types import Language
from src.core.language_learning import (
    CEFR_LEVELS,
    CefrLevel,
    default_variant,
    language_of_variant,
    next_level,
    previous_level,
    region_of_variant,
    require_variant,
    sibling_variants,
)
from src.core.training import PracticeLanguage

pytestmark = pytest.mark.unit


def test_every_lia_language_can_be_practised() -> None:
    assert set(get_args(PracticeLanguage)) == set(get_args(Language))


def test_levels_are_the_ordered_cefr_scale() -> None:
    assert CEFR_LEVELS == ("A1", "A2", "B1", "B2", "C1", "C2")
    assert set(get_args(CefrLevel)) == set(CEFR_LEVELS)


@pytest.mark.parametrize(
    ("level", "following", "preceding"),
    [("A1", "A2", None), ("B1", "B2", "A2"), ("C2", None, "C1")],
)
def test_neighbouring_levels(
    level: CefrLevel, following: str | None, preceding: str | None
) -> None:
    assert next_level(level) == following
    assert previous_level(level) == preceding


@pytest.mark.parametrize(
    ("language", "variant"),
    [("en", "en-GB"), ("es", "es-ES"), ("fr", "fr-FR"), ("de", "de-DE"), ("it", "it-IT")],
)
def test_the_first_declared_variant_is_the_default(language: Language, variant: str) -> None:
    assert default_variant(language) == variant


def test_chinese_is_practised_in_its_canonical_simplified_form() -> None:
    assert default_variant("zh-CN") == "zh-CN"


def test_a_variant_must_belong_to_its_language() -> None:
    assert require_variant("en", "en-US") == "en-US"
    assert require_variant("es", None) == "es-ES"
    with pytest.raises(ValueError, match="language_variant_mismatch"):
        require_variant("de", "en-US")


def test_every_declared_variant_names_its_language() -> None:
    for language, variants in LANGUAGE_VARIANTS.items():
        for variant in variants:
            assert language_of_variant(variant) == language


def test_chinese_keeps_its_canonical_language_code() -> None:
    # A variant is a name LIA gave: cutting ``zh-CN`` at the hyphen would answer ``zh``.
    assert language_of_variant("zh-CN") == "zh-CN"


@pytest.mark.parametrize("variant", ["pt-BR", "es", "ES-MX", ""])
def test_an_undeclared_variant_names_no_language(variant: str) -> None:
    assert language_of_variant(variant) is None
    assert sibling_variants(variant) == ()


@pytest.mark.parametrize(
    ("variant", "siblings"),
    [
        ("es-MX", ("es-ES",)),
        ("es-ES", ("es-MX",)),
        ("fr-CA", ("fr-FR",)),
        ("en-GB", ("en-US",)),
        ("de-DE", ()),
        ("zh-CN", ()),
    ],
)
def test_siblings_are_the_other_variants_of_the_same_language(
    variant: str, siblings: tuple[str, ...]
) -> None:
    assert sibling_variants(variant) == siblings


@pytest.mark.parametrize(
    ("variant", "region"),
    [("es-MX", "MX"), ("fr-CA", "CA"), ("en-GB", "GB"), ("zh-CN", "CN")],
)
def test_a_variant_names_its_region(variant: str, region: str) -> None:
    assert region_of_variant(variant) == region


def test_every_declared_variant_names_a_region_of_its_own() -> None:
    # A regional voice is told from its siblings by the region alone.
    for variants in LANGUAGE_VARIANTS.values():
        regions = [region_of_variant(variant) for variant in variants]
        assert all(regions)
        assert len(set(regions)) == len(regions)


def test_a_name_that_carries_no_region_names_none() -> None:
    assert region_of_variant("es") == ""
