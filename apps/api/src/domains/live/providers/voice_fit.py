"""How a voice stands to the character it would play, from what its vendor declares.

A session in a practised language plays a character: a keeper of the quarter, or
the partner a situation card invents. Heard on 2026-11-25, the day the voice of
the practised language was first chosen: a bookseller, a woman, speaking German
in a man's voice — the choice read the language and never the character.

Every vendor declares the gender of its voices, each in its own place (a tag, a
label, a column of its table); every provider reads it through this one scale.
A voice whose gender the vendor does not say, or says neutral, is not presumed
wrong: it gives way to nothing.
"""

from __future__ import annotations

from typing import Final, get_args

from src.core.training import VoiceGender

#: The vendor declares the voice as what is wanted, or nothing is wanted.
FITS: Final = 0
#: The vendor does not say.
UNSAID: Final = 1
#: The vendor declares the voice as something else.
AGAINST: Final = 2

_GENDERS: Final[tuple[str, ...]] = get_args(VoiceGender)


def gender_fit(declared: object, wanted: VoiceGender | None) -> int:
    """How a voice stands to the gender of the character it would play.

    Args:
        declared: The vendor's word for the voice's gender, whatever its case;
            anything else when it says none.
        wanted: The played character's gender; None when nobody declared one.

    Returns:
        :data:`FITS`, :data:`UNSAID` or :data:`AGAINST`.
    """
    if wanted is None:
        return FITS
    word = declared.strip().lower() if isinstance(declared, str) else ""
    if word == wanted:
        return FITS
    return AGAINST if word in _GENDERS else UNSAID


def other_gender(gender: VoiceGender) -> VoiceGender:
    """The gender a voice must not be declared in to play a character of ``gender``."""
    return "male" if gender == "female" else "female"


__all__ = ["AGAINST", "FITS", "UNSAID", "gender_fit", "other_gender"]
