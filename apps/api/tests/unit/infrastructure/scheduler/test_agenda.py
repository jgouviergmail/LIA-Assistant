"""The jobs' agenda (ADR-046 amendment 2026-12-04).

What the administration reads of the scheduler:

- each job's cadence, as its trigger declares it — the same on every worker;
- its next run, as the LEADER's running scheduler holds it — an interval counts
  from the moment that scheduler started, with the jitter it drew, so no other
  worker can compute it; a paused job has none;
- published where any worker reads it, for as many publications as declared,
  and said absent — never stale-shown — once nobody writes or it cannot be read.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_AGENDA_KEY, SCHEDULER_AGENDA_TTL_PUBLICATIONS
from src.infrastructure.scheduler import agenda as agenda_module
from src.infrastructure.scheduler.agenda import build_agenda, publish_agenda, read_agenda

pytestmark = pytest.mark.unit


async def _noop() -> None:
    """A job body: the agenda reads triggers and next runs, never what a job does."""


def _scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=UTC)
    scheduler.add_job(_noop, trigger="interval", seconds=300, jitter=45, id="every_five")
    scheduler.add_job(_noop, trigger="cron", hour=3, minute=0, id="nightly")
    scheduler.add_job(_noop, trigger="cron", day_of_week="sun", hour=3, minute=0, id="weekly")
    scheduler.add_job(
        _noop, trigger="date", run_date=datetime(2030, 1, 1, 6, 0, tzinfo=UTC), id="once"
    )
    return scheduler


class _Redis:
    """Enough of redis.asyncio for one key: its value and the expiry it was set with."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expiries: dict[str, int | None] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.values[key] = value
        self.expiries[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        return self.values.get(key)


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Redis]:
    fake = _Redis()

    async def _cache() -> _Redis:
        return fake

    monkeypatch.setattr(agenda_module, "get_redis_cache", _cache)
    yield fake


def test_every_cadence_is_described_as_its_trigger_declares_it() -> None:
    """A worker whose scheduler never started — not the leader — knows no next run."""
    agenda = build_agenda(_scheduler(), now=datetime(2026, 12, 4, 12, 0, tzinfo=UTC))

    jobs = {job.id: job for job in agenda.jobs}
    assert jobs["every_five"].trigger == "interval"
    assert (jobs["every_five"].interval_seconds, jobs["every_five"].jitter_seconds) == (300, 45)
    assert jobs["nightly"].trigger == "cron"
    assert jobs["nightly"].cron is not None
    assert (jobs["nightly"].cron.hour, jobs["nightly"].cron.minute) == ("3", "0")
    assert jobs["nightly"].cron.day_of_week == "*"
    assert jobs["weekly"].cron is not None and jobs["weekly"].cron.day_of_week == "sun"
    assert jobs["once"].trigger == "date"
    assert jobs["once"].run_at == datetime(2030, 1, 1, 6, 0, tzinfo=UTC)
    assert all(job.next_run_at is None for job in agenda.jobs)
    assert agenda.timezone == "UTC"


async def test_the_next_runs_are_the_running_schedulers_and_a_paused_job_has_none() -> None:
    scheduler = _scheduler()
    scheduler.start(paused=True)
    try:
        now = datetime.now(UTC)
        scheduler.pause_job("weekly")

        agenda = build_agenda(scheduler, now=now)
    finally:
        scheduler.shutdown(wait=False)

    jobs = {job.id: job for job in agenda.jobs}
    nightly = jobs["nightly"].next_run_at
    assert nightly is not None
    assert (nightly.hour, nightly.minute, nightly.utcoffset()) == (3, 0, timedelta(0))
    assert now < nightly <= now + timedelta(days=1)
    # An interval counts from the scheduler's start, its jitter drawn on top.
    every_five = jobs["every_five"].next_run_at
    assert every_five is not None
    assert now + timedelta(seconds=299) <= every_five <= now + timedelta(seconds=346)
    assert jobs["weekly"].next_run_at is None
    assert jobs["once"].next_run_at == datetime(2030, 1, 1, 6, 0, tzinfo=UTC)


async def test_a_worker_reads_what_the_leader_published_for_its_declared_lifetime(
    redis: _Redis,
) -> None:
    scheduler = _scheduler()
    scheduler.start(paused=True)
    try:
        await publish_agenda(scheduler)
    finally:
        scheduler.shutdown(wait=False)

    read = await read_agenda()

    assert read is not None
    assert {job.id for job in read.jobs} == {"every_five", "nightly", "weekly", "once"}
    assert next(job for job in read.jobs if job.id == "nightly").next_run_at is not None
    # The snapshot outlives a few publications, never a leader that stopped writing.
    assert redis.expiries[SCHEDULER_AGENDA_KEY] == (
        settings.scheduler_agenda_publish_interval_seconds * SCHEDULER_AGENDA_TTL_PUBLICATIONS
    )


async def test_nothing_published_or_an_unreadable_snapshot_reads_as_no_agenda(
    redis: _Redis,
) -> None:
    assert await read_agenda() is None

    # A snapshot an earlier release wrote in another shape is not shown as this one.
    redis.values[SCHEDULER_AGENDA_KEY] = json.dumps({"jobs": [{"id": 3}]})
    assert await read_agenda() is None
