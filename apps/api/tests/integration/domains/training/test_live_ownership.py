"""Native ordinary/training Live races, privacy withdrawal and joined ownership."""

import asyncio
import json
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from google import genai
from google.genai import types as genai_types
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request

from src.core.config import settings
from src.core.conversation_execution import (
    ExecutionKind,
    ExecutionPhase,
    ExecutionRevoked,
    LiveOccupied,
    ReservedWork,
    RunBusy,
)
from src.core.conversation_publication import PinnedReservationPublication
from src.core.conversation_source import current_conversation_source
from src.core.exceptions import BaseAPIException
from src.core.reservation_work import reservation_work_scope
from src.core.security.utils import encrypt_data
from src.core.training import TrainingFeature
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.execution_models import ConversationExecution
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.models import Conversation
from src.domains.conversations.publication_repository import ConversationPublicationRepository
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.live.service import LiveService
from src.domains.live.session_store import LiveSessionStore
from src.domains.system_settings.models import SystemSettingKey
from src.domains.system_settings.service import write_setting
from src.domains.training.checkpoint_schemas import CheckpointRequest
from src.domains.training.checkpoints import TrainingCheckpoints
from src.domains.training.controls import TrainingControls
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.execution_store import admit_capacity
from src.domains.training.executions import TrainingExecutions
from src.domains.training.language_captions import confirm_caption
from src.domains.training.language_live import remaining_duration
from src.domains.training.language_quarter import eligible_dialogue
from src.domains.training.live_closing import close_connection, release_closed_cache
from src.domains.training.live_evidence import acknowledge
from src.domains.training.live_runtime import open_connection
from src.domains.training.live_schemas import (
    LiveSegmentReport,
    TrainingLiveClose,
    TrainingLiveEvidence,
    TrainingLiveStart,
)
from src.domains.training.live_usage import owned_usage, record_observation
from src.domains.training.live_usage_schemas import LiveUsageObservation
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import lock_owner
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import (
    ConfirmCaption,
    ControlCommand,
    CreateAttempt,
    Preparation,
    RevisionCommand,
    SourceSelection,
)
from src.domains.training.service import TrainingService
from src.domains.users.account_cleanup import refuse_account_writers
from src.domains.users.models import User
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import TicketUpdate
from src.domains.workboard.service import WorkboardService
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.cache.redis import get_redis_cache
from tests.helpers.committed_users import commit_owner
from tests.helpers.language_sessions import install_card, profile

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("live_attempt", ["theatre", "language"], indirect=True)
async def test_private_open_uses_the_native_sdk_key_capacity_and_no_ordinary_context(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep native SQL/Redis/admission/SDK and the real offer verdict; replace HTTP only."""
    owner, attempt = live_attempt
    model = "gemini-3.8-live"
    # An explicitly declared inert tariff fixture, read by the genuine native price door.
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {
                model: CachedModelPrice(
                    1, 2, 0.1, audio_input_unit_price=3, audio_output_unit_price=4
                )
            },
            1,
            1,
        ),
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        db.add(
            Connector(
                user_id=owner,
                connector_type=ConnectorType.GEMINI_LIVE,
                status=ConnectorStatus.ACTIVE,
                scopes=[],
                credentials_encrypted=encrypt_data(
                    json.dumps({"api_key": "inert-private-live-key"})
                ),
                connector_metadata={"model": model, "voice": "Kore"},
            )
        )
        await db.commit()
        user = await db.get(User, owner)
        assert user is not None
        await db.commit()
        captured: list[httpx.Request] = []

        async def respond(request: httpx.Request) -> httpx.Response:
            assert not db.in_transaction()
            async with AsyncSession(async_engine) as observer:
                assert (
                    await observer.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                            "AND state = 'idle in transaction'"
                        )
                    )
                    == 0
                )
            captured.append(request)
            assert request.headers["x-goog-api-key"] == "inert-private-live-key"
            return httpx.Response(200, json={"name": "auth_tokens/inert-private"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:

            def client(api_key: str) -> genai.Client:
                return genai.Client(
                    api_key=api_key, http_options=genai_types.HttpOptions(httpx_async_client=http)
                )

            monkeypatch.setattr("src.domains.live.providers.gemini.gemini_client_of", client)
            request = TrainingLiveStart(command_id=uuid4(), revision=2)
            attempt_row = await db.get(TrainingAttempt, attempt)
            assert attempt_row is not None
            language_quarter = attempt_row.feature == TrainingFeature.LANGUAGE
            expected = "PARTNER_BRIEF" if language_quarter else "Synthetic rehearsal"
            await db.commit()
            result = await open_connection(LiveService(db), user, attempt, request, language="en")
            assert len(captured) == 1 and result.purpose == "training"
            assert "conversation_id" not in result.model_dump()
            assert result.setup["systemInstruction"]["parts"][0]["text"].find(expected) >= 0
            assert "tools" not in result.setup and "sessionResumption" not in result.setup
            sent = json.loads(captured[0].content)
            assert "send_to_lia" not in json.dumps(sent)
            assert expected in json.dumps(sent)
            store = LiveSessionStore(await get_redis_cache())
            record = await store.get(owner)
            assert record is not None and record.purpose == "training" and not record.setup_inputs
            parent = await db.get(LiveReservation, record.lia_activity_id)
            assert parent is not None and parent.capacity_held
            assert not await db.scalar(
                select(func.count()).select_from(Conversation).where(Conversation.user_id == owner)
            )
            await db.commit()
            with pytest.raises(BaseAPIException):
                await open_connection(LiveService(db), user, attempt, request, language="en")
            await db.rollback()
            assert len(captured) == 1
            await _close_after_usage_refusal(db, owner, request.command_id, result.generation)
            await release_closed_cache(owner, request.command_id)
            assert await store.get(owner) is None


async def _close_after_usage_refusal(
    db: AsyncSession, owner: UUID, session: UUID, generation: int
) -> None:
    """A refused observation leaves the same close command free to settle the saved meter."""
    saved = LiveUsageObservation(
        reports=1, text_in=19, audio_in=0, text_out=0, audio_out=0, thoughts=0, seconds=7
    )
    await record_observation(db, owner, session, generation, saved)
    await db.commit()
    close = TrainingLiveClose(
        command_id=uuid4(), generation=generation, action="stop", transport_joined=True
    )
    # Representable counters, but the tariff captured at opening yields an unstorable cost.
    excessive = saved.model_copy(update={"text_in": 10**18})
    with pytest.raises(BaseAPIException) as refused:
        await close_connection(db, owner, session, close.model_copy(update={"usage": excessive}))
    assert refused.value.status_code == 422
    detail: object = refused.value.detail
    assert detail == {"error_code": "training_live_usage_invalid"}
    await db.rollback()
    for _ in range(2):  # A lost response replays the identical bare command.
        result = await close_connection(db, owner, session, close)
        assert result.phase == ExecutionPhase.CLOSED
        await db.commit()
    row = await owned_usage(db, owner, session)
    assert row is not None and row.finalized and row.tokens == 19 and row.seconds == 7


@pytest.fixture
async def live_attempt(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> tuple[UUID, UUID]:
    """Prepare and start privately through the same free doors used by HTTP."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "live_enabled", True)
    feature = TrainingFeature(getattr(request, "param", "theatre"))
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = TrainingService(db, feature)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(
                    title="Synthetic rehearsal",
                    goal="Ask for assistance",
                    immersion=(
                        profile(language="en", variant="en-GB")
                        if feature == TrainingFeature.LANGUAGE
                        else None
                    ),
                ),
                modality="live",
            ),
        )
        if feature == TrainingFeature.LANGUAGE:
            await install_card(db, grant.resource_id)
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
    return owner, grant.resource_id


async def _open(engine: AsyncEngine, owner: UUID, attempt: UUID, revision: int = 2) -> ReservedWork:
    """Commit one real opening contribution without contacting a voice provider."""
    async with AsyncSession(engine) as db:
        work = await ConversationReservationRepository(db).open_training(
            owner,
            attempt,
            revision,
            session_id=uuid4().hex,
            run_id=uuid4().hex,
            worker_id=uuid4(),
        )
        await db.commit()
        return work


async def test_training_owns_one_native_slot_and_no_discussion_or_relay(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    with reservation_work_scope(opening):
        assert current_conversation_source() is None
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        assert (
            await db.scalar(
                select(func.count()).select_from(Conversation).where(Conversation.user_id == owner)
            )
            == 0
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(ConversationExecution)
                .where(ConversationExecution.user_id == owner)
            )
            == 0
        )
        with pytest.raises(ExecutionRevoked):
            await ConversationPublicationRepository(db).resolve(
                PinnedReservationPublication(opening)
            )
        with pytest.raises(ExecutionRevoked):
            await repo.fork(opening, worker_id=uuid4(), purpose="relay")
        await db.rollback()
        assert await repo.finish(opening)
        await db.commit()
        closing = await repo.begin_closing(opening.admission, worker_id=uuid4())
        assert await repo.finish(closing)
        await db.commit()
        assert await repo.is_closed(opening.admission)


async def test_ordinary_and_training_race_share_one_native_authority(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        target = await ConversationCatalogueService(db).ensure_primary(owner)
        await db.commit()

    async def ordinary() -> bool:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                admission = await ConversationExecutionRepository(db).admit(
                    target,
                    run_id=uuid4().hex,
                    stream_id=uuid4().hex,
                    worker_id=uuid4(),
                    kind=ExecutionKind.LIVE,
                )
                await db.commit()
                return not isinstance(admission, RunBusy)
            except LiveOccupied:
                return False

    async def training() -> bool:
        try:
            await _open(async_engine, owner, attempt)
            return True
        except LiveOccupied:
            return False

    assert sum(await asyncio.gather(ordinary(), training())) == 1
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(LiveReservation)
                .where(
                    LiveReservation.user_id == owner, LiveReservation.phase != ExecutionPhase.CLOSED
                )
            )
            == 1
        )


async def test_pause_withdraws_generation_but_capacity_waits_for_the_last_join(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        await repo.finish(opening)
        request = await repo.begin(opening.admission, worker_id=uuid4(), purpose="request")
        await db.commit()
        await TrainingControls(db).apply(
            owner, attempt, ControlCommand(command_id=uuid4(), revision=3, action="pause")
        )
        await db.commit()
        with pytest.raises(ExecutionRevoked):
            await repo.require_current(request)
        await db.rollback()
        with pytest.raises(BaseAPIException):
            await admit_capacity(db, owner, attempt, await lock_owner(db, owner))
        await db.rollback()
        closing = await repo.begin_closing(opening.admission, worker_id=uuid4())
        assert await repo.finish(closing)
        await db.commit()
        assert not await repo.is_closed(opening.admission)
        assert await repo.finish(request)
        await db.commit()
        await TrainingControls(db).apply(
            owner, attempt, ControlCommand(command_id=uuid4(), revision=4, action="resume")
        )
        await db.commit()
    second = await _open(async_engine, owner, attempt, 5)
    assert second.admission.destination != opening.admission.destination
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        with pytest.raises(ExecutionRevoked):
            await ConversationReservationRepository(db).require_current(request)


async def test_erasure_and_unknown_work_never_release_the_common_owner(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        await repo.mark_unknown(opening)
        await db.commit()
        await TrainingService(db).delete(
            owner, attempt, RevisionCommand(command_id=uuid4(), revision=3)
        )
        await db.commit()
        assert await db.get(TrainingAttempt, attempt) is None
        assert not await repo.retire_idle(opening.admission)
        assert not await repo.finish(opening)
        await db.rollback()
        with pytest.raises(ValueError):
            await repo.close_stopped(opening.admission, stopped_workers={uuid4()})
        await db.rollback()
        assert await repo.close_stopped(opening.admission, stopped_workers={opening.worker_id})
        await db.commit()
        assert await repo.is_closed(opening.admission)


async def test_forged_ordinary_target_cannot_publish_with_a_valid_native_token(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        primary = await ConversationCatalogueService(db).ensure_primary(owner)
        await db.commit()
        forged = replace(opening, admission=replace(opening.admission, destination=primary))
        with pytest.raises(ExecutionRevoked):
            await ConversationPublicationRepository(db).resolve(
                PinnedReservationPublication(forged)
            )


@pytest.mark.parametrize(
    "setting",
    [SystemSettingKey.CAPABILITY_THEATRE_ENABLED, SystemSettingKey.CAPABILITY_LIVE_ENABLED],
)
async def test_off_on_cycle_cannot_revive_a_connection_and_deletion_waits_for_unknown_work(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    setting: SystemSettingKey,
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
        for enabled in (False, True):
            await write_setting(
                db,
                setting,
                enabled,
                action="training_test_capability",
                admin_user_id=owner,
                request=request,
                change_reason="Disposable authority test",
            )
        with pytest.raises(ExecutionRevoked):
            await repo.require_current(opening)
        await db.rollback()
        await repo.mark_unknown(opening)
        user = await db.get(User, owner)
        assert user is not None
        user.is_active = False
        await db.commit()
        with pytest.raises(BaseAPIException) as blocked:
            await refuse_account_writers(db, owner)
        assert blocked.value.status_code == 409
        await db.rollback()
        assert await repo.close_stopped(opening.admission, stopped_workers={opening.worker_id})
        await db.commit()
        await refuse_account_writers(db, owner)


async def test_native_source_revocation_and_live_publication_follow_the_same_lock_order(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "workboard_enabled", True)
    monkeypatch.setattr(settings, "live_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        ticket = WorkboardTicket(
            owner_user_id=owner, title="Synthetic request", description="Selected context"
        )
        db.add(ticket)
        await db.commit()
        service = TrainingService(db)
        preview = await service.ticket_preview(owner, ticket.id)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Synthetic rehearsal", goal="Ask for help"),
                modality="live",
                source=SourceSelection(ticket_id=ticket.id, digest=preview.digest),
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
    opening = await _open(async_engine, owner, grant.resource_id)

    async def withdraw_source() -> None:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            user = await db.get(User, owner)
            assert user is not None
            await WorkboardService(db).update(
                user, ticket.id, TicketUpdate(description="Changed context")
            )
            await db.commit()

    async def publication() -> None:
        async with AsyncSession(async_engine) as db:
            try:
                await ConversationReservationRepository(db).require_current(opening)
                await db.commit()
            except ExecutionRevoked:
                await db.rollback()

    await asyncio.wait_for(asyncio.gather(withdraw_source(), publication()), timeout=10)
    async with AsyncSession(async_engine) as db:
        repo = ConversationReservationRepository(db)
        with pytest.raises(ExecutionRevoked):
            await repo.require_current(opening)
        await db.rollback()
        row = await db.get(LiveReservation, opening.admission.activity_id)
        assert row is not None and row.revoked_at is not None and row.phase != ExecutionPhase.CLOSED
        assert await repo.finish(opening)
        await db.commit()
        closing = await repo.begin_closing(opening.admission, worker_id=uuid4())
        assert await repo.finish(closing)
        await db.commit()


async def test_live_captions_are_once_only_and_close_seals_the_generation(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    session = UUID(opening.admission.stream_id)
    report = LiveSegmentReport(
        segment_id=uuid4(),
        sequence=1,
        speaker="person",
        text="I need more time.",
        status="complete",
        finality="provider_turn_complete",
        playback="unknown",
    )
    request = TrainingLiveEvidence(command_id=uuid4(), revision=3, generation=1, segments=[report])
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        await repo.finish(opening)
        work = await repo.begin(opening.admission, worker_id=uuid4(), purpose="request")
        await db.commit()
        first = await acknowledge(db, work, request)
        await db.commit()
        assert first.revision == 4 and not first.replayed
        assert (await acknowledge(db, work, request)).replayed
        await db.commit()
        view = await TrainingService(db).read(owner, attempt)
        assert len(view.evidence) == 1
        assert view.evidence[0].text == report.text
        assert view.evidence[0].live == report.origin(session, 1)
        await db.commit()
        close = TrainingLiveClose(
            command_id=uuid4(), generation=1, action="pause", transport_joined=True
        )
        pending = await close_connection(db, owner, session, close)
        await db.commit()
        assert pending.phase == ExecutionPhase.DRAINING
        with pytest.raises(ExecutionRevoked):
            await acknowledge(
                db, work, request.model_copy(update={"command_id": uuid4(), "revision": 5})
            )
        await db.rollback()
        assert await repo.finish(work)
        await db.commit()
        joined = await close_connection(db, owner, session, close)
        assert joined.phase == ExecutionPhase.CLOSED
        view = await TrainingService(db).read(owner, attempt)
        assert view.phase == "paused" and len(view.evidence) == 1
        assert not await db.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.user_id == owner)
        )


@pytest.mark.parametrize(
    ("speaker", "status", "words"),
    [("person", "partial", "I was"), ("person", "missing", ""), ("actor", "complete", "Why?")],
)
async def test_coaching_requires_quotable_personal_words_before_reserving_spend(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    speaker: str,
    status: str,
    words: str,
) -> None:
    """Actual encrypted native observations cannot buy a coach with no admissible quote."""
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    report = LiveSegmentReport.model_validate(
        {
            "segment_id": uuid4(),
            "sequence": 1,
            "speaker": speaker,
            "text": words,
            "status": status,
            "finality": "connection_end",
            "playback": "unknown",
        }
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        await acknowledge(
            db,
            opening,
            TrainingLiveEvidence(command_id=uuid4(), revision=3, generation=1, segments=[report]),
        )
        await db.commit()
        await ConversationReservationRepository(db).finish(opening)
        await db.commit()
        await close_connection(
            db,
            owner,
            UUID(opening.admission.stream_id),
            TrainingLiveClose(
                command_id=uuid4(), generation=1, action="stop", transport_joined=True
            ),
        )
        await db.commit()
        view = await TrainingService(db).read(owner, attempt)
        assert view.phase == "review"
        with pytest.raises(BaseAPIException) as refused:
            await TrainingExecutions(db).reserve(
                owner,
                attempt,
                RunRequest(command_id=uuid4(), revision=view.revision, purpose="feedback"),
            )
        assert refused.value.status_code == 422
        await db.rollback()
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingExecution)
                .where(TrainingExecution.user_id == owner)
            )
            == 0
        )


async def test_free_close_drains_opening_and_erased_or_unknown_generations(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    session = UUID(opening.admission.stream_id)
    close = TrainingLiveClose(
        command_id=uuid4(), generation=1, action="stop", transport_joined=True
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        await TrainingService(db).delete(
            owner, attempt, RevisionCommand(command_id=uuid4(), revision=3)
        )
        await db.commit()
        pending = await close_connection(db, owner, session, close)
        await db.commit()
        assert pending.phase == ExecutionPhase.DRAINING
        assert await db.get(TrainingAttempt, attempt) is None
        await repo.mark_unknown(opening)
        await db.commit()
        repeated = await close_connection(db, owner, session, close)
        await db.commit()
        assert repeated.phase == ExecutionPhase.RECOVERING
        assert not await repo.finish(opening)
        await db.commit()
        assert not await repo.is_closed(opening.admission)


@pytest.mark.parametrize("fault", ["gap", "rewrite", "generation"])
async def test_live_evidence_rejects_gaps_rewrites_and_stale_generation(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], fault: str
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    report = LiveSegmentReport(
        segment_id=uuid4(),
        sequence=1,
        speaker="actor",
        text="Can we discuss it?",
        status="interrupted",
        finality="connection_end",
        playback="unknown",
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        await acknowledge(
            db,
            opening,
            TrainingLiveEvidence(command_id=uuid4(), revision=3, generation=1, segments=[report]),
        )
        await db.commit()
        changes: dict[str, object] = (
            {"sequence": 3, "segment_id": uuid4()}
            if fault == "gap"
            else {"text": "Invented replacement"}
        )
        changed = LiveSegmentReport.model_validate({**report.model_dump(), **changes})
        with pytest.raises(BaseAPIException):
            await acknowledge(
                db,
                opening,
                TrainingLiveEvidence(
                    command_id=uuid4(),
                    revision=4,
                    generation=2 if fault == "generation" else 1,
                    segments=[changed],
                ),
            )
        await db.rollback()
        view = await TrainingService(db).read(owner, attempt)
        assert len(view.evidence) == 1 and view.evidence[0].text == report.text


@pytest.mark.parametrize("live_attempt", ["language"], indirect=True)
async def test_uncertain_language_caption_must_be_confirmed_before_retry(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID]
) -> None:
    owner, attempt = live_attempt
    opening = await _open(async_engine, owner, attempt)
    session = UUID(opening.admission.stream_id)
    partial = LiveSegmentReport(
        segment_id=uuid4(),
        sequence=1,
        speaker="person",
        text="At seven",
        status="partial",
        finality="client_quiet",
        playback="unknown",
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        repo = ConversationReservationRepository(db)
        await repo.finish(opening)
        await db.commit()
        work = await repo.begin(opening.admission, worker_id=uuid4(), purpose="request")
        await db.commit()
        await acknowledge(
            db,
            work,
            TrainingLiveEvidence(command_id=uuid4(), revision=3, generation=1, segments=[partial]),
        )
        await db.commit()
        await repo.finish(work)
        await db.commit()
        await close_connection(
            db,
            owner,
            session,
            TrainingLiveClose(
                command_id=uuid4(), generation=1, action="pause", transport_joined=True
            ),
        )
        await db.commit()
        service = TrainingService(db, TrainingFeature.LANGUAGE)
        view = await service.read(owner, attempt)
        assert not eligible_dialogue(view.evidence)
        with pytest.raises(BaseAPIException):
            await TrainingCheckpoints(db).create(
                owner,
                attempt,
                CheckpointRequest(command_id=uuid4(), revision=view.revision, watermark=1),
            )
        await db.rollback()
        view = await service.read(owner, attempt)
        reservation = await db.scalar(
            select(LiveReservation).where(
                LiveReservation.user_id == owner, LiveReservation.attempt_id == attempt
            )
        )
        assert reservation is not None and reservation.closed_at is not None
        budget = timedelta(seconds=settings.language_quarter_live_max_seconds)
        assert await remaining_duration(db, owner, attempt) == budget - (
            reservation.closed_at - reservation.created_at
        )
        reservation.created_at = reservation.closed_at - budget
        await db.flush()
        with pytest.raises(BaseAPIException) as spent:
            await remaining_duration(db, owner, attempt)
        detail: object = spent.value.detail
        assert detail == {"error_code": "language_live_duration_spent"}
        await db.rollback()
        view = await service.read(owner, attempt)
        original = view.evidence[0]
        command = ConfirmCaption(
            command_id=uuid4(), revision=view.revision, text="At seventeen forty."
        )
        receipt = await confirm_caption(db, owner, attempt, original.id, command)
        assert (await confirm_caption(db, owner, attempt, original.id, command)).replayed
        reread = await service.read(owner, attempt)
        assert [piece.text for piece in reread.evidence] == ["At seven", "At seventeen forty."]
        assert [piece.text for piece in eligible_dialogue(reread.evidence)] == [
            "At seventeen forty."
        ]
        checkpoint = await TrainingCheckpoints(db).create(
            owner,
            attempt,
            CheckpointRequest(command_id=uuid4(), revision=receipt.revision, watermark=2),
        )
        assert checkpoint.checkpoint_id
        grant = await service.grant(owner)
        child = await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=view.preparation,
                modality="written",
                checkpoint_id=checkpoint.checkpoint_id,
            ),
        )
        retry = await service.read(owner, child.resource_id)
        assert retry.parent_attempt_id == attempt and [
            (item.text, item.sequence) for item in retry.evidence
        ] == [("At seventeen forty.", 1)]
        # The retry replays the same scene from the card it was played from.
        assert retry.card is not None and retry.card == view.card
