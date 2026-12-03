"""The countries the Media section serves, declared (design 2026-11-26).

One entry per country: the zone its evenings are read in, the start window of
its first prime-time programme and the weekday its cinemas release films on.
Both figures were MEASURED on 2026-11-26, never assumed: the windows on a
histogram of the evening starts of programmes of 40 minutes or more on the
country's main channels, the weekdays on the theatrical release dates TMDB
gives for about twenty-four current films per region (FR Wednesday 20/25, DE
Thursday 24/27, IT Thursday 17/23, GB 18/22, ES 22/22, US 16/20 and CN 23/33
Friday). The United States window is the networks' 8 pm convention, not
measured (its guide's anchor was inconclusive).

The default country of each interface language (owner decision Q3,
2026-11-26) is a table keyed by the six canonical codes (ADR-323); the person
changes it in the settings.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from types import MappingProxyType
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.i18n import normalize_language
from src.core.i18n_types import Language
from src.infrastructure.startup.errors import StartupCompletenessError

#: ``date.weekday()`` values, named for the declarations below.
MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = range(7)


@dataclass(frozen=True, slots=True)
class MediaCountry:
    """What the section knows of one country.

    Attributes:
        code: ISO 3166-1 alpha-2, upper case (also the TMDB region).
        zone: IANA zone its evenings and TV days are read in.
        prime_start: Earliest local start of a first prime-time programme.
        prime_end: Latest local start of a first prime-time programme.
        release_weekday: ``date.weekday()`` of its theatrical releases.
    """

    code: str
    zone: str
    prime_start: time
    prime_end: time
    release_weekday: int


MEDIA_COUNTRIES: Final[Mapping[str, MediaCountry]] = MappingProxyType(
    {
        "FR": MediaCountry("FR", "Europe/Paris", time(20, 50), time(21, 30), WEDNESDAY),
        "GB": MediaCountry("GB", "Europe/London", time(19, 55), time(21, 5), FRIDAY),
        "DE": MediaCountry("DE", "Europe/Berlin", time(20, 10), time(20, 30), THURSDAY),
        "ES": MediaCountry("ES", "Europe/Madrid", time(21, 50), time(22, 50), FRIDAY),
        "IT": MediaCountry("IT", "Europe/Rome", time(21, 10), time(21, 50), THURSDAY),
        "US": MediaCountry("US", "America/New_York", time(19, 55), time(20, 35), FRIDAY),
        "CN": MediaCountry("CN", "Asia/Shanghai", time(19, 25), time(20, 0), FRIDAY),
    }
)

#: The country a person's interface language opens on (owner decision Q3).
DEFAULT_COUNTRY_BY_LANGUAGE: Final[Mapping[Language, str]] = MappingProxyType(
    {
        "fr": "FR",
        "en": "GB",
        "es": "ES",
        "de": "DE",
        "it": "IT",
        "zh-CN": "CN",
    }
)


def default_country_for(language: str | None) -> str:
    """The country a language opens the section on.

    Args:
        language: A stored or requested language, any spelling.

    Returns:
        A declared country code.
    """
    return DEFAULT_COUNTRY_BY_LANGUAGE[normalize_language(language)]


def country(code: str) -> MediaCountry | None:
    """The declared country for ``code`` (case-insensitive), or ``None``."""
    return MEDIA_COUNTRIES.get(code.strip().upper())


def require_country(code: str) -> MediaCountry:
    """Normalize a declared region or refuse it before any source/cache lookup.

    Args:
        code: The requested country code.

    Returns:
        The canonical country and its display calendar.

    Raises:
        ValueError: The requested country is not served by Media.
    """
    place = country(code)
    if place is None:
        raise ValueError("media: undeclared country")
    return place


def assert_countries_complete() -> None:
    """Refuse to boot on a country the section could not serve (ADR-085 pattern).

    Raises:
        StartupCompletenessError: A language opens on an undeclared country, a
            zone is unknown, a prime window is empty or a weekday is out of range.
    """
    for language, code in DEFAULT_COUNTRY_BY_LANGUAGE.items():
        if code not in MEDIA_COUNTRIES:
            raise StartupCompletenessError(f"media: language {language} opens on undeclared {code}")
    for code, entry in MEDIA_COUNTRIES.items():
        if entry.code != code:
            raise StartupCompletenessError(f"media: country {code} declared under {entry.code}")
        try:
            ZoneInfo(entry.zone)
        except ZoneInfoNotFoundError as exc:
            raise StartupCompletenessError(f"media: country {code} has unknown zone") from exc
        if entry.prime_start >= entry.prime_end:
            raise StartupCompletenessError(f"media: country {code} has an empty prime window")
        if not MONDAY <= entry.release_weekday <= SUNDAY:
            raise StartupCompletenessError(f"media: country {code} release weekday out of range")
