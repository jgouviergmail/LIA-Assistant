"""The shared vocabulary of language learning: CEFR levels and regional variants.

A leaf for configuration and domains alike: it reads constants and the language
literal, nothing else, so the settings, the learning store and the training
policy name a level or a variant the same way.
"""

from typing import Literal, get_args

from src.core.constants import LANGUAGE_VARIANTS
from src.core.i18n_types import Language

CefrLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]

#: The CEFR scale in its order, from the first steps to mastery.
CEFR_LEVELS: tuple[CefrLevel, ...] = get_args(CefrLevel)


def next_level(level: CefrLevel) -> CefrLevel | None:
    """The level above, or None at mastery."""
    index = CEFR_LEVELS.index(level)
    return CEFR_LEVELS[index + 1] if index + 1 < len(CEFR_LEVELS) else None


def previous_level(level: CefrLevel) -> CefrLevel | None:
    """The level below, or None at the first step."""
    index = CEFR_LEVELS.index(level)
    return CEFR_LEVELS[index - 1] if index > 0 else None


def default_variant(language: Language) -> str:
    """The variant practised when the person names none: the first declared."""
    return LANGUAGE_VARIANTS[language][0]


def language_of_variant(variant: str) -> Language | None:
    """The language a declared regional variant belongs to, or None for an undeclared one.

    Read from the declaration (``LANGUAGE_VARIANTS``), never cut out of the
    code: a variant is a name LIA gave, not a locale to parse.
    """
    return next(
        (language for language, variants in LANGUAGE_VARIANTS.items() if variant in variants),
        None,
    )


def sibling_variants(variant: str) -> tuple[str, ...]:
    """The other declared variants of the same language (``es-MX`` → ``("es-ES",)``)."""
    language = language_of_variant(variant)
    if language is None:
        return ()
    return tuple(other for other in LANGUAGE_VARIANTS[language] if other != variant)


def region_of_variant(variant: str) -> str:
    """The region a declared variant names (``es-MX`` → ``MX``), upper-case.

    The vocabulary a voice vendor declares a regional voice in. Empty for a
    name that carries none.
    """
    return variant.partition("-")[2].upper()


def require_variant(language: Language, variant: str | None) -> str:
    """Return the variant to practise, refusing one of another language.

    Args:
        language: The practised language.
        variant: The requested regional variant, or None for the default.

    Returns:
        A variant declared for ``language``.

    Raises:
        ValueError: ``language_variant_mismatch`` when the variant belongs to no
            variant list of ``language``.
    """
    if variant is None:
        return default_variant(language)
    if variant not in LANGUAGE_VARIANTS[language]:
        raise ValueError("language_variant_mismatch")
    return variant
