"""How a lost original comes back, and the operator's one way to bring it back (ADR-395 §7).

A document whose stored original is gone keeps serving the search — its
passages live in PostgreSQL — but can be neither attached nor downloaded
(``document_access.original_presence``). Where the original can come from
again depends on what the document is a COPY of:

* a Drive file or a Gmail thread is still held by its source: it is asked
  again by the id its document stored, under the source's lease, through the
  path an incremental pass takes (``drive_push.restore_files``,
  ``mail_sync.restore_threads``) — never by a full synchronisation, which lists
  a bounded page of the source (a label's newest
  ``rag_mail_max_threads_per_sync`` threads, a tree's first
  ``RAG_DRIVE_MAX_FILES_PER_SYNC`` files) and could not reach every lost
  original;
* minutes and a kept answer are RENDERINGS of a record LIA keeps: the domain
  owning the record projects it again;
* an upload exists only on the person's device: nothing on the server can bring
  it back, and the survey says so instead of promising it.

The table is declared HERE for every source type and the boot refuses a type
it does not answer. The two domains owning a record (``meetings``,
``bookmarks``) import this one, so they INSTALL their reprojector at
composition (``startup/registries``) instead of being imported — the
``portrait_sources`` seam. The run re-drives every way back under the reaper's
concurrency bound, and ONE restoration runs at a time across workers (a held
owner-token claim): a second one would project the same records twice.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from functools import partial
from types import MappingProxyType
from typing import Final, Literal, Protocol
from uuid import UUID

from fastapi import status
from sqlalchemy import select

from src.core.config import settings
from src.core.constants import (
    RAG_ORIGINALS_RESTORATION_CLAIM_KEY,
    RAG_ORIGINALS_RESTORATION_CLAIM_TTL_SECONDS,
    RAG_ORIGINALS_RESTORATION_MAX_HOLD_SECONDS,
    RAG_ORIGINALS_SCAN_PAGE_SIZE,
)
from src.core.exceptions import BaseAPIException
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.rag_spaces.document_access import originals_present
from src.domains.rag_spaces.drive_push import restore_files
from src.domains.rag_spaces.drive_sync import RAGDriveSyncService
from src.domains.rag_spaces.mail_source_service import RAGMailSyncService
from src.domains.rag_spaces.mail_sync import restore_threads
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentSourceType, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceKind, background_source_lease
from src.domains.rag_spaces.source_worker_runtime import run_source_worker
from src.domains.users.repository import UserRepository
from src.infrastructure.async_utils import cancel_and_join, safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.locks.redis_claim import ClaimLost, held_claim, try_claim
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.startup.errors import StartupCompletenessError

logger = get_logger(__name__)

#: The stable codes the administration screen translates.
RESTORATION_RUNNING_CODE = "originals_restoration_running"
RESTORATION_UNAVAILABLE_CODE = "originals_restoration_unavailable"


class Restoration(StrEnum):
    """Where a lost original can come from again."""

    #: Its source still holds it: asked again by the id its document stored.
    REFETCH = "refetch"
    #: It renders a record LIA keeps: the owning domain projects it again.
    REPROJECT = "reproject"
    #: Only the person holds it: a new upload.
    PERSON_ONLY = "person_only"


#: How each kind of document's original comes back — ONE table, held complete
#: against the model's vocabulary at boot (:func:`assert_restorations_complete`).
RESTORATIONS: Final[Mapping[str, Restoration]] = MappingProxyType(
    {
        RAGDocumentSourceType.UPLOAD: Restoration.PERSON_ONLY,
        RAGDocumentSourceType.DRIVE: Restoration.REFETCH,
        RAGDocumentSourceType.MAIL: Restoration.REFETCH,
        RAGDocumentSourceType.MEETING: Restoration.REPROJECT,
        RAGDocumentSourceType.BOOKMARK: Restoration.REPROJECT,
    }
)


def document_source_types() -> frozenset[str]:
    """Every value ``rag_documents.source_type`` can hold, read from the model."""
    return frozenset(
        value
        for name, value in vars(RAGDocumentSourceType).items()
        if name.isupper() and isinstance(value, str)
    )


# ============================================================================
# The reprojectors — installed by the domains owning a record
# ============================================================================


class Reprojector(Protocol):
    """Writes a lost rendering back from the record it was made from."""

    async def __call__(self, document_id: UUID) -> bool:
        """Re-project the record behind ``document_id``.

        Returns:
            True when this call brought the original back; False when no record
            points at the document any more, or the projection did not complete
            (the owning domain's state says why).
        """
        ...


_REPROJECTORS: dict[str, Reprojector] = {}


def install_reprojector(source_type: str, reprojector: Reprojector) -> None:
    """Offer the way back for one kind of rendering.

    Args:
        source_type: A kind :data:`RESTORATIONS` brings back by re-projection.
        reprojector: The owning domain's re-projection.

    Raises:
        ValueError: The kind is not brought back by a re-projection, or another
            reprojector already serves it.
    """
    if RESTORATIONS.get(source_type) is not Restoration.REPROJECT:
        raise ValueError(f"{source_type!r} is not brought back by a re-projection")
    installed = _REPROJECTORS.get(source_type)
    if installed is not None and installed is not reprojector:
        raise ValueError(f"{source_type!r} already has a reprojector")
    _REPROJECTORS[source_type] = reprojector


def assert_restorations_complete() -> None:
    """Refuse to boot while a kind of document has no way back declared or served.

    Raises:
        StartupCompletenessError: A source type missing from :data:`RESTORATIONS`,
            or a re-projected kind nobody installed a reprojector for.
    """
    undeclared = sorted(document_source_types() - RESTORATIONS.keys())
    unserved = sorted(
        kind
        for kind, way in RESTORATIONS.items()
        if way is Restoration.REPROJECT and kind not in _REPROJECTORS
    )
    problems = []
    if undeclared:
        problems.append(f"no restoration declared for: {', '.join(undeclared)}")
    if unserved:
        problems.append(f"no reprojector installed for: {', '.join(unserved)}")
    if problems:
        raise StartupCompletenessError("Lost originals with no way back — " + "; ".join(problems))


# ============================================================================
# The scan
# ============================================================================


@dataclass(frozen=True, slots=True)
class LostOriginal:
    """A personal document whose stored original is gone."""

    document_id: UUID
    user_id: UUID
    space_id: UUID
    source_type: str


@dataclass(frozen=True, slots=True)
class SourceToRefetch:
    """A folder or label, and the lost originals it still holds, by their ids."""

    source_type: str
    source_id: UUID
    space_id: UUID
    user_id: UUID
    #: The ids the documents stored: Drive file ids, or Gmail thread ids.
    item_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LostOriginalsScan:
    """Every lost original, counted, and sorted by its way back."""

    #: The personal documents examined.
    checked: int
    lost_by_source: Mapping[str, int]
    #: The accounts owning at least one lost original.
    accounts: int
    #: One entry per source, carrying every lost original it holds.
    sources: tuple[SourceToRefetch, ...]
    reprojections: tuple[LostOriginal, ...]
    #: Lost originals a source or a record can bring back.
    restorable: int
    #: Lost originals only their owner can add again (uploads, unlinked copies).
    left_to_person: int

    @property
    def from_sources(self) -> int:
        """The lost originals a source is asked for again."""
        return sum(len(source.item_ids) for source in self.sources)

    @property
    def runnable(self) -> bool:
        """Whether a run has anything to re-drive."""
        return bool(self.sources or self.reprojections)


async def _document_pages(*, page_size: int) -> AsyncIterator[list[RAGDocument]]:
    """Every personal document, by id, one short session per page.

    A system space is rebuilt from ``docs/knowledge`` at boot: it has no lost
    original to report.
    """
    after: UUID | None = None
    while True:
        statement = (
            select(RAGDocument)
            .join(RAGSpace, RAGSpace.id == RAGDocument.space_id)
            .where(RAGSpace.is_system.is_(False), RAGDocument.user_id.is_not(None))
            .order_by(RAGDocument.id)
            .limit(page_size)
        )
        if after is not None:
            statement = statement.where(RAGDocument.id > after)
        async with get_db_context() as db:
            page = list((await db.scalars(statement)).all())
        if not page:
            return
        yield page
        if len(page) < page_size:
            return
        after = page[-1].id


def _held_by(document: RAGDocument) -> tuple[UUID, str] | None:
    """The source still holding a synced copy, and the id it knows it by."""
    if document.source_type == RAGDocumentSourceType.DRIVE:
        source_id, item_id = document.drive_source_id, document.drive_file_id
    elif document.source_type == RAGDocumentSourceType.MAIL:
        source_id, item_id = document.mail_source_id, document.mail_thread_id
    else:
        return None
    return (source_id, item_id) if source_id is not None and item_id else None


class _Sorter:
    """Accumulates one scan's lost originals by their way back, page after page."""

    def __init__(self) -> None:
        self._lost_by_source: Counter[str] = Counter()
        self._owners: set[UUID] = set()
        self._refetch: dict[UUID, SourceToRefetch] = {}
        self._refetch_ids: dict[UUID, list[str]] = {}
        self._reproject: list[LostOriginal] = []
        self._left_to_person = 0

    def add(self, document: RAGDocument, owner: UUID) -> None:
        """Count one lost original and file it under its way back."""
        self._lost_by_source[document.source_type] += 1
        self._owners.add(owner)
        way = RESTORATIONS.get(document.source_type, Restoration.PERSON_ONLY)
        held = _held_by(document) if way is Restoration.REFETCH else None
        if held is not None:
            source_id, item_id = held
            self._refetch.setdefault(
                source_id,
                SourceToRefetch(
                    source_type=document.source_type,
                    source_id=source_id,
                    space_id=document.space_id,
                    user_id=owner,
                    item_ids=(),
                ),
            )
            self._refetch_ids.setdefault(source_id, []).append(item_id)
        elif way is Restoration.REPROJECT:
            self._reproject.append(
                LostOriginal(
                    document_id=document.id,
                    user_id=owner,
                    space_id=document.space_id,
                    source_type=document.source_type,
                )
            )
        else:
            self._left_to_person += 1

    def scan(self, checked: int) -> LostOriginalsScan:
        """The scan these pages make."""
        return LostOriginalsScan(
            checked=checked,
            lost_by_source=dict(self._lost_by_source),
            accounts=len(self._owners),
            sources=tuple(
                replace(source, item_ids=tuple(self._refetch_ids[source_id]))
                for source_id, source in self._refetch.items()
            ),
            reprojections=tuple(self._reproject),
            restorable=sum(self._lost_by_source.values()) - self._left_to_person,
            left_to_person=self._left_to_person,
        )


async def scan_lost_originals(
    *, page_size: int = RAG_ORIGINALS_SCAN_PAGE_SIZE
) -> LostOriginalsScan:
    """Find every personal document whose original is gone, and how it comes back.

    Read-only: one session per page, the files judged off the event loop
    between two pages (``originals_present``). A kind the table does not know,
    or a synced copy whose source was unlinked, is never promised a way back.

    Args:
        page_size: Documents read per page.

    Returns:
        The counts and the ways back.
    """
    checked = 0
    sorter = _Sorter()
    async for page in _document_pages(page_size=page_size):
        checked += len(page)
        presence = await originals_present(page)
        for document in page:
            if not presence[document.id] and document.user_id is not None:
                sorter.add(document, document.user_id)
    return sorter.scan(checked)


# ============================================================================
# The run
# ============================================================================


#: What one way back can end as, counted by the run.
Outcome = Literal["refetched", "busy", "unavailable", "reprojected", "not_reprojected", "failed"]


@dataclass(frozen=True, slots=True)
class RestorationOutcome:
    """What one run did, counted — the next scan says what is still lost."""

    #: Sources asked again for their lost originals.
    refetched: int = 0
    #: The source was already synchronising: asked again at the next run.
    busy: int = 0
    #: Switched off, unlinked, an account that can no longer act, or a drive or
    #: a Gmail connector that is not the one connected.
    unavailable: int = 0
    reprojected: int = 0
    not_reprojected: int = 0
    failed: int = 0


def _sync_enabled(source_type: str) -> bool:
    if source_type == RAGDocumentSourceType.DRIVE:
        return settings.rag_spaces_drive_sync_enabled
    return settings.rag_spaces_mail_sync_enabled


async def _claim_source(
    source: SourceToRefetch, worker_id: str
) -> Literal["claimed", "busy", "unavailable"]:
    """The checks and the lease the « Synchronise » button takes, on a short session.

    What cannot synchronise now is never started: the source keeps the state
    its owner last saw instead of turning to an error nobody asked for — an
    account that can no longer act, a drive that is not the one connected, a
    Gmail connector that is off (the parity of the drive's own check).
    """
    async with get_db_context() as db:
        owner = await UserRepository(db).get_by_id(source.user_id)
        if owner is None or not owner.is_active or owner.is_deleted:
            return "unavailable"
        try:
            if source.source_type == RAGDocumentSourceType.DRIVE:
                drive = RAGDriveSyncService(db)
                await drive.require_live_source(source.space_id, source.source_id, source.user_id)
                claimed = await drive.try_acquire_sync_lock(source.source_id, worker_id=worker_id)
            else:
                mail = RAGMailSyncService(db)
                await mail.get_sync_status(source.space_id, source.source_id, source.user_id)
                if not await ConnectorService(db).is_connector_active(
                    source.user_id, ConnectorType.GOOGLE_GMAIL
                ):
                    return "unavailable"
                claimed = await mail.try_acquire_sync_lock(source.source_id, worker_id=worker_id)
        except BaseAPIException:
            return "unavailable"
    return "claimed" if claimed else "busy"


async def _refetch(source: SourceToRefetch) -> Outcome:
    """Ask the source again for its lost originals, under the lease of its button."""
    if not _sync_enabled(source.source_type):
        return "unavailable"
    kind: SourceKind = "drive" if source.source_type == RAGDocumentSourceType.DRIVE else "mail"
    lease = background_source_lease(kind, source.source_id, source.space_id, source.user_id)
    claim = await _claim_source(source, lease.worker_id)
    if claim != "claimed":
        return claim
    if source.source_type == RAGDocumentSourceType.DRIVE:
        work = partial(restore_files, source.source_id, source.user_id, source.item_ids)
    else:
        work = partial(restore_threads, source.source_id, source.user_id, source.item_ids)
    done = await run_source_worker(lease, work)
    return "refetched" if done else "unavailable"


async def _reproject(lost: LostOriginal) -> Outcome:
    """Hand one rendering back to the domain owning its record."""
    restored = await _REPROJECTORS[lost.source_type](lost.document_id)
    return "reprojected" if restored else "not_reprojected"


async def _bounded(
    bound: asyncio.Semaphore,
    way_back: Callable[[], Awaitable[Outcome]],
    *,
    source_type: str,
    target: UUID,
) -> Outcome:
    """One way back under the run's bound; a failure is counted, never raised.

    It takes a FACTORY: the work starts once the bound admits it, so a run
    cancelled while it waits leaves no coroutine behind that nobody awaits.
    """
    async with bound:
        try:
            return await way_back()
        except Exception as exc:
            logger.warning(
                "rag_original_restoration_failed",
                source_type=source_type,
                target_id=str(target),
                error_type=type(exc).__name__,
            )
            return "failed"


async def restore_lost_originals(scan: LostOriginalsScan) -> RestorationOutcome:
    """Re-drive every way back the scan found, bounded like the reaper.

    Each source is asked once for every lost original it holds; each rendering
    goes back to the domain owning its record. One failure is counted and never
    stops the others.

    Args:
        scan: What :func:`scan_lost_originals` found.

    Returns:
        The counts of what this run did.
    """
    bound = asyncio.Semaphore(settings.rag_job_reaper_concurrency)
    outcomes = await asyncio.gather(
        *(
            _bounded(
                bound,
                partial(_refetch, source),
                source_type=source.source_type,
                target=source.source_id,
            )
            for source in scan.sources
        ),
        *(
            _bounded(
                bound,
                partial(_reproject, lost),
                source_type=lost.source_type,
                target=lost.document_id,
            )
            for lost in scan.reprojections
        ),
    )
    tally = Counter(outcomes)
    outcome = RestorationOutcome(
        refetched=tally["refetched"],
        busy=tally["busy"],
        unavailable=tally["unavailable"],
        reprojected=tally["reprojected"],
        not_reprojected=tally["not_reprojected"],
        failed=tally["failed"],
    )
    logger.info("rag_originals_restoration_complete", **asdict(outcome))
    return outcome


# ============================================================================
# One restoration at a time
# ============================================================================


@dataclass(frozen=True, slots=True)
class RestorationPlan:
    """What a started restoration will attempt."""

    #: Lost originals asked again of the source still holding them.
    from_sources: int
    #: Renderings written again from the record LIA keeps.
    from_records: int
    left_to_person: int


async def restoration_running() -> bool:
    """Whether a restoration holds the claim; an unreachable cache cannot say so.

    Reading « not running » then is harmless: the start itself refuses (503).
    """
    try:
        redis = await get_redis_cache()
        return await redis.get(RAG_ORIGINALS_RESTORATION_CLAIM_KEY) is not None
    except Exception as exc:  # noqa: BLE001 — a status read never fails the survey
        logger.debug("rag_originals_restoration_status_unreadable", error_type=type(exc).__name__)
        return False


async def _run_holding(prepared: asyncio.Future[RestorationPlan]) -> None:
    """Own admission, the scan and restoration in one task, without a lease handoff."""
    try:
        await _scan_and_restore(prepared)
    except ClaimLost as lost:
        logger.warning("rag_originals_restoration_stopped", reason=lost.reason)
        if not prepared.done():
            prepared.set_exception(
                BaseAPIException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={"code": RESTORATION_UNAVAILABLE_CODE},
                    log_event="rag_originals_restoration_unavailable",
                )
            )
    except BaseException as exc:
        if prepared.done():
            raise
        prepared.set_exception(exc)


async def _scan_and_restore(prepared: asyncio.Future[RestorationPlan]) -> None:
    """Renew admission during the scan too, and publish the plan once it is known."""
    token = uuid.uuid4().hex
    try:
        redis = await get_redis_cache()
        claimed = await try_claim(
            redis,
            RAG_ORIGINALS_RESTORATION_CLAIM_KEY,
            token,
            ttl_seconds=RAG_ORIGINALS_RESTORATION_CLAIM_TTL_SECONDS,
        )
    except Exception as exc:
        raise BaseAPIException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": RESTORATION_UNAVAILABLE_CODE},
            log_event="rag_originals_restoration_unavailable",
            error_type=type(exc).__name__,
        ) from exc
    if not claimed:
        raise BaseAPIException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": RESTORATION_RUNNING_CODE},
            log_event="rag_originals_restoration_running",
        )
    async with held_claim(
        redis,
        RAG_ORIGINALS_RESTORATION_CLAIM_KEY,
        token,
        ttl_seconds=RAG_ORIGINALS_RESTORATION_CLAIM_TTL_SECONDS,
        max_hold_seconds=RAG_ORIGINALS_RESTORATION_MAX_HOLD_SECONDS,
    ):
        scan = await scan_lost_originals()
        plan = RestorationPlan(
            from_sources=scan.from_sources,
            from_records=len(scan.reprojections),
            left_to_person=scan.left_to_person,
        )
        if prepared.cancelled():
            return
        if scan.runnable:
            logger.info("rag_originals_restoration_started", **asdict(plan))
            prepared.set_result(plan)
            await restore_lost_originals(scan)
    # An empty scan returns only once the claim has been released.
    if not prepared.done():
        prepared.set_result(plan)


async def start_restoration() -> RestorationPlan:
    """Scan under renewed admission, then let that same task restore the originals.

    The request waits for the plan; cancellation before the plan is returned
    cancels and joins its worker. After return, the background registry owns
    the worker until completion or application shutdown.

    Returns:
        What the run will attempt; an empty plan holds no claim.

    Raises:
        BaseAPIException: 409 while a restoration runs; 503 when the cache
            cannot arbitrate one or the scan loses its claim.
    """
    prepared: asyncio.Future[RestorationPlan] = asyncio.get_running_loop().create_future()
    worker = safe_fire_and_forget(_run_holding(prepared), name="rag_originals_restoration")
    try:
        return await asyncio.shield(prepared)
    except BaseException:
        prepared.cancel()
        await cancel_and_join(worker)
        raise
