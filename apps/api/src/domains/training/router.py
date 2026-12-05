"""Cookie-authenticated private rehearsal; retained reads and erasure stay available."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, UploadFile

from src.core.config import settings
from src.core.constants import TRAINING_CREATIONS_PER_DAY, TRAINING_DOCUMENT_UPLOADS_PER_MINUTE
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.private_http import private_response
from src.core.session_dependencies import get_current_active_session_for_stream
from src.core.training import PracticeLanguage
from src.domains.shared.private_bulk import BulkErasure
from src.domains.training import commands
from src.domains.training.authority import lock_authority
from src.domains.training.bulk import erase_entries
from src.domains.training.checkpoint_schemas import CheckpointRequest
from src.domains.training.checkpoints import TrainingCheckpoints
from src.domains.training.controls import TrainingControls
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.documents import read_document
from src.domains.training.executions import TrainingExecutions
from src.domains.training.features import training_policy
from src.domains.training.grants import fingerprint
from src.domains.training.language_captions import confirm_caption
from src.domains.training.language_drills import submit_drill
from src.domains.training.live_routes import router as live_router
from src.domains.training.mail_routes import router as mail_router
from src.domains.training.model_config import require_http_contract
from src.domains.training.notes import TrainingNotes
from src.domains.training.recovery import release_dead_producers
from src.domains.training.repository import TrainingRepository
from src.domains.training.run_reads import read_run, recover_command
from src.domains.training.run_schemas import RunRequest, RunView
from src.domains.training.runner import serve
from src.domains.training.saved_routes import router as saved_router
from src.domains.training.schemas import (
    AttemptView,
    BulkErase,
    CommandResult,
    ConfirmCaption,
    ControlCommand,
    CreateAttempt,
    GrantView,
    RevisionCommand,
    SourcePreview,
    SubmitDrill,
    UpdateNotes,
    UpdatePreparation,
)
from src.domains.training.service import TrainingService
from src.domains.training.types import TrainingFeature
from src.domains.training.workspace import read_workspace
from src.domains.training.workspace_schemas import TrainingWorkspace
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter
from src.infrastructure.streaming.live_orphans import release_dead_live_work

router = APIRouter(prefix="/training", tags=["Training"], dependencies=[Depends(private_response)])
router.include_router(live_router)
router.include_router(saved_router)
router.include_router(mail_router)
_creation_limit = create_user_rate_limiter(
    "training_grant", TRAINING_CREATIONS_PER_DAY, authenticate=get_current_active_session_for_stream
)
_document_limit = create_user_rate_limiter(
    "training_document",
    TRAINING_DOCUMENT_UPLOADS_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)


@router.post(
    "/theatre/documents/preview",
    response_model=TrainingDocument,
    dependencies=[Depends(_document_limit)],
)
async def preview_document(
    file: UploadFile,
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingDocument:
    """Read a volunteered file off-loop, without a session spanning extraction or any persistence."""
    async with get_db_context() as db:
        await lock_authority(db, user.id, new_act=True, feature=TrainingFeature.THEATRE)
    document = await read_document(file)
    async with get_db_context() as db:
        await lock_authority(db, user.id, new_act=True, feature=TrainingFeature.THEATRE)
    return document


@router.post("/theatre/grants", response_model=GrantView, dependencies=[Depends(_creation_limit)])
async def create_grant(user: User = Depends(get_current_active_session_for_stream)) -> GrantView:
    """Offer a bounded preparation identity, without a model call."""
    async with get_db_context() as db:
        return await TrainingService(db).grant(user.id)


@router.get("/theatre", response_model=TrainingWorkspace)
async def get_workspace(
    offset: int = Query(default=0, ge=0, description="Private dated history offset"),
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingWorkspace:
    """Read retained Theatre history and current offers without starting work."""
    async with get_db_context() as db:
        return await read_workspace(db, user.id, TrainingFeature.THEATRE, offset)


@router.post("/theatre/attempts", response_model=CommandResult)
async def create_attempt(
    payload: CreateAttempt, user: User = Depends(get_current_active_session_for_stream)
) -> CommandResult:
    """Prepare explicit private words idempotently."""
    async with get_db_context() as db:
        return await TrainingService(db).create(user.id, payload)


@router.post("/language/grants", response_model=GrantView, dependencies=[Depends(_creation_limit)])
async def create_language_grant(
    user: User = Depends(get_current_active_session_for_stream),
) -> GrantView:
    """Offer a bounded preparation identity, without a model call."""
    async with get_db_context() as db:
        return await TrainingService(db, TrainingFeature.LANGUAGE).grant(user.id)


@router.get("/language", response_model=TrainingWorkspace)
async def get_language_workspace(
    offset: int = Query(default=0, ge=0, description="Private dated history offset"),
    language: PracticeLanguage | None = Query(
        default=None, description="Practised language whose sessions the history lists"
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> TrainingWorkspace:
    """Read retained Language history and current offers without starting work."""
    async with get_db_context() as db:
        return await read_workspace(
            db, user.id, TrainingFeature.LANGUAGE, offset, language=language
        )


@router.post("/language/attempts", response_model=CommandResult)
async def create_language_attempt(
    payload: CreateAttempt, user: User = Depends(get_current_active_session_for_stream)
) -> CommandResult:
    """Prepare explicit private words idempotently."""
    async with get_db_context() as db:
        return await TrainingService(db, TrainingFeature.LANGUAGE).create(user.id, payload)


@router.get("/theatre/ticket-preview/{identity}", response_model=SourcePreview)
async def preview_ticket(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> SourcePreview:
    """Show the exact optional source before its words enter a rehearsal."""
    async with get_db_context() as db:
        return await TrainingService(db).ticket_preview(user.id, identity)


@router.get("/attempts/{identity}", response_model=AttemptView)
async def read_attempt(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> AttemptView:
    """Read owned, unexpired preparation even when new acts are disabled."""
    async with get_db_context() as db:
        return await TrainingService(db).read(user.id, identity)


@router.patch("/attempts/{identity}/preparation", response_model=CommandResult)
async def edit_preparation(
    identity: UUID,
    payload: UpdatePreparation,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Replace a preparation at its observed revision."""
    async with get_db_context() as db:
        return await TrainingService(db).edit(user.id, identity, payload)


@router.post("/bulk-delete", response_model=BulkErasure)
async def bulk_delete(
    payload: BulkErase, user: User = Depends(get_current_active_session_for_stream)
) -> BulkErasure:
    """Delete the selected history entries, each answered; nothing else changes."""
    async with get_db_context() as db:
        return await erase_entries(db, user.id, payload)


@router.delete("/attempts/{identity}", response_model=CommandResult)
async def delete_attempt(
    identity: UUID,
    payload: RevisionCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Erase owned words; a response loss cannot recreate them."""
    async with get_db_context() as db:
        return await TrainingService(db).delete(user.id, identity, payload)


@router.patch("/attempts/{identity}/notes", response_model=CommandResult)
async def write_notes(
    identity: UUID,
    payload: UpdateNotes,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Save personal notes without invoking a model or extending content retention."""
    async with get_db_context() as db:
        return await TrainingNotes(db).write(user.id, identity, payload)


@router.post("/attempts/{identity}/controls", response_model=CommandResult)
async def control_attempt(
    identity: UUID,
    payload: ControlCommand,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Apply a free explicit control; stopping remains available when disabled."""
    async with get_db_context() as db:
        return await TrainingControls(db).apply(user.id, identity, payload)


@router.post("/attempts/{identity}/runs", response_model=CommandResult)
async def request_model_run(
    identity: UUID,
    payload: RunRequest,
    request: Request,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """An explicit actor or coach request owns its execution through joined finalization."""
    async with get_db_context() as db:
        replay = await commands.replay(
            db,
            user.id,
            payload.command_id,
            fingerprint(payload.purpose, identity, payload.model_dump_json()),
        )
        if replay is not None:
            return replay
        feature = (await TrainingRepository(db).owned(user.id, identity)).feature
    policy = training_policy(feature)
    policy.require_purpose(payload.purpose)
    await enforce_usage_limit(user.id, layer=policy.slot_for(payload.purpose))
    snapshot = None
    # What dead workers left in the way — a training slot, a Live session's unfinished
    # work — is freed first, each in its own transaction (ADR-378 amendment 2026-12-04).
    await release_dead_producers(user.id)
    await release_dead_live_work(user.id)
    async with get_db_context() as db:
        result, producer = await TrainingExecutions(db).reserve(user.id, identity, payload)
        if producer is not None:
            snapshot = get_llm_config_for_agent(
                settings, policy.slot_for(payload.purpose)
            ).model_copy(deep=True)
            require_http_contract(policy.slot_for(payload.purpose), snapshot, payload.wait_seconds)
    if producer is not None and snapshot is not None:
        await serve(producer, payload.purpose, user.language, snapshot, request)
    return result


@router.get("/runs/{identity}", response_model=RunView)
async def read_model_run(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> RunView:
    """Read an owned execution even after its preparation was erased."""
    async with get_db_context() as db:
        return await read_run(db, user.id, identity)


@router.post("/attempts/{identity}/captions/{segment}/confirm", response_model=CommandResult)
async def confirm_language_caption(
    identity: UUID,
    segment: UUID,
    payload: ConfirmCaption,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Record what the learner meant while retaining the original transcription."""
    async with get_db_context() as db:
        return await confirm_caption(db, user.id, identity, segment, payload)


@router.post("/attempts/{identity}/drill-answers", response_model=CommandResult)
async def answer_language_drill(
    identity: UUID,
    payload: SubmitDrill,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Grade an exercise set's answers once, free, and end the set."""
    async with get_db_context() as db:
        return await submit_drill(db, user.id, identity, payload)


@router.post("/attempts/{identity}/checkpoints", response_model=CommandResult)
async def create_checkpoint(
    identity: UUID,
    payload: CheckpointRequest,
    user: User = Depends(get_current_active_session_for_stream),
) -> CommandResult:
    """Select an acknowledged passage; the create-preparation door performs its explicit retry."""
    async with get_db_context() as db:
        return await TrainingCheckpoints(db).create(user.id, identity, payload)


@router.get("/commands/{identity}/run", response_model=RunView)
async def recover_model_run(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> RunView:
    """Recover a lost acknowledgment without issuing any provider request."""
    async with get_db_context() as db:
        return await recover_command(db, user.id, identity)
