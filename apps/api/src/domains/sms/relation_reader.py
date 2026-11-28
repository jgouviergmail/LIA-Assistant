"""One bounded directory read, exact sender aggregates, fresh publication.

Relations and contact history resolve sender names through the same identity book. Contact
history also matches the saved phone numbers with ``sent_from_lines``. It reads the newest
senders first and reports when the scan reaches its bound.
"""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from uuid import UUID

from sqlalchemy import Row, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceConflictError
from src.domains.shared.aggregates import NameActivity
from src.domains.shared.relation_sms import PersonalSms, RelationSmsPage, RelationSmsProof
from src.domains.sms.constants import SmsDirection
from src.domains.sms.content import read_sms_content
from src.domains.sms.facade import resolved_view
from src.domains.sms.identity import IdentityBook, SenderIdentity, sent_from_lines
from src.domains.sms.identity_resolution import resolve_senders
from src.domains.sms.identity_store import ResolutionScope, validate_resolutions
from src.domains.sms.models import SmsMessage
from src.domains.sms.read_authority import require_read
from src.domains.sms.repository import project
from src.infrastructure.database.keyset import Keyset, older_than
from src.infrastructure.database.session import get_db_context

type _SenderRow = Row[tuple[str, str, int, datetime]]


@asynccontextmanager
async def _read_db() -> AsyncIterator[AsyncSession]:
    async with get_db_context() as db:
        await db.execute(
            select(func.set_config("statement_timeout", str(settings.sms_search_timeout_ms), True))
        )
        yield db


async def source_stamp(db: AsyncSession, owner: UUID) -> str:
    count, latest = (
        await db.execute(
            select(func.count(), func.max(SmsMessage.created_at)).where(SmsMessage.user_id == owner)
        )
    ).one()
    return hashlib.sha256(f"{count}:{latest}".encode()).hexdigest()


async def _sender_rows(
    db: AsyncSession, owner: UUID, *, recent_first: bool
) -> Sequence[_SenderRow]:
    """Fetch distinct senders, with one extra row to detect a partial scan."""
    latest = func.max(SmsMessage.received_at)
    statement = (
        select(SmsMessage.sender_hash, func.min(SmsMessage.sender_encrypted), func.count(), latest)
        .where(SmsMessage.user_id == owner)
        .group_by(SmsMessage.sender_hash)
    )
    if recent_first:
        statement = statement.order_by(latest.desc(), SmsMessage.sender_hash)
    return (await db.execute(statement.limit(settings.sms_directory_max_contacts + 1))).all()


async def _sender_snapshot(
    owner: UUID, *, assistant: bool, recent_first: bool = False
) -> tuple[RelationSmsProof, Sequence[_SenderRow]]:
    """Capture the archive revision and sender rows before any directory lookup."""
    async with _read_db() as db:
        actor = await require_read(db, owner, assistant=assistant)
        proof = RelationSmsProof(
            owner_id=owner,
            revision=actor.extraction_revision or 0,
            stamp=await source_stamp(db, owner),
            as_of=datetime.now(UTC),
            assistant=assistant,
        )
        return proof, await _sender_rows(db, owner, recent_first=recent_first)


async def _sender_identities(
    owner: UUID, rows: Sequence[_SenderRow], proof: RelationSmsProof
) -> tuple[IdentityBook, dict[str, SenderIdentity], ResolutionScope | None]:
    """Prepare sender names outside the SQL publication transaction."""
    if not rows:
        return IdentityBook(complete=True), {}, None
    resolved = await resolve_senders(
        owner,
        [read_sms_content(row[1]) for row in rows],
        revision=proof.revision,
        assistant=proof.assistant,
    )
    return IdentityBook(resolver=resolved.resolver), resolved.identities, resolved.scope


async def _check_stamp(db: AsyncSession, proof: RelationSmsProof, revision: int) -> None:
    if revision != proof.revision or await source_stamp(db, proof.owner_id) != proof.stamp:
        raise ResourceConflictError("sms", detail={"error_code": "STALE_STATE"})


@asynccontextmanager
async def _publication_db(
    proof: RelationSmsProof, scope: ResolutionScope | None
) -> AsyncIterator[AsyncSession]:
    """Recheck the archive and identity generation after resolving names."""
    async with _read_db() as db:
        actor = await require_read(db, proof.owner_id, assistant=proof.assistant)
        if scope is not None:
            await validate_resolutions(db, scope, assistant=proof.assistant)
        await _check_stamp(db, proof, actor.extraction_revision or 0)
        yield db


def _messages_from(owner: UUID, hashes: Sequence[str]) -> Select[tuple[SmsMessage]]:
    return select(SmsMessage).where(SmsMessage.user_id == owner, SmsMessage.sender_hash.in_(hashes))


async def _latest_messages(
    db: AsyncSession, selected: Select[tuple[SmsMessage]], limit: int
) -> Sequence[SmsMessage]:
    return (
        await db.scalars(
            selected.order_by(SmsMessage.received_at.desc(), SmsMessage.id.desc()).limit(limit)
        )
    ).all()


class SmsRelationReader:
    async def read(
        self,
        owner: UUID,
        *,
        person: str | None = None,
        limit: int = 10,
        assistant: bool = False,
        before: Keyset | None = None,
    ) -> RelationSmsPage:
        if not 1 <= limit <= settings.relations_max_items_per_section:
            raise ValueError("Invalid relation SMS page size")
        proof, rows = await _sender_snapshot(owner, assistant=assistant)
        if len(rows) > settings.sms_directory_max_contacts:
            raise ResourceConflictError("sms", detail={"error_code": "QUERY_TOO_BROAD"})
        book, identities, scope = await _sender_identities(owner, rows, proof)
        activities, hashes = await self._resolve(rows, book, identities, person)
        async with _publication_db(proof, scope) as db:
            selected = _messages_from(owner, hashes)
            total = await db.scalar(select(func.count()).select_from(selected.subquery())) or 0
            # A relationship timeline resumes after its cursor; the total stays
            # the person's whole count.
            if before is not None:
                selected = selected.where(older_than(SmsMessage.received_at, SmsMessage.id, before))
            messages = await _latest_messages(db, selected, limit) if person is not None else ()
            items = []
            for row in messages:
                raw = project(row)
                item = resolved_view(raw, identities[raw.sender])
                items.append(PersonalSms.model_validate(item.model_dump()))
            return RelationSmsPage(
                available=True, activities=activities, messages=items, total=total, proof=proof
            )

    @staticmethod
    async def _resolve(
        rows: Sequence[_SenderRow],
        book: IdentityBook,
        identities: dict[str, SenderIdentity],
        person: str | None,
        *,
        numbers: Sequence[str] = (),
    ) -> tuple[list[NameActivity], list[str]]:
        activities = []
        hashes = []
        target = book.resolver.key(person) if person is not None else None
        deadline = perf_counter() + settings.sms_identity_timeout_seconds
        for index, (digest, encrypted, count, latest) in enumerate(rows):
            if perf_counter() > deadline:
                raise ResourceConflictError("sms", detail={"error_code": "QUERY_TOO_BROAD"})
            if index % 16 == 0:
                await asyncio.sleep(0)
            sender = read_sms_content(encrypted)
            identity = identities[sender]
            activities.append(NameActivity(identity.display_name, count, latest))
            matches_name = target is None or book.resolver.key(identity.display_name) == target
            if matches_name or (numbers and sent_from_lines(sender, numbers)):
                hashes.append(digest)
        return activities, hashes

    async def check(
        self, db: AsyncSession, owner: UUID, proof: RelationSmsProof | RelationSmsPage
    ) -> None:
        selected = proof.proof if isinstance(proof, RelationSmsPage) else proof
        if selected is None or selected.owner_id != owner or not selected.assistant:
            raise ResourceConflictError("sms", detail={"error_code": "STALE_STATE"})
        actor = await require_read(db, owner, assistant=True)
        await _check_stamp(db, selected, actor.extraction_revision or 0)


@dataclass(frozen=True, slots=True)
class LineText:
    """A text for contact history, with the sender omitted from the preview.

    Attributes:
        id: The SMS.
        at: Its instant.
        body: Its words.
        direction: ``in`` when the contact wrote it, ``out`` when the person sent it from LIA.
    """

    id: UUID
    at: datetime
    body: str
    direction: SmsDirection = "in"


@dataclass(frozen=True, slots=True)
class LineTexts:
    """The latest matching texts and whether the scan hid older senders."""

    texts: list[LineText]
    cut: bool


async def texts_from_contact(
    owner: UUID, numbers: Sequence[str], *, name: str, limit: int
) -> LineTexts | None:
    """Read the latest texts matching a contact's relationship or saved numbers.

    Args:
        owner: The account reading its own archive.
        numbers: The contact's saved phone numbers.
        name: The contact's saved name, resolved through Relations' identity rules.
        limit: The number of previews requested.

    Returns:
        The newest unique matches, or None for an empty archive.
    """
    proof, senders = await _sender_snapshot(owner, assistant=False, recent_first=True)
    if not senders:
        return None
    bound = settings.sms_directory_max_contacts
    rows = senders[:bound]
    book, identities, scope = await _sender_identities(owner, rows, proof)
    _, hashes = await SmsRelationReader._resolve(rows, book, identities, name, numbers=numbers)
    async with _publication_db(proof, scope) as db:
        return await _text_previews(db, owner, hashes, limit=limit, cut=len(senders) > bound)


async def texts_from_lines(
    db: AsyncSession, owner: UUID, numbers: Sequence[str], *, limit: int
) -> LineTexts | None:
    """The latest texts exchanged with these numbers, both ways.

    Args:
        db: A session the caller owns; nothing here waits on the network.
        owner: The account.
        numbers: The person's numbers, written however they were saved.
        limit: How many texts the list holds.

    Returns:
        The texts, newest first, with ``cut`` when the archive holds more senders than the
        directory's bound reads; None when it holds no text at all.

    Raises:
        AuthorizationError: SMS are switched off (``CAPABILITY_DISABLED``), as the SMS page
            refuses them.
        ResourceConflictError: The senders could not be read within their time budget.
        ExternalServiceError: A stored text cannot be read.
    """
    await require_read(db, owner)
    await db.execute(
        select(func.set_config("statement_timeout", str(settings.sms_search_timeout_ms), True))
    )
    bound = settings.sms_directory_max_contacts
    senders = await _sender_rows(db, owner, recent_first=True)
    if not senders:
        return None
    hashes = await _on_lines([(row[0], row[1]) for row in senders[:bound]], numbers)
    return await _text_previews(db, owner, hashes, limit=limit, cut=len(senders) > bound)


async def _text_previews(
    db: AsyncSession, owner: UUID, hashes: list[str], *, limit: int, cut: bool
) -> LineTexts:
    rows = await _latest_messages(db, _messages_from(owner, hashes), limit) if hashes else ()
    texts = [
        LineText(
            id=row.id,
            at=row.received_at,
            body=read_sms_content(row.body_encrypted),
            direction="out" if row.direction == "out" else "in",
        )
        for row in rows
    ]
    return LineTexts(texts=texts, cut=cut)


async def _on_lines(senders: list[tuple[str, str]], numbers: Sequence[str]) -> list[str]:
    """The digests of the senders written on one of the lines, within the identity budget."""
    deadline = perf_counter() + settings.sms_identity_timeout_seconds
    found = []
    for index, (digest, encrypted) in enumerate(senders):
        if perf_counter() > deadline:
            raise ResourceConflictError("sms", detail={"error_code": "QUERY_TOO_BROAD"})
        if index % 16 == 0:
            await asyncio.sleep(0)
        if sent_from_lines(read_sms_content(encrypted), numbers):
            found.append(digest)
    return found
