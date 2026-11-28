"""The operator's two doors on lost originals (ADR-395 §7).

Mounted BEFORE the ``/{space_id}`` routes of the space router (a literal
``admin`` would otherwise be read as a space id); it inherits the prefix, the
tags and the capability gate. The survey is read-only; the restoration takes
the instance's one claim and runs in the background — the next survey says
what came back.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from src.core.session_dependencies import get_current_superuser_session
from src.domains.rag_spaces.original_restoration import (
    restoration_running,
    scan_lost_originals,
    start_restoration,
)
from src.domains.rag_spaces.schemas import (
    LostOriginalsRestorationResponse,
    LostOriginalsSurveyResponse,
)
from src.domains.users.models import User

router = APIRouter()


@router.get(
    "/admin/originals",
    response_model=LostOriginalsSurveyResponse,
    summary="Survey the lost originals of personal documents (admin)",
)
async def survey_lost_originals(
    user: User = Depends(get_current_superuser_session),
) -> LostOriginalsSurveyResponse:
    """Count the personal documents whose original is gone, by its way back."""
    scan = await scan_lost_originals()
    return LostOriginalsSurveyResponse(
        checked=scan.checked,
        lost_by_source=dict(scan.lost_by_source),
        accounts=scan.accounts,
        restorable=scan.restorable,
        left_to_person=scan.left_to_person,
        running=await restoration_running(),
    )


@router.post(
    "/admin/originals/restore",
    response_model=LostOriginalsRestorationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Bring lost originals back from their sources (admin)",
)
async def restore_lost_originals(
    user: User = Depends(get_current_superuser_session),
) -> LostOriginalsRestorationResponse:
    """Ask every source again for its lost originals and re-project every record."""
    plan = await start_restoration()
    return LostOriginalsRestorationResponse(
        from_sources=plan.from_sources,
        from_records=plan.from_records,
        left_to_person=plan.left_to_person,
    )
