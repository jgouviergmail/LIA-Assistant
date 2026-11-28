"""Where a film comes from: the cinema's origin filter, as pure functions (lot O, 2026-11-28).

Facts measured on TMDB (2026-11-28, France's « now playing », 183 films):

- a LIST's films carry their original LANGUAGE only (100 French, 34 English, 8 Korean…);
  the country a film comes from is in its own record (``origin_country``, ISO 3166-1
  codes, several for a co-production), with ``production_countries`` naming whoever
  financed it — a wider set, read only where the first is empty;
- TMDB has no province: Québec is read as a Canadian film whose original language is
  French, the closest fact the catalogue holds.

So the filter is a closed vocabulary (``CinemaOrigin``): the countries a person asks for,
and the parts of the world for a wider cut — never every country of the world. A part of
the world is a declared table of country codes, each in ONE part (a test holds it).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import MEDIA_CINEMA_ORIGIN_COUNTRIES_MAX
from src.infrastructure.startup.errors import StartupCompletenessError

_COUNTRY_RE: Final = re.compile(r"^[A-Z]{2}$")
#: The original language that makes a Canadian film a Québec one.
_QUEBEC_LANGUAGE: Final = "fr"


class CinemaOrigin(StrEnum):
    """What the cinema can be narrowed to: a country, or a part of the world."""

    US = "us"
    FR = "fr"
    GB = "gb"
    CA = "ca"
    QUEBEC = "qc"
    CN = "cn"
    KR = "kr"
    JP = "jp"
    IN = "in"
    RU = "ru"
    IT = "it"
    ES = "es"
    DE = "de"
    EUROPE = "europe"
    NORTH_AMERICA = "north_america"
    LATIN_AMERICA = "latin_america"
    ASIA = "asia"
    AFRICA = "africa"
    OCEANIA = "oceania"


#: The country each country choice names (ISO 3166-1 alpha-2, as TMDB writes it).
ORIGIN_COUNTRIES: Final[Mapping[CinemaOrigin, str]] = {
    CinemaOrigin.US: "US",
    CinemaOrigin.FR: "FR",
    CinemaOrigin.GB: "GB",
    CinemaOrigin.CA: "CA",
    CinemaOrigin.QUEBEC: "CA",
    CinemaOrigin.CN: "CN",
    CinemaOrigin.KR: "KR",
    CinemaOrigin.JP: "JP",
    CinemaOrigin.IN: "IN",
    CinemaOrigin.RU: "RU",
    CinemaOrigin.IT: "IT",
    CinemaOrigin.ES: "ES",
    CinemaOrigin.DE: "DE",
}


#: What each origin means, as a model reads it (technical English, never shown to a
#: person: the page names a country in the reader's language).
ORIGIN_MEANINGS: Final[Mapping[CinemaOrigin, str]] = {
    CinemaOrigin.US: "United States",
    CinemaOrigin.FR: "France",
    CinemaOrigin.GB: "United Kingdom",
    CinemaOrigin.CA: "Canada",
    CinemaOrigin.QUEBEC: "Quebec: Canadian films in French",
    CinemaOrigin.CN: "China",
    CinemaOrigin.KR: "South Korea",
    CinemaOrigin.JP: "Japan",
    CinemaOrigin.IN: "India",
    CinemaOrigin.RU: "Russia",
    CinemaOrigin.IT: "Italy",
    CinemaOrigin.ES: "Spain",
    CinemaOrigin.DE: "Germany",
    CinemaOrigin.EUROPE: "any European country",
    CinemaOrigin.NORTH_AMERICA: "United States and Canada",
    CinemaOrigin.LATIN_AMERICA: "Mexico, Central and South America, the Caribbean",
    CinemaOrigin.ASIA: "any Asian country",
    CinemaOrigin.AFRICA: "any African country",
    CinemaOrigin.OCEANIA: "Australia, New Zealand and the Pacific",
}


def origins_line() -> str:
    """Every origin and what it means, for a model: ``us = United States; fr = France; …``."""
    return "; ".join(f"{origin.value} = {ORIGIN_MEANINGS[origin]}" for origin in CinemaOrigin)


def _codes(text: str) -> frozenset[str]:
    return frozenset(text.split())


#: The countries of each part of the world. Beside ISO 3166-1, TMDB's own codes of
#: countries that no longer exist (SU, YU, CS, XC Czechoslovakia, XG East Germany) and of
#: Kosovo (XK) and Northern Ireland (XI): a film re-released keeps the country that made it.
#: Mexico, Central America and the Caribbean are Latin America, as a cinema reads them.
ORIGIN_AREAS: Final[Mapping[CinemaOrigin, frozenset[str]]] = {
    CinemaOrigin.EUROPE: _codes(
        "AD AL AT AX BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT "
        "JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA "
        "XK XI SU YU CS XC XG"
    ),
    CinemaOrigin.NORTH_AMERICA: _codes("US CA GL BM PM"),
    CinemaOrigin.LATIN_AMERICA: _codes(
        "MX GT BZ HN SV NI CR PA CU DO HT JM PR TT BS BB AG DM GD KN LC VC AW CW SX BQ AI KY "
        "MS TC VG VI GP MQ BL MF GF CO VE GY SR EC PE BO BR PY UY AR CL FK"
    ),
    CinemaOrigin.ASIA: _codes(
        "AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM "
        "MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE"
    ),
    CinemaOrigin.AFRICA: _codes(
        "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW KE KM LR LS LY "
        "MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA "
        "ZM ZW"
    ),
    CinemaOrigin.OCEANIA: _codes(
        "AS AU CK FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS"
    ),
}


def assert_origins_complete() -> None:
    """Refuse to boot on an origin the filter could not decide (ADR-085 pattern).

    Raises:
        StartupCompletenessError: An origin is neither a country nor a part of the world,
            or is both; an origin has no meaning for a model; a country sits in two parts
            of the world; a country choice sits in none.
    """
    countries, areas = set(ORIGIN_COUNTRIES), set(ORIGIN_AREAS)
    if countries & areas or countries | areas != set(CinemaOrigin):
        raise StartupCompletenessError("media: a cinema origin is not exactly one kind")
    if set(ORIGIN_MEANINGS) != set(CinemaOrigin):
        raise StartupCompletenessError("media: a cinema origin has no meaning for a model")
    placed: dict[str, CinemaOrigin] = {}
    for area, codes in ORIGIN_AREAS.items():
        for code in codes:
            if code in placed:
                raise StartupCompletenessError(f"media: country {code} sits in two parts")
            placed[code] = area
    for origin, code in ORIGIN_COUNTRIES.items():
        if code not in placed:
            raise StartupCompletenessError(f"media: origin {origin.value} sits in no part")


class FilmOrigin(BaseModel):
    """The countries a film comes from, as TMDB's record names them (the cached form)."""

    model_config = ConfigDict(frozen=True)

    countries: tuple[str, ...] = Field(
        default=(), description="ISO 3166-1 codes of its countries of origin, TMDB's order."
    )


def _country_codes(raw: Iterable[object]) -> tuple[str, ...]:
    """The well-formed codes of a list, each once, in order, within the published bound."""
    codes: list[str] = []
    for value in raw:
        code = value.strip().upper() if isinstance(value, str) else ""
        if _COUNTRY_RE.fullmatch(code) and code not in codes:
            codes.append(code)
        if len(codes) >= MEDIA_CINEMA_ORIGIN_COUNTRIES_MAX:
            break
    return tuple(codes)


def origin_countries_from(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """A film's countries of origin, from its TMDB record.

    Args:
        payload: TMDB's ``/movie/{id}`` answer.

    Returns:
        ``origin_country`` as given; where TMDB left it empty, the countries that produced
        the film (``production_countries``). Empty when the record names none.
    """
    origin = payload.get("origin_country")
    codes = _country_codes(origin if isinstance(origin, list) else ())
    if codes:
        return codes
    produced = payload.get("production_countries")
    entries = produced if isinstance(produced, list) else ()
    return _country_codes(
        entry.get("iso_3166_1") for entry in entries if isinstance(entry, Mapping)
    )


def comes_from(
    origin: CinemaOrigin, countries: Iterable[str], original_language: str | None
) -> bool:
    """Whether a film comes from an origin.

    A co-production comes from each of its countries. Québec is a Canadian film whose
    original language is French; Canada holds every Canadian film, those included.

    Args:
        origin: The origin asked for.
        countries: The film's countries of origin (ISO 3166-1).
        original_language: ISO 639-1 code of its original language.

    Returns:
        Whether the film is kept.
    """
    made_in = frozenset(countries)
    area = ORIGIN_AREAS.get(origin)
    if area is not None:
        return not made_in.isdisjoint(area)
    if ORIGIN_COUNTRIES[origin] not in made_in:
        return False
    return origin is not CinemaOrigin.QUEBEC or original_language == _QUEBEC_LANGUAGE
