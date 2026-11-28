"""What analysing the whole inbox would take, told before the person asks for it.

The COUNT is the inbox's own: its ids listed through the one door (``inbox.read_inbox_ids``,
no message read), up to the covered bound — a cut is said —, less the mails the rows already
know. The mailbox is opened, and a provider's failure refused, as the Tools' mailbox does it
(``workbench.clients`` and ``workbench.calls``): the screen words the same codes. The COST is
what an analysed mail cost HERE, as the billing ledger says it (``spend.cost_per_mail``). With
none billed yet, no figure is said rather than one invented (ADR-185). Read by hand in the
Tools (ADR-369): no model runs, no register row.
"""

from __future__ import annotations

from datetime import UTC, datetime

from src.core.config import settings
from src.core.time_utils import resolve_user_timezone
from src.domains.mail_analysis.inbox import read_inbox_ids
from src.domains.mail_analysis.repository import MailAnalysisItemRepository
from src.domains.mail_analysis.schemas import MailAnalysisWholeInbox
from src.domains.mail_analysis.source import source_of
from src.domains.mail_analysis.spend import cost_per_mail
from src.domains.mail_analysis.sync import inbox_query
from src.domains.users.models import User
from src.domains.workbench.calls import provider_call
from src.domains.workbench.clients import open_tool_client
from src.domains.workbench.features import WorkbenchTool
from src.infrastructure.database.session import get_db_context


async def estimate_whole_inbox(user: User) -> MailAnalysisWholeInbox:
    """The mails of the inbox the rows do not know yet, and what analysing them would cost.

    Args:
        user: The person.

    Returns:
        The estimate.

    Raises:
        BaseAPIException: The Tools' own refusal (``detail.code``): the mailbox to connect
            or reconnect, or the provider's failure while it listed the inbox.
    """
    zone = resolve_user_timezone(user)
    async with open_tool_client(WorkbenchTool.MAIL, user.id) as opened:
        source = source_of(opened)
        async with provider_call(WorkbenchTool.MAIL, "list_inbox", act=False):
            listing = await read_inbox_ids(
                opened.client,
                inbox_query(source, None, zone),
                limit=settings.mail_analysis_tracked_max,
            )
    async with get_db_context() as db:
        items = MailAnalysisItemRepository(db)
        known = await items.known(user.id, source)
        analysed = await items.reanalysable(user.id)
    mails = sum(message_id not in known for message_id in listing.ids)
    each = await cost_per_mail(user.id, now=datetime.now(UTC))
    return MailAnalysisWholeInbox(
        mails=mails,
        complete=listing.complete,
        cost_eur=round(each * mails, 4) if each is not None else None,
        analysed=analysed,
        again_cost_eur=round(each * (mails + analysed), 4) if each is not None else None,
        tracked_max=settings.mail_analysis_tracked_max,
    )


__all__ = ["estimate_whole_inbox"]
