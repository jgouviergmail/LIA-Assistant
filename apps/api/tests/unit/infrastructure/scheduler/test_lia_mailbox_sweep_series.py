"""The series the mailbox's two alerts read exist at zero from the sweep's import (ADR-119).

``increase()`` reads a difference: a labelled counter that never fired exposes no series,
so its first event would be born with its value and never counted — and « nothing since
boot », the stalled sweep itself, would be a series nobody sees. The sweep's module is
imported by the job's registration, and only there: what it exports is what a deployment
that ships the mailbox shows from its first scrape.
"""

from __future__ import annotations

import inspect
from unittest.mock import patch

import pytest
from prometheus_client import CollectorRegistry, Counter

from src.infrastructure.scheduler import lia_mailbox_sweep as sweep
from src.infrastructure.scheduler.lia_mailbox_sweep import PassOutcome, SweepOutcome

pytestmark = pytest.mark.unit


def _exported() -> CollectorRegistry:
    """What the module exports, on fresh counters: a series another test created cannot
    stand in for the export."""
    registry = CollectorRegistry()
    passes = Counter("lia_mailbox_sweep_passes", "test", ["outcome"], registry=registry)
    sweeps = Counter("lia_mailbox_sweeps", "test", ["outcome"], registry=registry)
    arrivals = Counter("lia_mailbox_arrivals", "test", ["verdict", "reason"], registry=registry)
    with (
        patch.object(sweep, "lia_mailbox_sweep_passes_total", passes),
        patch.object(sweep, "lia_mailbox_sweeps_total", sweeps),
        patch.object(sweep, "lia_mailbox_arrivals_total", arrivals),
    ):
        sweep._export_alerted_series()
    return registry


def _series(registry: CollectorRegistry, name: str) -> list[dict[str, str]]:
    return [
        dict(sample.labels)
        for family in registry.collect()
        for sample in family.samples
        if sample.name == name
    ]


def test_every_way_a_tick_ends_exists_at_zero() -> None:
    """The stalled-sweep alert reads the ticks that ended: each is a series from boot."""
    registry = _exported()

    assert {member.value for member in PassOutcome} == {"completed", "off", "failed"}
    for outcome in PassOutcome:
        labels = {"outcome": outcome.value}
        assert registry.get_sample_value("lia_mailbox_sweep_passes_total", labels) == 0


def test_every_outcome_of_a_mailbox_s_sweep_exists_at_zero() -> None:
    registry = _exported()

    for outcome in SweepOutcome:
        labels = {"outcome": outcome.value}
        assert registry.get_sample_value("lia_mailbox_sweeps_total", labels) == 0


def test_the_reasons_of_an_unread_verdict_exist_at_zero_and_no_other() -> None:
    """Only what an alert reads is exported: the other reasons are born with their event,
    which no rule reads through a difference. The block AND the stamps in it are read
    strictly, on shapes measured: either refused says the provider wrote another."""
    registry = _exported()

    assert sorted(
        _series(registry, "lia_mailbox_arrivals_total"), key=lambda labels: labels["reason"]
    ) == [
        {"verdict": "unproven", "reason": "no_google_block"},
        {"verdict": "unproven", "reason": "unknown_block_header"},
        {"verdict": "unproven", "reason": "unreadable_stamp"},
    ]


def test_the_export_runs_when_the_sweep_is_imported() -> None:
    """The helper is only worth something if the import calls it."""
    assert "\n_export_alerted_series()\n" in inspect.getsource(sweep)
