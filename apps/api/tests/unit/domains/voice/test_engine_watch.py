"""When a speech engine is down for a stream: two failures in time, never one (ADR-082 amendment 2026-12-04)."""

import pytest

from src.domains.voice.engine_watch import EngineFailureWatch

pytestmark = pytest.mark.unit


def test_one_failure_is_a_blip() -> None:
    watch = EngineFailureWatch()

    watch.failed(0, sent=1)

    assert not watch.down


def test_a_sentence_sent_once_the_failure_was_known_that_fails_too_is_an_engine_down() -> None:
    watch = EngineFailureWatch()

    watch.failed(0, sent=1)
    watch.failed(1, sent=2)

    assert watch.down


def test_sentences_in_flight_when_the_failure_became_known_fail_as_one_blip() -> None:
    watch = EngineFailureWatch()

    for position in range(3):
        watch.failed(position, sent=3)

    assert not watch.down
    watch.failed(3, sent=4)
    assert watch.down


def test_a_success_clears_the_failure_it_follows() -> None:
    watch = EngineFailureWatch()

    watch.failed(0, sent=1)
    watch.succeeded()
    watch.failed(2, sent=3)

    assert not watch.down


def test_an_engine_down_stays_down_for_its_stream() -> None:
    watch = EngineFailureWatch()
    watch.failed(0, sent=1)
    watch.failed(1, sent=2)

    watch.succeeded()

    assert watch.down
