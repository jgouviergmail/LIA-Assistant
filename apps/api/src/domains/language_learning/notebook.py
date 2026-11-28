"""The notebook: entries kept per language, their words encrypted, their reviews scheduled.

One term is one entry per account and language, whatever its spelling (case, spacing,
outer punctuation): a keyed fingerprint of its normal form holds it once. Reviews are
scheduled by FSRS (``fsrs.py``) and recorded without words in the review log; a resent
review reads the first one back. No model, provider or network call happens here.
"""

from collections.abc import Sequence
from datetime import datetime, time
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    LANGUAGE_MATURE_STABILITY_DAYS,
    LANGUAGE_NEW_PER_DAY,
    LANGUAGE_NOTEBOOK_MAX_ENTRIES,
    LANGUAGE_NOTEBOOK_PAGE_SIZE,
)
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.training import PracticeLanguage
from src.domains.language_learning import fsrs
from src.domains.language_learning.answers import entry_fingerprint, fold
from src.domains.language_learning.errors import refuse
from src.domains.language_learning.models import LanguageNotebookEntry, LanguageReviewLog
from src.domains.language_learning.notebook_schemas import (
    EntryCreate,
    EntryEdit,
    EntryKnown,
    EntryView,
    EntryWords,
    HarvestItem,
    HarvestResult,
    NotebookKind,
    NotebookOrigin,
    NotebookPage,
    NotebookStatus,
    ReviewMode,
    ReviewOutcome,
    ReviewQueue,
    ReviewRequest,
)
from src.domains.language_learning.repository import lock_learner
from src.domains.shared.private_bulk import BulkErasure, erase_each
from src.infrastructure.account_exports import get_account_exports

_Entry = LanguageNotebookEntry


def status_parts(known: bool, reps: int, state: str, stability: float | None) -> NotebookStatus:
    """Where an entry's memory stands, from its schedule alone."""
    if known:
        return "known"
    if reps == 0:
        return "new"
    if state != "review":
        return "learning"
    return "mature" if (stability or 0) >= LANGUAGE_MATURE_STABILITY_DAYS else "review"


def status_of(row: LanguageNotebookEntry) -> NotebookStatus:
    """Where a stored entry's memory stands."""
    return status_parts(row.known, row.reps, row.state, row.stability)


def _status_filter(status: NotebookStatus) -> ColumnElement[bool]:
    """The same partition as :func:`status_of`, in SQL."""
    active = _Entry.known.is_(False)
    if status == "known":
        return _Entry.known.is_(True)
    if status == "new":
        return and_(active, _Entry.reps == 0)
    if status == "learning":
        return and_(active, _Entry.reps > 0, _Entry.state != "review")
    mature = func.coalesce(_Entry.stability, 0) >= LANGUAGE_MATURE_STABILITY_DAYS
    return and_(active, _Entry.state == "review", mature if status == "mature" else ~mature)


def _words(row: LanguageNotebookEntry) -> EntryWords:
    return EntryWords.model_validate_json(decrypt_data(row.content_encrypted))


def entry_view(row: LanguageNotebookEntry) -> EntryView:
    """An entry with its words decrypted for its owner."""
    words = _words(row)
    return EntryView.model_validate(
        {
            **words.model_dump(),
            "id": row.id,
            "language": row.language,
            "kind": row.kind,
            "origin": row.origin,
            "source_attempt_id": row.source_attempt_id,
            "status": status_of(row),
            "due_at": row.due_at,
            "last_review_at": row.last_review_at,
            "reps": row.reps,
            "lapses": row.lapses,
            "revision": row.revision,
            "created_at": row.created_at,
        }
    )


async def review_words(
    db: AsyncSession, owner: UUID, language: str, identities: Sequence[UUID]
) -> dict[UUID, EntryWords]:
    """The stored words of the owner's entries a session will bring back, in that language.

    An entry of another account or another language, or taken out of the reviews (known),
    is absent from the answer.
    """
    rows = await db.scalars(
        select(_Entry).where(
            _Entry.user_id == owner,
            _Entry.language == language,
            _Entry.known.is_(False),
            _Entry.id.in_(identities),
        )
    )
    return {row.id: _words(row) for row in rows}


_STATES: dict[str, fsrs.State] = {
    "learning": "learning",
    "review": "review",
    "relearning": "relearning",
}


def _only_words(model: EntryWords) -> EntryWords:
    """The words of a request, without its other fields."""
    return EntryWords.model_validate(model.model_dump(include=set(EntryWords.model_fields)))


def _memory(row: LanguageNotebookEntry) -> fsrs.Memory:
    return fsrs.Memory(
        state=_STATES[row.state],
        step=row.step,
        stability=row.stability,
        difficulty=row.difficulty,
        due=row.due_at,
        last_review=row.last_review_at,
        reps=row.reps,
        lapses=row.lapses,
    )


def _schedule(row: LanguageNotebookEntry, memory: fsrs.Memory) -> None:
    row.state, row.step = memory.state, memory.step
    row.stability, row.difficulty = memory.stability, memory.difficulty
    row.due_at, row.last_review_at = memory.due, memory.last_review
    row.reps, row.lapses = memory.reps, memory.lapses


class NotebookService:
    """Serve the account's notebook under its learning fence; reads need no capability."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _owned(self, owner: UUID, identity: UUID) -> LanguageNotebookEntry:
        row = await self.db.scalar(
            select(_Entry)
            .where(_Entry.id == identity, _Entry.user_id == owner)
            .execution_options(populate_existing=True)
        )
        if row is None:
            refuse("language_entry_unavailable", 404)
        check_resource_ownership_by_user_id(row, owner, "language_entry", hide_existence=True)
        return row

    async def _holder(self, owner: UUID, language: str, fingerprint: str) -> UUID | None:
        holder: UUID | None = await self.db.scalar(
            select(_Entry.id).where(
                _Entry.user_id == owner,
                _Entry.language == language,
                _Entry.fingerprint == fingerprint,
            )
        )
        return holder

    async def _count(self, owner: UUID, language: str) -> int:
        count = await self.db.scalar(
            select(func.count())
            .select_from(_Entry)
            .where(_Entry.user_id == owner, _Entry.language == language)
        )
        return int(count or 0)

    def _new_row(
        self,
        owner: UUID,
        language: str,
        kind: NotebookKind,
        words: EntryWords,
        origin: NotebookOrigin,
        source_attempt_id: UUID | None,
        now: datetime,
    ) -> LanguageNotebookEntry:
        memory = fsrs.new_memory(now)
        row = _Entry(
            id=uuid4(),
            user_id=owner,
            language=language,
            kind=kind,
            fingerprint=entry_fingerprint(owner, language, words.term),
            content_encrypted=encrypt_data(_only_words(words).model_dump_json()),
            origin=origin,
            source_attempt_id=source_attempt_id,
            known=False,
            revision=1,
            created_at=now,
            updated_at=now,
        )
        _schedule(row, memory)
        self.db.add(row)
        return row

    async def page(
        self,
        owner: UUID,
        language: PracticeLanguage,
        *,
        kind: NotebookKind | None = None,
        status: NotebookStatus | None = None,
        query: str = "",
        offset: int = 0,
    ) -> NotebookPage:
        """One page of the notebook, newest first, with the exact total of its filters.

        A text search reads the language's words (bounded by the notebook's ceiling) and
        matches without case, diacritics or punctuation.
        """
        await lock_learner(self.db, owner)
        conditions = [_Entry.user_id == owner, _Entry.language == language]
        if kind is not None:
            conditions.append(_Entry.kind == kind)
        if status is not None:
            conditions.append(_status_filter(status))
        ordered = (
            select(_Entry).where(*conditions).order_by(_Entry.created_at.desc(), _Entry.id.desc())
        )
        if query.strip():
            needle = fold(query)
            matching = [
                view
                for view in map(entry_view, await self.db.scalars(ordered))
                if needle in fold(f"{view.term} {view.gloss} {view.example} {view.note}")
            ]
            return NotebookPage(
                items=matching[offset : offset + LANGUAGE_NOTEBOOK_PAGE_SIZE],
                total=len(matching),
                offset=offset,
            )
        total = await self.db.scalar(select(func.count()).select_from(_Entry).where(*conditions))
        rows = await self.db.scalars(ordered.offset(offset).limit(LANGUAGE_NOTEBOOK_PAGE_SIZE))
        return NotebookPage(
            items=[entry_view(row) for row in rows], total=int(total or 0), offset=offset
        )

    async def add(self, owner: UUID, request: EntryCreate) -> EntryView:
        """Add an entry by hand; a term already kept is refused, never duplicated."""
        now = await lock_learner(self.db, owner, new_act=True)
        fingerprint = entry_fingerprint(owner, request.language, request.term)
        if await self._holder(owner, request.language, fingerprint) is not None:
            refuse("language_entry_exists")
        if await self._count(owner, request.language) >= LANGUAGE_NOTEBOOK_MAX_ENTRIES:
            refuse("language_notebook_full")
        row = self._new_row(owner, request.language, request.kind, request, "manual", None, now)
        await get_account_exports().invalidate(self.db, owner)
        await self.db.flush()
        return entry_view(row)

    async def edit(self, owner: UUID, identity: UUID, request: EntryEdit) -> EntryView:
        """Replace an entry's words at the revision seen; its schedule is kept."""
        now = await lock_learner(self.db, owner, new_act=True)
        row = await self._owned(owner, identity)
        if row.revision != request.revision:
            refuse("language_entry_revision_conflict")
        fingerprint = entry_fingerprint(owner, row.language, request.term)
        holder = await self._holder(owner, row.language, fingerprint)
        if holder is not None and holder != row.id:
            refuse("language_entry_exists")
        row.kind, row.fingerprint = request.kind, fingerprint
        row.content_encrypted = encrypt_data(_only_words(request).model_dump_json())
        row.revision += 1
        row.updated_at = now
        await get_account_exports().invalidate(self.db, owner)
        await self.db.flush()
        return entry_view(row)

    async def mark_known(self, owner: UUID, identity: UUID, request: EntryKnown) -> EntryView:
        """Take an entry out of the reviews, or put it back."""
        now = await lock_learner(self.db, owner, new_act=True)
        row = await self._owned(owner, identity)
        if row.revision != request.revision:
            refuse("language_entry_revision_conflict")
        row.known = request.known
        row.revision += 1
        row.updated_at = now
        await self.db.flush()
        return entry_view(row)

    async def delete(self, owner: UUID, identity: UUID, revision: int) -> None:
        """Delete an entry at the revision seen; its review history stays, wordless."""
        await lock_learner(self.db, owner)
        row = await self._owned(owner, identity)
        if row.revision != revision:
            refuse("language_entry_revision_conflict")
        await self.db.delete(row)
        await get_account_exports().invalidate(self.db, owner)
        await self.db.flush()

    async def bulk_delete(self, owner: UUID, items: Sequence[tuple[UUID, int]]) -> BulkErasure:
        """Delete each selected entry through the single delete, each one answered."""

        async def erase(item: tuple[UUID, int]) -> None:
            await self.delete(owner, item[0], item[1])

        return await erase_each(
            self.db, items, lambda item: item[0], erase, scope="language_notebook"
        )

    async def review(self, owner: UUID, identity: UUID, request: ReviewRequest) -> ReviewOutcome:
        """Schedule an entry after a graded review, once per command."""
        now = await lock_learner(self.db, owner, new_act=True)
        logged = await self.db.scalar(
            select(LanguageReviewLog).where(
                LanguageReviewLog.user_id == owner,
                LanguageReviewLog.command_id == request.command_id,
            )
        )
        if logged is not None:
            if logged.entry_id != identity:
                refuse("language_review_conflict")
            return ReviewOutcome(
                entry=entry_view(await self._owned(owner, identity)), replayed=True
            )
        row = await self._owned(owner, identity)
        await self._log(owner, row, request.rating, request.mode, request.command_id, now)
        return ReviewOutcome(entry=entry_view(row), replayed=False)

    async def _log(
        self,
        owner: UUID,
        row: LanguageNotebookEntry,
        rating: int,
        mode: str,
        command_id: UUID,
        now: datetime,
    ) -> None:
        """Reschedule the entry and record the review, in the caller's transaction."""
        first = row.reps == 0
        _schedule(row, fsrs.review(_memory(row), rating, now))
        row.updated_at = now
        self.db.add(
            LanguageReviewLog(
                user_id=owner,
                entry_id=row.id,
                command_id=command_id,
                language=row.language,
                rating=rating,
                mode=mode,
                first_review=first,
                reviewed_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await self.db.flush()

    async def record_practice(
        self,
        owner: UUID,
        identity: UUID,
        rating: int,
        command_id: UUID,
        now: datetime,
        *,
        mode: ReviewMode,
    ) -> bool:
        """A use of the entry in a session is a review, once, under the caller's fences.

        Args:
            owner: The entry's account.
            identity: The entry.
            rating: FSRS rating the use earned.
            command_id: Stable identity of this use, so a replay records nothing more.
            now: The caller's database instant.
            mode: ``context`` for a conversation, ``drill`` for an exercise set.

        Returns:
            True when the review was recorded now; False for an entry gone, known, or a
            command already recorded.
        """
        recorded = await self.db.scalar(
            select(LanguageReviewLog.id).where(
                LanguageReviewLog.user_id == owner, LanguageReviewLog.command_id == command_id
            )
        )
        row = await self.db.scalar(
            select(_Entry).where(_Entry.id == identity, _Entry.user_id == owner)
        )
        if recorded is not None or row is None or row.known:
            return False
        await self._log(owner, row, rating, mode, command_id, now)
        return True

    async def queue(
        self, owner: UUID, language: PracticeLanguage, *, limit: int, zone: ZoneInfo
    ) -> ReviewQueue:
        """What to review now: due entries first, then today's allowance of new ones."""
        now = await lock_learner(self.db, owner)
        active = [_Entry.user_id == owner, _Entry.language == language, _Entry.known.is_(False)]
        due = [*active, _Entry.reps > 0, _Entry.due_at <= now]
        fresh = [*active, _Entry.reps == 0]
        due_total = await self.db.scalar(select(func.count()).select_from(_Entry).where(*due))
        new_total = await self.db.scalar(select(func.count()).select_from(_Entry).where(*fresh))
        local = now.astimezone(zone)
        midnight = datetime.combine(local.date(), time(), tzinfo=zone)
        started_today = await self.db.scalar(
            select(func.count())
            .select_from(LanguageReviewLog)
            .where(
                LanguageReviewLog.user_id == owner,
                LanguageReviewLog.language == language,
                LanguageReviewLog.first_review.is_(True),
                LanguageReviewLog.reviewed_at >= midnight,
            )
        )
        allowance = max(0, LANGUAGE_NEW_PER_DAY - int(started_today or 0))
        rows = list(
            await self.db.scalars(
                select(_Entry).where(*due).order_by(_Entry.due_at, _Entry.id).limit(limit)
            )
        )
        room = min(allowance, limit - len(rows))
        if room > 0:
            rows += list(
                await self.db.scalars(
                    select(_Entry).where(*fresh).order_by(_Entry.created_at, _Entry.id).limit(room)
                )
            )
        return ReviewQueue(
            language=language,
            due_total=int(due_total or 0),
            new_total=int(new_total or 0),
            new_allowance=allowance,
            items=[entry_view(row) for row in rows],
        )

    async def harvest(
        self,
        owner: UUID,
        language: PracticeLanguage,
        items: Sequence[HarvestItem],
        *,
        origin: NotebookOrigin,
        source_attempt_id: UUID | None,
        now: datetime,
    ) -> HarvestResult:
        """Keep what a debrief, a card or an exercise proposes, under the caller's fences.

        A term already kept stays one entry: it gains the example it lacked. Past the
        notebook's ceiling an item is counted as skipped, never an error.
        """
        result = HarvestResult()
        room = LANGUAGE_NOTEBOOK_MAX_ENTRIES - await self._count(owner, language)
        for item in items:
            holder = await self._holder(
                owner, language, entry_fingerprint(owner, language, item.term)
            )
            if holder is not None:
                if holder not in result.existing and holder not in result.added:
                    await self._complete(owner, holder, item, now)
                    result.existing.append(holder)
                continue
            if room <= 0:
                result.skipped += 1
                continue
            row = self._new_row(owner, language, item.kind, item, origin, source_attempt_id, now)
            await self.db.flush()
            result.added.append(row.id)
            room -= 1
        if result.added or result.existing:
            await get_account_exports().invalidate(self.db, owner)
        return result

    async def _complete(
        self, owner: UUID, identity: UUID, item: HarvestItem, now: datetime
    ) -> None:
        """Give a kept entry the example and note it lacked; its words are otherwise the person's."""
        row = await self._owned(owner, identity)
        words = _words(row)
        update = {
            "example": words.example or item.example,
            "note": words.note or item.note,
        }
        if update == {"example": words.example, "note": words.note}:
            return
        row.content_encrypted = encrypt_data(words.model_copy(update=update).model_dump_json())
        row.revision += 1
        row.updated_at = now
