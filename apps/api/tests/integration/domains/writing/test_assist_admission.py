"""A lost HTTP acknowledgement never creates a second paid writing call."""

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.config.writing import WritingSettings
from src.core.constants import (
    WRITING_MAX_REVIEW_NOTE_CHARS,
    WRITING_MICROS_PER_EUR,
)
from src.core.exceptions import BaseAPIException
from src.domains.writing.assist_jobs import WritingJobs
from src.domains.writing.assist_schemas import AssistCommand
from src.domains.writing.review import WritingReview
from src.domains.writing.review_schemas import ProposedEdit
from src.domains.writing.schemas import CreateDocument
from src.domains.writing.service import WritingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_a_long_summary_publishes_and_preserves_the_saved_document(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    source = "Saved content."
    synthesis = "a" * WRITING_MAX_REVIEW_NOTE_CHARS + " Final conclusion."
    async with AsyncSession(async_engine) as db:
        document = await WritingService(db).create(
            owner, CreateDocument(command_id=uuid4(), title="Draft", format="txt", text=source)
        )
        jobs = WritingJobs(db)
        _, ticket = await jobs.admit(
            owner,
            document.document.id,
            AssistCommand(command_id=uuid4(), expected_revision=1, operation="summarize"),
            cost_micros=100,
            timeout=10,
        )
        assert ticket is not None
        assert await jobs.publish(ticket, ProposedEdit(note=synthesis))
        await db.commit()

    async with AsyncSession(async_engine) as db:
        receipt = await WritingJobs(db).read(owner, document.document.id, ticket.job)
        proposals = (await WritingReview(db).listing(owner, document.document.id)).views()
        saved = await WritingService(db).read(owner, document.document.id)
    assert receipt.state == "ready" and receipt.proposal_id == ticket.job
    assert len(proposals) == 1 and proposals[0].summary.note == synthesis
    assert (saved.document.revision, saved.text) == (1, source)


@pytest.mark.parametrize(
    ("key", "value", "different_account", "leave_running", "reason"),
    [
        ("WRITING_ASSIST_DAY_REQUESTS", "1", False, False, "writing_assist_quota"),
        ("WRITING_ASSIST_USER_DAILY_BUDGET_EUR", "0.000150", False, False, "writing_assist_quota"),
        (
            "WRITING_ASSIST_INSTANCE_DAILY_BUDGET_EUR",
            "0.000150",
            True,
            False,
            "writing_assist_instance_quota",
        ),
        ("WRITING_ASSIST_INSTANCE_ACTIVE", "1", True, True, "writing_assist_busy"),
    ],
)
async def test_environment_quota_is_enforced_at_admission(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
    different_account: bool,
    leave_running: bool,
    reason: str,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"{key}={value}\n", encoding="utf-8")
    monkeypatch.delenv(key, raising=False)
    configured = WritingSettings(_env_file=env_file)
    attribute = key.lower()
    monkeypatch.setattr(settings, attribute, getattr(configured, attribute))
    monkeypatch.setattr(settings, "writing_enabled", True)
    first_owner = await commit_owner(async_engine, committed_user_ids)
    next_owner = (
        await commit_owner(async_engine, committed_user_ids) if different_account else first_owner
    )
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        first = await service.create(
            first_owner,
            CreateDocument(command_id=uuid4(), title="First", format="txt", text="draft"),
        )
        second = await service.create(
            next_owner,
            CreateDocument(command_id=uuid4(), title="Second", format="txt", text="draft"),
        )
        jobs = WritingJobs(db)
        command = AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite")
        _, ticket = await jobs.admit(
            first_owner, first.document.id, command, cost_micros=100, timeout=10
        )
        assert ticket is not None
        if not leave_running:
            await jobs.fail(ticket, "unknown", "writing_assist_unknown")
        with pytest.raises(BaseAPIException) as blocked:
            await jobs.admit(
                next_owner,
                second.document.id,
                command.model_copy(update={"command_id": uuid4()}),
                cost_micros=51,
                timeout=10,
            )
        detail: object = blocked.value.detail
        assert blocked.value.status_code == 429
        assert isinstance(detail, dict) and detail.get("error_code") == reason

        env_file.write_text(f"{key}=0\n", encoding="utf-8")
        unlimited = WritingSettings(_env_file=env_file)
        monkeypatch.setattr(settings, attribute, getattr(unlimited, attribute))
        receipt, ticket = await jobs.admit(
            next_owner,
            second.document.id,
            command.model_copy(update={"command_id": uuid4()}),
            cost_micros=51,
            timeout=10,
        )
        assert receipt.state == "running" and ticket is not None


@pytest.mark.parametrize("legacy", [False, True])
async def test_replay_and_cancel_keep_one_admitted_attempt(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    legacy: bool,
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        document = (
            await WritingService(db).create(
                owner,
                CreateDocument(command_id=uuid4(), title="Private", format="txt", text="draft"),
            )
        ).document.id
        await db.commit()
    command = AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite")
    initial = command.model_copy(update={"reference_spaces": ()}) if legacy else command
    async with AsyncSession(async_engine) as db:
        first, dispatch = await WritingJobs(db).admit(
            owner, document, initial, cost_micros=100, timeout=10
        )
        await db.commit()
    assert dispatch is not None
    async with AsyncSession(async_engine) as db:
        jobs = WritingJobs(db)
        replay, duplicate = await jobs.admit(owner, document, command, cost_micros=100, timeout=10)
        assert (replay.id, duplicate) == (first.id, None)
        next_command = command.model_copy(update={"command_id": uuid4()})
        with pytest.raises(BaseAPIException) as overlapping:
            await jobs.admit(owner, document, next_command, cost_micros=100, timeout=10)
        assert overlapping.value.status_code == 429
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        cancelled = await WritingJobs(db).cancel(owner, document, first.id)
        assert cancelled.state == "cancelled"
        await db.commit()
    async with AsyncSession(async_engine) as db:
        replay, duplicate = await WritingJobs(db).admit(
            owner, document, command, cost_micros=100, timeout=10
        )
        assert replay.state == "cancelled" and duplicate is None


async def test_deleting_the_draft_cannot_reclaim_spend_already_reserved(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_enabled", True)
    # This test exercises an enabled ceiling, independently of a deployment's
    # deliberate zero/unlimited configuration.
    monkeypatch.setattr(settings, "writing_assist_user_daily_budget_eur", Decimal("0.01"))
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = WritingService(db)
        start = CreateDocument(command_id=uuid4(), title="Private", format="txt", text="draft")
        first = await service.create(owner, start)
        second = await service.create(owner, start.model_copy(update={"command_id": uuid4()}))
        await db.commit()
    command = AssistCommand(command_id=uuid4(), expected_revision=1, operation="rewrite")
    async with AsyncSession(async_engine) as db:
        _, dispatch = await WritingJobs(db).admit(
            owner,
            first.document.id,
            command,
            cost_micros=int(settings.writing_assist_user_daily_budget_eur * WRITING_MICROS_PER_EUR),
            timeout=10,
        )
        assert dispatch is not None
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await WritingJobs(db).fail(dispatch, "unknown", "writing_assist_unknown")
        await WritingService(db).delete(owner, first.document.id, expected_revision=1)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as blocked:
            await WritingJobs(db).admit(
                owner,
                second.document.id,
                command.model_copy(update={"command_id": uuid4()}),
                cost_micros=1,
                timeout=10,
            )
    detail: object = blocked.value.detail
    assert isinstance(detail, dict) and detail.get("error_code") == "writing_assist_quota"
