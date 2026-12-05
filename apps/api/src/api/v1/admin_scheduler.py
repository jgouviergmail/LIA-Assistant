"""The jobs' agenda for the administration: superuser, read-only.

ADR-046 amendment 2026-12-04. No domain owns the process's scheduler, so its
read lives with the HTTP layer, as the health routes do. It serves what the
scheduler's LEADER published: the worker answering is rarely the leader, and
only the leader's running scheduler knows when each job runs next.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from src.core.config import settings
from src.core.security.authorization import require_superuser
from src.core.session_dependencies import get_current_active_session
from src.domains.users.models import User
from src.infrastructure.scheduler.agenda import SchedulerAgenda, read_agenda

router = APIRouter(prefix="/admin/scheduler", tags=["Admin", "Scheduler"])


class SchedulerAgendaResponse(BaseModel):
    """The agenda, or why there is none to show."""

    agenda: SchedulerAgenda | None = Field(
        ...,
        description=(
            "What the leader last published; None when no leader published within "
            "the snapshot's lifetime (starting, no leader, or a leader that stopped)."
        ),
    )
    publish_interval_seconds: int = Field(
        ...,
        description="How often the leader publishes it (SCHEDULER_AGENDA_PUBLISH_INTERVAL_SECONDS).",
    )


@router.get(
    "/agenda",
    response_model=SchedulerAgendaResponse,
    summary="The jobs' agenda",
    description=(
        "Every background job the platform runs: its cadence, and when it runs next, "
        "as the scheduler's leader published them."
    ),
)
async def get_scheduler_agenda(
    current_user: User = Depends(get_current_active_session),
) -> SchedulerAgendaResponse:
    """Serve the agenda the leader published (superuser only)."""
    require_superuser(current_user, "read the scheduler's agenda")
    return SchedulerAgendaResponse(
        agenda=await read_agenda(),
        publish_interval_seconds=settings.scheduler_agenda_publish_interval_seconds,
    )
