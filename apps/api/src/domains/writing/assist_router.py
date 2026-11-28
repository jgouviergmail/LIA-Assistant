"""Progress and cancellation for the writing assistant's private jobs."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from src.core.i18n import resolve_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.writing.assist_jobs import WritingJobs
from src.domains.writing.assist_model import model_for_writing
from src.domains.writing.assist_runner import run_writing_assist
from src.domains.writing.assist_schemas import AssistCommand, AssistReceipt, AssistUsagePage
from src.domains.writing.assist_usage import read_assist_usage
from src.domains.writing.errors import refuse
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/{document_id}/assists")


@router.post("", status_code=202, response_model=AssistReceipt)
async def request_assist(
    document_id: UUID,
    payload: AssistCommand,
    background: BackgroundTasks,
    user: User = Depends(get_current_active_session_for_stream),
) -> AssistReceipt:
    """Claim the exact version and close the admission transaction before dispatch."""
    if payload.use_web and not payload.research_query.strip():
        refuse("writing_search_query_required", 422)
    model = model_for_writing()
    async with get_db_context() as db:
        receipt, ticket = await WritingJobs(db).admit(
            user.id,
            document_id,
            payload,
            cost_micros=model.reserved_micros,
            timeout=model.timeout_seconds(),
        )
    if ticket is not None:
        background.add_task(run_writing_assist, ticket, model, resolve_language(user.language))
    return receipt


@router.get("", response_model=list[AssistReceipt])
async def recent_assists(
    document_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> list[AssistReceipt]:
    """Reconnect to recent attempts in this document."""
    async with get_db_context() as db:
        return await WritingJobs(db).recent(user.id, document_id)


@router.get("/usage", response_model=AssistUsagePage)
async def assist_usage(
    document_id: UUID,
    offset: int = Query(default=0, ge=0, description="Zero-based request history offset"),
    user: User = Depends(get_current_active_session_for_stream),
) -> AssistUsagePage:
    """Return the document's recorded spend and a page of individual requests."""
    async with get_db_context() as db:
        return await read_assist_usage(db, user.id, document_id, offset=offset)


@router.post("/{job_id}/cancel", response_model=AssistReceipt)
async def cancel_assist(
    document_id: UUID,
    job_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> AssistReceipt:
    """Withdraw the ability to publish this proposal."""
    async with get_db_context() as db:
        return await WritingJobs(db).cancel(user.id, document_id, job_id)
