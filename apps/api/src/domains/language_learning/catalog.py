"""The quarter's venues, situations and cast (ADR-396): identities in code, words in prompts/v1.

What a model reads (situation seeds, level guidance, variant names, personas) is technical
English; what a person reads in the practised language (names, greetings, shop signs) is
written in that language. Both live in ``prompts/v1`` files, read once per worker and checked
complete at boot: a venue without its keeper, or a greeting missing in one language, refuses
to start. The gender a character is heard in is an identity too: declared here beside the
venues, held equal to what its persona says in prose by a test.
"""

from dataclasses import dataclass
from functools import cache
from typing import Final, Literal, get_args

from pydantic import BaseModel, Field

from src.core.constants import LANGUAGE_VARIANTS
from src.core.i18n_types import Language
from src.core.language_learning import CEFR_LEVELS, CefrLevel
from src.core.prompt_store import parse_prompt_sections
from src.core.training import PracticeLanguage, VoiceGender
from src.domains.agents.prompts.prompt_loader import PromptName, load_prompt

VenueId = Literal[
    "station",
    "cafe",
    "bakery",
    "pharmacy",
    "pub",
    "bookshop",
    "tapas",
    "market",
    "trattoria",
    "boutique",
    "hotel",
    "teahouse",
    "noodles",
    "post_office",
    "tourist_office",
    "clinic",
    "agency",
    "coworking",
]
#: The look a storefront borrows; every venue practises every language whatever its look.
Culture = Literal["civic", "italian", "german", "english", "spanish", "french", "chinese"]
Theme = Literal[
    "transport",
    "food",
    "shopping",
    "health",
    "social",
    "leisure",
    "culture",
    "accommodation",
    "services",
    "directions",
    "housing",
    "work",
]
ResidentId = Literal[
    "painter",
    "retiree",
    "student",
    "musician",
    "dog_walker",
    "chess_player",
    "tourist",
    "neighbour",
]
CastField = Literal["name", "greeting"]
#: The gender each keeper is heard in, as its persona says it in prose (« Baker in
#: her fifties »). DECLARED, so that a spoken encounter gives the character a voice
#: of its own and no reader guesses it from a name or a pronoun.
KEEPER_VOICES: Final[dict[VenueId, VoiceGender]] = {
    "station": "male",
    "cafe": "female",
    "bakery": "female",
    "pharmacy": "male",
    "pub": "male",
    "bookshop": "female",
    "tapas": "male",
    "market": "female",
    "trattoria": "male",
    "boutique": "female",
    "hotel": "male",
    "teahouse": "female",
    "noodles": "male",
    "post_office": "female",
    "tourist_office": "male",
    "clinic": "female",
    "agency": "male",
    "coworking": "female",
}
#: The same for the residents of the square.
RESIDENT_VOICES: Final[dict[ResidentId, VoiceGender]] = {
    "painter": "male",
    "retiree": "female",
    "student": "female",
    "musician": "male",
    "dog_walker": "female",
    "chess_player": "male",
    "tourist": "female",
    "neighbour": "male",
}


@dataclass(frozen=True)
class Venue:
    """An establishment of the quarter and the culture its storefront is drawn in."""

    id: VenueId
    culture: Culture


@dataclass(frozen=True)
class Situation:
    """A practice situation held at a venue, with the level it suits first."""

    id: str
    venue: VenueId
    theme: Theme
    level: CefrLevel


VENUES: tuple[Venue, ...] = (
    Venue("station", "civic"),
    Venue("cafe", "italian"),
    Venue("bakery", "german"),
    Venue("pharmacy", "german"),
    Venue("pub", "english"),
    Venue("bookshop", "english"),
    Venue("tapas", "spanish"),
    Venue("market", "spanish"),
    Venue("trattoria", "italian"),
    Venue("boutique", "french"),
    Venue("hotel", "french"),
    Venue("teahouse", "chinese"),
    Venue("noodles", "chinese"),
    Venue("post_office", "civic"),
    Venue("tourist_office", "civic"),
    Venue("clinic", "civic"),
    Venue("agency", "civic"),
    Venue("coworking", "civic"),
)

SITUATIONS: tuple[Situation, ...] = (
    Situation("buy_ticket", "station", "transport", "A1"),
    Situation("change_ticket", "station", "transport", "A2"),
    Situation("missed_connection", "station", "transport", "B1"),
    Situation("order_coffee", "cafe", "food", "A1"),
    Situation("catch_up_friend", "cafe", "social", "A2"),
    Situation("buy_bread", "bakery", "shopping", "A1"),
    Situation("pharmacy_advice", "pharmacy", "health", "A2"),
    Situation("pub_small_talk", "pub", "social", "B1"),
    Situation("book_recommendation", "bookshop", "leisure", "B1"),
    Situation("tapas_evening", "tapas", "social", "B1"),
    Situation("market_produce", "market", "shopping", "A1"),
    Situation("market_bargain", "market", "shopping", "B1"),
    Situation("book_table", "trattoria", "food", "A2"),
    Situation("restaurant_order", "trattoria", "food", "A2"),
    Situation("restaurant_complaint", "trattoria", "food", "B1"),
    Situation("try_clothes", "boutique", "shopping", "A2"),
    Situation("return_item", "boutique", "shopping", "B1"),
    Situation("hotel_checkin", "hotel", "accommodation", "A2"),
    Situation("hotel_problem", "hotel", "accommodation", "B1"),
    Situation("tea_customs", "teahouse", "culture", "A2"),
    Situation("noodle_order", "noodles", "food", "A1"),
    Situation("send_parcel", "post_office", "services", "A2"),
    Situation("ask_directions", "tourist_office", "directions", "A1"),
    Situation("plan_day", "tourist_office", "leisure", "B1"),
    Situation("doctor_visit", "clinic", "health", "B1"),
    Situation("flat_viewing", "agency", "housing", "B2"),
    Situation("job_interview", "coworking", "work", "B2"),
    Situation("team_meeting", "coworking", "work", "C1"),
)

_LANGUAGES: tuple[Language, ...] = get_args(Language)
_SITUATIONS_BY_ID = {situation.id: situation for situation in SITUATIONS}


def situation(identity: str) -> Situation | None:
    """The catalogue situation with this identity, or None."""
    return _SITUATIONS_BY_ID.get(identity)


def keeper_of(venue: VenueId) -> str:
    """The cast identity of the person who keeps a venue."""
    return f"keeper.{venue}"


def resident(identity: ResidentId) -> str:
    """The cast identity of a resident of the square."""
    return f"resident.{identity}"


def character_ids() -> tuple[str, ...]:
    """Every character of the quarter: the keepers in venue order, then the residents."""
    return tuple(keeper_of(venue.id) for venue in VENUES) + tuple(
        resident(identity) for identity in get_args(ResidentId)
    )


def _voices() -> dict[str, VoiceGender]:
    """Every declared voice gender, under the cast identity it belongs to."""
    return {keeper_of(venue): gender for venue, gender in KEEPER_VOICES.items()} | {
        resident(identity): gender for identity, gender in RESIDENT_VOICES.items()
    }


def voice_gender(character: str) -> VoiceGender:
    """The gender a character of the quarter is heard in."""
    return _voices()[character]


@cache
def _sections(name: PromptName) -> dict[str, str]:
    """A ``key|text`` file as a mapping, read once per worker."""
    return dict(parse_prompt_sections(load_prompt(name), 2))


def _seeds() -> dict[str, str]:
    return _sections("language_situations")


def _levels() -> dict[str, str]:
    return _sections("language_levels")


def _variants() -> dict[str, str]:
    return _sections("language_variants")


def _cast() -> dict[str, str]:
    return _sections("language_cast")


def situation_seed(identity: str) -> str:
    """The model-only seed of a catalogue situation."""
    return _seeds()[identity]


def level_guidance(level: CefrLevel) -> str:
    """How the partner speaks and what the coach expects at a CEFR level."""
    return _levels()[level]


def variant_name(variant: str) -> str:
    """The model-only name of a regional variant."""
    return _variants()[variant]


def persona(character: str) -> str:
    """A character's model-only persona."""
    return _cast()[f"{character}.persona"]


def doing(character: str) -> str:
    """What a character is doing when the person meets them (model-only English)."""
    return _cast()[f"{character}.activity"]


def cast_line(character: str, field: CastField, language: PracticeLanguage) -> str:
    """A character's name or greeting in a practised language."""
    return _cast()[f"{character}.{field}.{language}"]


def sign(venue: VenueId, language: PracticeLanguage) -> str:
    """The name painted on a venue's storefront in a practised language."""
    return _cast()[f"venue.{venue}.sign.{language}"]


def _expected_cast() -> set[str]:
    """Every key the cast file must hold, and nothing else."""
    keys: set[str] = set()
    for venue in VENUES:
        keys |= {f"venue.{venue.id}.sign.{code}" for code in _LANGUAGES}
    for character in character_ids():
        keys |= {f"{character}.persona", f"{character}.activity"}
        keys |= {
            f"{character}.{field}.{code}" for field in get_args(CastField) for code in _LANGUAGES
        }
    return keys


def _complete(found: dict[str, str], expected: set[str]) -> bool:
    return set(found) == expected and all(value.strip() for value in found.values())


def assert_catalog() -> None:
    """Refuse to boot on a catalogue, level, variant or cast file that is not complete.

    Raises:
        ValueError: ``language_catalog_incomplete``, or ``language_cast_incomplete``
            when a character lacks a line of the cast file or its voice gender.
    """
    variants = {code for codes in LANGUAGE_VARIANTS.values() for code in codes}
    if not (
        _complete(_seeds(), set(_SITUATIONS_BY_ID))
        and _complete(_levels(), set(CEFR_LEVELS))
        and _complete(_variants(), variants)
        and {situation.venue for situation in SITUATIONS} == {venue.id for venue in VENUES}
    ):
        raise ValueError("language_catalog_incomplete")
    if not _complete(_cast(), _expected_cast()) or set(_voices()) != set(character_ids()):
        raise ValueError("language_cast_incomplete")


class SituationEntry(BaseModel):
    """A situation as the browser lists it; its words are translated there."""

    id: str = Field(description="Catalogue situation identity")
    theme: Theme = Field(description="What the situation is about")
    level: CefrLevel = Field(description="Level the situation suits first")


class VenueEntry(BaseModel):
    """A venue and the situations it holds."""

    id: VenueId = Field(description="Venue identity")
    culture: Culture = Field(description="Culture its storefront is drawn in")
    situations: list[SituationEntry] = Field(description="Situations held there")


class CatalogView(BaseModel):
    """Identities and levels only: the browser translates titles from its own locale."""

    languages: tuple[PracticeLanguage, ...] = Field(description="Languages that can be practised")
    levels: tuple[CefrLevel, ...] = Field(description="CEFR levels in order")
    variants: dict[PracticeLanguage, list[str]] = Field(
        description="Regional variants of each language, the default first"
    )
    venues: list[VenueEntry] = Field(description="Venues of the quarter in map order")
    residents: list[ResidentId] = Field(description="Residents met on the square")


class CastMember(BaseModel):
    """A character as the quarter shows it in one practised language."""

    id: str = Field(description="Cast identity")
    name: str = Field(description="Name in the practised language's culture")
    greeting: str = Field(description="Authored greeting in the practised language")


class QuarterResident(CastMember):
    """A resident of the square: a character, and what they do in the quarter."""

    role: ResidentId = Field(description="What the resident does in the quarter")


class QuarterVenue(BaseModel):
    """A venue's sign and keeper in one practised language."""

    id: VenueId = Field(description="Venue identity")
    sign: str = Field(description="Storefront name in the practised language")
    keeper: CastMember = Field(description="Who keeps the venue")


class QuarterView(BaseModel):
    """The quarter as it speaks one practised language."""

    language: PracticeLanguage = Field(description="Language the quarter speaks")
    venues: list[QuarterVenue] = Field(description="Venues in map order")
    residents: list[QuarterResident] = Field(description="Residents of the square")


def catalog_view() -> CatalogView:
    """The published catalogue, identical for every account."""
    return CatalogView(
        languages=_LANGUAGES,
        levels=CEFR_LEVELS,
        variants={code: list(LANGUAGE_VARIANTS[code]) for code in _LANGUAGES},
        venues=[
            VenueEntry(
                id=venue.id,
                culture=venue.culture,
                situations=[
                    SituationEntry(id=item.id, theme=item.theme, level=item.level)
                    for item in SITUATIONS
                    if item.venue == venue.id
                ],
            )
            for venue in VENUES
        ],
        residents=list(get_args(ResidentId)),
    )


def _member(character: str, language: PracticeLanguage) -> CastMember:
    return CastMember(
        id=character,
        name=cast_line(character, "name", language),
        greeting=cast_line(character, "greeting", language),
    )


def _resident(role: ResidentId, language: PracticeLanguage) -> QuarterResident:
    member = _member(resident(role), language)
    return QuarterResident(id=member.id, name=member.name, greeting=member.greeting, role=role)


def quarter_view(language: PracticeLanguage) -> QuarterView:
    """The quarter's signs, keepers and residents in one practised language."""
    return QuarterView(
        language=language,
        venues=[
            QuarterVenue(
                id=venue.id,
                sign=sign(venue.id, language),
                keeper=_member(keeper_of(venue.id), language),
            )
            for venue in VENUES
        ],
        residents=[_resident(role, language) for role in get_args(ResidentId)],
    )
