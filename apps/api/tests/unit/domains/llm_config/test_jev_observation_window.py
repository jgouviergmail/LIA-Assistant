"""A provisional observation's counter on the JEV screen: « OK » after its days or its volume.

Owner decision 2026-12-18 (option B): the passage reranking observes before it is applied,
and its screen says « OK » once seven whole UTC days passed since the first observation,
or once 120 searches were observed — whichever comes first. Counted from the FIRST
observation, never from the switch: seven days with nothing observed are no evidence.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.domains.llm_config import jev_admin as module
from src.domains.llm_config.jev_admin import observation_window
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage, ObservationWindow

pytestmark = pytest.mark.unit

WINDOW = ObservationWindow(days=7, operations=120)
TODAY = date(2026, 12, 21)


def test_nothing_observed_is_not_ready() -> None:
    status = observation_window(WINDOW, None, 0, TODAY)
    assert (status.first_day, status.days, status.operations, status.ready) == (None, 0, 0, False)
    assert (status.required_days, status.required_operations) == (7, 120)


def test_three_days_and_fifty_four_searches_are_not_enough() -> None:
    status = observation_window(WINDOW, date(2026, 12, 19), 54, TODAY)
    assert (status.days, status.ready) == (3, False)


def test_seven_days_are_enough() -> None:
    status = observation_window(WINDOW, date(2026, 12, 15), 30, TODAY)
    assert (status.days, status.ready) == (7, True)


def test_a_hundred_and_twenty_searches_are_enough_on_the_second_day() -> None:
    status = observation_window(WINDOW, date(2026, 12, 20), 120, TODAY)
    assert (status.days, status.ready) == (2, True)


async def test_only_a_usage_that_declares_a_window_shows_a_counter() -> None:
    span = AsyncMock(return_value=(date(2026, 12, 20), 12))
    repository = SimpleNamespace(observation_span=span)
    flags = {"global": True, **{usage.value: False for usage in JevUsage}}
    with (
        patch.object(
            module,
            "read_routing",
            AsyncMock(return_value=SimpleNamespace(flags=flags, thresholds={})),
        ),
        patch.object(module, "read_configuration", AsyncMock(return_value=("ready", None))),
        patch.object(module, "JevStatisticsRepository", return_value=repository),
    ):
        settings = await module.get_jev_settings(AsyncMock())

    windows = {
        status.usage: status.observation_window
        for status in settings.usages
        if status.observation_window is not None
    }
    provisional = {JevUsage.PASSAGE_RERANK_OBSERVATION}
    assert set(windows) == provisional
    assert {call.args for call in span.await_args_list} == {
        (usage.value, "observed") for usage in provisional
    }
    assert span.await_count == len(provisional)
    declared = JEV_USAGES[JevUsage.PASSAGE_RERANK_OBSERVATION].observation_window
    assert declared is not None
    assert windows[JevUsage.PASSAGE_RERANK_OBSERVATION].operations == 12
