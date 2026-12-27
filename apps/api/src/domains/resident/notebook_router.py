"""What an account reads of itself: whether a model lives there, and its notebook (spec 2026-12-22).

Two readings for whoever is signed in, of THEIR account alone: no route takes another, and
no administration route reads a notebook. The first decides whether the account's settings
offer the page. The second serves it, read-only; an account no model lives in — a person's,
an administrator's, one switched off since — gets the 404 of a route that is not there.

A notebook is a record: the operator's switch, which starts and stops sessions, closes
neither reading (ADR-280).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.dependencies import get_db
from src.core.exceptions import ResourceNotFoundError
from src.core.session_dependencies import get_current_active_session
from src.domains.resident.authority import lived_in
from src.domains.resident.notebook import Notebook, notebook_size
from src.domains.resident.schemas import NotebookNote, NotebookPage, ResidentSelf
from src.domains.users.models import User


def _no_store(response: Response) -> None:
    """Keep every answer of these routes out of any cache."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/residents/me",
    tags=["residents"],
    dependencies=[Depends(_no_store)],
)


@router.get("", response_model=ResidentSelf, summary="Whether a model lives in this account")
async def read_self(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ResidentSelf:
    """Tell the signed-in account whether a model lives in it.

    Args:
        current_user: The signed-in account.
        db: Session.

    Returns:
        What the one door answers of it.
    """
    return ResidentSelf(lived_in=await lived_in(db, current_user.id))


@router.get("/notebook", response_model=NotebookPage, summary="Read this account's notebook")
async def read_notebook(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> NotebookPage:
    """The notebook the model living in the signed-in account keeps, read-only.

    Args:
        current_user: The signed-in account.
        db: Session.

    Returns:
        Its notes, numbered as their author reads them, their size and their bound.

    Raises:
        ResourceNotFoundError: No model lives in the account.
    """
    if not await lived_in(db, current_user.id):
        raise ResourceNotFoundError("notebook", detail="Not Found")
    notes = await Notebook(db, current_user.id).notes()
    return NotebookPage(
        notes=[NotebookNote(number=number, text=text) for number, text in enumerate(notes, 1)],
        size=notebook_size(notes),
        limit=settings.resident_notebook_max_chars,
    )
