"""Real transactions prove preparation ownership, replay, erasure and retention."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import (
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_DOCUMENT_MAX_CHARS,
    TRAINING_GRANT_SECONDS,
)
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.training import scene_fit
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.grants import issue_grant
from src.domains.training.models import TrainingAttempt, TrainingCommandReceipt, TrainingPayload
from src.domains.training.schemas import (
    CreateAttempt,
    Preparation,
    RevisionCommand,
    UpdatePreparation,
)
from src.domains.training.service import TrainingService
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner
from tests.helpers.refusals import refusal_code

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """Commit the account so independent connections exercise the real fences."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    return await commit_owner(async_engine, committed_user_ids)


async def _request(engine: AsyncEngine, owner: UUID) -> CreateAttempt:
    """Obtain a native account-bound creation identity without spending."""
    async with AsyncSession(engine) as db:
        grant = await TrainingService(db).grant(owner)
        await db.commit()
    return CreateAttempt(
        command_id=uuid4(),
        resource_id=grant.resource_id,
        grant=grant.grant,
        preparation=Preparation(title="Fictional rehearsal", goal="Decline an extra request"),
    )


async def test_lost_ack_replays_once_and_different_words_are_refused(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        original = await TrainingService(db).create(owner, request)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        replay = await service.create(owner, request)
        assert replay.replayed and replay.resource_id == original.resource_id
        assert replay.revision == original.revision == 1
        changed = request.model_copy(
            update={"preparation": Preparation(title="Other", goal="Changed")}
        )
        with pytest.raises(BaseAPIException) as error:
            await service.create(owner, changed)
        assert error.value.status_code == 409
        view = await service.read(owner, original.resource_id)
        assert view.phase == "preparing" and view.started_at is None
        payload = await db.get(TrainingPayload, original.resource_id)
        assert payload is not None and request.preparation.goal not in payload.content_encrypted
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingAttempt)
                .where(TrainingAttempt.user_id == owner)
            )
            == 1
        )


async def test_same_command_race_has_one_resource_and_one_receipt(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _request(async_engine, owner)

    async def create() -> bool:
        async with AsyncSession(async_engine) as db:
            result = await TrainingService(db).create(owner, request)
            await db.commit()
            return result.replayed

    assert sorted(await asyncio.gather(create(), create())) == [False, True]
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingCommandReceipt)
                .where(TrainingCommandReceipt.user_id == owner)
            )
            == 1
        )


async def test_edit_preserves_expiry_and_delete_does_not_resurrect_on_create_replay(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        await service.create(owner, request)
        before = await service.read(owner, request.resource_id)
        edited = await service.edit(
            owner,
            request.resource_id,
            UpdatePreparation(
                command_id=uuid4(),
                revision=1,
                preparation=Preparation(title="Edited", goal="My revised words"),
            ),
        )
        after = await service.read(owner, request.resource_id)
        assert after.expires_at == before.expires_at and after.created_at == before.created_at
        assert after.revision == edited.revision == 2
        await db.commit()
        monkeypatch.setattr(settings, "theatre_enabled", False)
        deletion = RevisionCommand(command_id=uuid4(), revision=2)
        await service.delete(owner, request.resource_id, deletion)
        await db.commit()
        assert (await service.delete(owner, request.resource_id, deletion)).replayed
        assert (await service.create(owner, request)).replayed
        assert await db.get(TrainingAttempt, request.resource_id) is None
        assert await db.get(TrainingPayload, request.resource_id) is None


async def test_stranger_and_stale_editor_never_observe_or_replace_words(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    stranger = await commit_owner(async_engine, committed_user_ids)
    request = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        await service.create(owner, request)
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await service.read(stranger, request.resource_id)
        assert error.value.status_code == 404
        with pytest.raises(BaseAPIException) as error:
            await service.edit(
                owner,
                request.resource_id,
                UpdatePreparation(command_id=uuid4(), revision=2, preparation=request.preparation),
            )
        assert error.value.status_code == 409


async def test_expired_payload_is_unreadable_before_cleanup_and_cannot_be_edited(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        await service.create(owner, request)
        await db.commit()
        await db.execute(
            update(TrainingAttempt)
            .where(TrainingAttempt.id == request.resource_id)
            .values(
                created_at=func.clock_timestamp() - timedelta(days=2),
                expires_at=func.clock_timestamp() - timedelta(days=1),
            )
        )
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await service.read(owner, request.resource_id)
        assert error.value.status_code == 410
        with pytest.raises(BaseAPIException) as error:
            await service.edit(
                owner,
                request.resource_id,
                UpdatePreparation(command_id=uuid4(), revision=1, preparation=request.preparation),
            )
        assert error.value.status_code == 410


async def test_a_scene_no_call_could_read_is_refused_and_nothing_is_stored_or_replaced(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every slot reads its output budget plus 20 000 tokens: a rehearsal whose context and
    # documents alone outgrow that is said at once, before the person plays it.
    def small_window(app_settings: object, slot: str) -> LLMAgentConfig:
        config = get_llm_config_for_agent(settings, slot).model_copy(deep=True)
        config.context_window = config.max_tokens + 20_000
        return config

    monkeypatch.setattr(scene_fit, "get_llm_config_for_agent", small_window)
    pasted = "星期二早上我和姐姐去市场买水果、面包和奶酪。我们和卖家谈了今年涨了很多的价格。" * 400
    too_long = Preparation(
        title="Négocier",
        goal="Obtenir un délai",
        context=pasted[:TRAINING_CONTEXT_MAX_CHARS],
        documents=[TrainingDocument(name="notes.txt", text=pasted[:TRAINING_DOCUMENT_MAX_CHARS])],
    )
    refused = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        refusal = TrainingService(db).create(
            owner, refused.model_copy(update={"preparation": too_long})
        )
        assert await refusal_code(refusal) == "training_scene_too_long"
        await db.rollback()
        assert await db.get(TrainingAttempt, refused.resource_id) is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingCommandReceipt)
                .where(TrainingCommandReceipt.resource_id == refused.resource_id)
            )
            == 0
        )
    kept = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        await service.create(owner, kept)
        await db.commit()
        edit = service.edit(
            owner,
            kept.resource_id,
            UpdatePreparation(command_id=uuid4(), revision=1, preparation=too_long),
        )
        assert await refusal_code(edit) == "training_scene_too_long"
        await db.rollback()
        after = await service.read(owner, kept.resource_id)
        assert after.revision == 1 and after.preparation == kept.preparation


async def test_rollback_publishes_neither_preparation_nor_receipt(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    request = await _request(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await TrainingService(db).create(owner, request)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        assert await db.get(TrainingAttempt, request.resource_id) is None
        result = await TrainingService(db).create(owner, request)
        assert not result.replayed
        await db.commit()


async def test_grant_expiring_while_waiting_for_owner_lock_is_refused(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """The admission clock is sampled after contention, never at transaction start."""
    grant = issue_grant(owner, datetime.now(UTC) - timedelta(seconds=TRAINING_GRANT_SECONDS - 1))
    request = CreateAttempt(
        command_id=uuid4(),
        resource_id=grant.resource_id,
        grant=grant.grant,
        preparation=Preparation(title="Late", goal="No late creation"),
    )

    async def create() -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await TrainingService(db).create(owner, request)
                await db.commit()
                return 201
            except BaseAPIException as error:
                return error.status_code

    async with AsyncSession(async_engine) as blocker:
        await blocker.execute(select(User.id).where(User.id == owner).with_for_update())
        pending = asyncio.create_task(create())
        try:
            await asyncio.sleep(
                max(0, (grant.expires_at - datetime.now(UTC)).total_seconds()) + 0.1
            )
            assert not pending.done()
        finally:
            await blocker.rollback()
        assert await pending == 410
    async with AsyncSession(async_engine) as db:
        assert await db.get(TrainingAttempt, grant.resource_id) is None
