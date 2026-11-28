"""Real retention, ownership, replay and coalesced history for explicitly selected words."""

import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.security.utils import decrypt_data
from src.domains.account_export.builder import _row_to_dict, _table_query
from src.domains.chat.models import MessageTokenSummary
from src.domains.training.controls import TrainingControls
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.evidence import ActorReply
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.executions import TrainingExecutions
from src.domains.training.feedback import Feedback, Observation
from src.domains.training.history import history_page
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.models import TrainingAttempt, TrainingPayload, TrainingSavedOutcome
from src.domains.training.repository import lock_owner
from src.domains.training.retention import purge_owner
from src.domains.training.run_schemas import RunRequest
from src.domains.training.saved import TrainingSaved
from src.domains.training.saved_schemas import SaveOutcome, SelectedObservation, UpdateSavedOutcome
from src.domains.training.schemas import (
    AttemptView,
    ControlCommand,
    CreateAttempt,
    Preparation,
    RevisionCommand,
    SavedGoalSelection,
)
from src.domains.training.service import TrainingService
from src.domains.training.types import TrainingFeature
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """Committed accounts exercise the actual cross-connection ownership fence."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    return await commit_owner(async_engine, committed_user_ids)


async def _review(engine: AsyncEngine, owner: UUID) -> AttemptView:
    """Publish an inert actor/coach response through their real persistence doors, without HTTP."""
    async with AsyncSession(engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(
                    title="Shared title",
                    goal="Choose a feasible date",
                    documents=[TrainingDocument(name="brief.txt", text="UNSELECTED DOCUMENT FACT")],
                ),
            ),
        )
        controls, runs = TrainingControls(db), TrainingExecutions(db)
        await controls.apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        _, actor = await runs.reserve(
            owner,
            grant.resource_id,
            RunRequest(
                command_id=uuid4(),
                revision=2,
                purpose="actor",
                text="I can offer Friday, not Thursday.",
            ),
        )
        assert actor is not None
        await runs.dispatch(actor)
        assert await runs.publish_actor(actor, ActorReply(text="UNSELECTED ACTOR WORDS"))
        await runs.close(
            actor, outcome="answered", usage_state="available", decision_available=False
        )
        db.add(
            MessageTokenSummary(
                user_id=owner,
                run_id=actor.run_id,
                session_id=actor.run_id,
                total_prompt_tokens=11,
                total_completion_tokens=7,
                total_cost_eur=Decimal("0.0012"),
            )
        )
        view = await service.read(owner, grant.resource_id)
        stopped = await controls.apply(
            owner,
            view.id,
            ControlCommand(command_id=uuid4(), revision=view.revision, action="stop"),
        )
        _, coach = await runs.reserve(
            owner,
            view.id,
            RunRequest(command_id=uuid4(), revision=stopped.revision, purpose="feedback"),
        )
        assert coach is not None
        await runs.dispatch(coach)
        assert await runs.publish_feedback(
            coach,
            Feedback(
                overall_assessment="The offered date is clear; agreement remains unobserved.",
                observations=[
                    Observation(
                        evidence_id=view.evidence[0].id,
                        quote="I can offer Friday",
                        criterion="next_step",
                        comment="A specific date is offered.",
                    )
                ],
                alternative="Friday is possible.",
                next_goal="Offer one date.",
            ),
        )
        await runs.close(
            coach, outcome="answered", usage_state="unavailable", decision_available=False
        )
        await db.commit()
        return await service.read(owner, view.id)


def _selection(view: AttemptView) -> SaveOutcome:
    """Select one reviewed observation, a minimal exact quote and a later goal."""
    return SaveOutcome(
        command_id=uuid4(),
        revision=view.revision,
        feedback_execution_id=view.feedback[0].execution_id,
        overall_assessment=view.feedback[0].feedback.overall_assessment,
        observations=[
            SelectedObservation(index=0, comment="My reviewed observation", quote="offer Friday")
        ],
        next_goal="Offer one date.",
        wording="Friday is possible.",
    )


@pytest.mark.parametrize("remove_source", ["expire", "delete"])
async def test_selected_copy_survives_source_erasure_without_hidden_scene_and_keeps_its_bill(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch, remove_source: str
) -> None:
    source = await _review(async_engine, owner)
    command = _selection(source)
    async with AsyncSession(async_engine) as db:
        personal = TrainingLiveUsage(
            user_id=owner,
            attempt_id=source.id,
            generation=1,
            provider="gemini",
            model="voice-model",
            usd_eur_rate=Decimal(".9"),
            tokens=350,
            cost_eur=Decimal(".002"),
            seconds=40,
            finalized=True,
        )
        db.add(personal)
        saved = TrainingSaved(db)
        result = await saved.save(owner, source.id, command)
        await db.commit()
        assert (await saved.save(owner, source.id, command)).replayed
        row = await db.get(TrainingSavedOutcome, result.resource_id)
        assert row is not None
        assert "Friday" not in row.content_encrypted
        words = decrypt_data(row.content_encrypted)
        assert "UNSELECTED" not in words and "Thursday" not in words and "brief.txt" not in words
        before, count = await history_page(db, owner, TrainingFeature.THEATRE, 0, 20)
        assert count == 1 and before[0].kind == "attempt" and before[0].saved_outcome_id == row.id
        if remove_source == "expire":
            await db.execute(
                update(TrainingAttempt)
                .where(TrainingAttempt.id == source.id)
                .values(
                    created_at=func.clock_timestamp() - timedelta(days=2),
                    expires_at=func.clock_timestamp() - timedelta(days=1),
                )
            )
            await purge_owner(db, owner, await lock_owner(db, owner))
        else:
            await TrainingService(db).delete(
                owner, source.id, RevisionCommand(command_id=uuid4(), revision=source.revision)
            )
        await db.commit()
        monkeypatch.setattr(settings, "theatre_enabled", False)
        retained = await saved.read(owner, result.resource_id)
        assert retained.content.overall_assessment == command.overall_assessment
        assert retained.content.observations[0].quote == "offer Friday"
        assert retained.usage.prompt_tokens == 11 and retained.usage.completion_tokens == 7
        assert retained.usage.cost_eur == Decimal("0.0012") and retained.usage.unavailable_runs == 1
        assert len(retained.usage.personal_live) == 1
        assert retained.usage.personal_live[0].tokens == 350
        assert retained.usage.personal_live[0].cost_eur == Decimal(".002")
        after, count = await history_page(db, owner, TrainingFeature.THEATRE, 0, 20)
        assert count == 1 and after[0].id == source.id and after[0].kind == "saved"
        assert after[0].expires_at is None and after[0].usage == retained.usage
        await db.refresh(row)
        assert row.origin_attempt_id is None and row.origin_attempt_ref == source.id
        assert await db.get(TrainingPayload, source.id) is None
        assert (await saved.save(owner, source.id, command)).replayed
        personal_id = personal.id
        await saved.delete(
            owner, result.resource_id, RevisionCommand(command_id=uuid4(), revision=1)
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert await db.get(TrainingLiveUsage, personal_id) is None


async def test_two_saves_and_two_edits_are_serialized_without_lost_selection(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    source = await _review(async_engine, owner)
    command = _selection(source)

    async def save() -> bool:
        async with AsyncSession(async_engine) as db:
            result = await TrainingSaved(db).save(owner, source.id, command)
            await db.commit()
            return result.replayed

    assert sorted(await asyncio.gather(save(), save())) == [False, True]
    async with AsyncSession(async_engine) as db:
        retained = await TrainingSaved(db).for_attempt(owner, source.id)
        assert retained is not None
    identity = retained.id

    async def edit(wording: str) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await TrainingSaved(db).edit(
                    owner,
                    identity,
                    UpdateSavedOutcome(command_id=uuid4(), revision=1, wording=wording),
                )
                await db.commit()
                return 200
            except BaseAPIException as error:
                return error.status_code

    assert sorted(await asyncio.gather(edit("First edit"), edit("Second edit"))) == [200, 409]
    async with AsyncSession(async_engine) as db:
        view = await TrainingSaved(db).read(owner, identity)
        assert view.revision == 2 and view.content.observations == []
        assert view.content.overall_assessment == ""
        assert view.content.next_goal == "" and view.content.wording in {
            "First edit",
            "Second edit",
        }
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingSavedOutcome)
                .where(TrainingSavedOutcome.user_id == owner)
            )
            == 1
        )


async def test_quote_fabrication_foreign_access_and_stale_replacement_are_refused(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    source = await _review(async_engine, owner)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException) as error:
            await TrainingSaved(db).save(
                owner,
                source.id,
                _selection(source).model_copy(
                    update={
                        "observations": [
                            SelectedObservation(index=0, comment="Mine", quote="invented")
                        ]
                    }
                ),
            )
        assert error.value.status_code == 422
        await db.rollback()
        result = await TrainingSaved(db).save(owner, source.id, _selection(source))
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await TrainingSaved(db).read(stranger, result.resource_id)
        assert error.value.status_code == 404
        await db.rollback()
        with pytest.raises(BaseAPIException) as error:
            await TrainingSaved(db).save(owner, source.id, _selection(source))
        assert error.value.status_code == 409
        await db.rollback()
        with pytest.raises(BaseAPIException) as error:
            await TrainingSaved(db).edit(
                owner,
                result.resource_id,
                UpdateSavedOutcome(
                    command_id=uuid4(),
                    revision=1,
                    observations=[SelectedObservation(index=0, comment="Mine", quote="I can")],
                ),
            )
        assert error.value.status_code == 422  # The part already discarded cannot be resurrected.


async def test_mixed_history_pages_export_and_native_account_purge(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    first, second = await _review(async_engine, owner), await _review(async_engine, owner)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        selected = await TrainingSaved(db).save(owner, first.id, _selection(first))
        await TrainingService(db).delete(
            owner, first.id, RevisionCommand(command_id=uuid4(), revision=first.revision)
        )
        await db.commit()
        page1, total = await history_page(db, owner, TrainingFeature.THEATRE, 0, 1)
        page2, same = await history_page(db, owner, TrainingFeature.THEATRE, 1, 1)
        assert total == same == 2 and {item.id for item in page1 + page2} == {first.id, second.id}
        assert await history_page(db, owner, TrainingFeature.THEATRE, 2, 1) == ([], 2)
        assert await history_page(db, stranger, TrainingFeature.THEATRE, 0, 20) == ([], 0)
        for table in ("training_saved_outcomes", "training_payloads"):
            rows = (await db.execute(_table_query(table, owner))).all()
            assert len(rows) == 1
            exported = _row_to_dict(table, rows[0], owner)
            assert "Friday" in exported["content_encrypted"]
        assert (await db.execute(_table_query("training_saved_outcomes", stranger))).all() == []
        for name, statement in build_purge_statements(owner):
            if name.startswith("training_"):
                await db.execute(statement)
        await db.commit()
        assert await db.get(TrainingSavedOutcome, selected.resource_id) is None
        assert await history_page(db, owner, TrainingFeature.THEATRE, 0, 20) == ([], 0)


async def test_saved_goal_starts_a_fresh_preparation_after_source_expiry_without_old_scene(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This test is about a deadline: the deployment promises one (0, the default, keeps
    # a rehearsal until its owner deletes it — see test_training_kept_until_deleted.py).
    monkeypatch.setattr(settings, "training_retention_seconds", 3600)
    source = await _review(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        result = await TrainingSaved(db).save(owner, source.id, _selection(source))
        await TrainingService(db).delete(
            owner, source.id, RevisionCommand(command_id=uuid4(), revision=source.revision)
        )
        grant = await TrainingService(db).grant(owner)
        await TrainingService(db).create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                saved_goal=SavedGoalSelection(id=result.resource_id, revision=1),
                preparation=Preparation(title="New preparation", goal="My edited next goal"),
            ),
        )
        await db.commit()
        new = await TrainingService(db).read(owner, grant.resource_id)
        assert new.exercise_id == source.exercise_id and new.parent_attempt_id is None
        assert new.preparation.goal == "My edited next goal" and new.preparation.documents == []
        assert new.evidence == [] and new.feedback == [] and new.source is None
        assert new.expires_at > source.expires_at and new.phase == "preparing"
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingExecution)
                .where(TrainingExecution.attempt_id == new.id)
            )
            == 0
        )


async def test_retained_limit_deletion_replay_and_failed_transaction_leave_no_partial_copy(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "training_saved_max", 1)
    first, second = await _review(async_engine, owner), await _review(async_engine, owner)
    command = _selection(first)
    async with AsyncSession(async_engine) as db:
        await TrainingSaved(db).save(owner, first.id, command)
        await db.rollback()  # A crash before commit cannot leave a copy or its replay receipt.
    async with AsyncSession(async_engine) as db:
        result = await TrainingSaved(db).save(owner, first.id, command)
        assert not result.replayed
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await TrainingSaved(db).save(owner, second.id, _selection(second))
        assert error.value.status_code == 422
        await db.rollback()
        deletion = RevisionCommand(command_id=uuid4(), revision=1)
        await TrainingSaved(db).delete(owner, result.resource_id, deletion)
        await db.commit()
        assert (await TrainingSaved(db).delete(owner, result.resource_id, deletion)).replayed
        await TrainingSaved(db).save(owner, second.id, _selection(second))
        await db.commit()
        assert (await TrainingService(db).read(owner, first.id)).evidence
        await db.execute(delete(User).where(User.id == owner))
        await db.commit()
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingSavedOutcome)
                .where(TrainingSavedOutcome.user_id == owner)
            )
            == 0
        )
