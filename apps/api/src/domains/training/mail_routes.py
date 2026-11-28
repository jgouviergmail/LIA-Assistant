"""Cookie-authenticated selected mail previews; these routes never contact a mail provider."""

from uuid import UUID

from fastapi import APIRouter, Depends

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.training.mail_handoffs import TrainingMailHandoffs
from src.domains.training.mail_schemas import CreateMailHandoff, MailHandoffView
from src.domains.training.schemas import CommandResult
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter()


@router.post("/mail-handoffs", response_model=CommandResult)
async def create_mail_handoff(
    payload: CreateMailHandoff, user: User = Depends(get_current_active_session_for_stream)
) -> CommandResult:
    """File a reviewed selection without recipients, subject, or any provider write."""
    async with get_db_context() as db:
        return await TrainingMailHandoffs(db).create(user.id, payload)


@router.get("/mail-handoffs/{identity}", response_model=MailHandoffView)
async def read_mail_handoff(
    identity: UUID, user: User = Depends(get_current_active_session_for_stream)
) -> MailHandoffView:
    """Redeem the same composition identity; current source authority still governs its words."""
    async with get_db_context() as db:
        return await TrainingMailHandoffs(db).read(user.id, identity)
