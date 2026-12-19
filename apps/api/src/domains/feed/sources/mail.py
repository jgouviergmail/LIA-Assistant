"""The feed's e-mails (ADR-422): the urgent and important mails of the inbox analysis.

ONE judgement of a mail (ADR-399): the inbox analysis's, read through its own doors — its rows of
the mailbox the Tools open (``MailAnalysisItemRepository.shown``), its priority judged AT THE
READING (``panel.judged``: a deadline coming closer presses more), a row answered today still
shown until the day ends (``panel.still_shown``), its words decrypted for the cards shown only
(``panel.row_out``). No other notion of importance: without the analysis, no mail card (owner
decision 2026-12-14).

Remote for ONE thing: which mailbox. An update opens the mailbox's door once (no request to the
provider, the token freshened if it must be) to learn its binding, kept until the next update; a
display reads the rows in the base. Offered while the instance runs the analysis and the person
turned it on; a card opens the mail.
"""

from __future__ import annotations

from typing import ClassVar, Final

from pydantic import JsonValue

from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.connectors.models import ConnectorType
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.mail_analysis.availability import analysis_available, switched_on_by
from src.domains.mail_analysis.panel import Shown, row_out, shown_at
from src.domains.mail_analysis.repository import MailAnalysisItemRepository
from src.domains.mail_analysis.schemas import MailAnalysisRowOut
from src.domains.mail_analysis.source import MAILBOX_CATEGORY, MailSource, opening, source_of
from src.domains.mail_analysis.vocabulary import MailNeed, MailPriority
from src.infrastructure.database.session import get_db_context

#: What « important or urgent » means: the analysis's own pressing priorities.
_PRESSING: Final[frozenset[MailPriority]] = frozenset({MailPriority.URGENT, MailPriority.IMPORTANT})


class MailboxUnreadable(Exception):
    """The mailbox's door did not open: the update cannot say which mailbox the rows are of."""


def mail_card(row: MailAnalysisRowOut) -> FeedCardDraft:
    """A pressing mail's card: its subject, the analysis's words, who wrote and when it arrived,
    what it asks, and whether it was answered."""
    return FeedCardDraft(
        kind=FeedKind.EMAIL,
        item_key=f"ma:{row.id}",
        occurred_at=row.received_at,
        title=clipped(row.subject, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(row.summary, FEED_EXCERPT_MAX_CHARS),
        facts=(
            FeedFact(
                label_key="mail",
                values={
                    "sender": row.sender_name or row.sender_address,
                    "received_at": row.received_at.isoformat(),
                    "priority": row.priority.value if row.priority else None,
                    "deadline": row.deadline_on.isoformat() if row.deadline_on else None,
                    # Answered: the reply is no longer awaited (a durable fact of the analysis,
                    # learnt through its door: none is never « unanswered », ADR-379).
                    "reply_expected": MailNeed.REPLY in row.needs and row.answered_at is None,
                    "answered_at": row.answered_at.isoformat() if row.answered_at else None,
                },
            ),
        ),
        target=FeedTarget(type="mail", params={"id": row.message_id}),
    )


def _newest_first(shown: Shown) -> tuple[float, str]:
    return -shown.row.received_at.timestamp(), str(shown.row.id)


def _mailbox(kept: JsonValue | None) -> MailSource | None:
    if not isinstance(kept, dict):
        return None
    provider, binding = kept.get("provider"), kept.get("binding")
    if not isinstance(provider, str) or not isinstance(binding, str):
        return None
    try:
        return MailSource(provider=ConnectorType(provider), binding=binding)
    except ValueError:
        return None


class EmailSource(RemoteSource):
    """The pressing mails of the window, as the inbox analysis judges them now."""

    kind: ClassVar[FeedKind] = FeedKind.EMAIL

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance runs the analysis and the person turned it on."""
        return await analysis_available() and await switched_on_by(ctx.user.id)

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """Which mailbox the analysis reads: its provider and binding (no provider request).

        Raises:
            MailboxUnreadable: No mailbox could be opened (none connected, a grant revoked).
        """
        async with opening(open_active_client(MAILBOX_CATEGORY, ctx.user.id)) as opened:
            if not isinstance(opened, ActiveClient):
                raise MailboxUnreadable
            source = source_of(opened)
        return {"provider": source.provider.value, "binding": source.binding}

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's pressing mails, the newest first, with their exact count."""
        mailbox = _mailbox(kept)
        if mailbox is None:
            return SourceResult.unavailable(self.kind)
        async with get_db_context() as db:
            repository = MailAnalysisItemRepository(db)
            rows = await repository.shown(ctx.user.id, mailbox, since=ctx.since)
            pressing = sorted(
                (
                    shown
                    for shown in shown_at(rows, zone=ctx.zone, now=ctx.now)
                    if shown.priority in _PRESSING
                ),
                key=_newest_first,
            )
            page = pressing[: ctx.cap]
            words = await repository.words(ctx.user.id, [shown.row.id for shown in page])
        cards = [
            mail_card(row_out(shown, words=words.get(shown.row.id, (None, None)))) for shown in page
        ]
        return capped(self.kind, cards, len(pressing), ctx.cap)
