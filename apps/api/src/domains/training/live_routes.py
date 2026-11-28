"""Private native Live doors remain mounted so withdrawal can never hide Stop or recovery."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select

from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.conversations.live_models import LiveReservation
from src.domains.live.binding import session_work
from src.domains.live.schemas import LiveOfferRequest, LiveOfferResponse
from src.domains.live.service import LiveService
from src.domains.training.decision import file_live_decision
from src.domains.training.errors import refuse
from src.domains.training.live_closing import close_connection, release_closed_cache, status_of
from src.domains.training.live_evidence import acknowledge
from src.domains.training.live_offer_exchange import exchange_private_offer
from src.domains.training.live_runtime import open_connection
from src.domains.training.live_schemas import (
    TrainingLiveClose,
    TrainingLiveConnection,
    TrainingLiveEvidence,
    TrainingLiveStart,
    TrainingLiveStatus,
)
from src.domains.training.live_usage import record_observation, usage_view
from src.domains.training.live_usage_closing import with_personal_usage
from src.domains.training.live_usage_schemas import PersonalLiveUsage, TrainingLiveUsageReport
from src.domains.training.schemas import CommandResult
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter()


@router.post("/live/{identity}/offer", response_model=LiveOfferResponse)
async def exchange_live_offer(
    identity: UUID,
    payload: LiveOfferRequest,
    user: User = Depends(get_current_active_session_for_stream),
) -> LiveOfferResponse:
    """Exchange one private WebRTC offer on the selected provider's own API key."""
    async with get_db_context() as db:
        return await exchange_private_offer(
            LiveService(db), user, identity, payload, language=normalize_language(user.language)
        )


@router.post("/live/{identity}/close", response_model=TrainingLiveStatus)
async def close_live(
    identity: UUID,
    payload: TrainingLiveClose,
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingLiveStatus:
    """Join an explicitly stopped local transport without a model, relay or cached source read.

    The connection is then filed once in the decision register: a voice run LIA set up for the
    person, on their own key (``decision.file_live_decision``).
    """
    async with get_db_context() as db:
        result = await close_connection(db, user.id, identity, payload)
    await file_live_decision(user_id=user.id, session=identity)
    await release_closed_cache(user.id, identity)
    return await with_personal_usage(user, result)


@router.post("/live/{identity}/usage", response_model=PersonalLiveUsage)
async def publish_live_usage(
    identity: UUID,
    payload: TrainingLiveUsageReport,
    user: User = Depends(get_current_active_session_for_stream),
) -> PersonalLiveUsage:
    """Retain cumulative indicative figures, including when new practice is disabled."""
    async with get_db_context() as db:
        row = await record_observation(
            db, user.id, identity, payload.generation, payload.observation
        )
        if row is None:
            refuse("training_live_unavailable", 404)
        return usage_view(row)


@router.post("/live/{identity}/evidence", response_model=CommandResult)
async def publish_live_evidence(
    identity: UUID,
    payload: TrainingLiveEvidence,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Acknowledge only the current native generation, outside all ordinary transcript paths."""
    async with get_db_context() as db:
        async with session_work(
            LiveService(db),
            user,
            identity.hex,
            language=normalize_language(user.language),
            purpose="training",
        ) as work:
            result = await acknowledge(db, work, payload)
            await db.commit()
            return result


@router.post("/attempts/{identity}/live", response_model=TrainingLiveConnection)
async def start_live(
    identity: UUID,
    payload: TrainingLiveStart,
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingLiveConnection:
    """Explicit personal-key connection, with current source/feature/Live gates at admission."""
    async with get_db_context() as db:
        return await open_connection(
            LiveService(db),
            user,
            identity,
            payload,
            language=normalize_language(user.language),
        )


@router.get("/live/{identity}", response_model=TrainingLiveStatus)
async def read_live(
    identity: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingLiveStatus:
    """Recover facts after an uncertain start or close; no secret or private words are replayed."""
    async with get_db_context() as db:
        row = await db.scalar(
            select(LiveReservation).where(
                LiveReservation.user_id == user.id,
                LiveReservation.stream_id == identity.hex,
                LiveReservation.attempt_id.is_not(None),
            )
        )
        if row is None or row.attempt_id is None or row.generation is None:
            refuse("training_live_unavailable", 404)
        result = status_of(row)
    await release_closed_cache(user.id, identity)
    return await with_personal_usage(user, result)
