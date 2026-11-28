"""Native workers abort remote work on failed renewal and never leak their scope."""

import asyncio
from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.rag_spaces import source_worker_runtime as runtime
from src.domains.rag_spaces.source_worker_lease import (
    SourceAuthority,
    SourceLeaseLost,
    SourceWorkerLease,
    background_source_lease,
    current_source_worker,
    source_worker_scope,
)

pytestmark = pytest.mark.unit


def scope(authority: SourceAuthority = "application") -> SourceWorkerLease:
    return SourceWorkerLease(
        "drive", uuid4(), uuid4(), uuid4(), "native-owned", authority=authority
    )


async def test_legacy_remote_call_does_not_renew_or_install_a_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renewal = AsyncMock()
    monkeypatch.setattr(runtime, "renew_source", renewal)
    assert await runtime.source_worker_external(AsyncMock(return_value="value")) == "value"
    renewal.assert_not_awaited()


async def test_failed_initial_renewal_never_starts_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = AsyncMock()
    monkeypatch.setattr(runtime, "renew_source", AsyncMock(side_effect=SourceLeaseLost()))
    with source_worker_scope(scope()), pytest.raises(SourceLeaseLost):
        await runtime.source_worker_external(provider)
    provider.assert_not_awaited()
    assert current_source_worker() is None


@pytest.mark.parametrize("mismatch", ["source", "kind", "owner"])
async def test_native_heartbeat_refuses_a_different_target_before_sql(
    monkeypatch: pytest.MonkeyPatch, mismatch: str
) -> None:
    from src.domains.rag_spaces import jobs_repository

    lease = scope()
    db = AsyncMock()
    fence = AsyncMock(side_effect=SourceLeaseLost())
    monkeypatch.setattr(jobs_repository, "require_source_worker", fence)
    source_id = uuid4() if mismatch == "source" else lease.source_id
    table = (
        jobs_repository.MAIL_SOURCE_TABLE
        if mismatch == "kind"
        else jobs_repository.DRIVE_SOURCE_TABLE
    )
    worker_id = "other" if mismatch == "owner" else lease.worker_id
    with source_worker_scope(lease), pytest.raises(SourceLeaseLost):
        await jobs_repository.RAGJobsRepository(db).heartbeat_source(
            source_id, 60, table=table, worker_id=worker_id
        )
    db.execute.assert_not_awaited()


async def test_native_heartbeat_false_cannot_be_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    from src.domains.rag_spaces import jobs_repository

    db = AsyncMock()
    db.execute.return_value = MagicMock(rowcount=0)
    monkeypatch.setattr(jobs_repository, "require_source_worker", AsyncMock())
    lease = scope()
    with source_worker_scope(lease), pytest.raises(SourceLeaseLost):
        await jobs_repository.RAGJobsRepository(db).heartbeat_source(lease.source_id, 60)
    assert db.execute.await_args.args[1]["wid"] == lease.worker_id


async def test_failed_periodic_renewal_cancels_inflight_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()
    cancelled = asyncio.Event()
    never = asyncio.Event()

    async def provider() -> None:
        entered.set()
        try:
            await never.wait()
        finally:
            cancelled.set()

    async def renewal() -> None:
        if entered.is_set():
            raise SourceLeaseLost()

    monkeypatch.setattr(runtime, "renew_source", renewal)
    monkeypatch.setattr(runtime, "_heartbeat_interval", lambda: 0.001)
    with source_worker_scope(scope()), pytest.raises(SourceLeaseLost):
        await asyncio.wait_for(runtime.source_worker_external(provider), timeout=1)
    assert cancelled.is_set()
    assert current_source_worker() is None


async def test_success_and_cancellation_join_the_renewal_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renewal = AsyncMock()
    monkeypatch.setattr(runtime, "renew_source", renewal)
    with source_worker_scope(scope()):
        assert await runtime.source_worker_external(AsyncMock(return_value="done")) == "done"
        task = asyncio.create_task(runtime.source_worker_external(lambda: asyncio.sleep(10)))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert current_source_worker() is None
    assert not [task for task in asyncio.all_tasks() if task.get_name() == "source-renewal"]


async def test_source_and_document_renewals_continue_during_a_slow_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The slow call lasts until both renewals ran three times, never a fixed delay:
    # a 15 ms sleep against Windows' ~15.6 ms timer granularity let a loaded run
    # observe two renewals only.
    counts = {"source": 0, "document": 0}
    renewed = asyncio.Event()

    def counting(key: str) -> Callable[[], Awaitable[None]]:
        async def renew() -> None:
            counts[key] += 1
            if min(counts.values()) > 2:
                renewed.set()

        return renew

    monkeypatch.setattr(runtime, "renew_source", counting("source"))
    monkeypatch.setattr(runtime, "_heartbeat_interval", lambda: 0.001)
    with source_worker_scope(scope()):
        await asyncio.wait_for(
            runtime.source_worker_external(renewed.wait, renewal=counting("document")),
            timeout=5,
        )
    assert counts["source"] > 2
    assert counts["document"] > 2


async def test_document_renewal_loss_cancels_the_operation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "renew_source", AsyncMock())
    monkeypatch.setattr(runtime, "_heartbeat_interval", lambda: 0.001)
    document_renewal = AsyncMock(side_effect=[None, SourceLeaseLost()])
    stopped = asyncio.Event()

    async def operation() -> None:
        try:
            await asyncio.sleep(10)
        finally:
            stopped.set()

    with source_worker_scope(scope()), pytest.raises(SourceLeaseLost):
        await asyncio.wait_for(
            runtime.source_worker_external(operation, renewal=document_renewal), 1
        )
    assert stopped.is_set()


@pytest.mark.parametrize("authority", ["application", "sync"])
@pytest.mark.parametrize("failure", ["unavailable", "hung"])
async def test_unconfirmed_renewal_joins_both_the_request_and_its_renewal(
    monkeypatch: pytest.MonkeyPatch, authority: SourceAuthority, failure: str
) -> None:
    started = asyncio.Event()
    closed: set[str] = set()

    async def renewal() -> None:
        if not started.is_set():
            return
        try:
            if failure == "unavailable":
                raise ConnectionError("database unavailable")
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            closed.add("renewal")

    async def request() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            closed.add("request")

    monkeypatch.setattr(runtime, "renew_source", renewal)
    monkeypatch.setattr(runtime, "_heartbeat_interval", lambda: 0.01)
    with source_worker_scope(scope(authority)), pytest.raises(SourceLeaseLost):
        await asyncio.wait_for(runtime.source_worker_external(request), 2)
    assert closed == {"renewal", "request"}
    assert not [task for task in asyncio.all_tasks() if task.get_name() == "source-renewal"]


async def test_a_batch_for_another_source_never_starts() -> None:
    work = AsyncMock()
    with source_worker_scope(scope()), pytest.raises(SourceLeaseLost):
        await runtime.process_source_batch(uuid4(), table="rag_drive_sources", factory=work)
    work.assert_not_awaited()


def test_two_syncs_in_one_process_have_different_owners() -> None:
    source_id, space_id, actor_id = uuid4(), uuid4(), uuid4()
    first = background_source_lease("mail", source_id, space_id, actor_id)
    second = background_source_lease("mail", source_id, space_id, actor_id)
    assert first.worker_id != second.worker_id
    assert first.authority == second.authority == "sync"


async def test_repeated_cancellation_waits_for_the_provider_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, cleaning, release, closed = (asyncio.Event() for _ in range(4))
    monkeypatch.setattr(runtime, "renew_source", AsyncMock())

    async def request() -> None:
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            try:
                await release.wait()
            finally:
                closed.set()

    with source_worker_scope(scope()):
        owner = asyncio.create_task(runtime.source_worker_external(request))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        owner.cancel()
        await asyncio.wait_for(cleaning.wait(), 2)
        owner.cancel()
        for _ in range(3):
            await asyncio.sleep(0)
        assert not closed.is_set()
        assert not owner.done()
    finally:
        release.set()
        await asyncio.gather(owner, return_exceptions=True)
    assert owner.cancelled()
    assert closed.is_set()
