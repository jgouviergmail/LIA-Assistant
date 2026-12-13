"""The sentences a person reads about an operations run (ADR-408), in six languages.

Two things nothing else holds: the late delivery's phrases exist in every
language with the same placeholders, and the whole table speaks to the person
the way the rest of the product does — informally (tu, du, tú, tu, 你). It was
written formal at first, and read as another product's voice beside every
other message of the chat.
"""

from __future__ import annotations

import re
from string import Formatter

import pytest

from src.core.i18n import SUPPORTED_LANGUAGES
from src.core.i18n_devops import (
    FAILURE_REASONS,
    LATE_DELIVERY,
    REFUSAL_REASONS,
    get_failure_reason,
    get_late_delivery_phrases,
    get_refusal_reason,
)

pytestmark = pytest.mark.unit

_TABLES = {"failure": FAILURE_REASONS, "refusal": REFUSAL_REASONS, "late": LATE_DELIVERY}

#: What addressing the person formally looks like, by language. German pronouns
#: are capitalised wherever they stand, so the sentences avoid opening on « Sie »
#: or « Ihr » even where they would mean « she » or « its ».
_FORMAL = {
    "fr": re.compile(r"\b(?:vous|votre|vos)\b", re.IGNORECASE),
    "de": re.compile(r"\b(?:Sie|Ihnen|Ihr|Ihre|Ihrer|Ihren|Ihrem)\b"),
    "es": re.compile(r"\busted(?:es)?\b", re.IGNORECASE),
    "it": re.compile(r"\b(?:Lei|Suo|Sua|Vi)\b"),
    "zh-CN": re.compile("您"),
}


def _placeholders(sentence: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(sentence) if name}


def test_the_late_delivery_speaks_six_languages_with_the_same_phrases_and_placeholders() -> None:
    assert set(LATE_DELIVERY) == set(SUPPORTED_LANGUAGES)
    reference = LATE_DELIVERY["en"]
    for language, phrases in LATE_DELIVERY.items():
        assert set(phrases) == set(reference), language
        for key, sentence in phrases.items():
            assert sentence.strip(), f"{language}.{key}"
            assert _placeholders(sentence) == _placeholders(reference[key]), f"{language}.{key}"


@pytest.mark.parametrize("language", sorted(_FORMAL))
def test_the_person_is_addressed_informally_like_everywhere_else(language: str) -> None:
    formal = [
        f"{table}.{key}: {sentence}"
        for table, by_language in _TABLES.items()
        for key, sentence in by_language[language].items()
        if _FORMAL[language].search(sentence)
    ]

    assert formal == []


def test_a_sentence_is_read_in_the_language_asked_and_in_english_for_one_nobody_knows() -> None:
    assert get_failure_reason("busy", "fr") == FAILURE_REASONS["fr"]["busy"]
    assert get_failure_reason("busy", "zh") == FAILURE_REASONS["zh-CN"]["busy"]
    assert get_late_delivery_phrases("de") is LATE_DELIVERY["de"]
    assert get_refusal_reason("self-tamper", "it") == REFUSAL_REASONS["it"]["self-tamper"]


def test_a_code_nobody_listed_still_says_the_run_failed_and_names_it() -> None:
    sentence = get_failure_reason("a_newer_code", "en")

    assert "a_newer_code" in sentence and sentence != "a_newer_code"
    assert get_failure_reason(None, "en") == FAILURE_REASONS["en"]["fallback"].format(
        code="unknown"
    )


def test_a_rule_a_newer_kit_adds_is_said_in_the_kits_own_words() -> None:
    assert get_refusal_reason("a-newer-rule", "fr", stated="The kit's own words.") == (
        "The kit's own words."
    )
