"""From a guide's raw values to what a broadcast stores (design 2026-11-26).

Pure functions, no I/O, so the parser runs them off the event loop and the
tests run them on the shapes measured in the qualified guides:

- an instant is read under its source's DECLARED timestamp policy, never
  guessed (epg.pw writes China time behind a ``+0000`` offset);
- text is one line, markup removed when the guide wrote some (xmltvfr.fr puts
  ``<span style=…>Inédit</span>`` in a category), and bounded;
- an image or a logo is kept only on a host the source declares, and read over
  ``https`` (every declared host served it on 2026-11-26);
- a rating keeps its system and value and adds the age it means when the value
  states one; an unknown rating stays unknown, never « all audiences ».
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Final
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from src.core.markup_detection import looks_like_html
from src.domains.connectors.clients.normalizers.html_text import strip_html_to_line
from src.domains.media.tv_sources import TimestampPolicy

_INSTANT_RE: Final = re.compile(r"^\s*(\d{12}(?:\d{2})?)\s*(?:([+-])(\d{2}):?(\d{2}))?")
_FIRST_AGE_RE: Final = re.compile(r"(?<!\d)(\d{1,2})(?!\d)")
_ONSCREEN_RE: Final = re.compile(r"S\s{0,2}(\d{1,3})[\s.:-]{0,3}E\s{0,2}(\d{1,4})", re.IGNORECASE)
#: An on-screen episode number is a few characters; a longer text is read cut.
_ONSCREEN_MAX_CHARS: Final = 40
#: A season or an episode written with more digits than this is no number of one.
_EPISODE_MAX_DIGITS: Final = 4
_YEAR_RE: Final = re.compile(r"^\s*(\d{4})")

#: Rating values that state an audience without a number.
_AGE_WORDS: Final[dict[str, int]] = {
    "tout public": 0,
    "tous publics": 0,
    "tp": 0,
    "g": 0,
    "u": 0,
    "tv-g": 0,
    "tv-y": 0,
    "tv-ma": 17,
    "r": 17,
    "x": 18,
}
#: The highest age a rating can state; a larger number is not an age.
_MAX_AGE: Final = 21


def read_instant(raw: str | None, policy: TimestampPolicy, zone: ZoneInfo) -> datetime | None:
    """The absolute instant a guide's ``start``/``stop`` names.

    Args:
        raw: ``YYYYMMDDhhmm[ss] [±hhmm]``; XMLTV reads a missing offset as UTC.
        policy: What the source's offsets mean.
        zone: The country's zone, read under ``NAIVE_LOCAL``.

    Returns:
        A timezone-aware UTC instant, or ``None`` for an unreadable value.
    """
    match = _INSTANT_RE.match(raw or "")
    if match is None:
        return None
    digits, sign, hours, minutes = match.groups()
    try:
        wall = datetime.strptime(digits, "%Y%m%d%H%M%S" if len(digits) == 14 else "%Y%m%d%H%M")
        if policy is TimestampPolicy.NAIVE_LOCAL:
            return wall.replace(tzinfo=zone).astimezone(UTC)
        if sign is None:
            return wall.replace(tzinfo=UTC)
        offset = timedelta(hours=int(hours), minutes=int(minutes))
        return (wall - offset if sign == "+" else wall + offset).replace(tzinfo=UTC)
    except ValueError, OverflowError:
        # A placeholder at the edge of the calendar (« 00010101000000 +0100 ») leaves
        # the representable range once shifted: that programme is unreadable, not the guide.
        return None


def clean_line(raw: str | None, max_chars: int) -> str | None:
    """One readable line: markup removed if any, whitespace collapsed, bounded.

    Args:
        raw: The guide's text.
        max_chars: Characters kept.

    Returns:
        The line, or ``None`` when nothing readable is left.
    """
    if not raw:
        return None
    if looks_like_html(raw):
        text = strip_html_to_line(raw, max_length=max_chars)
    else:
        text = " ".join(raw.split())[:max_chars]
    return text.strip() or None


def image_url(raw: str | None, hosts: frozenset[str], max_chars: int) -> str | None:
    """An image reference the proxy may serve: a declared host, over https.

    Args:
        raw: The guide's ``src``.
        hosts: The hosts the source declares.
        max_chars: Longest address kept.

    Returns:
        The https address, or ``None`` (undeclared host, other scheme, too long).
    """
    if not raw or len(raw) > max_chars:
        return None
    try:
        parts = urlsplit(raw.strip())
        # ``port`` parses lazily: a non-numeric or out-of-range one raises here.
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or parts.hostname not in hosts:
        return None
    if parts.username or parts.password or port not in {None, 80, 443}:
        return None
    address = urlunsplit(("https", parts.hostname, parts.path, parts.query, ""))
    # Rebuilt over https, an http:// address grows by one character: the bound is the
    # address KEPT (it fills a column of that width), never the one read.
    return address if len(address) <= max_chars else None


def rating_age(value: str | None) -> int | None:
    """The minimum age a rating value states, when it states one.

    Args:
        value: The rating as written (« -12 », « FSK 16 », « TV-14 », « Tout public »).

    Returns:
        The age, ``0`` for an all-audience value, ``None`` when it says no age.
    """
    if not value:
        return None
    folded = " ".join(value.strip().lower().split())
    if folded in _AGE_WORDS:
        return _AGE_WORDS[folded]
    match = _FIRST_AGE_RE.search(folded)
    if match is None:
        return None
    age = int(match.group(1))
    return age if age <= _MAX_AGE else None


def episode_numbers(xmltv_ns: str | None, onscreen: str | None) -> tuple[int | None, int | None]:
    """Season and episode, one-based, from either XMLTV numbering.

    Args:
        xmltv_ns: ``season.episode.part``, zero-based, totals after ``/``.
        onscreen: A displayed form such as « S02E05 ».

    Returns:
        ``(season, episode)``, each ``None`` when not stated.
    """
    if xmltv_ns:
        parts = xmltv_ns.replace(" ", "").split(".")
        season = _zero_based(parts[0]) if parts else None
        episode = _zero_based(parts[1]) if len(parts) > 1 else None
        if season is not None or episode is not None:
            return season, episode
    if onscreen:
        match = _ONSCREEN_RE.search(onscreen[:_ONSCREEN_MAX_CHARS])
        if match:
            return int(match.group(1)), int(match.group(2))
    return None, None


def _zero_based(part: str) -> int | None:
    head = part.split("/")[0]
    # ASCII digits only (``isdigit`` accepts « ² »), and few of them (an INTEGER column).
    if not (head.isascii() and head.isdigit()) or len(head) > _EPISODE_MAX_DIGITS:
        return None
    return int(head) + 1


def production_year(raw: str | None, *, now: datetime) -> int | None:
    """The production year a ``<date>`` states, if plausible.

    Args:
        raw: The guide's ``<date>`` (``YYYY`` or ``YYYYMMDD``).
        now: The current instant (a year past next year is a defect).

    Returns:
        The year, or ``None``.
    """
    match = _YEAR_RE.match(raw or "")
    if match is None:
        return None
    year = int(match.group(1))
    return year if 1890 <= year <= now.year + 1 else None
