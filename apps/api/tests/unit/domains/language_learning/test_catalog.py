"""The quarter's venues, situations and cast: complete, in every language, from one source."""

import re
from typing import get_args

import pytest

from src.core.constants import LANGUAGE_VARIANTS
from src.core.i18n_types import Language
from src.core.language_learning import CEFR_LEVELS
from src.domains.language_learning import catalog
from src.domains.training.partner_language import require_partner_language

pytestmark = pytest.mark.unit

LANGUAGES: tuple[Language, ...] = get_args(Language)


def test_the_catalogue_is_complete_at_boot() -> None:
    catalog.assert_catalog()


def test_every_venue_offers_at_least_one_situation_with_a_known_level_and_theme() -> None:
    venues = {venue.id for venue in catalog.VENUES}
    assert len(venues) == len(catalog.VENUES)
    offered = {situation.venue for situation in catalog.SITUATIONS}
    assert offered == venues
    ids = [situation.id for situation in catalog.SITUATIONS]
    assert len(ids) == len(set(ids))
    for situation in catalog.SITUATIONS:
        assert situation.level in CEFR_LEVELS
        assert situation.theme in get_args(catalog.Theme)
        assert catalog.situation_seed(situation.id).strip()


def test_every_level_and_variant_reads_its_guidance_for_the_model() -> None:
    for level in CEFR_LEVELS:
        assert len(catalog.level_guidance(level)) > 80
    for variants in LANGUAGE_VARIANTS.values():
        for variant in variants:
            assert catalog.variant_name(variant)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_quarter_speaks_each_practice_language(language: Language) -> None:
    view = catalog.quarter_view(language)
    assert view.language == language
    assert [venue.id for venue in view.venues] == [venue.id for venue in catalog.VENUES]
    assert [resident.id for resident in view.residents] == [
        catalog.resident(code) for code in get_args(catalog.ResidentId)
    ]
    # The browser words a resident by role: it never parses the cast identity for it.
    assert [resident.role for resident in view.residents] == list(get_args(catalog.ResidentId))
    names = [venue.keeper.name for venue in view.venues] + [r.name for r in view.residents]
    assert all(name.strip() for name in names) and len(set(names)) == len(names)
    for venue in view.venues:
        assert venue.sign.strip() and venue.keeper.greeting.strip()


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_greeting_is_written_in_its_own_language(language: Language) -> None:
    view = catalog.quarter_view(language)
    for line in [venue.keeper.greeting for venue in view.venues] + [
        resident.greeting for resident in view.residents
    ]:
        require_partner_language(line, language)


def test_a_character_keeps_its_identity_across_languages() -> None:
    for character in catalog.character_ids():
        assert catalog.persona(character).strip()
        assert {catalog.cast_line(character, "name", code) for code in LANGUAGES}


def test_the_published_catalogue_names_ids_and_levels_only() -> None:
    view = catalog.catalog_view()
    assert view.languages == LANGUAGES and view.levels == CEFR_LEVELS
    assert view.variants == {code: list(LANGUAGE_VARIANTS[code]) for code in LANGUAGES}
    first = view.venues[0]
    assert first.situations and first.culture
    dumped = view.model_dump_json()
    assert "Railway ticket office" not in dumped and "persona" not in dumped


def test_an_incomplete_cast_refuses_to_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    real = catalog._cast
    monkeypatch.setattr(
        catalog,
        "_cast",
        lambda: {key: value for key, value in real().items() if key != "keeper.bakery.name.de"},
    )
    with pytest.raises(ValueError, match="language_cast_incomplete"):
        catalog.assert_catalog()


#: The words a persona says a character's gender in (model-only English).
_FEMALE_WORDS = {"her", "she", "woman"}
_MALE_WORDS = {"his", "he", "man"}


def test_every_character_declares_the_gender_its_persona_says() -> None:
    # The persona is what the partner model plays from, the declaration what the voice
    # is chosen from: a character heard in another gender than it is played in is a defect.
    for character in catalog.character_ids():
        words = set(re.findall(r"[a-z]+", catalog.persona(character).lower()))
        said = {"female": bool(words & _FEMALE_WORDS), "male": bool(words & _MALE_WORDS)}
        assert said[catalog.voice_gender(character)], character
        assert sum(said.values()) == 1, character


def test_a_character_without_its_voice_gender_refuses_to_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kept = {venue: gender for venue, gender in catalog.KEEPER_VOICES.items() if venue != "bakery"}
    monkeypatch.setattr(catalog, "KEEPER_VOICES", kept)
    with pytest.raises(ValueError, match="language_cast_incomplete"):
        catalog.assert_catalog()
