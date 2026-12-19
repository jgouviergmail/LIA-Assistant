"""The wordings of the Media tools, read by their manifests AND their ``@tool`` schemas.

One text per parameter (ADR-184): the planner reads it in the catalogue, the ReAct loop
in the bound schema, and every bound it states comes from the constant the tool
enforces. Kept apart from the manifests so that the tools import their words without
the catalogue (and the manifests stay under the file-size cap).
"""

from __future__ import annotations

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_FILM_SEARCH_DEFAULT,
    MEDIA_TOOL_FILM_SEARCH_MAX,
    MEDIA_TOOL_FILMS_DEFAULT,
    MEDIA_TOOL_FILMS_MAX,
    MEDIA_TOOL_MAKER_WORKS_DEFAULT,
    MEDIA_TOOL_MAKER_WORKS_MAX,
    MEDIA_TOOL_NAME_MAX_CHARS,
    MEDIA_TV_DAY_REACH_DAYS,
    MEDIA_TV_FILTER_VALUES_MAX,
    MEDIA_TV_SEARCH_MAX_CHARS,
)
from src.domains.media.cinema_origins import origins_line
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_windows import SLICE_BOUNDS, TimeSlice

WATCHLIST_SCOPE_DESCRIPTION = (
    "Independent list: cinema for cinema films, stream for streaming films. "
    "Use the list the person named or the Stream context of the film; defaults to cinema."
)

_SERVED = ", ".join(sorted(MEDIA_COUNTRIES))

COUNTRY_DESCRIPTION = (
    f"ISO 3166-1 alpha-2 code of a served country ({_SERVED}). "
    "Omitted: the person's own country (their choice, else their language's)."
)
TV_VIEW_DESCRIPTION = (
    "live: what airs now, with what follows (`then`); day: a whole TV day (06:00 to "
    "06:00); prime: the first part of the evening; late: its second part; tomorrow: "
    "the whole TV day of the person's calendar tomorrow; grid: a whole day of every "
    "channel. Whole channels are kept "
    "in the guide's order, main ones first, up to the answer's bound. Omitted: the "
    "person's default view."
)
TV_DAY_DESCRIPTION = (
    "The TV day (YYYY-MM-DD) read by day, grid, prime and late; omitted: the person's "
    "calendar today for day and grid, tonight's evening for prime and late. Within "
    f"about {MEDIA_TV_DAY_REACH_DAYS} days either way; a day the guide does not cover is "
    "refused with the days it covers."
)
CHANNELS_DESCRIPTION = (
    "Channel NAMES as the person says them (e.g. ['TF1', 'Arte']); omitted: every channel, "
    f"main ones first. At most {MEDIA_TV_FILTER_VALUES_MAX}, each at most "
    f"{MEDIA_TOOL_NAME_MAX_CHARS} characters."
)
TV_GENRES_DESCRIPTION = (
    "Genres to keep: "
    + ", ".join(genre.value for genre in TvGenre)
    + ". A guide that gives no genres (`genres_available`: false) refuses them."
)


def _moment(moment: TimeSlice) -> str:
    bounds = SLICE_BOUNDS.get(moment)
    if bounds is None:
        return f"{moment.value} (the rest of the night)"
    start, end = bounds
    return f"{moment.value} ({start:%H:%M}-{end:%H:%M})"


MOMENTS_DESCRIPTION = (
    "Parts of the day to keep, on the guide's clock, for a whole day (day, tomorrow, grid): "
    + ", ".join(_moment(moment) for moment in TimeSlice)
    + "."
)
TV_QUERY_DESCRIPTION = (
    f"Words of a title or synopsis to look for (at most {MEDIA_TV_SEARCH_MAX_CHARS} characters)."
)
CINEMA_VIEW_DESCRIPTION = (
    "all: every film now showing; this_week: this week's releases; still_showing: out "
    "before this week; upcoming: coming soon; best_rated; gems: well rated, less seen. "
    "Omitted: the person's default view."
)
FILM_GENRES_DESCRIPTION = (
    "Genre NAMES as the person says them, in their language (e.g. ['Drame', 'Comédie']). "
    f"At most {MEDIA_TV_FILTER_VALUES_MAX}, each at most {MEDIA_TOOL_NAME_MAX_CHARS} "
    "characters."
)
#: Every code with its meaning, in few words around it: a voice vendor refuses a parameter
#: whose description passes 500 characters (Fish Audio, measured 2026-12-16), and this one,
#: read on the phone and in a live session too, was 529 when it opened with a sentence.
FILM_ORIGIN_DESCRIPTION = "ONE code: " + origins_line() + ". Omitted: every origin."
FILM_QUERY_DESCRIPTION = (
    f"The title of a film, as the person says it (at most {MEDIA_FILM_SEARCH_MAX_CHARS} "
    "characters)."
)
FILMS_LIMIT_DESCRIPTION = (
    f"How many films to read, 1 to {MEDIA_TOOL_FILMS_MAX} (default {MEDIA_TOOL_FILMS_DEFAULT})."
)
SEARCH_LIMIT_DESCRIPTION = (
    f"How many films to read, 1 to {MEDIA_TOOL_FILM_SEARCH_MAX} "
    f"(default {MEDIA_TOOL_FILM_SEARCH_DEFAULT})."
)
MAKER_WORKS_LIMIT_DESCRIPTION = (
    f"How many of each maker's works to read, the latest first, 1 to {MEDIA_TOOL_MAKER_WORKS_MAX} "
    f"(default {MEDIA_TOOL_MAKER_WORKS_DEFAULT})."
)
TMDB_ID_DESCRIPTION = (
    f"TMDB's id of the film (1 to {MEDIA_TMDB_ID_MAX}): from a film list, a search, or a "
    "broadcast's matched film."
)
BROADCAST_CHANNEL_DESCRIPTION = (
    "The broadcast's `channel_id`, from a guide answer; pass its `country` too when it is "
    "not the person's."
)
BROADCAST_START_DESCRIPTION = (
    "The broadcast's `start_at` (ISO 8601 with offset), from a guide answer."
)
WATCHLIST_KEEP_DESCRIPTION = (
    "true: keep the film to watch (a film already kept stays as it is); false: take it out "
    "of the person's watch list."
)
