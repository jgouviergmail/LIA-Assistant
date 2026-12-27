"""One read of the person's mailbox, on PostgreSQL, through the production sessions.

The mailbox is a double (the provider's answers); every row, rule and preference is real SQL,
written by committed accounts so the read's own short sessions see them. What must hold: each
mail of the inbox gets ONE row, due for its sort, its words encrypted; a mail no longer found is
marked left and given back as it was when it returns — never deleted, never analysed twice; the
rows of another mailbox are marked left; LIA's own command e-mail is set aside wordless; a mail
answered already is ready and never sent to a model; a sender the person called noise is never
due, another rule is carried; two runs racing read the mailbox once (a claim), a read taken
over writes nothing; the bounds hold and the mails past them wait; a mail that cannot be read
is left for the next read; and a read that fails touches no row, says why as a code, and gives
its claim back.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import SMS_SEND_CODE_LENGTH
from src.core.exceptions import ConnectorAPIError, ConnectorTokenExpiredError
from src.core.mail_reply_state import ReplyMessage, ReplyState
from src.domains.connectors.act_refusals import PROVIDER_UNAVAILABLE, RECONNECT_REQUIRED
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis import inbox, sync
from src.domains.mail_analysis.models import (
    MailAnalysisItem,
    MailAnalysisPreferences,
    MailAnalysisSenderRule,
)
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.privacy import open_header, sender_digest
from src.domains.mail_analysis.source import MailSource
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailCategory
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from tests.helpers.committed_users import commit_owner
from tests.helpers.lia_own_mail import LIA_MAILBOX, install_lia_addresses

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)
_GMAIL = MailSource(provider=ConnectorType.GOOGLE_GMAIL, binding="a" * 64)
_OUTLOOK = MailSource(provider=ConnectorType.MICROSOFT_OUTLOOK, binding="b" * 64)
_UTC = ZoneInfo("UTC")


def _raw(message_id: str, minutes_ago: int, **overrides: object) -> dict[str, Any]:
    sent = _NOW - timedelta(minutes=minutes_ago)
    values: dict[str, Any] = {
        "id": message_id,
        "threadId": f"thread-{message_id}",
        "from": f'"Sender {message_id}" <{message_id}@example.com>',
        "to": "owner@example.test",
        "subject": f"Subject {message_id}",
        "internalDate": str(int(sent.timestamp() * 1000)),
    }
    values.update(overrides)
    return values


class _Inbox:
    """A mailbox double: its inbox, newest first; reads may fail."""

    def __init__(
        self, mails: Sequence[Mapping[str, Any]], *, failing: frozenset[str] = frozenset()
    ) -> None:
        self.mails = [dict(mail) for mail in mails]
        self.failing = failing
        self.listing_error: Exception | None = None
        self.reads: list[str] = []

    async def list_message_refs(
        self, query: str, *, max_results: int, page_token: str | None = None
    ) -> MessageRefsPage:
        if self.listing_error is not None:
            raise self.listing_error
        start = int(page_token or 0)
        ids = [str(mail["id"]) for mail in self.mails]
        page = ids[start : start + max_results]
        more = start + max_results < len(ids)
        return MessageRefsPage(
            ids=tuple(page), next_page_token=str(start + max_results) if more else None
        )

    async def get_message(
        self,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
        **_: object,
    ) -> dict[str, Any]:
        self.reads.append(message_id)
        if message_id in self.failing:
            raise ConnectorAPIError("google_gmail", 503, "unavailable")
        return next(dict(mail) for mail in self.mails if mail["id"] == message_id)

    async def conversations_of(
        self, messages: Sequence[Mapping[str, Any]], max_messages: int
    ) -> dict[str, Conversation]:
        return {}


async def _owner(engine: AsyncEngine, committed_user_ids: list[UUID], **preferences: Any) -> UUID:
    owner = await commit_owner(engine, committed_user_ids)
    async with AsyncSession(engine) as db:
        db.add(
            MailAnalysisPreferences(
                user_id=owner, enabled=True, since_on=_NOW.date(), **preferences
            )
        )
        await db.commit()
    return owner


async def _rows(engine: AsyncEngine, owner: UUID) -> dict[str, MailAnalysisItem]:
    async with AsyncSession(engine) as db:
        found = await db.scalars(select(MailAnalysisItem).where(MailAnalysisItem.user_id == owner))
        return {row.message_id: row for row in found}


async def _claim(owner: UUID) -> UUID:
    """Claim the person's read, as ``sync_inbox`` does before it opens the mailbox."""
    token = uuid4()
    async with get_db_context() as db:
        claimed = await MailAnalysisPreferencesRepository(db).claim_sync(
            owner, token=token, now=_NOW, stale_before=_NOW - timedelta(minutes=15)
        )
    assert claimed
    return token


async def _read(owner: UUID, inbox: _Inbox, source: MailSource = _GMAIL) -> sync.SyncOutcome:
    token = await _claim(owner)
    return await sync.reconcile(
        owner, inbox, source, token=token, since_on=None, zone=_UTC, now=_NOW
    )


def _open_with(inbox: _Inbox, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``sync_inbox`` open ``inbox`` as the person's Gmail mailbox."""

    @asynccontextmanager
    async def opened(_category: str, _user_id: UUID) -> AsyncIterator[ActiveClient]:
        yield ActiveClient(
            client=inbox, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    monkeypatch.setattr(sync, "open_active_client", opened)
    monkeypatch.setattr(sync, "source_of", lambda _opened: _GMAIL)


@pytest.mark.asyncio
async def test_a_first_read_gives_each_mail_a_row_due_for_its_sort(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m3", 5), _raw("m2", 10), _raw("m1", 15)])

    outcome = await _read(owner, inbox)

    rows = await _rows(async_engine, owner)
    assert outcome.added == 3 and outcome.complete
    assert {row.status for row in rows.values()} == {MailAnalysisStatus.PENDING}
    header = open_header(str(rows["m2"].header_encrypted))
    assert (header.sender_name, header.sender_address, header.subject) == (
        "Sender m2",
        "m2@example.com",
        "Subject m2",
    )
    assert rows["m2"].sender_digest == sender_digest(owner, "M2@Example.com ")
    assert rows["m2"].thread_id == "thread-m2"
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
    assert preferences is not None
    assert (preferences.synced_at, preferences.sync_failures) == (_NOW, 0)


@pytest.mark.asyncio
async def test_a_mail_gone_is_marked_left_and_given_back_as_it_was(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m3", 5), _raw("m2", 10), _raw("m1", 15)])
    await _read(owner, inbox)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(MailAnalysisItem)
            .where(MailAnalysisItem.user_id == owner, MailAnalysisItem.message_id == "m2")
            .values(status=MailAnalysisStatus.READY, analysis_encrypted="analysed")
        )
        await db.commit()

    inbox.mails = [_raw("m4", 1), _raw("m3", 5), _raw("m1", 15)]
    gone = await _read(owner, inbox)
    left = (await _rows(async_engine, owner))["m2"]
    inbox.mails = [_raw("m4", 1), _raw("m3", 5), _raw("m2", 10), _raw("m1", 15)]
    back = await _read(owner, inbox)
    returned = (await _rows(async_engine, owner))["m2"]

    assert (gone.left, gone.added, left.left_at) == (1, 1, _NOW)
    assert back.returned == 1 and back.added == 0
    assert returned.left_at is None
    assert (returned.status, returned.analysis_encrypted) == (MailAnalysisStatus.READY, "analysed")
    assert inbox.reads.count("m2") == 1


@pytest.mark.asyncio
async def test_a_mail_moved_out_while_the_inbox_was_listed_is_not_given_back_by_that_read(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # 2026-12-03: an act tells the analysis at once (`shared/inbox_moves`); a read that listed
    # the inbox just before still holds the mail, and must not undo the act.
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m2", 10), _raw("m1", 15)])
    await _read(owner, inbox)
    moved_out = _NOW + timedelta(seconds=30)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(MailAnalysisItem)
            .where(MailAnalysisItem.user_id == owner, MailAnalysisItem.message_id == "m2")
            .values(left_at=moved_out)
        )
        await db.commit()

    stale = await _read(owner, inbox)  # started at _NOW: its listing predates the act
    kept_out = (await _rows(async_engine, owner))["m2"]
    later = _NOW + timedelta(minutes=5)
    token = await _claim(owner)
    found = await sync.reconcile(
        owner, inbox, _GMAIL, token=token, since_on=None, zone=_UTC, now=later
    )
    back = (await _rows(async_engine, owner))["m2"]

    assert stale.returned == 0 and kept_out.left_at == moved_out
    # A read started after the act that still finds the mail in the inbox gives it back.
    assert found.returned == 1 and back.left_at is None


@pytest.mark.asyncio
async def test_the_rows_of_another_mailbox_are_marked_left(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    await _read(owner, _Inbox([_raw("g1", 5)]), _GMAIL)

    outcome = await _read(owner, _Inbox([_raw("o1", 3)]), _OUTLOOK)

    rows = await _rows(async_engine, owner)
    assert outcome.other_mailboxes == 1
    assert rows["g1"].left_at == _NOW
    assert rows["o1"].left_at is None and rows["o1"].provider is ConnectorType.MICROSOFT_OUTLOOK


@pytest.mark.asyncio
async def test_lia_s_own_command_mail_is_set_aside_wordless(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    command = _raw("c1", 2, subject="A" * SMS_SEND_CODE_LENGTH, cc="")

    await _read(owner, _Inbox([command]))

    row = (await _rows(async_engine, owner))["c1"]
    assert row.status is MailAnalysisStatus.SET_ASIDE
    assert (row.header_encrypted, row.analysis_encrypted) == (None, None)


@pytest.mark.asyncio
async def test_an_e_mail_lia_sent_from_its_own_mailbox_is_set_aside_wordless(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 2026-12-23, § 10: LIA's answer or notification is not mail to sort; the mail
    that arrived beside it is."""
    owner = await _owner(async_engine, committed_user_ids)
    asked = install_lia_addresses(monkeypatch, LIA_MAILBOX)
    own = _raw("l1", 2, **{"from": f"LIA <{LIA_MAILBOX}>"})

    await _read(owner, _Inbox([own, _raw("m1", 3)]))

    rows = await _rows(async_engine, owner)
    assert rows["l1"].status is MailAnalysisStatus.SET_ASIDE
    assert (rows["l1"].header_encrypted, rows["l1"].analysis_encrypted) == (None, None)
    assert rows["m1"].status is MailAnalysisStatus.PENDING
    assert rows["m1"].header_encrypted is not None
    assert asked == [owner]


@pytest.mark.asyncio
async def test_a_mail_answered_already_is_ready_and_never_sent_to_a_model(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    replied = _NOW - timedelta(minutes=1)
    state = ReplyState(
        status="answered",
        message=ReplyMessage(message_id="r1", at=replied),
        observed_at=_NOW,
        valid_until=_NOW + timedelta(minutes=2),
    )

    async def answered(
        _client: object, messages: Sequence[Mapping[str, Any]], **_: object
    ) -> dict[str, ReplyState]:
        return {str(message["id"]): state for message in messages if message["id"] == "m1"}

    monkeypatch.setattr(inbox, "reply_states_of", answered)

    outcome = await _read(owner, _Inbox([_raw("m2", 1), _raw("m1", 5)]))

    rows = await _rows(async_engine, owner)
    assert (outcome.read, outcome.answered) == (2, 1)
    assert (rows["m1"].status, rows["m1"].answered_at) == (MailAnalysisStatus.READY, replied)
    assert (rows["m2"].status, rows["m2"].answered_at) == (MailAnalysisStatus.PENDING, None)


@pytest.mark.asyncio
async def test_a_sender_called_noise_is_never_due_and_another_rule_is_carried(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        for address, category in (
            ("n1@example.com", MailCategory.NOISE),
            ("i1@example.com", MailCategory.IMPORTANT),
        ):
            db.add(
                MailAnalysisSenderRule(
                    user_id=owner,
                    sender_digest=sender_digest(owner, address),
                    sender_encrypted="ciphertext",
                    category=category,
                )
            )
        await db.commit()

    await _read(owner, _Inbox([_raw("n1", 1), _raw("i1", 2), _raw("x1", 3)]))

    rows = await _rows(async_engine, owner)
    assert (rows["n1"].status, rows["n1"].person_category) == (
        MailAnalysisStatus.READY,
        MailCategory.NOISE,
    )
    assert (rows["i1"].status, rows["i1"].person_category) == (
        MailAnalysisStatus.PENDING,
        MailCategory.IMPORTANT,
    )
    assert (rows["x1"].status, rows["x1"].person_category) == (MailAnalysisStatus.PENDING, None)


@pytest.mark.asyncio
async def test_two_runs_racing_read_the_mailbox_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw(f"m{index}", index) for index in range(1, 9)])
    _open_with(inbox, monkeypatch)

    outcomes = await asyncio.gather(
        sync.sync_inbox(owner, now=_NOW), sync.sync_inbox(owner, now=_NOW)
    )

    # One run holds the read; the other tried nothing and wrote nothing.
    read = [outcome for outcome in outcomes if isinstance(outcome, sync.SyncOutcome)]
    assert len(read) == 1 and outcomes.count(None) == 1
    assert len(await _rows(async_engine, owner)) == 8 == read[0].added
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
    assert preferences is not None and preferences.sync_claim_token is None


@pytest.mark.asyncio
async def test_a_read_taken_over_writes_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    stale = await _claim(owner)
    # Another run takes the read over once the first claim has gone stale.
    later = _NOW + timedelta(minutes=20)
    async with get_db_context() as db:
        assert await MailAnalysisPreferencesRepository(db).claim_sync(
            owner, token=uuid4(), now=later, stale_before=later - timedelta(minutes=15)
        )

    with pytest.raises(sync.SyncClaimLost):
        await sync.reconcile(
            owner, _Inbox([_raw("m1", 1)]), _GMAIL, token=stale, since_on=None, zone=_UTC, now=_NOW
        )

    assert await _rows(async_engine, owner) == {}
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
    assert preferences is not None and preferences.synced_at is None


@pytest.mark.asyncio
async def test_the_new_mails_past_one_read_s_bound_wait_for_the_next(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "mail_analysis_new_per_sync", 2)
    inbox = _Inbox([_raw(f"m{index}", index) for index in range(1, 6)])

    reads = [await _read(owner, inbox) for _ in range(3)]

    assert [read.added for read in reads] == [2, 2, 1]
    # The newest first; the next read due at once while mails wait, never at the next poll.
    assert inbox.reads[:2] == ["m1", "m2"]
    assert [read.more_to_read for read in reads] == [True, True, False]
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
        assert preferences is not None and preferences.more_to_read is False


@pytest.mark.asyncio
async def test_a_read_that_read_nothing_it_tried_leaves_the_next_to_the_poll(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "mail_analysis_new_per_sync", 1)
    inbox = _Inbox([_raw("m2", 1), _raw("m1", 5)], failing=frozenset({"m2"}))

    outcome = await _read(owner, inbox)

    # Mails wait past the bound, but this read moved on by none: a mailbox failing on every
    # mail is not read again and again.
    assert (outcome.added, outcome.unreadable, outcome.more_to_read) == (0, 1, False)


@pytest.mark.asyncio
async def test_a_mail_past_the_covered_newest_is_marked_left(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m3", 5), _raw("m2", 10), _raw("m1", 15)])
    await _read(owner, inbox)
    monkeypatch.setattr(settings, "mail_analysis_tracked_max", 2)
    inbox.mails = [_raw("m4", 1), *inbox.mails]

    outcome = await _read(owner, inbox)

    rows = await _rows(async_engine, owner)
    assert not outcome.complete
    assert {message_id for message_id, row in rows.items() if row.left_at is None} == {"m4", "m3"}


@pytest.mark.asyncio
async def test_a_mail_that_cannot_be_read_is_left_for_the_next_read(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m2", 1), _raw("m1", 5)], failing=frozenset({"m1"}))

    first = await _read(owner, inbox)
    inbox.failing = frozenset()
    second = await _read(owner, inbox)

    assert (first.added, first.unreadable) == (1, 1)
    assert (second.added, second.unreadable) == (1, 0)
    assert set(await _rows(async_engine, owner)) == {"m1", "m2"}


@pytest.mark.asyncio
async def test_a_read_that_fails_touches_no_row_and_says_why(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    inbox = _Inbox([_raw("m2", 1), _raw("m1", 5)])
    await _read(owner, inbox)
    inbox.listing_error = ConnectorAPIError("google_gmail", 503, "unavailable")
    _open_with(inbox, monkeypatch)

    outcome = await sync.sync_inbox(owner, now=_NOW + timedelta(minutes=5))

    assert outcome == sync.SyncRefused(code=PROVIDER_UNAVAILABLE)
    rows = await _rows(async_engine, owner)
    assert {row.left_at for row in rows.values()} == {None}
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
    assert preferences is not None
    assert (preferences.sync_failures, preferences.sync_error_code) == (1, PROVIDER_UNAVAILABLE)
    # The failed read gave its claim back: the next one is not held off.
    assert (preferences.synced_at, preferences.sync_claim_token) == (_NOW, None)


@pytest.mark.asyncio
async def test_a_grant_revoked_when_the_mailbox_is_opened_is_a_read_refused_by_its_code(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Measured 2026-11-25 on the development stack: Google answered ``invalid_grant`` to the
    # token refresh, which the client's door raises BEFORE any client exists; the read let it
    # through, the sweep filed a defect with its trace and the read's claim stayed held.
    owner = await _owner(async_engine, committed_user_ids)

    @asynccontextmanager
    async def revoked(_category: str, _user_id: UUID) -> AsyncIterator[ActiveClient]:
        raise ConnectorTokenExpiredError("The refresh token was revoked.", "google_gmail")
        yield  # pragma: no cover - never reached

    monkeypatch.setattr(sync, "open_active_client", revoked)

    outcome = await sync.sync_inbox(owner, now=_NOW)

    assert outcome == sync.SyncRefused(code=RECONNECT_REQUIRED)
    async with AsyncSession(async_engine) as db:
        preferences = await db.get(MailAnalysisPreferences, owner)
    assert preferences is not None
    assert (preferences.sync_failures, preferences.sync_error_code) == (1, RECONNECT_REQUIRED)
    # The refused read gave its claim back: the next one is not held off.
    assert preferences.sync_claim_token is None


@pytest.mark.asyncio
async def test_an_inactive_account_s_mailbox_is_never_opened(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == owner).values(is_active=False))
        await db.commit()
    opened: list[UUID] = []

    @asynccontextmanager
    async def refuse_to_open(_category: str, user_id: UUID) -> AsyncIterator[ActiveClient]:
        opened.append(user_id)
        raise AssertionError("an inactive account's mailbox was opened")
        yield  # pragma: no cover - never reached

    monkeypatch.setattr(sync, "open_active_client", refuse_to_open)

    assert await sync.sync_inbox(owner, now=_NOW) is None
    assert opened == []
