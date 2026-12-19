"""The opening clock: one measure per phase of a live opening, reported once (latency lot 0)."""

from __future__ import annotations

import pytest
from prometheus_client import REGISTRY

from src.domains.live.opening_clock import OpeningClock

pytestmark = pytest.mark.unit


class _Ticks:
    """A monotonic clock the test advances by hand."""

    def __init__(self) -> None:
        self.at = 100.0

    def __call__(self) -> float:
        return self.at


def _count(**labels: str) -> float:
    return REGISTRY.get_sample_value("live_opening_phase_seconds_count", labels) or 0.0


def _sum(**labels: str) -> float:
    return REGISTRY.get_sample_value("live_opening_phase_seconds_sum", labels) or 0.0


def test_each_phase_is_measured_and_the_total_spans_the_whole_opening() -> None:
    ticks = _Ticks()
    clock = OpeningClock("start", now=ticks)
    with clock.phase("admit"):
        ticks.at += 0.2
    ticks.at += 0.05  # time between phases belongs to no phase, only to the total
    with clock.phase("render"):
        ticks.at += 1.5
    labels = {"provider": "unit_clock_a", "mode": "direct", "path": "start"}
    before = {p: _sum(**labels, phase=p) for p in ("admit", "render", "total")}

    reported = clock.finish(provider="unit_clock_a", mode="direct", outcome="ok")

    assert reported == {"admit": 200, "render": 1500, "total": 1750}
    assert _sum(**labels, phase="admit") - before["admit"] == pytest.approx(0.2)
    assert _sum(**labels, phase="render") - before["render"] == pytest.approx(1.5)
    assert _sum(**labels, phase="total") - before["total"] == pytest.approx(1.75)


def test_a_phase_entered_twice_accumulates_and_is_observed_once() -> None:
    ticks = _Ticks()
    clock = OpeningClock("wake", now=ticks)
    for _ in range(2):
        with clock.phase("mint"):
            ticks.at += 0.3
    labels = {"provider": "unit_clock_b", "mode": "delegated", "path": "wake", "phase": "mint"}
    before = _count(**labels)

    reported = clock.finish(provider="unit_clock_b", mode="delegated", outcome="ok")

    assert reported["mint"] == 600
    assert _count(**labels) - before == 1


def test_a_phase_that_raises_is_still_measured() -> None:
    ticks = _Ticks()
    clock = OpeningClock("start", now=ticks)
    with pytest.raises(RuntimeError), clock.phase("agent_sync"):
        ticks.at += 0.4
        raise RuntimeError("vendor refused")

    reported = clock.finish(provider="unit_clock_c", mode="direct", outcome="refused")

    assert reported["agent_sync"] == 400


def test_a_refused_opening_is_reported_but_never_observed_in_the_histogram() -> None:
    # The histogram describes openings that reached the person: a refusal's
    # truncated phases would drag every quantile down. The log still says it.
    ticks = _Ticks()
    clock = OpeningClock("start", now=ticks)
    with clock.phase("admit"):
        ticks.at += 0.1
    labels = {"provider": "unit_clock_d", "mode": "direct", "path": "start", "phase": "admit"}
    before = _count(**labels)

    reported = clock.finish(provider="unit_clock_d", mode="direct", outcome="refused")

    assert reported == {"admit": 100, "total": 100}
    assert _count(**labels) - before == 0


def test_finishing_twice_reports_once() -> None:
    ticks = _Ticks()
    clock = OpeningClock("reconnect", now=ticks)
    with clock.phase("mint"):
        ticks.at += 0.1
    labels = {"provider": "unit_clock_e", "mode": "direct", "path": "reconnect", "phase": "mint"}
    before = _count(**labels)

    clock.finish(provider="unit_clock_e", mode="direct", outcome="ok")
    clock.finish(provider="unit_clock_e", mode="direct", outcome="ok")

    assert _count(**labels) - before == 1
