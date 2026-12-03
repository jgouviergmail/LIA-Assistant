"""Inbox analysis API: the panel above the Tools' mailbox, and what the person changes.

The ACTS of the analysis are guarded by the operator's switch
(``PlatformCapability.MAIL_ANALYSIS``): asking a read of the mailbox, asking for the whole
inbox and its estimate, retrying a failed mail — and turning it on, refused by the service with
the same refusal. The RECORD and the person's own switch stay readable and manageable whatever
the operator's says (ADR-280): the panel, turning it off, removing a mail, giving one a
category, the rules. The two reads that call the mailbox (the panel's « answered » marks, the
whole inbox's listing) hold no session while the provider answers (ADR-304) and are counted in
the Tools' read window; every act is a click in the Tools, counted in their write window — an
act on a selection once its size is read, the bulk window above one row
(``workbench.rate_limits.charge_selection``).

A mail the person moves out of the inbox, or back into it, through LIA — the panel's own trash
included, which is the Tools' act — is said by that act on the shared seam
(``domains/shared/inbox_moves``): the analysis installs its listener here, with its routes.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MAIL_ANALYSIS_PANEL_PAGE_DEFAULT, MAIL_ANALYSIS_PANEL_PAGE_MAX
from src.core.dependencies import get_db
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
)
from src.core.time_utils import resolve_user_timezone
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.mail_analysis.inbox_moves import apply_inbox_moves
from src.domains.mail_analysis.panel import read_marks, read_panel
from src.domains.mail_analysis.schemas import (
    MailAnalysisActed,
    MailAnalysisCorrection,
    MailAnalysisMarks,
    MailAnalysisPanel,
    MailAnalysisRuleOut,
    MailAnalysisSelection,
    MailAnalysisSettingsOut,
    MailAnalysisSettingsUpdate,
    MailAnalysisWholeInbox,
    MailAnalysisWholeInboxAsk,
)
from src.domains.mail_analysis.service import MailAnalysisService
from src.domains.mail_analysis.vocabulary import MailCategory
from src.domains.mail_analysis.whole_inbox import estimate_whole_inbox
from src.domains.shared.inbox_moves import install_inbox_listener
from src.domains.users.models import User
from src.domains.workbench.ids import ProviderId
from src.domains.workbench.rate_limits import (
    charge_selection,
    rate_limit_read,
    rate_limit_write,
)

router = APIRouter(prefix="/mail-analysis", tags=["Mail Analysis"])

# A mail moved out of the inbox, or back, through LIA reaches the panel at once (2026-12-03).
install_inbox_listener(apply_inbox_moves)

#: The operator's switch, on the routes that ARE the ability.
_ACT = capability_dependencies(PlatformCapability.MAIL_ANALYSIS)
#: Every act of the panel is a click in the Tools, charged to their write window.
_WRITE = [Depends(rate_limit_write)]

_Reader = Annotated[User, Depends(get_current_active_session_for_stream)]
_Person = Annotated[User, Depends(get_current_active_session)]
_Session = Annotated[AsyncSession, Depends(get_db)]


async def charged_selection(selection: MailAnalysisSelection, user: _Reader) -> list[UUID]:
    """The rows an act is asked for, charged once to their window by their number."""
    await charge_selection(user, len(selection.row_ids))
    return selection.row_ids


_Selection = Annotated[list[UUID], Depends(charged_selection)]


@router.get(
    "",
    response_model=MailAnalysisPanel,
    summary="The inbox analysis panel",
    description=(
        "The person's switch, where the mailbox read stands, every visible row counted by "
        "category at this reading, and one page of rows, the most pressing first."
    ),
    dependencies=[Depends(rate_limit_read)],
)
async def get_panel(
    user: _Reader,
    category: MailCategory | None = Query(
        default=None, description="Only the rows of this category."
    ),
    limit: int = Query(
        default=MAIL_ANALYSIS_PANEL_PAGE_DEFAULT,
        ge=1,
        le=MAIL_ANALYSIS_PANEL_PAGE_MAX,
        description="Page size.",
    ),
    offset: int = Query(default=0, ge=0, description="How many rows to skip."),
) -> MailAnalysisPanel:
    """Everything the panel shows, in one read."""
    return await read_panel(
        user.id, resolve_user_timezone(user), category=category, limit=limit, offset=offset
    )


@router.get(
    "/marks",
    response_model=MailAnalysisMarks,
    summary="What the analysis says of the mails a list shows",
    description=(
        "The category of each listed mail the analysis holds, as the panel shows it: where the "
        "analysis covers the list, the list's sort chip reads it instead of weighing the page."
    ),
    dependencies=[Depends(rate_limit_read)],
)
async def get_marks(
    user: _Reader,
    ids: list[ProviderId] = Query(
        min_length=1,
        max_length=MAIL_ANALYSIS_PANEL_PAGE_MAX,
        description="The mails the list shows, by their id in the mailbox read now.",
    ),
) -> MailAnalysisMarks:
    """The marks of the listed mails; nothing marked where the analysis does not cover them."""
    return await read_marks(user.id, resolve_user_timezone(user), ids)


@router.get(
    "/settings",
    response_model=MailAnalysisSettingsOut,
    summary="The person's switches of the inbox analysis",
    description=(
        "Whether the instance offers the analysis, whether the person turned it on, and whether "
        "a mail's first document is read with it: what the settings show, the mailbox unopened."
    ),
    dependencies=[Depends(rate_limit_read)],
)
async def get_settings(user: _Person, db: _Session) -> MailAnalysisSettingsOut:
    """The person's switches; readable whatever the operator's switch says (their record)."""
    return await MailAnalysisService(db).read_settings(user.id)


@router.patch(
    "/settings",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Turn the inbox analysis on or off, or choose what it reads",
    dependencies=_WRITE,
)
async def update_settings(payload: MailAnalysisSettingsUpdate, user: _Person, db: _Session) -> None:
    """Change the person's analysis; turning it on asks a read of the mailbox at once (403
    while the instance does not offer it — turning it off is always possible)."""
    await MailAnalysisService(db).update_settings(user, payload)


@router.post(
    "/read",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Ask a read of the mailbox now",
    dependencies=[*_ACT, *_WRITE],
)
async def request_read(user: _Person, db: _Session) -> None:
    """The panel opened: the next sweep reads the mailbox (422 when the analysis is off)."""
    await MailAnalysisService(db).request_read(user.id)


@router.get(
    "/whole-inbox",
    response_model=MailAnalysisWholeInbox,
    summary="What analysing the whole inbox would take",
    dependencies=[*_ACT, Depends(rate_limit_read)],
)
async def get_whole_inbox(user: _Reader) -> MailAnalysisWholeInbox:
    """The mails of the inbox not analysed yet, and what analysing them would cost.

    Raises:
        BaseAPIException: The Tools' refusal: the mailbox to connect or reconnect, or the
            provider failing while it lists the inbox.
    """
    return await estimate_whole_inbox(user)


@router.post(
    "/whole-inbox",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Analyse the whole inbox",
    dependencies=[*_ACT, *_WRITE],
)
async def ask_whole_inbox(payload: MailAnalysisWholeInboxAsk, user: _Person, db: _Session) -> None:
    """Ask for the inbox's newest mails, up to the bound, read and analysed — every one again
    when ``again`` (a complete re-analysis)."""
    await MailAnalysisService(db).ask_whole_inbox(user.id, again=payload.again)


@router.post(
    "/stop",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop the analysis under way: the mails being analysed are finished, no other",
    dependencies=_WRITE,
)
async def stop(user: _Person, db: _Session) -> None:
    """Each mail being analysed is finished; no other is taken until the person resumes it.
    Always possible, whatever the operator's switch says."""
    await MailAnalysisService(db).stop(user.id)


@router.post(
    "/resume",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Resume an analysis the person stopped",
    dependencies=[*_ACT, *_WRITE],
)
async def resume(user: _Person, db: _Session) -> None:
    """The analysis takes the mails waiting again, its mailbox read now (422 when it is off)."""
    await MailAnalysisService(db).resume(user.id)


@router.post(
    "/items/dismiss",
    response_model=MailAnalysisActed,
    summary="Remove mails from the analysis: a row's, or a section's",
)
async def dismiss(row_ids: _Selection, user: _Person, db: _Session) -> MailAnalysisActed:
    """The mails leave the panel and keep no words; they are never analysed again."""
    return MailAnalysisActed(row_ids=await MailAnalysisService(db).dismiss(user.id, row_ids))


@router.post(
    "/items/{row_id}/retry",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Analyse again a mail whose analysis failed",
    dependencies=[*_ACT, *_WRITE],
)
async def retry(row_id: UUID, user: _Person, db: _Session) -> None:
    """The mail is due again, its attempts forgotten (422 when it did not fail)."""
    await MailAnalysisService(db).retry(user.id, row_id)


@router.put(
    "/items/{row_id}/category",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Give a mail a category, for its sender too when asked",
    dependencies=_WRITE,
)
async def correct(
    row_id: UUID, payload: MailAnalysisCorrection, user: _Person, db: _Session
) -> None:
    """The person's category wins over the analysis'; « remember » makes it the sender's rule."""
    await MailAnalysisService(db).correct(user.id, row_id, payload)


@router.get(
    "/rules",
    response_model=list[MailAnalysisRuleOut],
    summary="The categories given to senders",
)
async def get_rules(user: _Person, db: _Session) -> list[MailAnalysisRuleOut]:
    """Every rule of the person's, the newest first."""
    return await MailAnalysisService(db).rules_of(user.id)


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a sender's category",
    dependencies=_WRITE,
)
async def delete_rule(rule_id: UUID, user: _Person, db: _Session) -> None:
    """Delete one of the person's rules; the mails it categorised keep their category."""
    await MailAnalysisService(db).delete_rule(user.id, rule_id)
