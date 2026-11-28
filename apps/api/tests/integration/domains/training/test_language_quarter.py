"""Exercise feature isolation and retained practice on real database transactions."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.language_learning import default_variant
from src.core.training import PracticeLanguage, TrainingFeature
from src.domains.language_learning.schemas import LearnerProfileRequest
from src.domains.language_learning.service import LearnerService
from src.domains.training import commands
from src.domains.training.controls import TrainingControls
from src.domains.training.grants import fingerprint
from src.domains.training.models import TrainingAttempt
from src.domains.training.router import router
from src.domains.training.saved import TrainingSaved
from src.domains.training.saved_schemas import SaveOutcome
from src.domains.training.schemas import (
    AttemptView,
    CommandResult,
    ControlCommand,
    CreateAttempt,
    GrantView,
    Preparation,
    UpdatePreparation,
)
from src.domains.training.service import TrainingService
from src.domains.training.workspace import read_workspace
from src.domains.training.workspace_schemas import TrainingWorkspace
from src.infrastructure.cache.redis import get_redis_session
from src.infrastructure.cache.session_store import SessionStore
from tests.helpers.committed_users import commit_owner
from tests.helpers.language_sessions import install_card, profile
from tests.helpers.refusals import refusal_code

pytestmark = pytest.mark.integration


async def test_creation_receipt_replays_after_its_target_is_retired(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """An earlier accepted preparation can be acknowledged again after erasure or a policy change."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db, TrainingFeature.LANGUAGE)
        request = CreateAttempt(
            resource_id=uuid4(),
            command_id=uuid4(),
            grant="previously-consumed",
            preparation=Preparation(
                title="Earlier practice",
                goal="Confirm the order",
                immersion=profile(
                    language="fr", variant="fr-FR", explanation="en", situation="order_coffee"
                ),
            ),
        )
        digest = fingerprint("create/language", request.resource_id, request.model_dump_json())
        await commands.record(
            db,
            owner,
            request.command_id,
            request.resource_id,
            "create",
            digest,
            1,
            datetime.now(UTC),
        )
        await db.commit()
        receipt = await service.create(owner, request)
        assert receipt.replayed and receipt.resource_id == request.resource_id
        assert (await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0)).history_total == 0


def _encounter(language: PracticeLanguage) -> Preparation:
    """An encounter needs no paid card: it starts on its character's greeting."""
    return Preparation(
        title="Same title",
        goal="Confirm the change",
        immersion=profile(
            language=language,
            variant=default_variant(language),
            activity="encounter",
            situation=None,
            npc="resident.tourist",
        ),
    )


async def _language_attempt(db: AsyncSession, owner: UUID, language: PracticeLanguage) -> UUID:
    """Prepare one written language session in ``language``."""
    service = TrainingService(db, TrainingFeature.LANGUAGE)
    grant = await service.grant(owner)
    receipt = await service.create(
        owner,
        CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=_encounter(language),
        ),
    )
    return receipt.resource_id


async def _theatre_attempt(db: AsyncSession, owner: UUID) -> UUID:
    """Prepare one Theatre rehearsal."""
    service = TrainingService(db)
    grant = await service.grant(owner)
    receipt = await service.create(
        owner,
        CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=Preparation(title="Same title", goal="Confirm the change"),
        ),
    )
    return receipt.resource_id


async def _control(
    db: AsyncSession, owner: UUID, attempt: UUID, revision: int, action: str
) -> None:
    await TrainingControls(db).apply(
        owner,
        attempt,
        ControlCommand.model_validate(
            {"command_id": uuid4(), "revision": revision, "action": action}
        ),
    )


@pytest.fixture
def both_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    for flag in ("theatre_enabled", "language_quarter_enabled"):
        monkeypatch.setattr(settings, flag, True)
    monkeypatch.setattr(settings, "training_retention_seconds", 0)


async def test_one_open_session_per_language_and_the_theatre_on_its_own(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        learners = LearnerService(db)
        for code in ("it", "es"):
            await learners.save(
                owner,
                code,
                LearnerProfileRequest.model_validate({"level": "A2", "explanation_language": "fr"}),
            )
        italian = await _language_attempt(db, owner, "it")
        spanish = await _language_attempt(db, owner, "es")
        second_italian = await _language_attempt(db, owner, "it")
        rehearsal = await _theatre_attempt(db, owner)
        await db.commit()
        await _control(db, owner, italian, 1, "start")
        await db.commit()
        assert [item.language for item in await learners.learners(owner)][0] == "it"
        await _control(db, owner, italian, 2, "pause")
        await _control(db, owner, spanish, 1, "start")
        await _control(db, owner, rehearsal, 1, "start")
        await db.commit()
        assert (
            await refusal_code(_control(db, owner, second_italian, 1, "start"))
            == "training_active_attempt_exists"
        )
        await db.rollback()
        view = await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0)
        assert view.active_attempts == {"it": italian, "es": spanish}
        theatre = await read_workspace(db, owner, TrainingFeature.THEATRE, 0)
        assert theatre.active_attempt_id == rehearsal and theatre.active_attempts == {}
        await _control(db, owner, italian, 3, "stop")
        await _control(db, owner, second_italian, 1, "start")
        await db.commit()
        assert (await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0)).active_attempts == {
            "it": second_italian,
            "es": spanish,
        }
        practised = {item.language: item.practised_at for item in await learners.learners(owner)}
        assert practised["it"] is not None and practised["es"] is not None


async def test_the_database_holds_one_open_session_per_language(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        first = await _language_attempt(db, owner, "de")
        second = await _language_attempt(db, owner, "de")
        await db.commit()
        rows = [await db.get(TrainingAttempt, identity) for identity in (first, second)]
        for row in rows:
            assert row is not None and row.practice_language == "de"
            row.phase, row.started_at = "practising", row.created_at
        with pytest.raises(IntegrityError):
            await db.commit()


async def test_creation_allowances_are_counted_per_feature(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    both_enabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "training_creations_per_day", 1)
    monkeypatch.setattr(settings, "language_creations_per_day", 2)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _theatre_attempt(db, owner)
        await _language_attempt(db, owner, "en")
        await _language_attempt(db, owner, "fr")
        await db.commit()
        assert await refusal_code(_theatre_attempt(db, owner)) == "training_creation_limit"
        await db.rollback()
        assert await refusal_code(_language_attempt(db, owner, "it")) == "training_creation_limit"


async def test_native_cookie_routes_keep_preparation_private_and_erasable_when_disabled(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use the same HTTP contracts as both browser hosts, including two real account cookies."""
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    monkeypatch.setattr(settings, "training_retention_seconds", 0)
    owner = await commit_owner(async_engine, committed_user_ids)
    neighbour = await commit_owner(async_engine, committed_user_ids)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    store = SessionStore(await get_redis_session())
    session = await store.create_session(str(owner))
    peer_session = await store.create_session(str(neighbour))
    workspace = "/api/v1/training/language"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get(workspace)).status_code == 401
            client.cookies.set("lia_session", session.session_id)
            initial = await client.get(workspace)
            assert initial.headers["cache-control"] == "private, no-store"
            assert "Cookie" in initial.headers["vary"]
            offer = TrainingWorkspace.model_validate(initial.json())
            assert offer.can_create and set(offer.practice_languages) == {
                "fr",
                "en",
                "es",
                "de",
                "it",
                "zh-CN",
            }
            grant = GrantView.model_validate((await client.post(workspace + "/grants")).json())
            request = CreateAttempt(
                resource_id=grant.resource_id,
                command_id=uuid4(),
                grant=grant.grant,
                preparation=Preparation(
                    title="A return ticket",
                    goal="Confirm the extra fare",
                    immersion=profile(language="zh-CN", variant="zh-CN"),
                ),
            ).model_dump(mode="json")
            retired = {**request["preparation"]["immersion"], "language": "xx"}
            refused = await client.post(
                workspace + "/attempts",
                json={
                    **request,
                    "preparation": {**request["preparation"], "immersion": retired},
                },
            )
            assert refused.status_code == 422
            created = await client.post(workspace + "/attempts", json=request)
            receipt = CommandResult.model_validate(created.json())
            assert not receipt.replayed
            again = await client.post(workspace + "/attempts", json=request)
            assert CommandResult.model_validate(again.json()).replayed
            path = f"/api/v1/training/attempts/{receipt.resource_id}"
            own = AttemptView.model_validate((await client.get(path)).json())
            assert own.expires_at is None and own.preparation.immersion is not None
            assert own.preparation.immersion.explanation == "fr"
            assert own.preparation.immersion.language == "zh-CN"
            assert own.card is None and own.debriefs == []
            client.cookies.set("lia_session", peer_session.session_id)
            assert (await client.get(path)).status_code == 404
            assert (
                TrainingWorkspace.model_validate((await client.get(workspace)).json()).history_total
                == 0
            )
            client.cookies.set("lia_session", session.session_id)
            monkeypatch.setattr(settings, "language_quarter_enabled", False)
            retained = TrainingWorkspace.model_validate((await client.get(workspace)).json())
            assert not retained.can_create and [row.id for row in retained.history] == [own.id]
            erased = await client.request(
                "DELETE", path, json={"command_id": str(uuid4()), "revision": own.revision}
            )
            assert CommandResult.model_validate(erased.json()).resource_id == own.id
            assert (await client.get(path)).status_code == 404
    finally:
        await store.delete_session(peer_session.session_id)
        await store.delete_session(session.session_id)


async def test_an_edit_that_changes_the_language_moves_the_session_to_that_language(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    """The open-session rule reads the session's language: an edit cannot slip past it."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        italian = await _language_attempt(db, owner, "it")
        moved = await _language_attempt(db, owner, "es")
        await db.commit()
        await _control(db, owner, italian, 1, "start")
        await TrainingService(db).edit(
            owner,
            moved,
            UpdatePreparation(command_id=uuid4(), revision=1, preparation=_encounter("it")),
        )
        await db.commit()
        row = await db.get(TrainingAttempt, moved, populate_existing=True)
        assert row is not None and row.practice_language == "it"
        assert (
            await refusal_code(_control(db, owner, moved, 2, "start"))
            == "training_active_attempt_exists"
        )


async def test_a_language_session_keeps_what_it_taught_in_the_notebook_not_a_saved_copy(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        attempt = await _language_attempt(db, owner, "en")
        await db.commit()
        await _control(db, owner, attempt, 1, "start")
        await _control(db, owner, attempt, 2, "stop")
        await db.commit()
        assert (
            await refusal_code(
                TrainingSaved(db).save(
                    owner,
                    attempt,
                    SaveOutcome(command_id=uuid4(), revision=3, notes="Garder ce mot"),
                )
            )
            == "training_feature_conflict"
        )


async def test_each_language_lists_its_own_sessions(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    """Every practised language is its own world: its history holds its sessions alone."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        italian = {await _language_attempt(db, owner, "it") for _ in range(2)}
        spanish = await _language_attempt(db, owner, "es")
        await db.commit()
        own = await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0, language="it")
        assert {row.id for row in own.history} == italian and own.history_total == 2
        other = await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0, language="es")
        assert [row.id for row in other.history] == [spanish] and other.history_total == 1
        every = await read_workspace(db, owner, TrainingFeature.LANGUAGE, 0)
        assert every.history_total == 3


def _situation(**overrides: object) -> Preparation:
    """A catalogue situation, the card's own kind of session."""
    return Preparation(
        title="Changer mon billet",
        goal="Prendre le train de ce soir",
        immersion=profile(**overrides),
    )


async def _prepared(db: AsyncSession, owner: UUID, preparation: Preparation, modality: str) -> UUID:
    service = TrainingService(db, TrainingFeature.LANGUAGE)
    grant = await service.grant(owner)
    receipt = await service.create(
        owner,
        CreateAttempt.model_validate(
            {
                "command_id": uuid4(),
                "resource_id": grant.resource_id,
                "grant": grant.grant,
                "preparation": preparation.model_dump(mode="json"),
                "modality": modality,
            }
        ),
    )
    return receipt.resource_id


def _edit(
    revision: int, preparation: Preparation, modality: str | None = None
) -> UpdatePreparation:
    return UpdatePreparation.model_validate(
        {
            "command_id": uuid4(),
            "revision": revision,
            "preparation": preparation.model_dump(mode="json"),
            "modality": modality,
        }
    )


async def test_back_to_preparation_keeps_the_paid_card_while_what_it_was_written_from_stays(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    """The modality, the opener and how corrections are given never cost the card again."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        attempt = await _prepared(db, owner, _situation(), "written")
        await install_card(db, attempt)
        await db.commit()
        service = TrainingService(db)
        await service.edit(owner, attempt, _edit(1, _situation(corrections="inline"), "live"))
        await db.commit()
        view = await service.read(owner, attempt)
        assert view.modality == "live" and view.card is not None
        await service.edit(owner, attempt, _edit(2, _situation(corrections="inline", level="B2")))
        await db.commit()
        view = await service.read(owner, attempt)
        # The level the card was written for changed: a new card is asked for; the modality stays.
        assert view.card is None and view.modality == "live"
        assert view.preparation.immersion is not None and view.preparation.immersion.level == "B2"


async def test_an_exercise_set_is_never_edited_into_a_spoken_session(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], both_enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    drill = _situation(activity="drill", situation=None, focus="Les articles")
    async with AsyncSession(async_engine) as db:
        exercises = await _prepared(db, owner, drill, "written")
        spoken = await _prepared(db, owner, _situation(), "live")
        await db.commit()
        service = TrainingService(db)
        assert (
            await refusal_code(service.edit(owner, exercises, _edit(1, drill, "live")))
            == "language_drill_written_only"
        )
        await db.rollback()
        # A spoken session edited into an exercise set without naming a modality is refused too.
        assert (
            await refusal_code(service.edit(owner, spoken, _edit(1, drill)))
            == "language_drill_written_only"
        )
