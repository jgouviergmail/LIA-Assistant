"""A recurrence is said back in the vocabulary it was dictated in (ADR-268).

``parameters_from_recurrence`` is the inverse of the ONE translation: a model asked to change
a schedule reads it in the flat vocabulary and answers in it, so a partial instruction
(« rather at 8 ») is an edit of what it sees, never a schedule re-invented from a sentence.

Its oracle is the round trip — what it says, dictated again, is the SAME recurrence — over
every family of the transcription corpus, on another « today »: nothing it says may lean on
the day it is read.
"""

from __future__ import annotations

import inspect
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.recurrence import RecurrenceSpec
from src.core.recurrence.dictation import parameters_from_recurrence, recurrence_from_parameters

pytestmark = pytest.mark.unit

CORPUS = json.loads(
    (Path(__file__).parent / "transcription_corpus.json").read_text(encoding="utf-8")
)
FAMILIES: list[dict[str, Any]] = CORPUS["families"]
#: Another day than any the corpus dictates on: the round trip must not read it.
ANOTHER_DAY = date(2001, 2, 3)
SPOKEN_VOCABULARY = set(inspect.signature(recurrence_from_parameters).parameters) - {"today"}


def _spec_of(family: dict[str, Any]) -> RecurrenceSpec:
    zone = family.get("timezone", CORPUS["default_timezone"])
    reference = datetime.fromisoformat(family.get("expect_from", CORPUS["reference_now"]))
    today = reference.astimezone(ZoneInfo(zone)).date()
    return recurrence_from_parameters(**family["params"], today=today)


@pytest.mark.parametrize("family", FAMILIES, ids=lambda family: family["id"])
def test_what_is_said_back_dictates_the_same_recurrence(family: dict[str, Any]) -> None:
    spec = _spec_of(family)

    spoken = parameters_from_recurrence(spec)

    assert recurrence_from_parameters(**spoken, today=ANOTHER_DAY) == spec


@pytest.mark.parametrize("family", FAMILIES, ids=lambda family: family["id"])
def test_it_speaks_the_declared_vocabulary_and_nothing_else(family: dict[str, Any]) -> None:
    spoken = parameters_from_recurrence(_spec_of(family))

    assert set(spoken) <= SPOKEN_VOCABULARY
    assert json.loads(json.dumps(spoken)) == spoken, "plain JSON: a model reads it as it is"


def test_only_what_the_recurrence_holds_is_said() -> None:
    """A selector it does not carry, an end it does not have, a step it does not use: unsaid."""
    spec = recurrence_from_parameters(
        repeat="weekly", weekdays=[1, 2, 3, 4, 5], times=["07:00"], today=date(2026, 12, 10)
    )

    assert parameters_from_recurrence(spec) == {
        "repeat": "weekly",
        "starting_on": "2026-12-10",
        "weekdays": [1, 2, 3, 4, 5],
        "times": ["07:00"],
    }


def test_a_stepped_window_an_interval_and_a_last_day_are_said_as_dictated() -> None:
    spec = recurrence_from_parameters(
        repeat="daily",
        repeat_every=2,
        every_minutes=30,
        window_start="09:00",
        window_end="17:00",
        until_date="2027-01-31",
        today=date(2026, 12, 10),
    )

    assert parameters_from_recurrence(spec) == {
        "repeat": "daily",
        "starting_on": "2026-12-10",
        "repeat_every": 2,
        "every_minutes": 30,
        "window_start": "09:00",
        "window_end": "17:00",
        "until_date": "2027-01-31",
    }


def test_the_second_tuesday_six_times_is_said_as_dictated() -> None:
    spec = recurrence_from_parameters(
        repeat="monthly",
        nth_weekday="2:2",
        times=["18:30"],
        max_occurrences=6,
        starting_on="2026-12-01",
        today=date(2026, 12, 10),
    )

    assert parameters_from_recurrence(spec) == {
        "repeat": "monthly",
        "starting_on": "2026-12-01",
        "nth_weekday": "2:2",
        "times": ["18:30"],
        "max_occurrences": 6,
    }


def test_the_day_the_series_starts_is_always_said() -> None:
    """The phase of « every other week » lives in it: left out, an edit would move it."""
    spec = recurrence_from_parameters(
        repeat="weekly",
        repeat_every=2,
        weekdays=[3],
        times=["08:15"],
        starting_on="2026-11-04",
        today=date(2026, 12, 10),
    )

    spoken = parameters_from_recurrence(spec)

    assert spoken["starting_on"] == "2026-11-04"
    assert recurrence_from_parameters(**spoken, today=ANOTHER_DAY) == spec
