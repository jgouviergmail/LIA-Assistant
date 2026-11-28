"""Pure facts of the Media cards: a rating, a count, an episode, a runtime, a date, credits.

Each one is written as the Media page writes it (``lib/media/format.ts``, ``lib/format.ts``
and the ``media.*`` locale keys): a rating rounded half up to a tenth and drawn whole
when it is whole (« 7/10 », « 7,5/10 »), a count grouped as ``Intl`` groups it with
``useGrouping`` on, a runtime in the page's words (« 1 h 35 »), a release on its long
date. One deliberate difference: the page swaps a French narrow no-break space for a
plain one, a card keeps it, so that a number never breaks across two lines.

A value the payload does not carry is no fact: every helper answers an empty string or
an empty list for it, never a guess.
"""

from collections.abc import Mapping
from datetime import UTC, date, datetime
from math import floor
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.core.i18n import resolve_language
from src.core.i18n_dates import get_month_name
from src.core.i18n_media_cards import MediaCardLabel, media_card_label
from src.domains.agents.display.components.base import format_date, format_time
from src.domains.agents.display.values import list_values, nonnegative_integer, scalar_text
from src.domains.media.tv_genres import TvGenre
from src.domains.media.xmltv_parser import CREDIT_ROLES

#: How each language writes a decimal and groups thousands (CLDR, as ``Intl`` does).
_DECIMAL_MARK: Final[dict[str, str]] = {
    "en": ".",
    "fr": ",",
    "de": ",",
    "es": ",",
    "it": ",",
    "zh-CN": ".",
}
_GROUP_MARK: Final[dict[str, str]] = {
    "en": ",",
    "fr": " ",
    "de": ".",
    "es": ".",
    "it": ".",
    "zh-CN": ",",
}
#: What parts two names of one credit line.
_NAME_SEPARATOR: Final[dict[str, str]] = {
    "en": ", ",
    "fr": ", ",
    "de": ", ",
    "es": ", ",
    "it": ", ",
    "zh-CN": "、",
}
#: The brackets a character's name stands in, after the actor's.
_ROLE_BRACKETS: Final[dict[str, tuple[str, str]]] = {
    "en": (" (", ")"),
    "fr": (" (", ")"),
    "de": (" (", ")"),
    "es": (" (", ")"),
    "it": (" (", ")"),
    "zh-CN": ("（", "）"),
}
_RATING_MAX: Final = 10.0
_MINUTES_PER_HOUR: Final = 60
_CREDIT_LABELS: Final[dict[str, MediaCardLabel]] = {
    "director": "credit_director",
    "actor": "credit_actor",
    "presenter": "credit_presenter",
    "guest": "credit_guest",
    "writer": "credit_writer",
    "producer": "credit_producer",
}
#: Every genre a guide states. ``other`` has no chip: a broadcast the guide gave no
#: label at all falls there, and an absence is never drawn as a fact.
_GENRE_LABELS: Final[dict[TvGenre, MediaCardLabel]] = {
    TvGenre.MOVIE: "genre_movie",
    TvGenre.TV_MOVIE: "genre_tv_movie",
    TvGenre.SERIES: "genre_series",
    TvGenre.DOCUMENTARY: "genre_documentary",
    TvGenre.NEWS: "genre_news",
    TvGenre.SPORT: "genre_sport",
    TvGenre.KIDS: "genre_kids",
    TvGenre.ENTERTAINMENT: "genre_entertainment",
    TvGenre.MAGAZINE: "genre_magazine",
    TvGenre.MUSIC: "genre_music",
    TvGenre.REALITY: "genre_reality",
    TvGenre.CULTURE: "genre_culture",
    TvGenre.ADULT: "genre_adult",
}


def count_text(count: int, language: str) -> str:
    """A whole number grouped as the page groups it (« 26 543 », « 6.211 »)."""
    digits = str(abs(count))
    head = len(digits) % 3 or 3
    groups = [digits[:head]] + [digits[i : i + 3] for i in range(head, len(digits), 3)]
    grouped = _GROUP_MARK[resolve_language(language)].join(groups)
    return f"-{grouped}" if count < 0 else grouped


def rating_text(value: object, language: str) -> str:
    """A rating out of ten, half up to a tenth as ``Math.round`` does; ``""`` for none."""
    if not isinstance(value, int | float) or isinstance(value, bool):
        return ""
    if not 0 <= value <= _RATING_MAX:
        return ""
    tenths = floor(value * 10 + 0.5)
    if tenths % 10 == 0:
        return str(tenths // 10)
    return f"{tenths // 10}{_DECIMAL_MARK[resolve_language(language)]}{tenths % 10}"


def votes_text(value: object, language: str) -> str:
    """« 12 345 votes » for a supplied count, ``""`` for none."""
    count = nonnegative_integer(value)
    if count is None:
        return ""
    key: MediaCardLabel = "film_votes_one" if count == 1 else "film_votes_other"
    return media_card_label(key, language, formatted=count_text(count, language))


def episode_text(season: object, episode: object, language: str) -> str:
    """« Season 2, episode 5 », « Episode 5 », or ``""`` without an episode number."""
    episode_number = nonnegative_integer(episode)
    if episode_number is None:
        return ""
    season_number = nonnegative_integer(season)
    if season_number is None:
        return media_card_label("episode", language, episode=episode_number)
    return media_card_label(
        "season_episode", language, season=season_number, episode=episode_number
    )


def runtime_text(minutes: object, language: str) -> str:
    """A runtime in the page's words (« 1 h 35 », « 2 h », « 45 min »), ``""`` for none."""
    count = nonnegative_integer(minutes)
    if not count:
        return ""
    hours, rest = divmod(count, _MINUTES_PER_HOUR)
    if not hours:
        return media_card_label("duration_minutes", language, minutes=rest)
    if not rest:
        return media_card_label("duration_hours", language, hours=hours)
    return media_card_label("duration_hours_minutes", language, hours=hours, minutes=f"{rest:02d}")


def genre_text(value: object, language: str) -> str:
    """A broadcast genre's name (« Documentaire »); ``""`` for ``other`` or an unknown value."""
    try:
        genre = TvGenre(scalar_text(value))
    except ValueError:
        return ""
    label = _GENRE_LABELS.get(genre)
    return media_card_label(label, language) if label else ""


def _calendar_day(value: object) -> date | None:
    try:
        return date.fromisoformat(scalar_text(value))
    except ValueError:
        return None


def calendar_day_text(value: object, language: str) -> str:
    """A TV day named in full (« vendredi 27 novembre 2026 »), ``""`` for none.

    The day is a DATE on the guide's calendar, never an instant: it is drawn at noon
    UTC in UTC, so no zone can move it to its neighbour.
    """
    day = _calendar_day(value)
    if day is None:
        return ""
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    return format_date(noon, resolve_language(language), UTC, "full")


def long_day_text(value: object, language: str) -> str:
    """A release day as the page's long date writes it (« 23 juin 1999 »), ``""`` for none."""
    day = _calendar_day(value)
    if day is None:
        return ""
    lang = resolve_language(language)
    month = get_month_name(day.month, lang)
    patterns: dict[str, str] = {
        "en": f"{month} {day.day}, {day.year}",
        "fr": f"{day.day} {month} {day.year}",
        "de": f"{day.day}. {month} {day.year}",
        "es": f"{day.day} de {month} de {day.year}",
        "it": f"{day.day} {month} {day.year}",
        "zh-CN": f"{day.year}年{day.month}月{day.day}日",
    }
    return patterns[lang]


def names_text(names: list[str], language: str) -> str:
    """Several names on one line, parted as the reader's language parts a list."""
    return _NAME_SEPARATOR[resolve_language(language)].join(names)


def role_text(name: str, role: str, language: str) -> str:
    """An actor and the character they play (« Keanu Reeves (Neo) », « …（尼奥）»)."""
    if not role:
        return name
    opening, closing = _ROLE_BRACKETS[resolve_language(language)]
    return f"{name}{opening}{role}{closing}"


def credit_lines(credits: object, language: str) -> list[tuple[str, str]]:
    """A broadcast's credits, role by role in the section's order, names joined.

    Args:
        credits: The payload's ``credits`` (names by role).
        language: The reader's language.

    Returns:
        ``(role label, names)`` for each declared role the payload names someone for.
    """
    if not isinstance(credits, Mapping):
        return []
    lines: list[tuple[str, str]] = []
    for role in CREDIT_ROLES:
        names = [text for name in list_values(credits.get(role)) if (text := scalar_text(name))]
        if names:
            lines.append(
                (media_card_label(_CREDIT_LABELS[role], language), names_text(names, language))
            )
    return lines


def guide_zone(item: Mapping[str, object]) -> ZoneInfo | None:
    """The zone of the guide a broadcast was read from (``None`` when it did not travel)."""
    try:
        return ZoneInfo(scalar_text(item.get("zone")))
    except ZoneInfoNotFoundError, ValueError:
        return None


def guide_hour(instant: object, local: object, zone: ZoneInfo | None, language: str) -> str:
    """An hour on the guide's clock, as the reader's language writes one.

    Without the guide's zone (a card stored before it travelled), the guide's own
    ``HH:MM`` is drawn as received.
    """
    if zone is not None:
        written = format_time(scalar_text(instant), language, zone)
        if written:
            return written
    return scalar_text(local)
