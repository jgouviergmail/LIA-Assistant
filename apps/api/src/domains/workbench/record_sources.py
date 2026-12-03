"""Where a record of the Tools came from: the mail it was created or changed from (the « Source »
badge, 2026-11-25). The person's own hands (ADR-369): no model, no register row.

- RECORDED when the person saves a form a mail opened (:func:`record`): the server reads the
  mail's headers itself, through the mail tool's door — the facts are the mailbox's, never the
  page's — and writes ONE row (``record_sources_repository``). A mail that cannot be read is
  refused like any read of the Tools; the record, already saved, stands, and the page says the
  source was not kept.
- READ for the badges of what a screen shows (:func:`sources_of`): one kind, one container, its
  ids; who wrote the mail and its subject are opened for the badge alone.
- READ the other way round for the marks of a page of mails (:func:`mail_marks`, 2026-12-02):
  which kinds were created from each, the mailbox read now naming the rows.
- FOLLOWED back (:func:`way_back`): the mailbox that read the mail is the one asked — another
  account or provider reading mail now is ``elsewhere``, never another mailbox's mail; its id
  first (a Gmail id never changes, a trashed one still answers), then its ``Message-ID`` (a
  Graph id changes on a move, an IMAP UID names one folder); a mail found nowhere is ``gone``; a
  mailbox that cannot tell now is ``unread``, never « gone ».
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.constants import (
    WORKBENCH_RECORD_SOURCE_SENDER_MAX_CHARS,
    WORKBENCH_RECORD_SOURCE_SUBJECT_MAX_CHARS,
)
from src.core.content_source import content_source_binding
from src.core.exceptions import BaseAPIException, raise_not_found_or_unauthorized
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.connectors.act_refusals import ITEM_GONE
from src.domains.connectors.clients.message_id_header import plain_message_id
from src.domains.connectors.clients.protocols import EmailClientProtocol
from src.domains.workbench.calls import provider_call
from src.domains.workbench.clients import open_tool_client
from src.domains.workbench.errors import NOT_CONNECTED, refusal_code_of
from src.domains.workbench.features import WorkbenchTool
from src.domains.workbench.mail_projection import first_address, received_at
from src.domains.workbench.record_sources_repository import (
    MailFacts,
    RecordKey,
    RecordSourceRepository,
)
from src.domains.workbench.schemas.record_sources import (
    MailMark,
    MailMarks,
    MailMarksRequest,
    MailWayBack,
    RecordSourceOut,
    RecordSourceRequest,
    RecordSources,
    RecordSourcesQuery,
    WayBackStatus,
)
from src.domains.workbench.source_models import RecordSource, RecordSourceKind
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

_TOOL = WorkbenchTool.MAIL
#: What a refusal of the way back says of the mail: no mailbox read now is « elsewhere », a mail
#: gone between two reads « gone »; any other refusal means the mailbox could not tell now.
_REFUSED: Final[dict[str, WayBackStatus]] = {NOT_CONNECTED: "elsewhere", ITEM_GONE: "gone"}
#: The order a mail's marks are drawn in, each kind once.
_MARK_ORDER: Final[tuple[RecordSourceKind, ...]] = (
    RecordSourceKind.EVENT,
    RecordSourceKind.TASK,
    RecordSourceKind.REMINDER,
)


class MailWords(BaseModel):
    """What a badge says of the mail, a third party's words: sealed in its row."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sender: str = Field(description="Who wrote it: a name, else an address; may be empty.")
    subject: str = Field(description="Its subject; may be empty.")


_NO_WORDS = MailWords(sender="", subject="")


def _words(raw: Mapping[str, Any]) -> MailWords:
    who = first_address(raw.get("from"))
    sender = (who.name or who.address) if who else ""
    return MailWords(
        sender=sender[:WORKBENCH_RECORD_SOURCE_SENDER_MAX_CHARS],
        subject=str(raw.get("subject") or "")[:WORKBENCH_RECORD_SOURCE_SUBJECT_MAX_CHARS],
    )


def _opened_words(sealed: str | None) -> MailWords:
    """The words a row holds; none when it holds none or cannot be read back (said, a fact)."""
    if not sealed:
        return _NO_WORDS
    try:
        return MailWords.model_validate_json(decrypt_data(sealed))
    except (ValueError, ValidationError) as failure:
        logger.warning("workbench_record_source_unreadable", error_type=type(failure).__name__)
        return _NO_WORDS


def _out(row: RecordSource) -> RecordSourceOut:
    words = _opened_words(row.mail_words_encrypted)
    return RecordSourceOut(
        id=row.id,
        record_id=row.record_id,
        act=row.act,
        sender=words.sender,
        subject=words.subject,
        received_at=row.mail_received_at,
        recorded_at=row.updated_at,
    )


def _reminder_id(key: RecordKey) -> UUID:
    try:
        return UUID(key.record_id)
    except ValueError:
        raise_not_found_or_unauthorized("reminder")


async def _read_mail(user_id: UUID, message_id: str) -> MailFacts:
    """The mail a form opened on, its headers read through the mail tool's door."""
    async with open_tool_client(_TOOL, user_id) as opened:
        client: EmailClientProtocol = opened.client
        async with provider_call(_TOOL, "record_source", act=False):
            raw = await client.get_message(message_id, format="metadata", use_cache=False)
        return MailFacts(
            provider=opened.connector_type,
            binding=content_source_binding(opened.client),
            message_id=str(raw.get("id") or message_id),
            rfc_id=plain_message_id(str(raw.get("rfc_message_id") or "")),
            received_at=received_at(raw.get("internalDate")),
            words_encrypted=encrypt_data(_words(raw).model_dump_json()),
        )


async def record(user_id: UUID, request: RecordSourceRequest) -> RecordSourceOut:
    """Keep that a record the person just saved came from a mail.

    Args:
        user_id: The account.
        request: The record saved, the act, the mail its form opened on.

    Returns:
        The source as its badge says it (« created » stays so after a change from that mail).

    Raises:
        BaseAPIException: The reminder is not the account's (404), or the mail could not be
            read — the Tools' refusal of that read.
    """
    record_ref = request.record
    reminded = record_ref.kind is RecordSourceKind.REMINDER
    # A reminder is LIA's own row: it has no container, whatever the page sent.
    key = RecordKey(record_ref.kind, "" if reminded else record_ref.container, record_ref.id)
    if reminded:
        reminder = _reminder_id(key)
        async with get_db_context() as db:
            if not await RecordSourceRepository(db).reminder_is_theirs(user_id, reminder):
                raise_not_found_or_unauthorized("reminder", reminder)
    facts = await _read_mail(user_id, request.message_id)
    async with get_db_context() as db:
        row = await RecordSourceRepository(db).record(
            user_id, key, request.act, facts, now=datetime.now(UTC)
        )
        kept = _out(row)
    # Facts only (ADR-317): never a subject, a sender or an id.
    logger.info("workbench_record_source_kept", kind=key.kind.value, act=kept.act.value)
    return kept


async def sources_of(user_id: UUID, query: RecordSourcesQuery) -> RecordSources:
    """The sources of the records a screen shows (see the module)."""
    async with get_db_context() as db:
        rows = await RecordSourceRepository(db).of_records(
            user_id, query.kind, query.container, query.ids
        )
    return RecordSources(items=[_out(row) for row in rows])


async def mail_marks(user_id: UUID, request: MailMarksRequest) -> MailMarks:
    """What was created from the mails a page shows (owner, 2026-12-02).

    The mailbox read now names the rows (never another account's or provider's mail with the
    same id); a mail is met by its id, or by its ``Message-ID`` where a move renamed it. Each
    kind is said once whatever the records made of it, in one order: events, tasks, reminders.
    A reminder deleted takes its source with it; an event or a task deleted at its provider
    is not known here, and its mark stays: it says what was made from the mail.

    Args:
        user_id: The account.
        request: The rows of the page, each with its ``Message-ID`` when read.

    Returns:
        The marks of the rows something was created from.

    Raises:
        BaseAPIException: The mailbox cannot be opened (the Tools' refusal).
    """
    async with open_tool_client(_TOOL, user_id) as opened:
        mailbox = (opened.connector_type, content_source_binding(opened.client))
    asked = [(ref.id, plain_message_id(ref.rfc_id)) for ref in request.messages]
    async with get_db_context() as db:
        rows = await RecordSourceRepository(db).made_from_mails(
            user_id,
            mailbox,
            [message_id for message_id, _ in asked],
            [rfc_id for _, rfc_id in asked if rfc_id is not None],
        )
    by_id: dict[str, set[RecordSourceKind]] = {}
    by_rfc: dict[str, set[RecordSourceKind]] = {}
    for message_id, rfc_id, kind in rows:
        by_id.setdefault(message_id, set()).add(kind)
        if rfc_id is not None:
            by_rfc.setdefault(rfc_id, set()).add(kind)
    items: list[MailMark] = []
    for message_id, rfc_id in asked:
        made = by_id.get(message_id, set()) | (by_rfc.get(rfc_id, set()) if rfc_id else set())
        if made:
            items.append(MailMark(id=message_id, kinds=[k for k in _MARK_ORDER if k in made]))
    return MailMarks(items=items)


async def _current_id(client: EmailClientProtocol, source: RecordSource) -> str | None:
    """The id the mail has now in its mailbox; None when it is found nowhere.

    Raises:
        BaseAPIException: The mailbox could not tell (any refusal but « gone »).
    """
    try:
        async with provider_call(_TOOL, "way_back", act=False):
            raw = await client.get_message(
                source.mail_message_id, format="metadata", use_cache=False
            )
        return str(raw.get("id") or source.mail_message_id)
    except BaseAPIException as refusal:
        if refusal_code_of(refusal) != ITEM_GONE:
            raise
    if source.mail_rfc_id is None:
        return None
    async with provider_call(_TOOL, "way_back_header", act=False):
        return await client.find_by_message_id(source.mail_rfc_id)


async def _follow(client: EmailClientProtocol, source: RecordSource) -> MailWayBack:
    found = await _current_id(client, source)
    if found is None:
        return MailWayBack(status="gone")
    async with provider_call(_TOOL, "way_back_place", act=False):
        trashed = await client.in_trash(found)
    return MailWayBack(status="trash" if trashed else "here", message_id=found)


async def way_back(user_id: UUID, source_id: UUID) -> MailWayBack:
    """Where the mail a record came from is now (see the module).

    Args:
        user_id: The account.
        source_id: One of its sources.

    Returns:
        Where the mail was found, or why it was not.

    Raises:
        BaseAPIException: The source is not the account's (404, its existence hidden).
    """
    async with get_db_context() as db:
        source = await RecordSourceRepository(db).owned(user_id, source_id)
    if source is None:
        raise_not_found_or_unauthorized("record_source", source_id)
    try:
        async with open_tool_client(_TOOL, user_id) as opened:
            reads = (opened.connector_type, content_source_binding(opened.client))
            if reads != (source.mail_provider, source.mail_binding):
                answer = MailWayBack(status="elsewhere")
            else:
                answer = await _follow(opened.client, source)
    except BaseAPIException as refusal:
        code = refusal_code_of(refusal)
        if code is None:
            raise
        answer = MailWayBack(status=_REFUSED.get(code, "unread"))
    logger.info("workbench_record_source_followed", status=answer.status)
    return answer


__all__ = ["MailWords", "mail_marks", "record", "sources_of", "way_back"]
