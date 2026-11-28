"""Stream an XMLTV guide into bounded batches of normalized records (design 2026-11-26).

A guide is read ONCE per refresh, off the event loop, one batch at a time: the
caller advances :func:`parse_batches` with ``asyncio.to_thread(next, …)`` and
writes each batch before the next is parsed, so a worker never holds a whole
guide (the largest qualified one: 82 475 broadcasts, 78 MB of XML).

Bounds and refusals, each a :class:`XmltvReadError` with a stable reason:

- ``too_large``: the decompressed XML passes the source's ceiling (a gzip bomb
  stops at the ceiling, never at the end of the archive);
- ``truncated``: the archive ends early;
- ``forbidden_markup``: an entity or external reference is declared (defusedxml;
  a DOCTYPE alone is allowed, xmltvfr.fr declares one, and it is never fetched);
- ``malformed``: the XML does not parse.

A programme without a readable start or stop, ending before it starts, lasting
a day or more, without a title, or on a channel the file did not declare first
is skipped and COUNTED, never repaired by guesswork.
"""

from __future__ import annotations

import gzip
import io
import zlib
from collections import Counter
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final
from xml.etree.ElementTree import Element, ParseError
from zoneinfo import ZoneInfo

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import iterparse

from src.core.constants import (
    MEDIA_TV_BROADCAST_MAX_MINUTES,
    MEDIA_TV_CATEGORIES_MAX,
    MEDIA_TV_CATEGORY_MAX_CHARS,
    MEDIA_TV_COUNTRIES_MAX,
    MEDIA_TV_CREDITS_PER_ROLE_MAX,
    MEDIA_TV_DESCRIPTION_MAX_CHARS,
    MEDIA_TV_NAME_MAX_CHARS,
    MEDIA_TV_RATING_MAX_CHARS,
    MEDIA_TV_TITLE_MAX_CHARS,
    MEDIA_TV_URL_MAX_CHARS,
)
from src.core.i18n_types import canonical_language
from src.domains.media.title_matching import FILM_GENRES, title_match_key
from src.domains.media.tv_genres import TvGenre, genre_for, is_new_label
from src.domains.media.tv_normalization import (
    clean_line,
    episode_numbers,
    image_url,
    production_year,
    rating_age,
    read_instant,
)
from src.domains.media.tv_sources import TvSource
from src.domains.shared.text_normalization import normalize_search_text

_GZIP_MAGIC: Final = b"\x1f\x8b"
#: The credit roles a broadcast keeps, in the order the page shows them (sync-tested
#: against ``apps/web/src/types/media.ts``: a role the page cannot name is not kept).
#: Measured on the real guides (2026-11-28): the French one names 2 883 guests for 525
#: directors, the German one 15 148 producers; composers, editors and commentators are
#: left out (a handful, or one guide alone).
CREDIT_ROLES: Final = ("director", "actor", "presenter", "guest", "writer", "producer")
_RECORD_TAGS: Final = frozenset({"channel", "programme"})


class XmltvReadError(Exception):
    """A guide that cannot be read whole; ``reason`` is a bounded label."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class TvChannelRecord:
    """A channel as the guide declares it."""

    source_id: str
    name: str
    logo_url: str | None
    rank: int | None


@dataclass(frozen=True, slots=True)
class TvBroadcastRecord:
    """A broadcast as the section stores it."""

    channel_source_id: str
    start_at: datetime
    stop_at: datetime
    title: str
    subtitle: str | None
    description: str | None
    categories: tuple[str, ...]
    genre: TvGenre
    image_url: str | None
    rating_system: str | None
    rating_value: str | None
    age_rating: int | None
    star_rating: str | None
    season: int | None
    episode: int | None
    year: int | None
    countries: tuple[str, ...]
    credits: dict[str, tuple[str, ...]]
    is_new: bool
    is_rerun: bool
    has_subtitles: bool
    audio_described: bool
    title_folded: str
    search_folded: str
    match_key: str | None = None


@dataclass(slots=True)
class TvBatch:
    """One bounded slice of a guide, written before the next is parsed."""

    channels: list[TvChannelRecord] = field(default_factory=list)
    broadcasts: list[TvBroadcastRecord] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)


class _BoundedReader:
    """What ``iterparse`` reads: the decompressed XML, refused past ``limit`` bytes."""

    def __init__(self, data: bytes, limit: int) -> None:
        self._inner: io.BufferedIOBase = (
            gzip.GzipFile(fileobj=io.BytesIO(data))
            if data.startswith(_GZIP_MAGIC)
            else io.BytesIO(data)
        )
        self._limit = limit
        self._read = 0

    def read(self, size: int = -1) -> bytes:
        """Read up to ``size`` bytes (never the whole archive at once).

        Raises:
            XmltvReadError: The decompressed XML passed the source's ceiling.
        """
        chunk = self._inner.read(size if size > 0 else self._limit + 1)
        self._read += len(chunk)
        if self._read > self._limit:
            raise XmltvReadError("too_large")
        return chunk


def _text(element: Element, tag: str, language: str) -> str | None:
    """The element's ``tag`` text in the source's language, else the first one."""
    candidates = element.findall(tag)
    wanted = canonical_language(language)
    for candidate in candidates:
        if wanted is not None and canonical_language(candidate.get("lang")) == wanted:
            return candidate.text
    return candidates[0].text if candidates else None


def channel_key(raw: str | None) -> str:
    """A channel id as the guide's channels and programmes are matched on (stripped, bounded)."""
    return (raw or "").strip()[:MEDIA_TV_NAME_MAX_CHARS]


def _icon(element: Element, source: TvSource) -> str | None:
    icon = element.find("icon")
    raw = icon.get("src") if icon is not None else None
    return image_url(raw, source.image_hosts, MEDIA_TV_URL_MAX_CHARS)


def _channel(
    element: Element, source: TvSource, order: int, ranks: dict[str, int]
) -> TvChannelRecord | None:
    source_id = channel_key(element.get("id"))
    name = clean_line(_text(element, "display-name", source.language), MEDIA_TV_NAME_MAX_CHARS)
    if not source_id or not name:
        return None
    rank = ranks.get(source_id) if source.main_channel_ids else order
    return TvChannelRecord(
        source_id=source_id, name=name, logo_url=_icon(element, source), rank=rank
    )


def _lines(element: Element, tag: str, max_chars: int) -> tuple[str, ...]:
    """Every readable ``tag`` text of the element, cleaned, in file order."""
    texts = (clean_line(child.text, max_chars) for child in element.findall(tag))
    return tuple(text for text in texts if text)


def _credits(element: Element) -> dict[str, tuple[str, ...]]:
    credits_element = element.find("credits")
    if credits_element is None:
        return {}
    credits: dict[str, tuple[str, ...]] = {}
    for role in CREDIT_ROLES:
        kept = _lines(credits_element, role, MEDIA_TV_NAME_MAX_CHARS)[
            :MEDIA_TV_CREDITS_PER_ROLE_MAX
        ]
        if kept:
            credits[role] = kept
    return credits


def _interval(
    element: Element, source: TvSource, zone: ZoneInfo, skipped: Counter[str]
) -> tuple[datetime, datetime] | None:
    """The broadcast's start and stop, or ``None`` (counted) when unreadable or implausible."""
    start = read_instant(element.get("start"), source.timestamp_policy, zone)
    stop = read_instant(element.get("stop"), source.timestamp_policy, zone)
    if start is None or stop is None:
        skipped["unreadable_time"] += 1
        return None
    if stop <= start or stop - start >= timedelta(minutes=MEDIA_TV_BROADCAST_MAX_MINUTES):
        skipped["implausible_duration"] += 1
        return None
    return start, stop


def _rating(element: Element) -> tuple[str | None, str | None, int | None]:
    """The rating's system, value and the age the value states."""
    rating = element.find("rating")
    if rating is None:
        return None, None, None
    value = clean_line(rating.findtext("value"), MEDIA_TV_RATING_MAX_CHARS)
    return clean_line(rating.get("system"), MEDIA_TV_RATING_MAX_CHARS), value, rating_age(value)


@dataclass(frozen=True, slots=True)
class _Marks:
    """What a broadcast's empty elements say of it."""

    is_new: bool
    is_rerun: bool
    has_subtitles: bool
    audio_described: bool


def _marks(element: Element, labels: tuple[str, ...]) -> _Marks:
    new = element.find("premiere") is not None or element.find("new") is not None
    subtitles = element.findall("subtitles")
    return _Marks(
        is_new=new or any(is_new_label(label) for label in labels),
        is_rerun=element.find("previously-shown") is not None,
        has_subtitles=any(s.get("type") in {"deaf-signed", "teletext"} for s in subtitles),
        audio_described=element.find("audio-described") is not None,
    )


def _episode(element: Element, system: str) -> str | None:
    for candidate in element.findall("episode-num"):
        if (candidate.get("system") or "xmltv_ns") == system:
            return candidate.text
    return None


def _star(element: Element) -> str | None:
    star = element.find("star-rating")
    return star.findtext("value") if star is not None else None


def _broadcast(
    element: Element, source: TvSource, zone: ZoneInfo, now: datetime, skipped: Counter[str]
) -> TvBroadcastRecord | None:
    interval = _interval(element, source, zone, skipped)
    if interval is None:
        return None
    title = clean_line(_text(element, "title", source.language), MEDIA_TV_TITLE_MAX_CHARS)
    if not title:
        skipped["untitled"] += 1
        return None
    subtitle = clean_line(_text(element, "sub-title", source.language), MEDIA_TV_TITLE_MAX_CHARS)
    description = clean_line(
        _text(element, "desc", source.language), MEDIA_TV_DESCRIPTION_MAX_CHARS
    )
    labels = _lines(element, "category", MEDIA_TV_CATEGORY_MAX_CHARS)
    season, episode = episode_numbers(_episode(element, "xmltv_ns"), _episode(element, "onscreen"))
    episodic = subtitle is not None or (season, episode) != (None, None)
    rating_system, rating_value, age_rating = _rating(element)
    marks = _marks(element, labels)
    date = element.findtext("date")
    genre = genre_for(labels, episodic=episodic)
    year = production_year(date, now=now) if source.production_dates else None
    return TvBroadcastRecord(
        channel_source_id=channel_key(element.get("channel")),
        start_at=interval[0],
        stop_at=interval[1],
        title=title,
        subtitle=subtitle,
        description=description,
        categories=tuple(label for label in labels if not is_new_label(label))[
            :MEDIA_TV_CATEGORIES_MAX
        ],
        genre=genre,
        image_url=_icon(element, source),
        rating_system=rating_system,
        rating_value=rating_value,
        age_rating=age_rating,
        star_rating=clean_line(_star(element), MEDIA_TV_RATING_MAX_CHARS),
        season=season,
        episode=episode,
        year=year,
        countries=_lines(element, "country", MEDIA_TV_NAME_MAX_CHARS)[:MEDIA_TV_COUNTRIES_MAX],
        credits=_credits(element),
        is_new=marks.is_new,
        is_rerun=marks.is_rerun,
        has_subtitles=marks.has_subtitles,
        audio_described=marks.audio_described,
        # Folding can lengthen a text (NFD splits a Hangul syllable into its jamo).
        title_folded=normalize_search_text(title)[:MEDIA_TV_TITLE_MAX_CHARS],
        search_folded=normalize_search_text(" ".join(filter(None, (title, subtitle, description)))),
        match_key=title_match_key(title, year) if genre in FILM_GENRES else None,
    )


@dataclass(slots=True)
class _Parse:
    """The state one guide read carries from element to element."""

    source: TvSource
    zone: ZoneInfo
    now: datetime
    ranks: dict[str, int]
    channels: set[str] = field(default_factory=set)
    batch: TvBatch = field(default_factory=TvBatch)

    def consume(self, element: Element) -> None:
        """Take one ``channel`` or ``programme`` element into the current batch."""
        if element.tag == "channel":
            record = _channel(element, self.source, len(self.channels), self.ranks)
            if record is not None and record.source_id not in self.channels:
                self.channels.add(record.source_id)
                self.batch.channels.append(record)
            return
        if channel_key(element.get("channel")) not in self.channels:
            self.batch.skipped["unknown_channel"] += 1
            return
        broadcast = _broadcast(element, self.source, self.zone, self.now, self.batch.skipped)
        if broadcast is not None:
            self.batch.broadcasts.append(broadcast)


@contextmanager
def _read_errors() -> Iterator[None]:
    """Turn every way a guide cannot be read whole into one :class:`XmltvReadError`."""
    try:
        yield
    except XmltvReadError:
        raise
    except DefusedXmlException as exc:
        raise XmltvReadError("forbidden_markup") from exc
    except ParseError as exc:
        raise XmltvReadError("malformed") from exc
    except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise XmltvReadError("truncated") from exc


def parse_batches(
    data: bytes, source: TvSource, *, zone: ZoneInfo, now: datetime, batch_size: int
) -> Generator[TvBatch]:
    """Parse a guide into batches of at most ``batch_size`` broadcasts.

    Channels come first in an XMLTV file (its DTD), so every batch's broadcasts
    name channels an earlier or the same batch carried.

    Args:
        data: The downloaded archive (gzip or plain XML).
        source: The guide's declaration.
        zone: The country's zone.
        now: The instant of the refresh (a production year past next year is a defect).
        batch_size: Broadcasts per batch.

    Yields:
        Batches; the last one may be empty of broadcasts but carries the skip counts.

    Raises:
        XmltvReadError: The guide cannot be read whole.
    """
    state = _Parse(
        source=source,
        zone=zone,
        now=now,
        ranks={channel_id: index for index, channel_id in enumerate(source.main_channel_ids)},
    )
    root: Element | None = None
    with _read_errors():
        for event, element in iterparse(
            _BoundedReader(data, source.max_decompressed_bytes), events=("start", "end")
        ):
            root = element if root is None else root
            if event != "end" or element.tag not in _RECORD_TAGS:
                continue
            state.consume(element)
            root.clear()
            if len(state.batch.broadcasts) >= batch_size:
                yield state.batch
                state.batch = TvBatch()
    yield state.batch
