"""The « Source » of a record on PostgreSQL, through the production sessions (``record_sources``).

The mailbox is a double; every row is real SQL. What must hold: a source is kept with what the
MAILBOX says of the mail — never what the page said — and read back for its badge; a reminder
of another account is never named; the way back asks the mailbox that read the mail, by its id
first, then by its ``Message-ID``, and says where the mail is: here, in the trash, gone, in a
mailbox no longer read — or that the mailbox could not tell, never « gone » for that.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.apple_imap import ImapMessageNotFoundError
from src.domains.connectors.models import ConnectorType
from src.domains.reminders.models import Reminder
from src.domains.workbench import record_sources
from src.domains.workbench.errors import NOT_CONNECTED, refuse
from src.domains.workbench.features import WorkbenchTool
from src.domains.workbench.schemas.record_sources import (
    MailMarksRequest,
    MailRef,
    RecordRef,
    RecordSourceRequest,
    RecordSourcesQuery,
)
from src.domains.workbench.source_models import RecordSource, RecordSourceAct, RecordSourceKind
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

RECEIVED = datetime(2026, 11, 24, 18, 30, tzinfo=UTC)


class _Mailbox:
    """The person's mailbox: one mail, moved or gone as a test says."""

    def __init__(self, *, binding: str = "acct-1") -> None:
        self.credentials = SimpleNamespace(account_binding=binding)
        self.held: dict[str, dict[str, Any]] = {"m-1": self._mail("m-1")}
        self.trashed: set[str] = set()
        self.moved_to: str | None = None
        self.failure: Exception | None = None
        self.searched: list[str] = []

    @staticmethod
    def _mail(message_id: str) -> dict[str, Any]:
        return {
            "id": message_id,
            "from": '"Claire Martin" <claire@example.com>',
            "subject": "Dîner chez les Lemaire",
            "internalDate": str(int(RECEIVED.timestamp() * 1000)),
            "rfc_message_id": "<m-1@example.com>",
        }

    async def get_message(self, message_id: str, **_: Any) -> dict[str, Any]:
        if self.failure is not None:
            raise self.failure
        if message_id not in self.held:
            raise ImapMessageNotFoundError("gone")
        return self.held[message_id]

    async def find_by_message_id(self, rfc_message_id: str) -> str | None:
        self.searched.append(rfc_message_id)
        return self.moved_to

    async def in_trash(self, message_id: str) -> bool:
        return message_id in self.trashed


def _install(
    monkeypatch: pytest.MonkeyPatch,
    mailbox: _Mailbox,
    *,
    provider: ConnectorType = ConnectorType.GOOGLE_GMAIL,
    unavailable: Callable[[], None] | None = None,
) -> None:
    @asynccontextmanager
    async def opened(tool: WorkbenchTool, user_id: UUID, **_: Any) -> AsyncIterator[ActiveClient]:
        assert tool is WorkbenchTool.MAIL
        if unavailable is not None:
            unavailable()
        yield ActiveClient(client=mailbox, connector_type=provider, preferred_name=None)

    monkeypatch.setattr(record_sources, "open_tool_client", opened)


def _event(act: RecordSourceAct = RecordSourceAct.CREATED) -> RecordSourceRequest:
    return RecordSourceRequest(
        record=RecordRef(kind=RecordSourceKind.EVENT, container="primary", id="ev-1"),
        act=act,
        message_id="m-1",
    )


async def _kept(engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch) -> UUID:
    _install(monkeypatch, _Mailbox())
    return (await record_sources.record(owner, _event())).id


@pytest.mark.asyncio
async def test_a_source_is_kept_with_what_the_mailbox_says_and_read_for_its_badge(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    _install(monkeypatch, _Mailbox())

    kept = await record_sources.record(owner, _event())
    again = await record_sources.record(owner, _event(RecordSourceAct.MODIFIED))

    assert (kept.sender, kept.subject, kept.received_at) == (
        "Claire Martin",
        "Dîner chez les Lemaire",
        RECEIVED,
    )
    assert again.id == kept.id and again.act is RecordSourceAct.CREATED
    shown = await record_sources.sources_of(
        owner, RecordSourcesQuery(kind=RecordSourceKind.EVENT, container="primary", ids=["ev-1"])
    )
    assert [item.id for item in shown.items] == [kept.id]
    async with AsyncSession(async_engine) as db:
        row = await db.scalar(select(RecordSource).where(RecordSource.id == kept.id))
    assert row is not None
    assert (row.mail_provider, row.mail_rfc_id) == (ConnectorType.GOOGLE_GMAIL, "<m-1@example.com>")
    # The mail's words rest encrypted; the binding is a digest, never the account's name.
    assert row.mail_words_encrypted and "Lemaire" not in row.mail_words_encrypted
    assert len(row.mail_binding) == 64 and row.mail_binding != "acct-1"


@pytest.mark.asyncio
async def test_a_reminder_of_another_account_is_never_named(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    reminder_id = uuid4()
    async with AsyncSession(async_engine) as db:
        theirs = Reminder(
            id=reminder_id,
            user_id=stranger,
            content="Acheter des fleurs",
            original_message="acheter des fleurs",
            recurrence={
                "freq": "once",
                "interval": 1,
                "anchor_date": "2026-12-05",
                "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
            },
            trigger_at=RECEIVED + timedelta(days=10),
            user_timezone="UTC",
        )
        db.add(theirs)
        await db.commit()
    _install(monkeypatch, _Mailbox())

    for named in (str(reminder_id), "not-a-reminder"):
        request = RecordSourceRequest(
            record=RecordRef(kind=RecordSourceKind.REMINDER, id=named),
            act=RecordSourceAct.CREATED,
            message_id="m-1",
        )
        with pytest.raises(BaseAPIException) as refused:
            await record_sources.record(owner, request)
        assert refused.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("trashed", "moved_to", "expected"),
    [
        (False, None, ("here", "m-1")),
        (True, None, ("trash", "m-1")),
    ],
    ids=["here", "in the trash"],
)
async def test_the_mail_found_by_its_id(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    trashed: bool,
    moved_to: str | None,
    expected: tuple[str, str],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source = await _kept(async_engine, owner, monkeypatch)
    mailbox = _Mailbox()
    if trashed:
        mailbox.trashed.add("m-1")
    _install(monkeypatch, mailbox)

    found = await record_sources.way_back(owner, source)

    assert (found.status, found.message_id) == expected
    assert mailbox.searched == []  # its id answered: its header was never searched


@pytest.mark.asyncio
async def test_a_mail_moved_is_found_by_its_message_id_and_one_deleted_is_gone(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source = await _kept(async_engine, owner, monkeypatch)
    mailbox = _Mailbox()
    mailbox.held = {}
    mailbox.moved_to = "m-moved"
    mailbox.trashed.add("m-moved")
    _install(monkeypatch, mailbox)

    moved = await record_sources.way_back(owner, source)
    mailbox.moved_to = None
    deleted = await record_sources.way_back(owner, source)

    assert (moved.status, moved.message_id) == ("trash", "m-moved")
    assert mailbox.searched == ["<m-1@example.com>", "<m-1@example.com>"]
    assert (deleted.status, deleted.message_id) == ("gone", None)


@pytest.mark.asyncio
async def test_another_mailbox_or_none_is_elsewhere_and_a_mute_one_is_unread(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source = await _kept(async_engine, owner, monkeypatch)

    other_account = _Mailbox(binding="acct-2")
    _install(monkeypatch, other_account)
    assert (await record_sources.way_back(owner, source)).status == "elsewhere"
    _install(monkeypatch, _Mailbox(), provider=ConnectorType.MICROSOFT_OUTLOOK)
    assert (await record_sources.way_back(owner, source)).status == "elsewhere"
    _install(monkeypatch, _Mailbox(), unavailable=lambda: refuse(NOT_CONNECTED))
    assert (await record_sources.way_back(owner, source)).status == "elsewhere"

    mute = _Mailbox()
    mute.failure = ConnectionError("down")
    _install(monkeypatch, mute)
    assert (await record_sources.way_back(owner, source)).status == "unread"


@pytest.mark.asyncio
async def test_another_account_s_source_is_never_followed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    source = await _kept(async_engine, owner, monkeypatch)

    with pytest.raises(BaseAPIException) as refused:
        await record_sources.way_back(stranger, source)
    assert refused.value.status_code == 404
    with pytest.raises(BaseAPIException):
        await record_sources.way_back(owner, uuid4())


def _made(kind: RecordSourceKind, record_id: str, message_id: str = "m-1", **extra: Any) -> Any:
    return RecordSourceRequest(
        record=RecordRef(
            kind=kind,
            container="" if kind is RecordSourceKind.REMINDER else "list-or-calendar",
            id=record_id,
        ),
        act=extra.get("act", RecordSourceAct.CREATED),
        message_id=message_id,
    )


async def _reminder(engine: AsyncEngine, owner: UUID) -> UUID:
    reminder_id = uuid4()
    async with AsyncSession(engine) as db:
        db.add(
            Reminder(
                id=reminder_id,
                user_id=owner,
                content="Relancer Claire",
                original_message="relancer claire",
                recurrence={
                    "freq": "once",
                    "interval": 1,
                    "anchor_date": "2026-12-05",
                    "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
                },
                trigger_at=RECEIVED + timedelta(days=10),
                user_timezone="UTC",
            )
        )
        await db.commit()
    return reminder_id


def _marks_request(*rows: tuple[str, str | None]) -> Any:
    return MailMarksRequest(messages=[MailRef(id=row_id, rfc_id=rfc) for row_id, rfc in rows])


@pytest.mark.asyncio
async def test_a_page_of_mails_is_told_each_kind_created_from_each_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two tasks and an event made from one mail mark it ONE task and ONE event, the event
    first; a record only CHANGED from a mail marks nothing; a mail nothing came from is absent."""
    owner = await commit_owner(async_engine, committed_user_ids)
    mailbox = _Mailbox()
    mailbox.held["m-2"] = {**mailbox._mail("m-2"), "rfc_message_id": "<m-2@example.com>"}
    _install(monkeypatch, mailbox)
    for request in (
        _made(RecordSourceKind.TASK, "task-1"),
        _made(RecordSourceKind.TASK, "task-2"),
        _made(RecordSourceKind.EVENT, "ev-1"),
        _made(RecordSourceKind.EVENT, "ev-2", "m-2", act=RecordSourceAct.MODIFIED),
    ):
        await record_sources.record(owner, request)

    marks = await record_sources.mail_marks(
        owner, _marks_request(("m-1", "<m-1@example.com>"), ("m-2", None), ("m-3", None))
    )

    assert [(mark.id, mark.kinds) for mark in marks.items] == [
        ("m-1", [RecordSourceKind.EVENT, RecordSourceKind.TASK])
    ]


@pytest.mark.asyncio
async def test_a_mail_a_move_renamed_is_met_by_its_message_id(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Graph and IMAP rename a mail they move: its row names it anew, its header does not."""
    owner = await commit_owner(async_engine, committed_user_ids)
    _install(monkeypatch, _Mailbox())
    await record_sources.record(owner, _made(RecordSourceKind.TASK, "task-1"))

    marks = await record_sources.mail_marks(
        owner, _marks_request(("m-moved", "<m-1@example.com>"), ("m-other", "<other@x>"))
    )

    assert [(mark.id, mark.kinds) for mark in marks.items] == [("m-moved", [RecordSourceKind.TASK])]


@pytest.mark.asyncio
async def test_another_mailbox_s_mail_with_the_same_id_is_never_marked(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    _install(monkeypatch, _Mailbox())
    await record_sources.record(owner, _made(RecordSourceKind.EVENT, "ev-1"))
    asked = _marks_request(("m-1", "<m-1@example.com>"))

    _install(monkeypatch, _Mailbox(binding="acct-2"))
    assert (await record_sources.mail_marks(owner, asked)).items == []
    _install(monkeypatch, _Mailbox(), provider=ConnectorType.MICROSOFT_OUTLOOK)
    assert (await record_sources.mail_marks(owner, asked)).items == []
    _install(monkeypatch, _Mailbox())
    assert (await record_sources.mail_marks(stranger, asked)).items == []


@pytest.mark.asyncio
async def test_a_reminder_s_mark_leaves_with_the_reminder(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    reminder_id = await _reminder(async_engine, owner)
    _install(monkeypatch, _Mailbox())
    await record_sources.record(owner, _made(RecordSourceKind.REMINDER, str(reminder_id)))
    asked = _marks_request(("m-1", None))

    assert [mark.kinds for mark in (await record_sources.mail_marks(owner, asked)).items] == [
        [RecordSourceKind.REMINDER]
    ]
    async with AsyncSession(async_engine) as db:
        reminder = await db.get(Reminder, reminder_id)
        assert reminder is not None
        await db.delete(reminder)
        await db.commit()

    assert (await record_sources.mail_marks(owner, asked)).items == []
