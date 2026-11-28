"""The SMS page's threads: one per person, newest first, exact totals (spec 2026-11-18, § 5.3).

A thread is every message — received under any spelling, or sent — of one person (``threads``).
The page lists each thread by its latest message; its total counts the whole conversation, its
received spellings are listed so blocking stays per spelling. Beyond the identity bound the
threads are spellings again and every row says so (``grouped = False``).
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.sms.content import read_sms_content
from src.domains.sms.cursors import SmsCursor, cursor_for, require_same_identities
from src.domains.sms.facade import resolved_view
from src.domains.sms.identity_resolution import resolve_senders
from src.domains.sms.identity_store import validate_resolutions
from src.domains.sms.models import SmsMessage
from src.domains.sms.read_authority import require_read
from src.domains.sms.read_schemas import SmsQuery, SmsSenderPage, SmsSenderView
from src.domains.sms.repository import after_cursor, count_messages, message_query, received_only
from src.domains.sms.threads import ThreadMap, thread_map


class SmsThreadReader:
    """Session-only threads of the SMS page; no assistant consent, model or register act."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def threads(
        self, owner: UUID, *, limit: int = 20, cursor: str | None = None
    ) -> SmsSenderPage:
        """One page of the person's threads, newest first.

        Args:
            owner: The account.
            limit: How many threads.
            cursor: The continuation of a previous page.

        Returns:
            The threads and their exact total.

        Raises:
            ResourceConflictError: The continuation is stale (data, revision or grouping).
        """
        actor = await require_read(self.db, owner)
        selected = SmsQuery(limit=limit, cursor=cursor)
        window = cursor_for(owner, selected, actor.extraction_revision or 0, surface="senders")
        archive = await message_query(self.db, owner, SmsQuery(), window, direction="conversation")
        threads = await thread_map(self.db, owner, archive, window.revision, assistant=False)
        require_same_identities(window, selected, threads.fingerprint if threads else None)
        rows, total = await self._latest_per_thread(owner, window, threads, limit)
        received = await self._received(owner, window, threads, [row for row, _ in rows[:limit]])
        items = [self._view(row, count, threads, received) for row, count in rows[:limit]]
        if threads is None and items:
            items = await self._resolved(owner, items, window.revision)
        following = None
        if len(rows) > limit:
            following = window.model_copy(
                update={
                    "stamp": items[-1].latest_at,
                    "id": items[-1].id,
                    "identities": threads.fingerprint if threads else None,
                }
            ).encode()
        await require_read(self.db, owner)
        return SmsSenderPage(
            items=items,
            total=total,
            as_of=window.as_of,
            revision=window.revision,
            next_cursor=following,
        )

    async def _latest_per_thread(
        self, owner: UUID, window: SmsCursor, threads: ThreadMap | None, limit: int
    ) -> tuple[list[Row[tuple[SmsMessage, int]]], int]:
        """Each thread's latest message past the cursor, and the exact number of threads."""
        group = threads.partition() if threads is not None else SmsMessage.sender_hash
        order = (SmsMessage.received_at.desc(), SmsMessage.id.desc())
        ranked = (
            select(
                SmsMessage.id.label("id"),
                func.row_number().over(partition_by=group, order_by=order).label("rank"),
                func.count().over(partition_by=group).label("total"),
            )
            .where(SmsMessage.user_id == owner, SmsMessage.created_at <= window.as_of)
            .subquery()
        )
        latest = select(SmsMessage).where(
            SmsMessage.user_id == owner,
            SmsMessage.id.in_(select(ranked.c.id).where(ranked.c.rank == 1)),
        )
        total = await count_messages(self.db, latest)
        rows = (
            await self.db.execute(
                after_cursor(latest, window)
                .add_columns(ranked.c.total)
                .join(ranked, ranked.c.id == SmsMessage.id)
                .limit(limit + 1)
            )
        ).all()
        return list(rows), total

    async def _received(
        self,
        owner: UUID,
        window: SmsCursor,
        threads: ThreadMap | None,
        rows: Sequence[SmsMessage],
    ) -> set[str]:
        """The digests of the page's threads that RECEIVED something (blockable spellings)."""
        digests = {
            member
            for row in rows
            for member in (threads.members(row.sender_hash) if threads else (row.sender_hash,))
        }
        if not digests:
            return set()
        found = await self.db.scalars(
            select(SmsMessage.sender_hash)
            .where(
                SmsMessage.user_id == owner,
                SmsMessage.created_at <= window.as_of,
                SmsMessage.sender_hash.in_(digests),
                received_only(),
            )
            .distinct()
        )
        return set(found.all())

    @staticmethod
    def _view(
        row: SmsMessage, count: int, threads: ThreadMap | None, received: set[str]
    ) -> SmsSenderView:
        """A thread as the page lists it: its person, its spellings, its latest message."""
        own = read_sms_content(row.sender_encrypted)
        if threads is None or threads.identities is None:
            spellings = [own] if row.direction == "in" else []
            return SmsSenderView(
                id=row.id,
                sender=own,
                display_name=own,
                total=count,
                latest_at=row.received_at,
                senders=spellings,
                latest_direction="out" if row.direction == "out" else "in",
                grouped=False,
            )
        members = threads.members(row.sender_hash)
        heard = [digest for digest in members if digest in received]
        spellings = sorted({threads.identities.senders[digest] for digest in heard})
        representative = heard[0] if heard else row.sender_hash
        view = SmsSenderView(
            id=row.id,
            sender=threads.identities.senders.get(representative, own),
            display_name=own,
            total=count,
            latest_at=row.received_at,
            senders=spellings,
            latest_direction="out" if row.direction == "out" else "in",
            grouped=True,
        )
        return resolved_view(view, threads.identities.by_hash[representative])

    async def _resolved(
        self, owner: UUID, items: list[SmsSenderView], revision: int
    ) -> list[SmsSenderView]:
        """Ungrouped rows still carry their sender's identity (the page's names)."""
        await self.db.commit()
        resolved = await resolve_senders(
            owner, [item.sender for item in items], revision=revision, assistant=False
        )
        await validate_resolutions(self.db, resolved.scope, assistant=False)
        return [resolved_view(item, resolved.identities[item.sender]) for item in items]
