"""Which TMDB film a TV film is: one deterministic decision (design 2026-11-26).

A guide names a film by its title in the guide's language and, most of the time, its
production year; TMDB names it by its title in the requested language, its original
title and its release year. The decision is exact or it is nothing:

- the titles must be the SAME once folded (:func:`title_identity`: compatibility
  forms, accents, case, typography and punctuation set aside, never a fuzzy distance)
  — a near title is another film often enough (sequels, remakes, homonyms) that a
  wrong poster, rating or trailer is worse than none;
- a year the guide states must agree within ``MEDIA_TV_MATCH_YEAR_TOLERANCE``
  (production year against release year);
- several films left — or one with no year to vouch for it — are told apart by the
  slot: the film's runtime within ``MEDIA_TV_MATCH_RUNTIME_TOLERANCE`` of it (a slot
  carries ads and credits); more than ``MEDIA_TV_MATCH_TIE_CANDIDATES_MAX`` films
  sharing a title is no match at all;
- the evidence is the search's pages read (``MEDIA_TV_MATCH_SEARCH_PAGES_MAX``): a
  search longer than that is enough only when the guide states a year — with no year,
  a homonym could sit on a page nobody read, so there is no decision.

Pure: the pass that asks TMDB and stores the decisions is ``title_match_pass``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Final

from src.core.constants import (
    MEDIA_TV_MATCH_RUNTIME_TOLERANCE,
    MEDIA_TV_MATCH_TIE_CANDIDATES_MAX,
    MEDIA_TV_MATCH_YEAR_TOLERANCE,
    MEDIA_TV_TITLE_MAX_CHARS,
)
from src.domains.media.cinema import Film
from src.domains.media.tv_genres import TvGenre
from src.domains.shared.text_normalization import fold_name

#: The genres whose broadcasts are matched to a TMDB film.
FILM_GENRES: Final = frozenset({TvGenre.MOVIE, TvGenre.TV_MOVIE})
#: Anything that is not a letter or a digit, in any script.
_NOT_A_WORD: Final = re.compile(r"[\W_]+")
_NO_YEAR: Final = "-"


def title_identity(title: str) -> str:
    """A title as matching compares it: folded as a name is (``fold_name``: compatibility
    forms, accents and case), punctuation and spacing set aside.

    ``Mission : Impossible`` (French typography) and ``Mission: Impossible`` are the
    same, and so are full-width ``Ｄｕｎｅ`` and ``Dune``; ``Dune`` and ``Dune :
    Deuxième partie`` are not.
    """
    folded = fold_name(title)
    return " ".join(_NOT_A_WORD.sub(" ", folded).split())[:MEDIA_TV_TITLE_MAX_CHARS]


def title_match_key(title: str, year: int | None) -> str | None:
    """The key a TV film's match is filed under, or ``None`` when its title folds to nothing."""
    identity = title_identity(title)
    if not identity:
        return None
    return f"{year if year is not None else _NO_YEAR}|{identity}"


def candidates(results: Sequence[Film], identity: str, year: int | None) -> list[Film]:
    """The search results that ARE the title (and agree on its year when there is one).

    Args:
        results: TMDB's search results, in its order.
        identity: The TV title's :func:`title_identity`.
        year: The year the guide states, if any.

    Returns:
        The candidates, each once, in TMDB's order.
    """
    found: list[Film] = []
    for film in results:
        titles = {title_identity(film.title), title_identity(film.original_title or "")}
        if identity not in titles or any(f.tmdb_id == film.tmdb_id for f in found):
            continue
        if year is not None and (
            film.release_date is None
            or abs(film.release_date.year - year) > MEDIA_TV_MATCH_YEAR_TOLERANCE
        ):
            continue
        found.append(film)
    return found


def _decidable(found: Sequence[Film], year: int | None, *, complete: bool) -> bool:
    """Whether the evidence can designate one film at all."""
    if not found or len(found) > MEDIA_TV_MATCH_TIE_CANDIDATES_MAX:
        return False
    return complete or year is not None


def needs_runtimes(found: Sequence[Film], year: int | None, *, complete: bool) -> bool:
    """Whether the decision needs the candidates' runtimes (asked of TMDB, one each).

    Args:
        found: The :func:`candidates`.
        year: The year the guide states, if any.
        complete: Whether every page of the search was read.

    Returns:
        True when the slot must tell the candidates apart (or vouch for a lone one).
    """
    if not _decidable(found, year, complete=complete):
        return False
    return len(found) > 1 or year is None


def fits_slot(runtime_minutes: int | None, slot_minutes: float) -> bool:
    """Whether a film of this runtime is what fills a slot this long."""
    if runtime_minutes is None or slot_minutes <= 0:
        return False
    return abs(slot_minutes - runtime_minutes) <= MEDIA_TV_MATCH_RUNTIME_TOLERANCE * slot_minutes


def decide(
    found: Sequence[Film],
    *,
    year: int | None,
    slot_minutes: float,
    runtimes: Mapping[int, int | None],
    complete: bool,
) -> Film | None:
    """The film the TV title is, or ``None``.

    Args:
        found: The :func:`candidates`.
        year: The year the guide states, if any.
        slot_minutes: How long the broadcast lasts.
        runtimes: Each candidate's runtime, when :func:`needs_runtimes` asked for them.
        complete: Whether every page of the search was read.

    Returns:
        The one film the evidence designates, else ``None``.
    """
    if not _decidable(found, year, complete=complete):
        return None
    if not needs_runtimes(found, year, complete=complete):
        return found[0]
    fitting = [film for film in found if fits_slot(runtimes.get(film.tmdb_id), slot_minutes)]
    return fitting[0] if len(fitting) == 1 else None
