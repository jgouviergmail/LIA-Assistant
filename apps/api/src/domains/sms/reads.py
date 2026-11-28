"""Fresh consent gates every reader; one projection powers all SMS surfaces."""

import builtins
from collections.abc import Callable
from datetime import datetime
from time import perf_counter
from typing import Never
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.domains.ingestion.key_material import key_for_owner
from src.domains.sms.constants import ReadDirection
from src.domains.sms.content import read_sms_content
from src.domains.sms.cursors import SmsCursor, cursor_for, require_same_identities
from src.domains.sms.models import SmsMessage
from src.domains.sms.outgoing_views import with_hand_offs
from src.domains.sms.read_authority import require_read
from src.domains.sms.read_schemas import SmsPage, SmsQuery, SmsView
from src.domains.sms.repository import (
    after_cursor,
    count_messages,
    lexical_candidates,
    message_query,
    project,
    received_only,
)
from src.domains.sms.search import blind_digest, blind_terms, tokenize
from src.domains.sms.search_limits import bounded_candidates
from src.domains.sms.sender_policy import normalize_sender
from src.domains.sms.threads import thread_digests_of, thread_map
from src.domains.users.models import User


class SmsReadService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(
        self,
        owner: UUID,
        query: SmsQuery,
        *,
        assistant: bool,
        direction: ReadDirection,
        unmentioned_only: bool = False,
        on_read: Callable[[], None] | None = None,
    ) -> SmsPage:
        if unmentioned_only and direction != "received":
            raise ValueError("A proactive candidate is a RECEIVED message")
        actor = await require_read(self.db, owner, assistant=assistant)
        cursor = cursor_for(owner, query, actor.extraction_revision or 0)
        if on_read is not None:
            on_read()
        empty = await self._unkeyed_empty_page(actor, query, cursor, assistant=assistant)
        if empty is not None:
            return empty
        sender_digest = (
            blind_digest(owner, "sender", normalize_sender(query.sender), key=key_for_owner(actor))
            if query.sender is not None
            else None
        )
        thread_digests, identities = await self._thread(
            owner, query, cursor, direction=direction, assistant=assistant
        )
        require_same_identities(cursor, query, identities)
        statement = await message_query(
            self.db,
            owner,
            query,
            cursor,
            direction=direction,
            sender_digest=sender_digest,
            thread_digests=thread_digests,
        )
        if unmentioned_only:
            statement = statement.where(SmsMessage.proactive_mentioned_at.is_(None))
        rows, total = await self._rows(actor, query, statement, cursor)
        views = await with_hand_offs(self.db, owner, [project(row) for row in rows[: query.limit]])
        next_cursor = (
            _next(cursor, views[-1].received_at, views[-1].id, identities)
            if len(rows) > query.limit
            else None
        )
        await require_read(self.db, owner, assistant=assistant)
        return SmsPage(
            items=views,
            total=total,
            as_of=cursor.as_of,
            revision=cursor.revision,
            next_cursor=next_cursor,
        )

    async def _thread(
        self,
        owner: UUID,
        query: SmsQuery,
        cursor: SmsCursor,
        *,
        direction: ReadDirection,
        assistant: bool,
    ) -> tuple[tuple[str, ...] | None, str | None]:
        """The digests of the thread ``query.sender_id`` names, and the grouping's fingerprint.

        A thread is a person (``threads``): every spelling they were read under, and what was
        sent to them when the reader reads the conversation.

        Returns:
            ``(None, None)`` without a thread filter.
        """
        if query.sender_id is None:
            return None, None
        archive = await message_query(self.db, owner, SmsQuery(), cursor, direction=direction)
        threads = await thread_map(self.db, owner, archive, cursor.revision, assistant=assistant)
        digests = await thread_digests_of(self.db, owner, query.sender_id, threads)
        return digests, threads.fingerprint if threads is not None else None

    async def _unkeyed_empty_page(
        self, actor: User, query: SmsQuery, cursor: SmsCursor, *, assistant: bool
    ) -> SmsPage | None:
        """An archive that never held an SMS answers a sender or text filter with nothing.

        Without the owner's key no digest can be computed; an archive that holds no row needs
        none. A text query is still validated, so a malformed one is refused as everywhere.

        Returns:
            The empty page, or None when the filter must run on a real archive.
        """
        if actor.ingestion_key_encrypted is not None or (
            query.sender is None and query.query is None
        ):
            return None
        existing = await self.db.scalar(
            select(SmsMessage.id).where(SmsMessage.user_id == actor.id).limit(1)
        )
        if existing is not None:
            return None
        if query.query is not None:
            _required_terms(query.query)
        await require_read(self.db, actor.id, assistant=assistant)
        return SmsPage(items=[], total=0, as_of=cursor.as_of, revision=cursor.revision)

    async def _rows(
        self, actor: User, query: SmsQuery, statement: Select[tuple[SmsMessage]], cursor: SmsCursor
    ) -> tuple[builtins.list[SmsMessage], int]:
        """One page past the cursor and the exact total: searched, or read in order."""
        if query.query is not None:
            return await self._search(actor, query, statement, cursor)
        total = await count_messages(self.db, statement)
        rows = list(
            (await self.db.scalars(after_cursor(statement, cursor).limit(query.limit + 1))).all()
        )
        return rows, total

    async def _search(
        self, actor: User, query: SmsQuery, statement: Select[tuple[SmsMessage]], cursor: SmsCursor
    ) -> tuple[builtins.list[SmsMessage], int]:
        started = perf_counter()
        text = query.query or ""
        terms = _required_terms(text)
        hashes = blind_terms(actor.id, text, key=key_for_owner(actor))
        candidates = await self._candidates(lexical_candidates(statement, actor.id, hashes))
        verified = _verify(candidates, set(terms), started + settings.sms_search_timeout_ms / 1000)
        total = len(verified)
        if cursor.stamp is not None and cursor.id is not None:
            verified = [
                row for row in verified if (row.received_at, row.id) < (cursor.stamp, cursor.id)
            ]
        return verified[: query.limit + 1], total

    async def _candidates(self, statement: Select[tuple[SmsMessage]]) -> builtins.list[SmsMessage]:
        return await bounded_candidates(self.db, statement)

    async def get(
        self,
        owner: UUID,
        message_id: UUID,
        *,
        assistant: bool,
        direction: ReadDirection,
        on_read: Callable[[], None] | None = None,
    ) -> SmsView:
        """Read one of the owner's SMS, the read guard checked before and after.

        Args:
            owner: The account.
            message_id: The SMS.
            assistant: Whether the assistant reads it, which needs the person's consent.
            direction: ``received`` refuses a sent SMS as if it did not exist.
            on_read: Called once the guard passed, before the row is read.

        Returns:
            The SMS view.

        Raises:
            AuthorizationError: SMS are off, or the assistant may not read them.
            ResourceNotFoundError: The SMS is not the owner's, or not of that direction.
        """
        await require_read(self.db, owner, assistant=assistant)
        if on_read is not None:
            on_read()
        statement = select(SmsMessage).where(
            SmsMessage.id == message_id, SmsMessage.user_id == owner
        )
        if direction == "received":
            statement = statement.where(received_only())
        message = await self.db.scalar(statement)
        if message is None:
            raise ResourceNotFoundError("sms", message_id)
        [result] = await with_hand_offs(self.db, owner, [project(message)])
        await require_read(self.db, owner, assistant=assistant)
        return result


def _next(cursor: SmsCursor, stamp: datetime, identifier: UUID, identities: str | None) -> str:
    return cursor.model_copy(
        update={"stamp": stamp, "id": identifier, "identities": identities}
    ).encode()


def _too_broad() -> Never:
    raise ResourceConflictError("sms_search", detail={"error_code": "QUERY_TOO_BROAD"})


def _required_terms(text: str) -> tuple[str, ...]:
    terms = tokenize(text)
    if not terms or len(terms) > settings.sms_search_max_query_terms:
        _too_broad()
    return terms


def _verify(candidates: list[SmsMessage], required: set[str], deadline: float) -> list[SmsMessage]:
    result = []
    decoded = 0
    for row in candidates:
        body = read_sms_content(row.body_encrypted)
        decoded += len(body)
        if decoded > settings.sms_search_max_verified_chars or perf_counter() > deadline:
            _too_broad()
        if required.issubset(tokenize(body)):
            result.append(row)
    if perf_counter() > deadline:
        _too_broad()
    return result
