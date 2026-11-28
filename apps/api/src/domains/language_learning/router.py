"""Cookie-authenticated learning store; reads and deletions survive a withdrawn capability."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from src.core.constants import (
    LANGUAGE_LEARNING_WRITES_PER_MINUTE,
    LANGUAGE_REVIEW_QUEUE_MAX,
    LANGUAGE_REVIEWS_PER_MINUTE,
    LANGUAGE_TERM_MAX_CHARS,
)
from src.core.private_http import private_response
from src.core.session_dependencies import get_current_active_session_for_stream
from src.core.time_utils import resolve_user_timezone
from src.core.training import PracticeLanguage
from src.domains.language_learning.catalog import (
    CatalogView,
    QuarterView,
    catalog_view,
    quarter_view,
)
from src.domains.language_learning.notebook import NotebookService
from src.domains.language_learning.notebook_schemas import (
    EntryCreate,
    EntryEdit,
    EntryKnown,
    EntryRevision,
    EntryView,
    NotebookBulkErase,
    NotebookKind,
    NotebookPage,
    NotebookStatus,
    ReviewOutcome,
    ReviewQueue,
    ReviewRequest,
)
from src.domains.language_learning.progress import ProgressView, read_progress
from src.domains.language_learning.schemas import (
    LearnerDeletion,
    LearnerProfileRequest,
    LearnersView,
    LearnerView,
)
from src.domains.language_learning.service import LearnerService
from src.domains.shared.private_bulk import BulkErasure
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(
    prefix="/language", tags=["Language learning"], dependencies=[Depends(private_response)]
)
_write_limit = create_user_rate_limiter(
    "language_learning_write",
    LANGUAGE_LEARNING_WRITES_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)


@router.get("/catalog", response_model=CatalogView)
async def read_catalog(
    _user: User = Depends(get_current_active_session_for_stream),
) -> CatalogView:
    """Venues, situations, levels and variants: identities only, the same for everyone."""
    return catalog_view()


@router.get("/quarter", response_model=QuarterView)
async def read_quarter(
    language: PracticeLanguage = Query(description="Language the quarter speaks"),
    _user: User = Depends(get_current_active_session_for_stream),
) -> QuarterView:
    """The quarter's signs, keepers and residents in one practised language."""
    return quarter_view(language)


@router.get("/learners", response_model=LearnersView)
async def list_learners(
    user: User = Depends(get_current_active_session_for_stream),
) -> LearnersView:
    """Every language the person learns, the most recently practised first."""
    async with get_db_context() as db:
        return LearnersView(learners=await LearnerService(db).learners(user.id))


@router.put(
    "/learners/{language}",
    response_model=LearnerView,
    dependencies=[Depends(_write_limit)],
)
async def save_learner(
    language: PracticeLanguage,
    payload: LearnerProfileRequest,
    user: User = Depends(get_current_active_session_for_stream),
) -> LearnerView:
    """Create a language's profile, or replace it at the revision the person saw."""
    async with get_db_context() as db:
        return await LearnerService(db).save(user.id, language, payload)


@router.delete(
    "/learners/{language}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(_write_limit)],
)
async def delete_learner(
    language: PracticeLanguage,
    payload: LearnerDeletion,
    user: User = Depends(get_current_active_session_for_stream),
) -> None:
    """Remove a language's profile; its notebook and sessions are kept."""
    async with get_db_context() as db:
        await LearnerService(db).delete(user.id, language, payload)


_review_limit = create_user_rate_limiter(
    "language_review",
    LANGUAGE_REVIEWS_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)


@router.get("/notebook", response_model=NotebookPage)
async def list_notebook(
    language: PracticeLanguage = Query(description="Practised language"),
    kind: NotebookKind | None = Query(default=None, description="Only this kind of entry"),
    status: NotebookStatus | None = Query(default=None, description="Only this memory state"),
    q: str = Query(default="", max_length=LANGUAGE_TERM_MAX_CHARS, description="Text to find"),
    offset: int = Query(default=0, ge=0, description="Page offset"),
    user: User = Depends(get_current_active_session_for_stream),
) -> NotebookPage:
    """One page of the notebook with the exact total of its filters."""
    async with get_db_context() as db:
        return await NotebookService(db).page(
            user.id, language, kind=kind, status=status, query=q, offset=offset
        )


@router.post("/notebook", response_model=EntryView, dependencies=[Depends(_write_limit)])
async def add_entry(
    payload: EntryCreate, user: User = Depends(get_current_active_session_for_stream)
) -> EntryView:
    """Add an entry by hand."""
    async with get_db_context() as db:
        return await NotebookService(db).add(user.id, payload)


@router.patch(
    "/notebook/{identity}", response_model=EntryView, dependencies=[Depends(_write_limit)]
)
async def edit_entry(
    identity: UUID, payload: EntryEdit, user: User = Depends(get_current_active_session_for_stream)
) -> EntryView:
    """Replace an entry's words at the revision the person saw."""
    async with get_db_context() as db:
        return await NotebookService(db).edit(user.id, identity, payload)


@router.post(
    "/notebook/{identity}/known", response_model=EntryView, dependencies=[Depends(_write_limit)]
)
async def mark_known(
    identity: UUID, payload: EntryKnown, user: User = Depends(get_current_active_session_for_stream)
) -> EntryView:
    """Take an entry out of the reviews, or put it back."""
    async with get_db_context() as db:
        return await NotebookService(db).mark_known(user.id, identity, payload)


@router.delete(
    "/notebook/{identity}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(_write_limit)],
)
async def delete_entry(
    identity: UUID,
    payload: EntryRevision,
    user: User = Depends(get_current_active_session_for_stream),
) -> None:
    """Delete an entry; its review history stays, without words."""
    async with get_db_context() as db:
        await NotebookService(db).delete(user.id, identity, payload.revision)


@router.post(
    "/notebook/bulk-delete", response_model=BulkErasure, dependencies=[Depends(_write_limit)]
)
async def bulk_delete_entries(
    payload: NotebookBulkErase, user: User = Depends(get_current_active_session_for_stream)
) -> BulkErasure:
    """Delete the entries selected on one page, each one answered."""
    async with get_db_context() as db:
        return await NotebookService(db).bulk_delete(
            user.id, [(item.id, item.revision) for item in payload.items]
        )


@router.post(
    "/notebook/{identity}/reviews",
    response_model=ReviewOutcome,
    dependencies=[Depends(_review_limit)],
)
async def review_entry(
    identity: UUID,
    payload: ReviewRequest,
    user: User = Depends(get_current_active_session_for_stream),
) -> ReviewOutcome:
    """Schedule an entry after a graded review; a resent review is read back."""
    async with get_db_context() as db:
        return await NotebookService(db).review(user.id, identity, payload)


@router.get("/review-queue", response_model=ReviewQueue)
async def read_review_queue(
    language: PracticeLanguage = Query(description="Practised language"),
    limit: int = Query(default=20, ge=1, le=LANGUAGE_REVIEW_QUEUE_MAX, description="Entries"),
    user: User = Depends(get_current_active_session_for_stream),
) -> ReviewQueue:
    """Due entries first, then today's allowance of new ones, in the account's day."""
    async with get_db_context() as db:
        return await NotebookService(db).queue(
            user.id, language, limit=limit, zone=resolve_user_timezone(user)
        )


@router.get("/progress", response_model=ProgressView)
async def read_language_progress(
    language: PracticeLanguage = Query(description="Practised language"),
    user: User = Depends(get_current_active_session_for_stream),
) -> ProgressView:
    """Progress in one language, from the account's own records."""
    async with get_db_context() as db:
        return await read_progress(db, user.id, language, resolve_user_timezone(user))
