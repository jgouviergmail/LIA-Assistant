"""Real SQL adoption fences, native draft entry, cancellation and expiring selected words."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import TRAINING_NOTES_MAX_CHARS, WORKBENCH_MAIL_BODY_MAX_CHARS
from src.core.exceptions import BaseAPIException
from src.core.security.utils import decrypt_data
from src.domains.account_export.builder import _row_to_dict, _table_query
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.mailbox_drafts import parse_message
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.shared.training_mail import training_mail
from src.domains.training import mail_adoption
from src.domains.training.mail_handoffs import TrainingMailHandoffs
from src.domains.training.mail_models import TrainingMailHandoff, TrainingMailPayload
from src.domains.training.mail_schemas import CreateMailHandoff
from src.domains.training.models import TrainingAttempt
from src.domains.training.notes import TrainingNotes
from src.domains.training.retention import purge_receipts
from src.domains.training.schemas import RevisionCommand, UpdateNotes
from src.domains.training.service import TrainingService
from src.domains.workbench import idempotency, mail_drafts
from src.domains.workbench.errors import PROVIDER_REFUSED, refuse
from src.domains.workbench.features import WorkbenchTool
from src.domains.workbench.mail_adoption import adopt_training_mail
from src.domains.workbench.schemas.mail_compose import DraftSave, DraftSend, MailDraft
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.training.test_saved_outcomes import _review
from tests.unit.domains.connectors.clients.test_gmail_drafts import FakeGmail

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """Use independently committed transactions for the real claim and settlement."""
    monkeypatch.setattr(settings, "theatre_enabled", True)

    @asynccontextmanager
    async def sessions() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db, db.begin():
            yield db

    monkeypatch.setattr(mail_adoption, "get_db_context", sessions)
    return await commit_owner(async_engine, committed_user_ids)


async def _handoff(
    engine: AsyncEngine,
    owner: UUID,
    *,
    body: str = "Selected and edited words.",
    html: str | None = None,
) -> tuple[UUID, UUID, int]:
    source = await _review(engine, owner)
    async with AsyncSession(engine) as db, db.begin():
        command = CreateMailHandoff(
            command_id=uuid4(),
            revision=source.revision,
            source_kind="attempt",
            source_id=source.id,
            body=body,
            html=html,
        )
        result = await TrainingMailHandoffs(db).create(owner, command)
        replay = await TrainingMailHandoffs(db).create(owner, command)
        assert replay.replayed and replay.resource_id == result.resource_id
        return result.resource_id, source.id, source.revision


@pytest.mark.parametrize("formatted", [False, True], ids=["plain", "html"])
async def test_native_draft_route_adopts_once_even_after_submission_cache_loss(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch, formatted: bool
) -> None:
    """The real native draft writer and Gmail MIME client cross the durable claim."""
    # A report can exceed the old personal-notes bound and must survive the full handoff.
    exchange = "é" * (TRAINING_NOTES_MAX_CHARS + 1)
    report = f"Simulation\n\nÉchange\nVous\nBienvenue.\n\nInterlocuteur\n{exchange}"
    assert len(report) < WORKBENCH_MAIL_BODY_MAX_CHARS
    html = (
        "<h1>Simulation</h1><h2>Échange</h2><p><strong>Vous</strong><br>Bienvenue.</p>"
        f"<p><strong>Interlocuteur</strong><br>{exchange}</p>"
        if formatted
        else None
    )
    identity, _, _ = await _handoff(
        async_engine, owner, body=report, html=f"{html}<script>discard</script>" if html else None
    )
    async with AsyncSession(async_engine) as db:
        imported = await TrainingMailHandoffs(db).read(owner, identity)
        assert imported.body == report
        assert imported.html == html
        payload = await db.get(TrainingMailPayload, identity)
        assert payload
        assert (decrypt_data(payload.html_encrypted) if payload.html_encrypted else None) == html
        exported = (await db.execute(_table_query("training_mail_payloads", owner))).one()
        assert _row_to_dict("training_mail_payloads", exported, owner)["html_encrypted"] == html
    gmail = FakeGmail()
    client = GoogleGmailClient(
        owner,
        ConnectorCredentials(
            access_token="synthetic",
            refresh_token="synthetic",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
        DetachedConnectorService(),
    )
    monkeypatch.setattr(client, "_make_request", gmail.request)
    redis: Redis = Redis.from_url(str(settings.redis_url), decode_responses=True)

    async def cache() -> Redis:
        return redis

    @asynccontextmanager
    async def opened(tool: WorkbenchTool, user_id: UUID) -> AsyncIterator[ActiveClient]:
        assert tool == WorkbenchTool.MAIL and user_id == owner
        yield ActiveClient(
            client=client, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    monkeypatch.setattr(idempotency, "get_redis_cache", cache)
    monkeypatch.setattr(mail_drafts, "open_tool_client", opened)
    request = DraftSave(
        idempotency_key=identity,
        training_handoff_id=identity,
        body=f"{report}\n\nEdited in the native composer.",
        html=f"{imported.html}<p>Edited in the native composer.</p>" if imported.html else None,
        to=[],
        subject="",
    )
    key = idempotency.submission_key(owner, identity)
    send_key = uuid4()
    try:
        result = await mail_drafts.save_draft(owner, request)
        if formatted:
            assert result.html == request.html
            assert exchange in result.body
        else:
            assert result.body.strip() == request.body
            assert result.html is None
        assert result.to == [] and result.subject == ""
        assert len(gmail.drafts) == 1
        async with AsyncSession(async_engine) as db:
            row = await db.get(TrainingMailHandoff, identity)
            assert row and row.state == "saved" and row.draft_id == result.id
            assert await db.get(TrainingMailPayload, identity) is None
        with pytest.raises(BaseAPIException):
            await mail_drafts.save_draft(owner, request)
        await redis.delete(key)
        with pytest.raises(BaseAPIException):
            await mail_drafts.save_draft(owner, request)
        assert len(gmail.drafts) == 1

        reopened = await mail_drafts.read_draft(owner, result.id)
        assert reopened.html == request.html
        addressed = await mail_drafts.save_draft(
            owner,
            DraftSave(
                draft_id=reopened.id, expected_revision=reopened.revision, to=["reader@example.org"]
            ),
        )
        sent = await mail_drafts.send_draft(
            owner,
            DraftSend(
                idempotency_key=send_key,
                draft_id=addressed.id,
                expected_revision=addressed.revision,
            ),
        )
        assert sent.id == "sent-1"
        (raw,) = gmail.sent
        delivered = parse_message(raw)
        assert delivered.get_content_type() == ("text/html" if formatted else "text/plain")
        assert delivered.get_content().strip() == (request.html or request.body)
    finally:
        await redis.delete(key)
        await redis.delete(idempotency.submission_key(owner, send_key))
        await redis.aclose()
        await client.close()


def _draft() -> MailDraft:
    return MailDraft(
        id="provider-draft",
        revision="provider-revision",
        sender=None,
        to=[],
        cc=[],
        bcc=[],
        subject="",
        body="Edited in the native composer.",
        attachments=[],
        updated_at=None,
    )


async def test_selection_redeems_once_and_exports_only_while_readable(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    identity, source, revision = await _handoff(async_engine, owner)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db, db.begin():
        first = await TrainingMailHandoffs(db).read(owner, identity)
        again = await TrainingMailHandoffs(db).read(owner, identity)
        assert first.id == again.id == identity
        assert first.body == again.body == "Selected and edited words."
        row = await db.get(TrainingMailPayload, identity)
        assert row and first.body not in row.body_encrypted
        assert decrypt_data(row.body_encrypted) == first.body
        source_row = await db.get(TrainingAttempt, source)
        assert source_row and first.expires_at <= source_row.expires_at
        exported = (await db.execute(_table_query("training_mail_payloads", owner))).one()
        assert (
            _row_to_dict("training_mail_payloads", exported, owner)["body_encrypted"] == first.body
        )
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as denied:
            await TrainingMailHandoffs(db).read(stranger, identity)
        assert denied.value.status_code == 404
    async with AsyncSession(async_engine) as db, db.begin():
        await TrainingNotes(db).write(
            owner,
            source,
            UpdateNotes(
                command_id=uuid4(),
                revision=revision,
                notes="Changed after preview",
            ),
        )
    async with AsyncSession(async_engine) as db:
        assert not (await db.execute(_table_query("training_mail_payloads", owner))).all()
        with pytest.raises(BaseAPIException):
            await TrainingMailHandoffs(db).read(owner, identity)


async def test_adoption_commits_before_provider_and_survives_source_erasure(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    identity, source, revision = await _handoff(async_engine, owner)
    calls = 0

    async def save() -> MailDraft:
        nonlocal calls
        calls += 1
        async with AsyncSession(async_engine) as db, db.begin():
            row = await db.get(TrainingMailHandoff, identity)
            assert row and row.state == "running" and row.claim_token
            assert not await db.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
                )
            )
            # Erasure after the committed Save cannot roll back or replay the native act.
            await TrainingService(db).delete(
                owner,
                source,
                RevisionCommand(
                    command_id=uuid4(),
                    revision=revision,
                ),
            )
        return _draft()

    result = await adopt_training_mail(owner, identity, identity, save)
    assert result.id == "provider-draft"
    async with AsyncSession(async_engine) as db, db.begin():
        read = await TrainingMailHandoffs(db).read(owner, identity)
        assert read.state == "saved" and read.draft_id == result.id and read.body is None
        assert await db.get(TrainingMailPayload, identity) is None
    with pytest.raises(BaseAPIException):
        await adopt_training_mail(owner, identity, identity, save)
    assert calls == 1


@pytest.mark.parametrize("cancel", [False, True])
async def test_unknown_or_cancelled_provider_write_never_restarts(
    async_engine: AsyncEngine, owner: UUID, cancel: bool
) -> None:
    identity, _, _ = await _handoff(async_engine, owner)
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def save() -> MailDraft:
        nonlocal calls
        calls += 1
        entered.set()
        await release.wait()
        raise httpx.ReadTimeout("Synthetic lost answer")

    task = asyncio.create_task(adopt_training_mail(owner, identity, identity, save))
    await entered.wait()
    with pytest.raises(BaseAPIException):
        await adopt_training_mail(owner, identity, identity, save)
    if cancel:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        release.set()
        with pytest.raises(httpx.ReadTimeout):
            await task
    async with AsyncSession(async_engine) as db, db.begin():
        row = await db.get(TrainingMailHandoff, identity)
        assert row and row.state == "unknown"
        await purge_receipts(db, row.expires_at + timedelta(seconds=1))
        assert await db.get(TrainingMailPayload, identity) is None
    with pytest.raises(BaseAPIException):
        await adopt_training_mail(owner, identity, identity, save)
    assert calls == 1


async def test_known_refusal_releases_only_its_token_and_allows_an_explicit_retry(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    identity, _, _ = await _handoff(async_engine, owner)

    async def rejected() -> MailDraft:
        refuse(PROVIDER_REFUSED)

    with pytest.raises(BaseAPIException):
        await adopt_training_mail(owner, identity, identity, rejected)
    async with AsyncSession(async_engine) as db, db.begin():
        old = await db.get(TrainingMailHandoff, identity)
        assert old and old.state == "ready" and old.claim_token
        stale = old.claim_token
    current = await training_mail().claim(owner, identity, identity)
    assert current != stale
    await training_mail().settle(owner, identity, stale, "saved", "wrong-draft")
    async with AsyncSession(async_engine) as db:
        row = await db.get(TrainingMailHandoff, identity)
        assert row and row.state == "running" and row.draft_id is None
    await training_mail().settle(owner, identity, current, "saved", "real-draft")


async def test_expiry_identity_and_limit_prevent_a_provider_call(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    identity, source, revision = await _handoff(async_engine, owner)
    monkeypatch.setattr(settings, "training_mail_handoffs_max", 1)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as limited:
            await TrainingMailHandoffs(db).create(
                owner,
                CreateMailHandoff(
                    command_id=uuid4(),
                    revision=revision,
                    source_kind="attempt",
                    source_id=source,
                    body="Again",
                ),
            )
        assert limited.value.detail == {"error_code": "training_mail_limit"}
    with pytest.raises(BaseAPIException) as mismatch:
        await training_mail().claim(owner, identity, uuid4())
    assert mismatch.value.status_code == 422
    async with AsyncSession(async_engine) as db, db.begin():
        await db.execute(
            update(TrainingMailHandoff)
            .where(TrainingMailHandoff.id == identity)
            .values(
                created_at=func.now() - timedelta(seconds=2),
                expires_at=func.now() - timedelta(seconds=1),
            )
        )
    with pytest.raises(BaseAPIException) as expired:
        await training_mail().claim(owner, identity, identity)
    assert expired.value.status_code == 410
