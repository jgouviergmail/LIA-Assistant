"""How a voice stands to the character it would play: one scale for every provider."""

from __future__ import annotations

import pytest

from src.domains.live.providers.voice_fit import AGAINST, FITS, UNSAID, gender_fit, other_gender

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("declared", "wanted", "fit"),
    [
        # The vendor's word, whatever its case and the blanks around it.
        ("female", "female", FITS),
        (" Female ", "female", FITS),
        ("MALE", "male", FITS),
        ("male", "female", AGAINST),
        ("female", "male", AGAINST),
        # A voice the vendor calls neutral, or of which it says nothing, is not presumed wrong.
        ("neutral", "female", UNSAID),
        ("", "male", UNSAID),
        (None, "male", UNSAID),
        (["female"], "female", UNSAID),
        # Nobody declared the character's gender: every voice plays it.
        ("male", None, FITS),
        (None, None, FITS),
    ],
)
def test_a_voice_fits_speaks_against_or_says_nothing(
    declared: object, wanted: str | None, fit: int
) -> None:
    assert gender_fit(declared, wanted) == fit  # type: ignore[arg-type]


def test_the_scale_orders_what_fits_before_what_is_unsaid_before_what_speaks_against() -> None:
    # Providers sort candidate voices on it.
    assert FITS < UNSAID < AGAINST


def test_the_other_gender_is_the_one_a_voice_must_not_be_declared_in() -> None:
    assert other_gender("female") == "male" and other_gender("male") == "female"
