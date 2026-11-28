"""The source qualification catches a guide whose times are shifted, the defect it exists for."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.media.measure_tv_sources import ANCHORS, Anchor, check_anchor
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_sources import declared_countries
from src.domains.media.xmltv_parser import TvBroadcastRecord

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NEWS = Anchor("France2.fr", r"^Journal 20h00$", time(20, 0))

_BASE = TvBroadcastRecord(
    channel_source_id="France2.fr",
    start_at=datetime(2026, 11, 26, 19, 0, tzinfo=UTC),
    stop_at=datetime(2026, 11, 26, 19, 40, tzinfo=UTC),
    title="Journal 20h00",
    subtitle=None,
    description=None,
    categories=(),
    genre=TvGenre.NEWS,
    image_url=None,
    rating_system=None,
    rating_value=None,
    age_rating=None,
    star_rating=None,
    season=None,
    episode=None,
    year=None,
    countries=(),
    credits={},
    is_new=False,
    is_rerun=False,
    has_subtitles=False,
    audio_described=False,
    title_folded="journal 20h00",
    search_folded="journal 20h00",
)


def _on(day: int, *, shift_hours: int = 0) -> TvBroadcastRecord:
    start = datetime(2026, 11, day, 19, 0, tzinfo=UTC) + timedelta(hours=shift_hours)
    return replace(_BASE, start_at=start, stop_at=start + timedelta(minutes=40))


def test_a_guide_on_time_passes() -> None:
    verdict = check_anchor([_on(26), _on(27)], NEWS, PARIS)
    assert verdict.passed and verdict.seen == 2 and verdict.worst_offset_minutes == 0


def test_a_guide_shifted_by_china_time_fails() -> None:
    verdict = check_anchor([_on(26, shift_hours=7), _on(27, shift_hours=7)], NEWS, PARIS)
    assert not verdict.passed
    assert verdict.worst_offset_minutes == 7 * 60


def test_a_guide_that_does_not_carry_the_anchor_is_not_qualified() -> None:
    assert not check_anchor([], NEWS, PARIS).passed


def test_one_late_edition_is_enough_to_fail() -> None:
    late = replace(_on(27), start_at=_on(27).start_at + timedelta(minutes=25))
    verdict = check_anchor([_on(26), late], NEWS, PARIS)
    assert not verdict.passed and verdict.on_time == 1


def test_every_anchor_names_a_declared_country() -> None:
    assert set(ANCHORS) <= set(declared_countries())
