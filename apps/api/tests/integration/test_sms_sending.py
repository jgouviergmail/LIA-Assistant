"""The one sending door, on real PostgreSQL, with the person's mailbox as the only double.

Spec 2026-11-18, § 5.4: a submission is claimed whole (caps and budget for all its recipients),
each recipient's attempt is committed BEFORE its e-mail leaves, the outcome is settled from what
the provider answered, a replayed key sends nothing, a retry re-claims only what certainly never
left, and every refusal happens before anything is claimed.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import (
    EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
    SMS_SEND_HAND_OFF_BOUND_SECONDS,
)
from src.core.exceptions import (
    AuthorizationError,
    BaseAPIException,
    ConnectorAPIError,
    ResourceConflictError,
    ResourceNotFoundError,
    StructuredValidationError,
)
from src.core.security.utils import decrypt_data
from src.domains.relations.debrief.models import DebriefState, RelationDebrief
from src.domains.sms.ingestion import SmsIngestionService
from src.domains.sms.models import SmsMessage
from src.domains.sms.sending import retry_sms, send_sms
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import SmsSendRequest
from src.domains.sms.sending_settings import activate_sending, deactivate_sending, reveal_code
from src.domains.sms.sending_transport import Mailbox
from src.domains.users.models import User
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_ingestion import authority, message

pytestmark = pytest.mark.integration

_ADDRESS = "owner@example.org"
_ALICE, _BOB, _CARL = "+33612345678", "+33698765432", "+33611223344"


@dataclass
class _Mailbox:
    """The person's own mailbox: states an address, takes each command e-mail, fails as told."""

    engine: AsyncEngine
    owner: UUID
    address: str | None = _ADDRESS
    failures: list[BaseException | None] = field(default_factory=list)
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    committed: list[Counter[str]] = field(default_factory=list)

    async def get_own_address(self) -> str | None:
        return self.address

    async def send_email(self, to: str, subject: str, body: str, **kwargs: Any) -> dict[str, str]:
        assert kwargs == {"is_html": False, "single_attempt": True}
        async with AsyncSession(self.engine) as probe:
            states = await probe.scalars(
                select(SmsOutgoing.state).where(SmsOutgoing.user_id == self.owner)
            )
            self.committed.append(Counter(states))
        self.sent.append((to, subject, body))
        failure = self.failures.pop(0) if self.failures else None
        if failure is not None:
            raise failure
        return {"id": f"m{len(self.sent)}"}


@pytest.fixture
def mailbox(
    async_engine: AsyncEngine, committed_actor: UUID, monkeypatch: pytest.MonkeyPatch
) -> Iterator[_Mailbox]:
    box = _Mailbox(async_engine, committed_actor)

    @asynccontextmanager
    async def door(owner: UUID) -> AsyncIterator[Mailbox]:
        assert owner == committed_actor
        address = box.address
        yield Mailbox("ready" if address else "no_address", "google", address, box)

    monkeypatch.setattr("src.domains.sms.sending.open_mailbox", door)
    monkeypatch.setattr("src.domains.sms.sending_settings.open_mailbox", door)
    yield box


@pytest_asyncio.fixture
async def activated(mailbox: _Mailbox, committed_actor: UUID) -> str:
    """Sending activated by the person; the code the iPhone checks."""
    await activate_sending(committed_actor)
    return (await reveal_code(committed_actor)).code


def _detail(error: BaseAPIException) -> dict[str, object]:
    """A structured refusal's facts (its detail is a mapping on these doors)."""
    detail: object = error.detail
    assert isinstance(detail, dict)
    return detail


def _said(error: BaseAPIException, key: str) -> object:
    """One fact of a structured refusal."""
    return _detail(error).get(key)


def _request(*recipients: str, body: str = "On se voit à 18 h ?", **extra: Any) -> SmsSendRequest:
    return SmsSendRequest(
        recipients=recipients, body=body, idempotency_key=extra.pop("key", uuid4()), **extra
    )


async def _rows(engine: AsyncEngine, owner: UUID) -> list[tuple[SmsOutgoing, SmsMessage]]:
    async with AsyncSession(engine) as db:
        found = await db.execute(
            select(SmsOutgoing, SmsMessage)
            .join(SmsMessage, SmsMessage.id == SmsOutgoing.message_id)
            .where(SmsOutgoing.user_id == owner)
            .order_by(SmsMessage.received_at, SmsOutgoing.created_at)
        )
        return [(outgoing, sent) for outgoing, sent in found.all()]


async def _count_out(engine: AsyncEngine, owner: UUID) -> int:
    async with AsyncSession(engine) as db:
        return (
            await db.scalar(
                select(func.count())
                .select_from(SmsMessage)
                .where(SmsMessage.user_id == owner, SmsMessage.direction == "out")
            )
            or 0
        )


class TestOneSubmission:
    async def test_a_group_is_claimed_whole_and_each_recipient_gets_its_own_email(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        result = await send_sms(
            committed_actor, _request(_ALICE, "06 98 76 54 32", _CARL), author="person"
        )

        assert [item.state for item in result.outcomes] == ["emailed"] * 3
        assert [item.line for item in result.outcomes] == [_ALICE, _BOB, _CARL]
        assert mailbox.sent == [
            (_ADDRESS, activated, f"{line}\nOn se voit à 18 h ?") for line in (_ALICE, _BOB, _CARL)
        ]
        # Each attempt was committed before its e-mail left; the rest waited, claimed.
        assert mailbox.committed == [
            Counter({"sending": 1, "queued": 2}),
            Counter({"emailed": 1, "sending": 1, "queued": 1}),
            Counter({"emailed": 2, "sending": 1}),
        ]
        rows = await _rows(async_engine, committed_actor)
        assert {outgoing.submission_id for outgoing, _ in rows} == {result.submission_id}
        for outgoing, sent in rows:
            assert (sent.direction, sent.origin, sent.receipt_id) == ("out", "lia", None)
            assert decrypt_data(sent.body_encrypted) == "On se voit à 18 h ?"
            assert (outgoing.state, outgoing.attempts, outgoing.author) == ("emailed", 1, "person")
            assert outgoing.settled_at is not None and outgoing.error_code is None

    async def test_a_double_click_sends_once(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        request = _request(_ALICE, _BOB)
        first = await send_sms(committed_actor, request, author="person")
        # The replay is answered from the record, before any mailbox is opened: a mailbox
        # that went silent meanwhile does not turn « already done » into a refusal.
        mailbox.address = None
        again = await send_sms(committed_actor, request, author="person")

        assert again == first
        assert len(mailbox.sent) == 2
        assert await _count_out(async_engine, committed_actor) == 2

    async def test_a_key_reused_for_another_text_is_refused_and_sends_nothing(
        self, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        key = uuid4()
        await send_sms(committed_actor, _request(_ALICE, key=key), author="person")
        with pytest.raises(ResourceConflictError) as refused:
            await send_sms(
                committed_actor, _request(_ALICE, body="Autre", key=key), author="person"
            )
        assert _detail(refused.value) == {"error_code": "SMS_SUBMISSION_REUSED"}
        assert len(mailbox.sent) == 1

    async def test_each_outcome_is_what_the_provider_answered(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        request = httpx.Request("POST", "https://provider.example/send")
        mailbox.failures = [
            None,
            ConnectorAPIError(connector_type="google_gmail", status_code=400, detail="refused"),
            httpx.ReadTimeout("lost", request=request),
        ]
        result = await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="assistant")

        assert [(item.state, item.error_code) for item in result.outcomes] == [
            ("emailed", None),
            ("failed", "provider_refused"),
            ("unknown", "outcome_unknown"),
        ]
        stored = [
            (outgoing.state, outgoing.author)
            for outgoing, _ in await _rows(async_engine, committed_actor)
        ]
        assert sorted(stored) == sorted(
            [("emailed", "assistant"), ("failed", "assistant"), ("unknown", "assistant")]
        )


class TestRefusedBeforeAnyClaim:
    @pytest.mark.parametrize(
        ("cap", "code"),
        [
            ("sms_send_max_per_minute", "SMS_SEND_MINUTE_CAP"),
            ("sms_send_max_per_day", "SMS_SEND_DAY_CAP"),
        ],
        ids=["minute", "day"],
    )
    async def test_a_cap_refuses_the_whole_group(
        self,
        async_engine: AsyncEngine,
        committed_actor: UUID,
        mailbox: _Mailbox,
        activated: str,
        monkeypatch: pytest.MonkeyPatch,
        cap: str,
        code: str,
    ) -> None:
        await send_sms(committed_actor, _request(_ALICE), author="person")
        monkeypatch.setattr(settings, cap, 2)

        with pytest.raises(ResourceConflictError) as refused:
            await send_sms(committed_actor, _request(_BOB, _CARL), author="person")

        assert _detail(refused.value) == {"error_code": code, "cap": 2}
        assert await _count_out(async_engine, committed_actor) == 1
        assert len(mailbox.sent) == 1

    async def test_the_archive_budget_holds_the_whole_group(
        self,
        async_engine: AsyncEngine,
        committed_actor: UUID,
        mailbox: _Mailbox,
        activated: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "sms_archive_max_logical_bytes", 64)
        with pytest.raises(ResourceConflictError) as refused:
            await send_sms(committed_actor, _request(_ALICE, _BOB), author="person")
        assert _detail(refused.value) == {"error_code": "STORAGE_FULL"}
        assert await _count_out(async_engine, committed_actor) == 0 and mailbox.sent == []

    async def test_deactivated_sending_refuses(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        await deactivate_sending(committed_actor)
        with pytest.raises(AuthorizationError) as refused:
            await send_sms(committed_actor, _request(_ALICE), author="person")
        assert _detail(refused.value) == {"error_code": "SMS_SENDING_DISABLED"}
        assert await _count_out(async_engine, committed_actor) == 0 and mailbox.sent == []

    async def test_a_mailbox_the_iphone_does_not_watch_refuses(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        mailbox.address = "someone.else@example.org"
        with pytest.raises(ResourceConflictError) as refused:
            await send_sms(committed_actor, _request(_ALICE), author="person")
        assert _detail(refused.value) == {"error_code": "DESTINATION_CHANGED"}
        assert await _count_out(async_engine, committed_actor) == 0 and mailbox.sent == []

    async def test_a_mailbox_stating_no_address_refuses(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        mailbox.address = None
        with pytest.raises(ResourceConflictError) as refused:
            await send_sms(committed_actor, _request(_ALICE), author="person")
        assert _detail(refused.value) == {"error_code": "MAIL_CONNECTOR_NO_ADDRESS"}
        assert await _count_out(async_engine, committed_actor) == 0

    async def test_the_operator_switch_refuses(
        self,
        async_engine: AsyncEngine,
        committed_actor: UUID,
        mailbox: _Mailbox,
        activated: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "sms_sending_enabled", False)
        with pytest.raises(AuthorizationError) as refused:
            await send_sms(committed_actor, _request(_ALICE), author="person")
        assert _said(refused.value, "error_code") == "CAPABILITY_DISABLED"
        assert await _count_out(async_engine, committed_actor) == 0 and mailbox.sent == []

    async def test_a_text_holding_a_code_is_sent_from_the_phone_instead(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        with pytest.raises(StructuredValidationError) as refused:
            await send_sms(
                committed_actor,
                _request(_ALICE, body="Ton code de vérification est 482913"),
                author="person",
            )
        assert _said(refused.value, "type") == "sms_text_sensitive"
        assert await _count_out(async_engine, committed_actor) == 0 and mailbox.sent == []


class TestAnswers:
    @pytest_asyncio.fixture
    async def received(self, async_engine: AsyncEngine, committed_actor: UUID) -> UUID:
        """One SMS received from Alice, archived through the real ingestion door."""
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            actor = await db.get(User, committed_actor)
            assert actor is not None
            principal = await authority(db, actor)
            await SmsIngestionService(db).ingest(
                principal, [message(sender=_ALICE, body="Tu viens ce soir ?")]
            )
            found = await db.scalar(
                select(SmsMessage.id).where(
                    SmsMessage.user_id == committed_actor, SmsMessage.direction == "in"
                )
            )
        assert found is not None
        return found

    async def test_an_answer_goes_to_the_line_that_texted(
        self,
        async_engine: AsyncEngine,
        committed_actor: UUID,
        received: UUID,
        mailbox: _Mailbox,
        activated: str,
    ) -> None:
        result = await send_sms(
            committed_actor, _request("06 12 34 56 78", in_reply_to=received), author="person"
        )
        assert [item.line for item in result.outcomes] == [_ALICE]
        [(outgoing, _)] = await _rows(async_engine, committed_actor)
        assert outgoing.in_reply_to_id == received

    async def test_an_answer_to_another_line_is_refused(
        self, committed_actor: UUID, received: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        with pytest.raises(StructuredValidationError) as refused:
            await send_sms(committed_actor, _request(_BOB, in_reply_to=received), author="person")
        assert _said(refused.value, "type") == "sms_reply_line_mismatch"
        assert mailbox.sent == []

    async def test_only_a_received_sms_can_be_answered(
        self, committed_actor: UUID, received: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        sent = await send_sms(committed_actor, _request(_ALICE), author="person")
        with pytest.raises(ResourceNotFoundError):
            await send_sms(
                committed_actor,
                _request(_ALICE, in_reply_to=sent.outcomes[0].message_id),
                author="person",
            )
        with pytest.raises(ResourceNotFoundError):
            await send_sms(committed_actor, _request(_ALICE, in_reply_to=uuid4()), author="person")


class TestRetries:
    async def test_only_what_certainly_never_left_is_handed_over_again(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        request = httpx.Request("POST", "https://provider.example/send")
        mailbox.failures = [
            None,
            ConnectorAPIError(connector_type="google_gmail", status_code=503, detail="down"),
            httpx.ReadTimeout("lost", request=request),
        ]
        emailed, failed, unknown = (
            await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="person")
        ).outcomes

        retried = await retry_sms(committed_actor, failed.message_id)

        assert (retried.state, retried.line) == ("emailed", _BOB)
        assert mailbox.sent[-1][2].startswith(f"{_BOB}\n")
        for kept in (unknown, emailed):
            with pytest.raises(ResourceConflictError) as refused:
                await retry_sms(committed_actor, kept.message_id)
            assert _said(refused.value, "error_code") == "SMS_NOT_RETRYABLE"
        attempts = {
            sent.id: outgoing.attempts
            for outgoing, sent in await _rows(async_engine, committed_actor)
        }
        assert attempts[failed.message_id] == 2 and attempts[unknown.message_id] == 1
        assert len(mailbox.sent) == 4

    async def test_a_cancelled_group_leaves_the_rest_claimed_then_retryable(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        mailbox.failures = [None, asyncio.CancelledError()]
        with pytest.raises(asyncio.CancelledError):
            await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="person")

        rows = await _rows(async_engine, committed_actor)
        by_line = {decrypt_data(sent.sender_encrypted): outgoing for outgoing, sent in rows}
        assert {line: row.state for line, row in by_line.items()} == {
            _ALICE: "emailed",
            _BOB: "unknown",
            _CARL: "queued",
        }
        never_attempted = by_line[_CARL]
        with pytest.raises(ResourceConflictError):
            await retry_sms(committed_actor, never_attempted.message_id)

        # Once the claim has waited longer than every recipient ahead of it could take, it
        # reads « not handed over », and a retry hands it over.
        stale = datetime.now(UTC) - timedelta(
            seconds=SMS_SEND_HAND_OFF_BOUND_SECONDS * settings.sms_send_max_recipients + 1
        )
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(SmsOutgoing)
                .where(SmsOutgoing.id == never_attempted.id)
                .values(updated_at=stale)
            )
            await db.commit()
        retried = await retry_sms(committed_actor, never_attempted.message_id)
        assert (retried.state, retried.line) == ("emailed", _CARL)


async def test_a_sent_sms_drops_the_debriefs_that_read_the_sms(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    async with AsyncSession(async_engine) as db:
        db.add(
            RelationDebrief(
                user_id=committed_actor,
                name_key="alice",
                display_name="Alice",
                generated_for=datetime.now(UTC).date(),
                generated_at=datetime.now(UTC),
                language="fr",
                scope_digest="s" * 64,
                evidence_digest="e" * 64,
                sections_used=["sms"],
                unavailable=[],
                body={"version": 1},
                state=DebriefState.READY,
            )
        )
        await db.commit()

    await send_sms(committed_actor, _request(_ALICE), author="person")

    async with AsyncSession(async_engine) as db:
        debrief = await db.scalar(
            select(RelationDebrief).where(RelationDebrief.user_id == committed_actor)
        )
    assert debrief is not None and (debrief.body, debrief.evidence_digest) == (None, None)


async def test_a_settle_names_its_attempt_and_never_closes_another(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    """Two actors on one row: a late settle of an attempt the row no longer holds is a no-op."""
    from src.domains.sms import sending
    from src.domains.sms.sending_transport import HandOff

    mailbox.failures = [None, asyncio.CancelledError()]
    with pytest.raises(asyncio.CancelledError):
        await send_sms(committed_actor, _request(_ALICE, _BOB), author="person")
    [row] = [
        outgoing
        for outgoing, sent in await _rows(async_engine, committed_actor)
        if outgoing.state == "unknown"
    ]
    async with AsyncSession(async_engine) as db:
        await db.execute(update(SmsOutgoing).where(SmsOutgoing.id == row.id).values(state="queued"))
        await db.commit()
    first = await sending._mark(committed_actor, row.message_id)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(SmsOutgoing).where(SmsOutgoing.id == row.id).values(state="queued"))
        await db.commit()
    second = await sending._mark(committed_actor, row.message_id)
    assert first is not None and second is not None and first != second

    await sending._settle(committed_actor, row.message_id, first, HandOff("failed", "late"))
    async with AsyncSession(async_engine) as db:
        held = await db.get(SmsOutgoing, row.id)
        assert held is not None and (held.state, held.attempt_token) == ("sending", second)

    await sending._settle(committed_actor, row.message_id, second, HandOff("emailed"))
    async with AsyncSession(async_engine) as db:
        settled = await db.get(SmsOutgoing, row.id)
        assert settled is not None and (settled.state, settled.error_code) == ("emailed", None)


async def test_every_page_tells_a_sent_sms_by_its_hand_off(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    """The conversation shows each sent SMS with what became of it, never « sent »."""
    from src.domains.sms.display_reads import SmsDisplayReader
    from src.domains.sms.display_schemas import SmsDisplayQuery
    from src.domains.sms.read_schemas import SmsQuery
    from src.domains.sms.reads import SmsReadService

    request = httpx.Request("POST", "https://provider.example/send")
    mailbox.failures = [None, httpx.ConnectError("never left", request=request)]
    emailed, failed = (
        await send_sms(committed_actor, _request(_ALICE, _BOB), author="assistant")
    ).outcomes
    expected = {
        emailed.message_id: ("emailed", None),
        failed.message_id: ("failed", "provider_unavailable"),
    }

    async with AsyncSession(async_engine) as db:
        listed = await SmsReadService(db).list(
            committed_actor, SmsQuery(), assistant=False, direction="conversation"
        )
        shown = await SmsDisplayReader(db).list(committed_actor, SmsDisplayQuery())
        focused = await SmsReadService(db).get(
            committed_actor, failed.message_id, assistant=False, direction="conversation"
        )
    for page in (listed, shown):
        assert {item.id: (item.state, item.error_code) for item in page.items} == expected
        assert {item.author for item in page.items} == {"assistant"}
    assert (focused.state, focused.author, focused.in_reply_to_id) == ("failed", "assistant", None)


class TestTheSettingsFold:
    async def test_activation_needs_a_mailbox_stating_its_address(
        self, async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox
    ) -> None:
        from src.domains.sms.sending_settings import read_sending_status

        mailbox.address = None
        with pytest.raises(ResourceConflictError) as refused:
            await activate_sending(committed_actor)
        assert _detail(refused.value) == {"error_code": "MAIL_CONNECTOR_NO_ADDRESS"}
        status = await read_sending_status(committed_actor)
        assert (status.enabled, status.has_code, status.connector) == (False, False, "no_address")

    async def test_a_changed_mailbox_stops_sending_until_the_person_confirms(
        self, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        from src.domains.sms.sending_settings import confirm_destination, read_sending_status

        mailbox.address = "new.box@example.org"
        status = await read_sending_status(committed_actor)
        assert status.destination_changed and status.address == "new.box@example.org"
        with pytest.raises(ResourceConflictError):
            await send_sms(committed_actor, _request(_ALICE), author="person")

        confirmed = await confirm_destination(committed_actor)
        assert not confirmed.destination_changed
        await send_sms(committed_actor, _request(_ALICE), author="person")
        assert mailbox.sent == [
            ("new.box@example.org", activated, f"{_ALICE}\nOn se voit à 18 h ?")
        ]

    async def test_a_regenerated_code_is_what_the_next_email_carries(
        self, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        from src.domains.sms.sending_settings import regenerate_code

        fresh = (await regenerate_code(committed_actor)).code
        assert fresh != activated and len(fresh) == 32
        assert (await reveal_code(committed_actor)).code == fresh
        await send_sms(committed_actor, _request(_ALICE), author="person")
        assert mailbox.sent[-1][1] == fresh

    async def test_deactivation_keeps_the_code_for_the_next_activation(
        self, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:

        off = await deactivate_sending(committed_actor)
        assert (off.enabled, off.has_code) == (False, True)
        again = await activate_sending(committed_actor)
        assert again.enabled and (await reveal_code(committed_actor)).code == activated

    async def test_the_fold_counts_the_last_day_without_saying_sent(
        self, committed_actor: UUID, mailbox: _Mailbox, activated: str
    ) -> None:
        from src.domains.sms.sending_settings import read_sending_status

        request = httpx.Request("POST", "https://provider.example/send")
        mailbox.failures = [
            None,
            httpx.ConnectError("never left", request=request),
            httpx.ReadTimeout("lost", request=request),
        ]
        await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="person")
        status = await read_sending_status(committed_actor)
        assert (status.offered, status.enabled, status.connector, status.provider) == (
            True,
            True,
            "ready",
            "google",
        )
        assert (status.sent_today, status.failed_today, status.uncertain_today) == (3, 1, 1)
        # What a submission may hold is published to whoever writes one (ADR-184).
        assert (
            status.max_recipients,
            status.max_body_chars,
            status.recipient_query_min_chars,
        ) == (
            settings.sms_send_max_recipients,
            settings.sms_send_max_body_chars,
            EMAIL_SHARE_RECIPIENT_QUERY_MIN_CHARS,
        )


async def test_the_status_says_whether_lia_may_read_the_thread_it_answers(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox
) -> None:
    """« Suggest a reply » reads the thread with the SMS assistant consent (§ 5.9, ADR-357)."""
    from src.domains.sms.sending_settings import read_sending_status

    assert (await read_sending_status(committed_actor)).assistant_reads is False
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(User)
            .where(User.id == committed_actor)
            .values(sms_preferences={"assistant_enabled": True})
        )
        await db.commit()
    assert (await read_sending_status(committed_actor)).assistant_reads is True


async def test_the_statistics_count_what_lia_handed_over_as_the_page_reads_it(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    """Owner 2026-11-19: Settings › SMS counts the SMS sent from LIA, each as the page shows it.

    Exact over the whole archive (ADR-185), apart from what was received: handed over, certainly
    not handed over, possibly left, and still on its way — a hand-off nobody settled reads
    « unknown » past its bound, never « sending » forever.
    """
    from src.domains.sms.management_read_schemas import SmsSentCounts
    from src.domains.sms.management_reads import SmsManagementReader

    request = httpx.Request("POST", "https://provider.example/send")
    mailbox.failures = [
        None,
        httpx.ConnectError("never left", request=request),
        httpx.ReadTimeout("lost", request=request),
    ]
    await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="person")
    on_its_way = (await send_sms(committed_actor, _request(_ALICE), author="person")).outcomes[0]
    left_unsettled = (await send_sms(committed_actor, _request(_BOB), author="person")).outcomes[0]
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(SmsOutgoing)
            .where(SmsOutgoing.message_id == on_its_way.message_id)
            .values(state="sending", updated_at=datetime.now(UTC))
        )
        await db.execute(
            update(SmsOutgoing)
            .where(SmsOutgoing.message_id == left_unsettled.message_id)
            .values(state="sending", updated_at=long_ago)
        )
        await db.commit()

    async with AsyncSession(async_engine) as db:
        view = await SmsManagementReader(db).settings(committed_actor)

    assert view.sent == SmsSentCounts(total=5, emailed=1, failed=1, unknown=2, in_progress=1)
    # What arrived is counted apart: nothing was received here.
    assert view.usage.message_count == 0


async def test_a_row_another_attempt_holds_is_never_sent_twice_and_is_read_as_it_stands(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    from src.domains.sms import sending

    sent = await send_sms(committed_actor, _request(_ALICE), author="person")
    [outcome] = sent.outcomes
    held = sending._Claimed(outcome.message_id, outcome.line)

    again = await sending._hand_over(
        committed_actor,
        held,
        "On se voit à 18 h ?",
        Mailbox("ready", "google", _ADDRESS, mailbox),
        sending._Route(activated, _ADDRESS),
        "person",
    )

    assert (again.state, again.error_code) == ("emailed", None)
    assert len(mailbox.sent) == 1


async def test_the_fold_counts_a_hand_off_as_the_page_reads_it(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    """A crash's leftovers are counted as they are shown: never attempted, or possibly left."""
    from src.domains.sms.sending_settings import read_sending_status

    mailbox.failures = [None, asyncio.CancelledError()]
    with pytest.raises(asyncio.CancelledError):
        await send_sms(committed_actor, _request(_ALICE, _BOB, _CARL), author="person")
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(SmsOutgoing)
            .where(SmsOutgoing.user_id == committed_actor, SmsOutgoing.state == "queued")
            .values(updated_at=long_ago)
        )
        await db.commit()

    status = await read_sending_status(committed_actor)

    # Alice emailed; Bob may have left (cancelled mid hand-off); Carl never attempted.
    assert (status.sent_today, status.failed_today, status.uncertain_today) == (3, 1, 1)
