"""A broadcast's genre, read from its guide's categories (design 2026-11-26).

The guides speak several vocabularies, often inside one file (measured
2026-11-26: the German guide mixes German, English, French and Turkish labels),
and nest them from broad to specific (« News & Documentary / News »,
« Series / Animated / Children », « Intrattenimento / Fiction »). The genre is
therefore DECLARED by stems, never guessed by a model:

- a **specific** label names a genre; inside one label the first rule in
  ``_SPECIFIC`` order wins (« Série documentaire » is a documentary, « Magazine
  sportif » sport);
- across labels, ``_PRIORITY`` decides (« Children / Educational » is for
  children, « Series / Cooking » a magazine);
- a **film-genre adjective** alone (« Drama », « Krimi », « Commedia ») makes a
  series when the broadcast is an episode, a film otherwise;
- a **broad** label (« Entertainment », a bare « Series ») answers last.

Labels are compared folded (``normalize_search_text``) and padded with spaces,
so a stem written with a leading space matches at a word start only (« jeu »
is not « déjeuner ») while a bare stem also matches inside a German compound
(« Krimiserie »). A label nothing matches leaves the genre ``other``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from src.domains.shared.text_normalization import normalize_search_text


class TvGenre(StrEnum):
    """The section's genres, the filter's vocabulary."""

    MOVIE = "movie"
    TV_MOVIE = "tv_movie"
    SERIES = "series"
    DOCUMENTARY = "documentary"
    NEWS = "news"
    SPORT = "sport"
    KIDS = "kids"
    ENTERTAINMENT = "entertainment"
    MAGAZINE = "magazine"
    MUSIC = "music"
    REALITY = "reality"
    CULTURE = "culture"
    ADULT = "adult"
    OTHER = "other"


#: Specific labels, in the order a single label is read.
_SPECIFIC: Final[tuple[tuple[TvGenre, tuple[str, ...]], ...]] = (
    (TvGenre.ADULT, ("erot", "adult", "xxx")),
    (
        TvGenre.KIDS,
        (
            "enfant",
            "jeunesse",
            "children",
            " kids",
            "kinder",
            "jugend",
            "ragazzi",
            "bimbi",
            "bambini",
            "infantil",
            "ninos",
            "under 5",
            "dessin anime",
            "dessins anime",
            "animation",
            "animati",
            "animazion",
            "animated",
            "zeichentrick",
            "cartoon",
            "cartoni",
            " anime ",
        ),
    ),
    (TvGenre.TV_MOVIE, ("telefilm", "fernsehfilm", "tv movie", "tv-movie", "film tv", "tvfilm")),
    (TvGenre.REALITY, ("realite", "reality", "realidad", "dokusoap", "doku-soap", "docusoap")),
    (
        TvGenre.DOCUMENTARY,
        (
            "documentair",
            "documentar",
            "documental",
            "doku",
            " doc ",
            " docu",
            "reportage",
            "inchiesta",
            "factual",
            "decouverte",
            "scoperta",
            "nature",
            "natura",
            "animal",
            "history",
            "histoire",
            "historique",
            "storia",
            "geschicht",
            "biograph",
            "portrait",
            "portrat",
            "science ",
            "sciences",
            "scientif",
            "scienza",
            "wissen",
            "educ",
        ),
    ),
    (
        TvGenre.SERIES,
        ("serie", "sitcom", "sit-com", "soap", "telenovela", "feuilleton", " saga", " fiction"),
    ),
    (
        TvGenre.NEWS,
        (
            " info",
            "infos",
            "information",
            "journal",
            "news",
            "nachrichten",
            "notiziar",
            "telegiornale",
            " tg",
            "noticia",
            "notizie",
            "meteo",
            "weather",
            "wetter",
            "actualit",
            "politi",
            "public affairs",
            "debat",
            "debate",
            "dibattito",
            "approfond",
            "econom",
            "financ",
            "business",
            "wirtschaft",
        ),
    ),
    (
        TvGenre.SPORT,
        (
            "sport",
            "football",
            "fussball",
            "fußball",
            "futbol",
            "calcio",
            "soccer",
            "rugby",
            "tennis",
            "basket",
            "handball",
            "volley",
            "hockey",
            "baseball",
            "golf",
            " ski",
            "biathlon",
            "langlauf",
            "formel 1",
            "formule 1",
            "formula 1",
            "motorrad",
            "automobil",
            "racing",
            "cyclis",
            "ciclis",
            "radsport",
            "athlet",
            "boxe",
            "boxing",
            "nuoto",
            "natation",
            "swimming",
            "wrestling",
            "bundesliga",
        ),
    ),
    (
        TvGenre.MUSIC,
        (
            "musique",
            "music",
            "musik",
            "musica",
            " clip",
            "concert",
            "konzert",
            "rock",
            " pop",
            "jazz",
        ),
    ),
    (
        TvGenre.MOVIE,
        (
            " film",
            "spielfilm",
            "movie",
            "cinema",
            "kino",
            "pelicula",
            "court metrage",
            "court-metrage",
            "courts metrages",
            "kurzfilm",
            "cortometraggio",
        ),
    ),
    (
        TvGenre.CULTURE,
        (
            "cultur",
            "kultur",
            "theatre",
            "theater",
            "teatro",
            "opera",
            "ballet",
            "danse",
            "spectacle",
            " arts",
            " art ",
            " arte ",
            "litterat",
            "litterair",
            "literat",
        ),
    ),
    (
        TvGenre.MAGAZINE,
        (
            "magazine",
            "magazin",
            " mag ",
            "rubrica",
            "lifestyle",
            "art de vivre",
            "cuisine",
            "cooking",
            "cucina",
            "koch",
            "cocina",
            "travel",
            "viaggi",
            "voyage",
            "reise",
            "touris",
            "tendenze",
            "consumer",
            "fashion",
            " mode ",
            "health",
            "sante",
            "gesundheit",
            "auto",
            "motoring",
            "house",
            "garden",
            "jardin",
            "food",
            "outdoor",
            "bricolage",
        ),
    ),
    (
        TvGenre.ENTERTAINMENT,
        (
            "divertissement",
            " jeu",
            "game",
            "quiz",
            "show",
            "variet",
            "talk",
            "humour",
            "humor",
            "comic",
            "gesprach",
            "interview",
            "gaming",
        ),
    ),
)

#: Across labels: the first genre of this order that some label named wins.
_PRIORITY: Final[tuple[TvGenre, ...]] = (
    TvGenre.ADULT,
    TvGenre.KIDS,
    TvGenre.TV_MOVIE,
    TvGenre.MOVIE,
    TvGenre.REALITY,
    TvGenre.SPORT,
    TvGenre.NEWS,
    TvGenre.DOCUMENTARY,
    TvGenre.MUSIC,
    TvGenre.MAGAZINE,
    TvGenre.ENTERTAINMENT,
    TvGenre.CULTURE,
    TvGenre.SERIES,
)

#: Film-genre adjectives: an episode's genre is a series, anything else a film.
_FILM_GENRE_ADJECTIVES: Final[tuple[str, ...]] = (
    "dram",
    "comed",
    "comedi",
    "komod",
    "commedia",
    "krimi",
    "crime",
    "thriller",
    "horror",
    "horreur",
    "western",
    "fantas",
    "aventur",
    "avventur",
    "adventure",
    "action",
    "azione",
    "policier",
    "polizi",
    "giallo",
    "sentiment",
    "romance",
    "romantic",
    "romanz",
    "mystery",
    "detective",
    "medical",
    "suspense",
)

#: Broad buckets, read only when nothing more specific is said. A bare
#: « Series » is the US and British guides' mark of an episodic programme.
_BROAD: Final[dict[str, TvGenre]] = {
    "entertainment": TvGenre.ENTERTAINMENT,
    "unterhaltung": TvGenre.ENTERTAINMENT,
    "intrattenimento": TvGenre.ENTERTAINMENT,
    "entretenimiento": TvGenre.ENTERTAINMENT,
    "series": TvGenre.SERIES,
    "serie": TvGenre.SERIES,
}

#: Science fiction is a film genre, never a science documentary: its spellings are
#: taken out of a label (and mark it a film-genre adjective) before any stem is read,
#: so « Série de science-fiction » stays a series and « Fantascienza » is no documentary.
_SCIENCE_FICTION: Final[tuple[str, ...]] = (
    "science-fiction",
    "science fiction",
    "sci-fi",
    "scifi",
    "fantascienza",
    "ciencia ficcion",
    "ciencia-ficcion",
)

#: Labels that say a broadcast is new, not what it is (xmltvfr.fr writes « Inédit »).
_NEW_LABELS: Final[frozenset[str]] = frozenset({"inedit"})


def _folded(label: str) -> str:
    return " ".join(normalize_search_text(label).split())


def _specific_genre(padded: str) -> TvGenre | None:
    for genre, stems in _SPECIFIC:
        if any(stem in padded for stem in stems):
            return genre
    return None


def is_new_label(label: str) -> bool:
    """Whether a category only says the broadcast is new (« Inédit »)."""
    return _folded(label) in _NEW_LABELS


@dataclass(slots=True)
class _Reading:
    """What a broadcast's labels said, before the priority decides."""

    named: set[TvGenre] = field(default_factory=set)
    adjective: bool = False
    broad: TvGenre | None = None


def _read(categories: Iterable[str]) -> _Reading:
    reading = _Reading()
    for label in categories:
        folded = _folded(label)
        if not folded or folded in _NEW_LABELS:
            continue
        if folded in _BROAD:
            reading.broad = reading.broad or _BROAD[folded]
            continue
        padded = f" {folded} "
        for spelling in _SCIENCE_FICTION:
            if spelling in padded:
                padded = padded.replace(spelling, " ")
                reading.adjective = True
        specific = _specific_genre(padded)
        if specific is not None:
            reading.named.add(specific)
        elif any(stem in padded for stem in _FILM_GENRE_ADJECTIVES):
            reading.adjective = True
    return reading


def genre_for(categories: Iterable[str], *, episodic: bool) -> TvGenre:
    """The genre a broadcast's categories declare.

    Args:
        categories: The guide's labels, markup already removed, in file order.
        episodic: Whether the broadcast carries an episode number or subtitle.

    Returns:
        The genre; ``TvGenre.OTHER`` when no label names one.
    """
    reading = _read(categories)
    named = next((genre for genre in _PRIORITY if genre in reading.named), None)
    if named is not None:
        return named
    if reading.adjective:
        series = episodic or reading.broad is TvGenre.SERIES
        return TvGenre.SERIES if series else TvGenre.MOVIE
    return reading.broad or TvGenre.OTHER
