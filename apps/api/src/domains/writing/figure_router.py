"""Ask for a figure of a Word document, and read what became of it.

The request is admitted and answered at once (202): the picture is produced by a background
run, and the editor reads the receipt until it names the picture — an image takes minutes,
longer than a request through a reverse proxy may last.
"""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends

from src.core.config import settings
from src.core.i18n import resolve_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.writing.assist_model import model_for_writing
from src.domains.writing.errors import refuse
from src.domains.writing.figure_chart import require_figures
from src.domains.writing.figure_image import plan_image
from src.domains.writing.figure_jobs import FigureJobs
from src.domains.writing.figure_runner import FigurePlan, run_writing_figure
from src.domains.writing.figure_schemas import FigureCommand, FigureReceipt
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(prefix="/{document_id}/figures")

# The image tools' own anti-runaway ceiling (a paid external API), counted for this door.
_image_rate_limit = create_user_rate_limiter(
    "writing_image",
    max_calls=settings.image_generation_rate_limit_calls,
    window_seconds=settings.image_generation_rate_limit_window,
    authenticate=get_current_active_session_for_stream,
)


@router.post("", status_code=202, response_model=FigureReceipt)
async def request_figure(
    document_id: UUID,
    payload: FigureCommand,
    background: BackgroundTasks,
    user: User = Depends(get_current_active_session_for_stream),
) -> FigureReceipt:
    """Decide what the figure would cost, admit it, then dispatch its run.

    Every refusal that needs no spending is given here, before anything is reserved: Word
    authoring switched off, image generation not offered or switched off by the person, a
    model nobody can price, a selection that states no number.
    """
    if not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    plan: FigurePlan
    if payload.kind == "image":
        await _image_rate_limit(user)
        plan = await plan_image(user)
    else:
        if payload.selection is not None:
            require_figures(payload.selection)
        plan = model_for_writing()
    async with get_db_context() as db:
        receipt, ticket = await FigureJobs(db).admit_figure(
            user.id,
            document_id,
            payload,
            cost_micros=plan.reserved_micros,
            timeout=plan.timeout_seconds(),
        )
    if ticket is not None:
        background.add_task(run_writing_figure, ticket, plan, resolve_language(user.language))
    return receipt


@router.get("/{job_id}", response_model=FigureReceipt)
async def read_figure(
    document_id: UUID,
    job_id: UUID,
    user: User = Depends(get_current_active_session_for_stream),
) -> FigureReceipt:
    """Read one figure: still running, its picture, or why none was produced."""
    async with get_db_context() as db:
        return await FigureJobs(db).read_figure(user.id, document_id, job_id)
