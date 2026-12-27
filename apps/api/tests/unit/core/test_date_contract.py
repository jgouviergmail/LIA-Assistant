"""The one contract of a date a tool is given (ADR-310, ADR-318).

A tool never replaces a value it cannot read (ADR-310): « demain », « 24/09 »
and an impossible day are refused with the accepted format and today's date,
so the model corrects its own call. A date stays a date and a datetime a
datetime — « how many days » and « how many hours » are different questions,
and promoting every value to midnight would answer the first with the second.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from itertools import product
from zoneinfo import ZoneInfo

import pytest

from src.core import date_contract
from src.core.date_contract import (
    ISO_MOMENT_DESCRIPTION,
    InvertedPeriodError,
    PastMomentError,
    UnreadableDateError,
    local_day_bounds,
    period_bounds,
    read_moment,
    require_ahead,
    unreadable_date_message,
)

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NEW_YORK = ZoneInfo("America/New_York")


class TestWhatIsRead:
    def test_a_date_stays_a_date(self) -> None:
        assert read_moment("2026-09-24", PARIS) == date(2026, 9, 24)

    def test_a_datetime_without_offset_is_read_in_the_given_zone(self) -> None:
        moment = read_moment("2026-09-24T14:30", PARIS)

        assert isinstance(moment, datetime)
        assert moment == datetime(2026, 9, 24, 14, 30, tzinfo=PARIS)
        assert moment.utcoffset() == timedelta(hours=2)

    def test_a_datetime_with_an_offset_keeps_it(self) -> None:
        moment = read_moment("2026-09-24T14:30:00+05:00", PARIS)

        assert moment == datetime(2026, 9, 24, 14, 30, tzinfo=timezone(timedelta(hours=5)))

    def test_a_trailing_z_is_utc(self) -> None:
        assert read_moment("2026-09-24T12:00:00Z", PARIS) == datetime(2026, 9, 24, 12, tzinfo=UTC)

    def test_surrounding_spaces_are_ignored(self) -> None:
        assert read_moment("  2026-09-24 ", PARIS) == date(2026, 9, 24)


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        "reference",
        ["demain", "tomorrow", "24/09/2026", "09/24/2026", "2026-02-30", "2026-13-01", "", "  "],
    )
    def test_anything_but_iso(self, reference: str) -> None:
        with pytest.raises(UnreadableDateError) as caught:
            read_moment(reference, PARIS)

        assert caught.value.reference == reference.strip()


class TestTheRefusalMessage:
    def test_it_names_the_value_the_format_and_today(self) -> None:
        from src.core.time_utils import now_in_timezone

        message = unreadable_date_message("demain", "Europe/Paris")

        assert "'demain'" in message
        assert "YYYY-MM-DD" in message
        assert now_in_timezone("Europe/Paris").date().isoformat() in message
        assert "Europe/Paris" in message


def test_the_published_description_names_the_format() -> None:
    assert "YYYY-MM-DD" in ISO_MOMENT_DESCRIPTION
    assert "timezone" in ISO_MOMENT_DESCRIPTION


NOW = datetime(2026, 9, 24, 12, 0, tzinfo=UTC)


class TestAMomentThatMustBeAhead:
    """Refused once it has passed, with what the model needs to write the right one."""

    @pytest.fixture(autouse=True)
    def _their_present(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def now(zone: str) -> datetime:
            return NOW.astimezone(ZoneInfo(zone))

        monkeypatch.setattr(date_contract, "now_in_timezone", now)

    def test_the_moment_and_the_present_are_said_on_the_persons_clock(self) -> None:
        with pytest.raises(PastMomentError) as refused:
            require_ahead(datetime(2025, 9, 25, tzinfo=UTC), "Asia/Tokyo")

        assert str(refused.value) == (
            "2025-09-25T09:00:00 has already passed: it is 2026-09-24T21:00:00 now (Asia/Tokyo)"
        )

    def test_this_very_instant_is_not_ahead(self) -> None:
        with pytest.raises(PastMomentError):
            require_ahead(NOW, "Europe/Paris")

    def test_the_next_second_is(self) -> None:
        require_ahead(NOW + timedelta(seconds=1), "Europe/Paris")

    def test_a_reader_of_value_errors_still_catches_it(self) -> None:
        assert issubclass(PastMomentError, ValueError)


class TestAPeriod:
    """Two optional ISO values become two instants; a day is a WHOLE day."""

    def test_two_days_cover_both_whole_days(self) -> None:
        since, until = period_bounds("2026-09-21", "2026-09-22", PARIS, now=NOW, default_days=7)

        assert since == datetime(2026, 9, 21, tzinfo=PARIS)
        assert until == datetime(2026, 9, 23, tzinfo=PARIS)

    def test_one_day_is_that_day(self) -> None:
        since, until = period_bounds("2026-09-21", "2026-09-21", PARIS, now=NOW, default_days=7)

        assert since is not None and until is not None
        assert until - since == timedelta(days=1)

    def test_nothing_given_is_the_default_window_ending_now(self) -> None:
        assert period_bounds(None, None, PARIS, now=NOW, default_days=7) == (
            NOW - timedelta(days=7),
            NOW,
        )

    def test_only_a_start_runs_until_now(self) -> None:
        since, until = period_bounds("2026-09-01", None, PARIS, now=NOW, default_days=7)

        assert (since, until) == (datetime(2026, 9, 1, tzinfo=PARIS), NOW)

    def test_only_an_end_looks_back_the_default_window(self) -> None:
        since, until = period_bounds(None, "2026-09-10", PARIS, now=NOW, default_days=7)

        assert until == datetime(2026, 9, 11, tzinfo=PARIS)
        assert since == until - timedelta(days=7)

    def test_without_a_default_window_an_open_end_stays_open(self) -> None:
        assert period_bounds(None, None, PARIS, now=NOW, default_days=None) == (None, None)
        assert period_bounds("2026-09-01", None, PARIS, now=NOW, default_days=None) == (
            datetime(2026, 9, 1, tzinfo=PARIS),
            None,
        )

    def test_datetimes_are_taken_as_instants(self) -> None:
        since, until = period_bounds(
            "2026-09-21T08:00", "2026-09-21T12:00:00Z", PARIS, now=NOW, default_days=7
        )

        assert since == datetime(2026, 9, 21, 8, tzinfo=PARIS)
        assert until == datetime(2026, 9, 21, 12, tzinfo=UTC)

    def test_a_period_ending_before_it_starts_is_refused(self) -> None:
        with pytest.raises(InvertedPeriodError):
            period_bounds("2026-09-22", "2026-09-21", PARIS, now=NOW, default_days=7)

    def test_an_unreadable_bound_is_the_contract_s_refusal(self) -> None:
        with pytest.raises(UnreadableDateError):
            period_bounds("last week", None, PARIS, now=NOW, default_days=7)

    @pytest.mark.parametrize("zone", [PARIS, NEW_YORK], ids=["east", "west"])
    @pytest.mark.parametrize(
        ("start", "end"),
        [
            ("0001-01-01", "9999-12-31"),
            ("0001-01-01T00:00:00", "9999-12-31T23:59:59"),
        ],
    )
    def test_a_bound_at_the_edge_of_the_calendar_leaves_that_side_open(
        self, start: str, end: str, zone: ZoneInfo
    ) -> None:
        """A model writes « no end » 9999-12-31, a provider « never » 0001-01-01: the day
        after the one, or that hour in another zone, is an instant no ``datetime`` holds."""
        since, until = period_bounds(start, end, zone, now=NOW, default_days=None)

        assert since is not None and until is not None
        # In UTC, where the database's driver reads them.
        assert since.astimezone(UTC).year == 1
        assert until.astimezone(UTC).year == 9999

    @pytest.mark.parametrize("zone", [PARIS, NEW_YORK], ids=["east", "west"])
    @pytest.mark.parametrize("default_days", [None, 7, 366])
    def test_no_pair_of_values_leaves_the_contract(
        self, default_days: int | None, zone: ZoneInfo
    ) -> None:
        """Two instants the database's driver can read, or a period said to be inverted."""
        values = [
            None,
            "0001-01-01",
            "0001-01-02",
            "0001-01-08",
            "0001-01-01T00:00:00",
            "0001-01-01T00:00:00+05:00",
            "2026-09-21",
            "9999-12-31",
            "9999-12-31T23:59:59",
            "9999-12-31T23:59:59-05:00",
        ]
        for start, end in product(values, repeat=2):
            try:
                bounds = period_bounds(start, end, zone, now=NOW, default_days=default_days)
            except InvertedPeriodError:
                continue
            for bound in bounds:
                assert bound is None or bound.astimezone(UTC)


class TestTheLocalDayOfAValue:
    """« Do I have a reminder that day? », the day being a ticket's deadline (ADR-390
    qualification, E08): the plan passes an INSTANT, often in UTC, and the person
    means the day it falls on where they live."""

    def test_a_date_is_that_whole_local_day(self) -> None:
        assert local_day_bounds("2026-11-17", PARIS) == (
            datetime(2026, 11, 17, tzinfo=PARIS),
            datetime(2026, 11, 18, tzinfo=PARIS),
        )

    def test_an_instant_stands_for_the_local_day_it_falls_on(self) -> None:
        """23:30 UTC on the 17th is already the 18th in Paris."""
        assert local_day_bounds("2026-11-17T23:30:00+00:00", PARIS) == (
            datetime(2026, 11, 18, tzinfo=PARIS),
            datetime(2026, 11, 19, tzinfo=PARIS),
        )

    def test_an_instant_without_offset_is_read_in_the_zone(self) -> None:
        assert local_day_bounds("2026-11-17T10:00", PARIS)[0] == datetime(
            2026, 11, 17, tzinfo=PARIS
        )

    def test_a_day_the_clocks_go_back_lasts_twenty_five_hours(self) -> None:
        """Measured on absolute instants: Python subtracts two datetimes sharing a
        tzinfo on their wall clocks, 24 h for the 25 of a clock change (ADR-318)."""
        since, until = local_day_bounds("2026-10-25", PARIS)

        assert until.astimezone(UTC) - since.astimezone(UTC) == timedelta(hours=25)

    @pytest.mark.parametrize("zone", [PARIS, NEW_YORK], ids=["east", "west"])
    @pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
    def test_the_calendar_s_first_and_last_days_are_days_too(
        self, day: str, zone: ZoneInfo
    ) -> None:
        since, until = local_day_bounds(day, zone)

        # In UTC, where the database's driver reads them.
        assert since.astimezone(UTC) < until.astimezone(UTC)
        noon = datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=zone)
        assert since <= noon < until

    @pytest.mark.parametrize("reference", ["le jour de l'échéance", "0001-01-01T00:00:00+05:00"])
    def test_an_unreadable_value_is_the_contract_s_refusal(self, reference: str) -> None:
        with pytest.raises(UnreadableDateError):
            local_day_bounds(reference, PARIS)
