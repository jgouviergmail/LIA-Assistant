"""Typed list reads and Stream writes, with no provider-dependent removal.

The list's records never wait for TMDB; where they can be watched is a separate, bounded
reading (`/offers`, `worklist_offers`).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from src.core.constants import MEDIA_WATCHLIST_MAX
from src.core.exceptions import raise_service_not_set_up
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.media.api_access import (
    MEDIA_READ,
    TmdbIdPath,
    rate_limit_reads,
    reader,
    required_detail,
)
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.errors import raise_watchlist_full
from src.domains.media.stream_api import kept_offer_response, kept_response
from src.domains.media.stream_schemas import (
    NoQuery,
    WorklistIdsResponse,
    WorklistItemResponse,
    WorklistOffersQuery,
    WorklistOffersResponse,
    WorklistQuery,
    WorklistResponse,
    WorklistScopeQuery,
)
from src.domains.media.watchlist import (
    WatchlistFull,
    drop_work,
    find_kept_work,
    keep_work,
    kept_work_refs,
    read_work_page,
)
from src.domains.media.worklist_offers import read_kept_offers
from src.domains.media.works import WorkKind, WorkRef, WorkSnapshot
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/watchlist/works")


@router.get("", response_model=WorklistResponse, dependencies=[Depends(rate_limit_reads)])
async def get_worklist(
    asked: Annotated[WorklistQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> WorklistResponse:
    """Read only the caller's retained records, including while Media is switched off."""
    async with get_db_context() as db:
        rows, total = await read_work_page(
            db, user.id, scope=asked.scope, kind=asked.kind, offset=asked.offset, limit=asked.limit
        )
        return WorklistResponse(
            items=[kept_response(row) for row in rows],
            total=total,
            offset=asked.offset,
            limit=asked.limit,
        )


@router.get("/ids", response_model=WorklistIdsResponse, dependencies=[Depends(rate_limit_reads)])
async def get_worklist_ids(
    asked: Annotated[WorklistScopeQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> WorklistIdsResponse:
    """Every typed membership and exact consumption of the requested list's quota."""
    async with get_db_context() as db:
        refs = await kept_work_refs(db, user.id, scope=asked.scope)
    return WorklistIdsResponse(refs=refs, total=len(refs))


@router.get("/offers", response_model=WorklistOffersResponse, dependencies=MEDIA_READ)
async def get_worklist_offers(
    asked: Annotated[WorklistOffersQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> WorklistOffersResponse:
    """Say where the kept works can be watched; the list itself never waits for this."""
    code, _ = await reader(user, asked.country)
    async with get_db_context() as db:
        refs = await kept_work_refs(db, user.id, scope=asked.scope)
    try:
        offers = await read_kept_offers(refs, country=code)
    except CinemaUnavailable as error:
        raise_service_not_set_up("tmdb", error.reason)
    return WorklistOffersResponse(
        country=code,
        items=[kept_offer_response(offer) for offer in offers],
        pending=sum(offer.state == "pending" for offer in offers),
    )


@router.put("/{kind}/{tmdb_id}", response_model=WorklistItemResponse, dependencies=MEDIA_READ)
async def put_work(
    kind: WorkKind,
    tmdb_id: TmdbIdPath,
    _asked: Annotated[NoQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> WorklistItemResponse:
    """Keep a source-authored snapshot once; a duplicate requires no provider read."""
    ref = WorkRef(kind=kind, tmdb_id=tmdb_id)
    async with get_db_context() as db:
        existing = await find_kept_work(db, user.id, ref)
        if existing is not None:
            return kept_response(existing)
    code, _ = await reader(user, None)
    detail = await required_detail(ref, country=code, user=user)
    work = detail.work
    snapshot = WorkSnapshot(
        ref=work.ref,
        title=work.title,
        original_title=work.original_title,
        release_date=work.release_date,
        poster_path=work.poster_path,
    )
    async with get_db_context() as db:
        try:
            row = await keep_work(db, user.id, snapshot)
        except WatchlistFull:
            raise_watchlist_full(MEDIA_WATCHLIST_MAX, user.language)
        return kept_response(row)


@router.delete("/{kind}/{tmdb_id}", status_code=204, dependencies=MEDIA_READ)
async def delete_work(
    kind: WorkKind,
    tmdb_id: TmdbIdPath,
    _asked: Annotated[NoQuery, Query()],
    user: User = Depends(get_current_active_session_for_stream),
) -> Response:
    """An idempotent removal touches only the authenticated account and never reads TMDB."""
    async with get_db_context() as db:
        await drop_work(db, user.id, WorkRef(kind=kind, tmdb_id=tmdb_id))
    return Response(status_code=204)
