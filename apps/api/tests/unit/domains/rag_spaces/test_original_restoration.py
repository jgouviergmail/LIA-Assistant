"""How a lost original comes back, declared for every source type (ADR-395).

The registry says, for each kind of document, where its original can come
from again — its source (a Drive folder, a Gmail label), the record LIA keeps
(minutes, a kept answer), or nobody but the person (an upload) — and the boot
refuses a kind with no answer. The scan reads every personal document once;
the run re-drives each way back under the reaper's concurrency bound, one
restoration at a time across workers.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces import original_restoration as restoration
from src.domains.rag_spaces.original_restoration import (
    RESTORATIONS,
    LostOriginal,
    LostOriginalsScan,
    Restoration,
    assert_restorations_complete,
    document_source_types,
    install_reprojector,
    restoration_running,
    restore_lost_originals,
    scan_lost_originals,
    start_restoration,
)
from src.infrastructure.startup.errors import StartupCompletenessError
from tests.helpers.redis_double import InMemoryRedis
from tests.helpers.source_worker_sql import source_worker_sql_stub as source_worker_sql_stub

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _source_sql(source_worker_sql_stub: None) -> None:
    """Source orchestration uses SQL doubles; the real lease has integration coverage."""


MODULE = "src.domains.rag_spaces.original_restoration"


async def _restored(document_id: UUID) -> bool:
    return True


async def _other(document_id: UUID) -> bool:
    return False


@pytest.fixture
def empty_registry(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A registry nobody installed into, restored after the test."""
    installed: dict[str, Any] = {}
    monkeypatch.setattr(restoration, "_REPROJECTORS", installed)
    return installed


# ============================================================================
# The declaration
# ============================================================================


class TestDeclaration:
    def test_the_vocabulary_is_read_from_the_model(self) -> None:
        assert document_source_types() == {"upload", "drive", "mail", "meeting", "bookmark"}

    def test_every_source_type_declares_how_its_original_comes_back(self) -> None:
        assert set(RESTORATIONS) == document_source_types()

    def test_what_only_the_person_holds_is_never_promised(self) -> None:
        assert RESTORATIONS["upload"] is Restoration.PERSON_ONLY

    def test_a_synced_copy_is_asked_again_of_its_source(self) -> None:
        assert RESTORATIONS["drive"] is Restoration.REFETCH
        assert RESTORATIONS["mail"] is Restoration.REFETCH

    def test_a_rendering_comes_back_from_its_record(self) -> None:
        assert RESTORATIONS["meeting"] is Restoration.REPROJECT
        assert RESTORATIONS["bookmark"] is Restoration.REPROJECT


class TestRegistry:
    def test_a_registry_missing_a_reprojector_refuses_to_boot(self, empty_registry) -> None:
        with pytest.raises(StartupCompletenessError, match="bookmark, meeting"):
            assert_restorations_complete()

    def test_a_complete_registry_boots(self, empty_registry) -> None:
        install_reprojector("meeting", _restored)
        install_reprojector("bookmark", _restored)

        assert_restorations_complete()

    def test_only_a_reprojected_kind_takes_a_reprojector(self, empty_registry) -> None:
        with pytest.raises(ValueError, match="drive"):
            install_reprojector("drive", _restored)
        assert empty_registry == {}

    def test_one_kind_has_one_reprojector(self, empty_registry) -> None:
        install_reprojector("meeting", _restored)
        install_reprojector("meeting", _restored)  # the boot step runs twice in tests

        with pytest.raises(ValueError, match="meeting"):
            install_reprojector("meeting", _other)
        assert empty_registry["meeting"] is _restored

    def test_the_boot_installs_every_reprojector(self, empty_registry) -> None:
        from src.infrastructure.startup.registries import _install_original_reprojectors

        _install_original_reprojectors()

        assert set(empty_registry) == {"meeting", "bookmark"}


# ============================================================================
# The scan
# ============================================================================


def _doc(
    source_type: str,
    *,
    owner: UUID,
    drive: UUID | None = None,
    drive_file: str | None = None,
    mail: UUID | None = None,
    thread: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        user_id=owner,
        space_id=uuid4(),
        source_type=source_type,
        drive_source_id=drive,
        drive_file_id=drive_file,
        mail_source_id=mail,
        mail_thread_id=thread,
    )


@asynccontextmanager
async def _scanning(pages: list[list[SimpleNamespace]], present: set[UUID]) -> AsyncIterator[None]:
    async def document_pages(*, page_size: int) -> AsyncIterator[list[SimpleNamespace]]:
        for page in pages:
            yield page

    async def presence(documents: Any) -> dict[UUID, bool]:
        return {document.id: document.id in present for document in documents}

    with (
        patch(f"{MODULE}._document_pages", document_pages),
        patch(f"{MODULE}.originals_present", presence),
    ):
        yield


async def test_the_scan_sorts_every_lost_original_by_its_way_back() -> None:
    owner_a, owner_b = uuid4(), uuid4()
    folder, label = uuid4(), uuid4()
    upload = _doc("upload", owner=owner_a)
    drive_one = _doc("drive", owner=owner_a, drive=folder, drive_file="file-1")
    drive_two = _doc("drive", owner=owner_a, drive=folder, drive_file="file-2")
    unlinked = _doc("drive", owner=owner_b, drive_file="file-3")  # its folder was unlinked
    thread = _doc("mail", owner=owner_b, mail=label, thread="thread-1")
    minutes = _doc("meeting", owner=owner_b)
    kept = _doc("bookmark", owner=owner_a)
    documents = [upload, drive_one, drive_two, unlinked, thread, minutes, kept]

    # Two pages: one source's lost originals gather across them.
    async with _scanning([documents[:2], documents[2:]], present={kept.id}):
        scan = await scan_lost_originals()

    assert scan.checked == 7
    assert scan.lost_by_source == {"upload": 1, "drive": 3, "mail": 1, "meeting": 1}
    assert scan.accounts == 2
    # One entry per SOURCE, carrying every id it is asked for.
    by_source = {source.source_id: source.item_ids for source in scan.sources}
    assert by_source == {folder: ("file-1", "file-2"), label: ("thread-1",)}
    assert scan.from_sources == 3
    assert [lost.document_id for lost in scan.reprojections] == [minutes.id]
    assert scan.restorable == 4
    assert scan.left_to_person == 2


async def test_a_synced_copy_with_no_id_to_ask_for_is_left_to_its_owner() -> None:
    owner, label = uuid4(), uuid4()
    orphan = _doc("mail", owner=owner, mail=label, thread=None)

    async with _scanning([[orphan]], present=set()):
        scan = await scan_lost_originals()

    assert scan.sources == ()
    assert scan.left_to_person == 1
    assert scan.restorable == 0


async def test_a_scan_with_nothing_lost_has_nothing_to_do() -> None:
    owner = uuid4()
    documents = [_doc("upload", owner=owner), _doc("meeting", owner=owner)]

    async with _scanning([documents], present={document.id for document in documents}):
        scan = await scan_lost_originals()

    assert scan.checked == 2
    assert scan.lost_by_source == {}
    assert scan.accounts == 0
    assert scan.restorable == 0
    assert not scan.runnable


# ============================================================================
# The run
# ============================================================================


def _scan(
    *,
    sources: tuple[restoration.SourceToRefetch, ...] = (),
    reprojections: tuple[LostOriginal, ...] = (),
) -> LostOriginalsScan:
    return LostOriginalsScan(
        checked=len(sources) + len(reprojections),
        lost_by_source={},
        accounts=1,
        sources=sources,
        reprojections=reprojections,
        restorable=len(sources) + len(reprojections),
        left_to_person=0,
    )


def _source(kind: str, *item_ids: str) -> restoration.SourceToRefetch:
    return restoration.SourceToRefetch(
        source_type=kind,
        source_id=uuid4(),
        space_id=uuid4(),
        user_id=uuid4(),
        item_ids=item_ids or (f"{kind}-item",),
    )


def _lost(kind: str) -> LostOriginal:
    return LostOriginal(document_id=uuid4(), user_id=uuid4(), space_id=uuid4(), source_type=kind)


@pytest.fixture
def harness() -> Iterator[SimpleNamespace]:
    """Both source services, both targeted passes and the switches, all doubles."""
    drive = MagicMock()
    drive.require_live_source = AsyncMock()
    drive.try_acquire_sync_lock = AsyncMock(return_value=True)
    mail = MagicMock()
    mail.get_sync_status = AsyncMock()
    mail.try_acquire_sync_lock = AsyncMock(return_value=True)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=AsyncMock())
    context.__aexit__ = AsyncMock(return_value=False)
    switches = SimpleNamespace(
        rag_spaces_drive_sync_enabled=True,
        rag_spaces_mail_sync_enabled=True,
        rag_job_reaper_concurrency=4,
    )
    owner = SimpleNamespace(is_active=True, is_deleted=False)
    users = MagicMock()
    users.get_by_id = AsyncMock(return_value=owner)
    connectors = MagicMock()
    connectors.is_connector_active = AsyncMock(return_value=True)
    with (
        patch(f"{MODULE}.get_db_context", return_value=context),
        patch(f"{MODULE}.RAGDriveSyncService", return_value=drive),
        patch(f"{MODULE}.RAGMailSyncService", return_value=mail),
        patch(f"{MODULE}.UserRepository", return_value=users),
        patch(f"{MODULE}.ConnectorService", return_value=connectors),
        patch(f"{MODULE}.restore_files", AsyncMock(return_value=True)) as restore_files,
        patch(f"{MODULE}.restore_threads", AsyncMock(return_value=True)) as restore_threads,
        patch(f"{MODULE}.settings", switches),
    ):
        yield SimpleNamespace(
            drive=drive,
            mail=mail,
            owner=owner,
            connectors=connectors,
            restore_files=restore_files,
            restore_threads=restore_threads,
            switches=switches,
        )


async def test_a_live_folder_is_asked_again_for_each_lost_file(harness) -> None:
    folder = _source("drive", "file-1", "file-2")

    outcome = await restore_lost_originals(_scan(sources=(folder,)))

    harness.drive.require_live_source.assert_awaited_once_with(
        folder.space_id, folder.source_id, folder.user_id
    )
    claim = harness.drive.try_acquire_sync_lock.await_args
    assert claim.args == (folder.source_id,)
    assert claim.kwargs["worker_id"].startswith("sync-")
    harness.restore_files.assert_awaited_once_with(
        folder.source_id, folder.user_id, ("file-1", "file-2")
    )
    harness.restore_threads.assert_not_awaited()
    assert outcome.refetched == 1


async def test_a_label_is_asked_again_for_each_lost_thread_by_its_id(harness) -> None:
    # Never a full sync: it lists the label's newest threads only, from page one.
    label = _source("mail", "thread-old", "thread-older")

    outcome = await restore_lost_originals(_scan(sources=(label,)))

    harness.mail.get_sync_status.assert_awaited_once_with(
        label.space_id, label.source_id, label.user_id
    )
    harness.restore_threads.assert_awaited_once_with(
        label.source_id, label.user_id, ("thread-old", "thread-older")
    )
    harness.restore_files.assert_not_awaited()
    assert outcome.refetched == 1


async def test_a_source_already_syncing_is_left_to_that_sync(harness) -> None:
    harness.drive.try_acquire_sync_lock.return_value = False

    outcome = await restore_lost_originals(_scan(sources=(_source("drive"),)))

    harness.restore_files.assert_not_awaited()
    assert outcome.busy == 1
    assert outcome.refetched == 0


async def test_a_folder_whose_drive_is_gone_is_said_unavailable(harness) -> None:
    harness.drive.require_live_source.side_effect = BaseAPIException(
        status_code=409, detail={"code": "drive_source_paused"}
    )

    outcome = await restore_lost_originals(_scan(sources=(_source("drive"),)))

    harness.drive.try_acquire_sync_lock.assert_not_awaited()
    harness.restore_files.assert_not_awaited()
    assert outcome.unavailable == 1


async def test_a_switched_off_synchronisation_touches_nothing(harness) -> None:
    harness.switches.rag_spaces_mail_sync_enabled = False

    outcome = await restore_lost_originals(_scan(sources=(_source("mail"),)))

    harness.mail.get_sync_status.assert_not_awaited()
    harness.restore_threads.assert_not_awaited()
    assert outcome.unavailable == 1


async def test_a_pass_that_could_not_run_is_not_counted_as_done(harness) -> None:
    harness.restore_threads.return_value = False

    outcome = await restore_lost_originals(_scan(sources=(_source("mail"),)))

    assert outcome.refetched == 0
    assert outcome.unavailable == 1


async def test_an_account_that_can_no_longer_act_is_never_synchronised(harness) -> None:
    harness.owner.is_active = False

    outcome = await restore_lost_originals(_scan(sources=(_source("drive"), _source("mail"))))

    harness.drive.try_acquire_sync_lock.assert_not_awaited()
    harness.mail.try_acquire_sync_lock.assert_not_awaited()
    harness.restore_files.assert_not_awaited()
    harness.restore_threads.assert_not_awaited()
    assert outcome.unavailable == 2


async def test_a_label_whose_gmail_is_off_keeps_the_state_its_owner_saw(harness) -> None:
    # The drive's own check refuses a disconnected drive before its lease; the
    # label gets the same, or its source would turn to an error nobody asked for.
    harness.connectors.is_connector_active.return_value = False
    label = _source("mail")

    outcome = await restore_lost_originals(_scan(sources=(label,)))

    harness.connectors.is_connector_active.assert_awaited_once()
    assert harness.connectors.is_connector_active.call_args.args[0] == label.user_id
    harness.mail.try_acquire_sync_lock.assert_not_awaited()
    harness.restore_threads.assert_not_awaited()
    assert outcome.unavailable == 1


async def test_a_run_cancelled_while_waiting_leaves_nothing_behind(harness, empty_registry) -> None:
    harness.switches.rag_job_reaper_concurrency = 1
    gate = asyncio.Event()
    created: list[UUID] = []
    real = restoration._reproject

    def recording(lost: LostOriginal) -> Coroutine[Any, Any, restoration.Outcome]:
        created.append(lost.document_id)  # the coroutine exists from here on
        return real(lost)

    async def blocking(document_id: UUID) -> bool:
        await gate.wait()
        return True

    install_reprojector("meeting", blocking)
    install_reprojector("bookmark", blocking)
    first, second = _lost("meeting"), _lost("bookmark")
    with patch(f"{MODULE}._reproject", recording):
        run = asyncio.create_task(restore_lost_originals(_scan(reprojections=(first, second))))
        while not created:
            await asyncio.sleep(0)
        await asyncio.sleep(0)
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run

    # The way back still waiting for the bound was never even created: a run
    # cancelled there leaves no coroutine for the collector to report.
    assert created == [first.document_id]


async def test_each_rendering_goes_back_to_the_domain_that_owns_its_record(
    harness, empty_registry
) -> None:
    meeting_calls: list[UUID] = []
    bookmark_calls: list[UUID] = []

    async def meeting(document_id: UUID) -> bool:
        meeting_calls.append(document_id)
        return True

    async def bookmark(document_id: UUID) -> bool:
        bookmark_calls.append(document_id)
        return False

    install_reprojector("meeting", meeting)
    install_reprojector("bookmark", bookmark)
    minutes, kept = _lost("meeting"), _lost("bookmark")

    outcome = await restore_lost_originals(_scan(reprojections=(minutes, kept)))

    assert meeting_calls == [minutes.document_id]
    assert bookmark_calls == [kept.document_id]
    assert outcome.reprojected == 1
    assert outcome.not_reprojected == 1


async def test_a_failing_way_back_never_stops_the_others(harness, empty_registry) -> None:
    async def broken(document_id: UUID) -> bool:
        raise RuntimeError("the record could not be read")

    install_reprojector("meeting", broken)
    install_reprojector("bookmark", _restored)
    harness.restore_files.side_effect = RuntimeError("the drive answered 500")

    outcome = await restore_lost_originals(
        _scan(
            sources=(_source("drive"), _source("mail")),
            reprojections=(_lost("meeting"), _lost("bookmark")),
        )
    )

    harness.restore_threads.assert_awaited_once()
    assert outcome.failed == 2
    assert outcome.refetched == 1
    assert outcome.reprojected == 1


async def test_the_run_never_exceeds_the_reaper_concurrency(harness, empty_registry) -> None:
    harness.switches.rag_job_reaper_concurrency = 2
    running = 0
    peak = 0

    async def slow(document_id: UUID) -> bool:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return True

    install_reprojector("meeting", slow)
    install_reprojector("bookmark", slow)

    outcome = await restore_lost_originals(
        _scan(reprojections=tuple(_lost("meeting") for _ in range(7)))
    )

    assert outcome.reprojected == 7
    assert peak == 2


# ============================================================================
# One restoration at a time
# ============================================================================


@pytest.fixture
def redis() -> Iterator[InMemoryRedis]:
    cache = InMemoryRedis()
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=cache)):
        yield cache


def _lost_scan() -> LostOriginalsScan:
    return LostOriginalsScan(
        checked=3,
        lost_by_source={"drive": 1, "meeting": 1, "upload": 1},
        accounts=1,
        sources=(_source("drive"),),
        reprojections=(_lost("meeting"),),
        restorable=2,
        left_to_person=1,
    )


async def test_a_restoration_is_launched_with_what_it_will_attempt(redis) -> None:
    gate = asyncio.Event()
    seen_running: list[bool] = []

    async def run(scan: LostOriginalsScan) -> restoration.RestorationOutcome:
        seen_running.append(await restoration_running())
        await gate.wait()
        return restoration.RestorationOutcome()

    with (
        patch(f"{MODULE}.scan_lost_originals", AsyncMock(return_value=_lost_scan())),
        patch(f"{MODULE}.restore_lost_originals", run),
    ):
        plan = await start_restoration()
        await asyncio.sleep(0)
        assert (plan.from_sources, plan.from_records, plan.left_to_person) == (1, 1, 1)
        assert await restoration_running() is True
        # A second click, from any worker, while the first runs:
        with pytest.raises(BaseAPIException) as refused:
            await start_restoration()
        assert refused.value.status_code == 409
        assert refused.value.detail == {"code": "originals_restoration_running"}
        gate.set()
        for _ in range(20):
            await asyncio.sleep(0)
            if not await restoration_running():
                break

    assert seen_running == [True]
    assert await restoration_running() is False


async def test_nothing_to_restore_holds_no_claim(redis) -> None:
    empty = LostOriginalsScan(
        checked=2,
        lost_by_source={"upload": 2},
        accounts=1,
        sources=(),
        reprojections=(),
        restorable=0,
        left_to_person=2,
    )
    run = AsyncMock()
    with (
        patch(f"{MODULE}.scan_lost_originals", AsyncMock(return_value=empty)),
        patch(f"{MODULE}.restore_lost_originals", run),
    ):
        plan = await start_restoration()

    assert (plan.from_sources, plan.from_records, plan.left_to_person) == (0, 0, 2)
    run.assert_not_awaited()
    assert redis.store == {}


async def test_a_failed_scan_releases_the_claim(redis) -> None:
    with (
        patch(f"{MODULE}.scan_lost_originals", AsyncMock(side_effect=OSError("disk"))),
        pytest.raises(OSError),
    ):
        await start_restoration()

    assert redis.store == {}


async def test_a_slow_scan_keeps_its_claim_and_cancellation_joins_it(
    redis: InMemoryRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scanning a large disk must not leave an unrenewed admission lease."""
    monkeypatch.setattr(restoration, "RAG_ORIGINALS_RESTORATION_CLAIM_TTL_SECONDS", 1)
    entered = asyncio.Event()
    finished = asyncio.Event()
    restore = AsyncMock()

    async def scan() -> LostOriginalsScan:
        entered.set()
        try:
            await asyncio.Event().wait()
            return _lost_scan()
        finally:
            finished.set()

    with (
        patch(f"{MODULE}.scan_lost_originals", scan),
        patch(f"{MODULE}.restore_lost_originals", restore),
    ):
        request = asyncio.create_task(start_restoration())
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            async with asyncio.timeout(2):
                while redis.refreshes == 0:
                    await asyncio.sleep(0.01)
        finally:
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request

    assert finished.is_set()
    assert redis.store == {}
    restore.assert_not_awaited()


async def test_without_the_cache_no_restoration_starts() -> None:
    with (
        patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=InMemoryRedis(broken=True))),
        patch(f"{MODULE}.scan_lost_originals", AsyncMock()) as scan,
        pytest.raises(BaseAPIException) as refused,
    ):
        await start_restoration()

    assert refused.value.status_code == 503
    assert refused.value.detail == {"code": "originals_restoration_unavailable"}
    scan.assert_not_awaited()


async def test_an_unreachable_cache_reads_as_not_running() -> None:
    with patch(f"{MODULE}.get_redis_cache", AsyncMock(return_value=InMemoryRedis(broken=True))):
        assert await restoration_running() is False
