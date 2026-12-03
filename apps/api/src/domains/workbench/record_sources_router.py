"""Routes of the « Source » badge of the Tools' records (``record_sources``, 2026-11-25).

Mounted under ``/workbench`` (the capability guard is the parent router's). A source is kept when
the person saves a form a mail opened, the badges of one screen are read in one request, a page of
mails reads what was created from each (its marks), and the way back says where the mail is now. A provider id travels in the body or the query string
(``ids``); a source's id is LIA's own. Each is counted in its window (``rate_limits``).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.workbench import record_sources
from src.domains.workbench.rate_limits import rate_limit_read, rate_limit_write
from src.domains.workbench.schemas.record_sources import (
    MailMarks,
    MailMarksRequest,
    MailWayBack,
    RecordSourceOut,
    RecordSourceRequest,
    RecordSources,
    RecordSourcesQuery,
)

router = APIRouter(prefix="/record-sources")

_Account = Annotated[User, Depends(get_current_active_session_for_stream)]


@router.post(
    "",
    response_model=RecordSourceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Keep the mail a record the person just saved came from",
    dependencies=[Depends(rate_limit_write)],
)
async def keep_source(request: RecordSourceRequest, user: _Account) -> RecordSourceOut:
    """The mail's headers are read by the server; one row per record and mail."""
    return await record_sources.record(user.id, request)


@router.get(
    "",
    response_model=RecordSources,
    summary="The sources of the records one screen shows",
    dependencies=[Depends(rate_limit_read)],
)
async def read_sources(
    query: Annotated[RecordSourcesQuery, Query()], user: _Account
) -> RecordSources:
    """One kind, one container, its ids; a record with no source is absent."""
    return await record_sources.sources_of(user.id, query)


@router.post(
    "/mail-marks",
    response_model=MailMarks,
    summary="What was created from the mails a page shows: events, tasks, reminders",
    dependencies=[Depends(rate_limit_read)],
)
async def read_mail_marks(request: MailMarksRequest, user: _Account) -> MailMarks:
    """A read, posted because a page of ids fits no address; the mailbox read now answers."""
    return await record_sources.mail_marks(user.id, request)


@router.get(
    "/{source_id}/mail",
    response_model=MailWayBack,
    summary="Where the mail a record came from is now",
    dependencies=[Depends(rate_limit_read)],
)
async def follow_source(source_id: UUID, user: _Account) -> MailWayBack:
    """Here, in the trash, gone, in a mailbox no longer read, or not known now."""
    return await record_sources.way_back(user.id, source_id)
