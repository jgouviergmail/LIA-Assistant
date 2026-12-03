"""Each News pass tells an account's pages once per stage, never once per article.

Measured in production on 2026-12-02: seven sources added in six minutes brought 209
articles, each shown by two commits, each commit a « news changed » hint. Every hint made the
open pages read their News records again, until the account's read budget refused the
person's own reads (« Too many requests »). The passes now gather the hints of a stage and
send one per account when it ends (`news_hints_per_pass`); these tests hold the composition
to it: which steps share a stage, and that every stage is closed when the pass returns.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID, uuid4

import pytest

from src.domains.news import events
from src.domains.news.collection import NewsPassReport
from src.domains.news.job_state import NewsJobClaim
from src.infrastructure.scheduler import news as news_scheduler
from src.infrastructure.scheduler import news_runs

pytestmark = pytest.mark.unit


def _stage() -> object:
    """The stage open where a step runs, or None outside any."""
    hints = events._PASS.get()
    assert hints is None or not hints.closed, "a step ran in a stage already closed"
    return hints


@asynccontextmanager
async def _no_database() -> AsyncIterator[object]:
    yield object()


async def test_collection_tells_once_what_arrived_then_once_what_it_prepared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    async def due(_db: object, *, now: datetime, limit: int) -> tuple[UUID, ...]:
        return ()

    async def collect(*, now: datetime, automatic_owners: tuple[UUID, ...]) -> NewsPassReport:
        seen["collect"] = _stage()
        return NewsPassReport(1, 1, (uuid4(),))

    async def arrive(*, now: datetime, sources: tuple[UUID, ...]) -> tuple[UUID, ...]:
        seen["arrive"] = _stage()
        return ()

    def step(name: str) -> Callable[..., Awaitable[None]]:
        async def run(**_: object) -> None:
            seen[name] = _stage()

        return run

    monkeypatch.setattr(news_scheduler, "get_db_context", _no_database)
    monkeypatch.setattr(news_scheduler, "take_due_accounts", due)
    monkeypatch.setattr(news_scheduler, "collect_due_news", collect)
    monkeypatch.setattr(news_scheduler, "prepare_arrived_originals", arrive)
    for name in ("prepare_news_metadata", "prepare_news_assists", "label_news_articles"):
        monkeypatch.setattr(news_scheduler, name, step(name))

    await news_scheduler.run_news_collection()

    # What arrived is told with its collection, before anything slower runs.
    assert seen["collect"] is not None and seen["collect"] is seen["arrive"]
    assert seen["prepare_news_metadata"] is not None
    assert seen["prepare_news_metadata"] is seen["prepare_news_assists"]
    assert seen["prepare_news_metadata"] is not seen["collect"]
    # Labelling tells each account once by itself, as soon as that account is done: in a
    # stage of all accounts, one account's hint would wait for the others' provider calls.
    assert seen["label_news_articles"] is None
    assert events._PASS.get() is None


def _claim(owner: UUID) -> NewsJobClaim:
    return NewsJobClaim(job_id=uuid4(), user_id=owner, token=uuid4(), fence=1)


async def test_each_claim_tells_its_account_once_and_waits_for_no_other_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, UUID, object]] = []

    async def unit(claim: NewsJobClaim, **_: object) -> None:
        seen.append(("settle", claim.user_id, _stage()))

    async def publish(owner: UUID, job: UUID) -> bool:
        seen.append(("publish", owner, _stage()))
        return True

    async def file(job: UUID) -> None:
        return None

    monkeypatch.setattr(news_runs, "run_news_unit", unit)
    monkeypatch.setattr(news_runs, "publish_translation", publish)
    monkeypatch.setattr(news_runs, "file_news_decision", file)
    first, second = uuid4(), uuid4()
    await news_runs.serve_news_claim(_claim(first))
    await news_runs.serve_news_claim(_claim(second))

    # A claim's two commits share its stage; another claim has its own.
    stages = {
        owner: {id(stage) for _, who, stage in seen if who == owner} for owner in (first, second)
    }
    assert all(len(ids) == 1 for ids in stages.values())
    assert stages[first] != stages[second]
    assert all(stage is not None for _, _, stage in seen)
    assert events._PASS.get() is None


async def test_maintenance_tells_once_for_its_whole_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []

    async def step(*_: object, **__: object) -> None:
        seen.append(_stage())

    for name in (
        "reconcile_received_news",
        "recover_news_publications",
        "recover_news_decisions",
        "expire_personal_views",
        "expire_articles",
        "purge_tombstones",
        "purge_source_commands",
        "expire_job_content",
        "purge_job_tombstones",
        "release_unsent_orphans",
        "purge_closed_calls",
    ):
        monkeypatch.setattr(news_scheduler, name, step)

    class _Rows:
        def all(self) -> list[object]:
            return []

    class _Gauges:
        async def execute(self, *_: object) -> _Rows:
            return _Rows()

    @asynccontextmanager
    async def gauges() -> AsyncIterator[_Gauges]:
        yield _Gauges()

    # The debt gauges read last, outside the pass: the steps above ran inside it.
    calls = iter([_no_database] * 8 + [gauges])
    monkeypatch.setattr(news_scheduler, "get_db_context", lambda: next(calls)())
    await news_scheduler.run_news_maintenance()

    assert len(seen) == 11 and seen[0] is not None
    assert all(stage is seen[0] for stage in seen)
    assert events._PASS.get() is None
