"""Qualify the declared TV guide sources — a MEASUREMENT, never a gate (NETWORK, on demand).

A guide is declared in ``src/domains/media/tv_sources.py`` only once its times were
checked against the real hour of programmes that air at a fixed time (lot 0 of the
Media plan, 2026-11-26: epg.pw was found to write China time behind a ``+0000``
offset). This script repeats that qualification with the PRODUCTION download and
parser, so an operator can check a source before trusting it, and a source that
drifts is seen:

- each ANCHOR below names a channel, a title and the local hour it airs at; a guide
  passes when every anchored programme it carries starts within the tolerance;
- the report also gives the guide's size, its coverage, what the parser skipped, and
  how much of it has a genre and an image.

Usage (from apps/api, through task: the parser's imports need the settings the root
.env provides):
    task media:sources:measure
    task media:sources:measure -- --country FR --country CN
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.core.constants import MEDIA_TV_INSERT_BATCH_SIZE  # noqa: E402
from src.domains.media.countries import country  # noqa: E402
from src.domains.media.tv_genres import TvGenre  # noqa: E402
from src.domains.media.tv_ingestion import GuideDownloadError, fetch_guide  # noqa: E402
from src.domains.media.tv_sources import declared_countries, tv_source  # noqa: E402
from src.domains.media.xmltv_parser import (  # noqa: E402
    TvBroadcastRecord,
    XmltvReadError,
    parse_batches,
)

#: How far an anchored programme may start from its hour and still be on time.
TOLERANCE = timedelta(minutes=10)


@dataclass(frozen=True, slots=True)
class Anchor:
    """A programme that airs at a fixed local hour on one channel."""

    channel_id: str
    title_pattern: str
    local_time: time


#: Programmes airing ONCE a day at a fixed local hour (2026-11-26). A title a channel
#: repeats (the « Tagesschau » airs at 12:00 and 20:00, eight hours apart, the exact
#: epg.pw shift) cannot qualify a guide. The United States has none conclusive: its
#: streamed network feeds re-air the evening news overnight.
ANCHORS: dict[str, tuple[Anchor, ...]] = {
    "FR": (
        Anchor("France2.fr", r"^Journal 20h00$", time(20, 0)),
        Anchor("France2.fr", r"^Journal 13h00$", time(13, 0)),
    ),
    "DE": (Anchor("RTL.de", r"^RTL Aktuell$", time(18, 45)),),
    "GB": (Anchor("BBC.One.EastHD.uk", r"^BBC News at One", time(13, 0)),),
    "ES": (Anchor("La.1.es", r"^Telediario 1$", time(15, 0)),),
    "IT": (Anchor("Rai1.it", r"^L'Eredità$", time(18, 40)),),
    "CN": (Anchor("545945", r"^东方时空$", time(20, 0)),),
}


@dataclass(frozen=True, slots=True)
class AnchorVerdict:
    """What the guide says of one anchor."""

    anchor: Anchor
    seen: int
    on_time: int
    worst_offset_minutes: int | None

    @property
    def passed(self) -> bool:
        """Every anchored programme the guide carries starts on time (and it carries one)."""
        return self.seen > 0 and self.on_time == self.seen


def check_anchor(
    broadcasts: Iterable[TvBroadcastRecord], anchor: Anchor, zone: ZoneInfo
) -> AnchorVerdict:
    """Compare every broadcast of the anchor with its local hour.

    Args:
        broadcasts: The guide's broadcasts.
        anchor: The fixed-time programme.
        zone: The country's zone.

    Returns:
        How many were seen, how many on time, and the largest offset in minutes.
    """
    pattern = re.compile(anchor.title_pattern)
    seen = on_time = 0
    worst: int | None = None
    for broadcast in broadcasts:
        if broadcast.channel_source_id != anchor.channel_id or not pattern.search(broadcast.title):
            continue
        seen += 1
        local = broadcast.start_at.astimezone(zone)
        expected = local.replace(
            hour=anchor.local_time.hour, minute=anchor.local_time.minute, second=0
        )
        offset = min(
            (abs(local - (expected + timedelta(days=days))) for days in (-1, 0, 1)),
        )
        minutes = int(offset.total_seconds() // 60)
        worst = minutes if worst is None else max(worst, minutes)
        if offset <= TOLERANCE:
            on_time += 1
    return AnchorVerdict(anchor=anchor, seen=seen, on_time=on_time, worst_offset_minutes=worst)


async def _measure(code: str) -> bool:
    source = tv_source(code)
    declared = country(code)
    if source is None or declared is None:
        print(f"{code}: no guide declared")
        return False
    try:
        download = await fetch_guide(source.url, {}, source.max_compressed_bytes)
    except GuideDownloadError as exc:
        print(f"{code}: download failed ({exc.reason})")
        return False
    if download.body is None:
        print(f"{code}: answered HTTP {download.status}")
        return False
    zone = ZoneInfo(declared.zone)
    broadcasts: list[TvBroadcastRecord] = []
    skipped: Counter[str] = Counter()
    channels = 0
    try:
        for batch in parse_batches(
            download.body,
            source,
            zone=zone,
            now=datetime.now(UTC),
            batch_size=MEDIA_TV_INSERT_BATCH_SIZE,
        ):
            channels += len(batch.channels)
            broadcasts.extend(batch.broadcasts)
            skipped.update(batch.skipped)
    except XmltvReadError as exc:
        print(f"{code}: unreadable ({exc.reason})")
        return False
    return _report(code, source.timestamp_policy.value, channels, broadcasts, skipped, zone)


def _report(
    code: str,
    policy: str,
    channels: int,
    broadcasts: Sequence[TvBroadcastRecord],
    skipped: Counter[str],
    zone: ZoneInfo,
) -> bool:
    total = len(broadcasts) or 1
    other = sum(1 for b in broadcasts if b.genre is TvGenre.OTHER)
    images = sum(1 for b in broadcasts if b.image_url)
    first = min((b.start_at for b in broadcasts), default=None)
    last = max((b.stop_at for b in broadcasts), default=None)
    print(
        f"{code} [{policy}]: {channels} channels, {len(broadcasts)} broadcasts, "
        f"{first:%Y-%m-%d} to {last:%Y-%m-%d}, genre other {100 * other / total:.1f} %, "
        f"images {100 * images / total:.1f} %, skipped {dict(skipped)}"
        if first and last
        else f"{code}: no broadcast"
    )
    verdicts = [check_anchor(broadcasts, anchor, zone) for anchor in ANCHORS.get(code, ())]
    for verdict in verdicts:
        state = "ok" if verdict.passed else "OFF"
        print(
            f"   {state} {verdict.anchor.channel_id} {verdict.anchor.title_pattern!r} "
            f"{verdict.on_time}/{verdict.seen} on time, worst {verdict.worst_offset_minutes} min"
        )
    if not verdicts:
        print("   no anchor declared: times not qualified by this script")
    # Qualified only when at least one anchor was checked and every one held:
    # a country with no anchor, or a guide that read nothing, is NOT qualified.
    return bool(verdicts) and all(verdict.passed for verdict in verdicts)


async def _main(codes: Sequence[str]) -> int:
    # A guide's titles are in its own script (Chinese, accented): never the console's code page.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    results = [await _measure(code) for code in codes]
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--country", action="append", help="A declared country (repeatable)")
    arguments = parser.parse_args()
    sys.exit(asyncio.run(_main(arguments.country or declared_countries())))
