"""The feed's SMS (ADR-422): the messages that arrived during the window.

Read through the SMS archive's own display reader (``SmsDisplayReader``: the owner's fence, the
names resolved from the contacts, an exact total), asking what ARRIVED (``received_only``): a
message sent from LIA is no news to the person. Access codes never reach the archive
(``sms/sensitive_filter``). Offered while the instance offers SMS; a card opens the message.
"""

from __future__ import annotations

from typing import ClassVar, Final

from pydantic import JsonValue

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.sms.display_reads import SmsDisplayReader
from src.domains.sms.display_schemas import SmsDisplayQuery
from src.domains.sms.read_schemas import SmsView
from src.infrastructure.database.session import get_db_context

#: The display reader's page bound (``SmsQuery.limit``): the feed reads pages up to its cap.
_PAGE: Final = 50


def sms_card(message: SmsView) -> FeedCardDraft:
    """A received SMS's card: who wrote (a contact's name when known) and what."""
    return FeedCardDraft(
        kind=FeedKind.SMS,
        item_key=str(message.id),
        occurred_at=message.received_at,
        title=clipped(message.display_name, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(message.body, FEED_EXCERPT_MAX_CHARS),
        target=FeedTarget(type="sms", params={"id": str(message.id)}),
    )


class SmsSource(LocalSource):
    """The SMS received during the window."""

    kind: ClassVar[FeedKind] = FeedKind.SMS

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers SMS: the verdict of the SMS page and its header
        destination, no personal switch (the display reader re-checks the archive's door)."""
        return await is_capability_enabled(PlatformCapability.SMS)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's received SMS, the newest first, with their exact total."""
        messages: list[SmsView] = []
        total = 0
        cursor: str | None = None
        async with get_db_context() as db:
            reader = SmsDisplayReader(db)
            while len(messages) < ctx.cap:
                page = await reader.list(
                    ctx.user.id,
                    SmsDisplayQuery(
                        from_ts=ctx.since,
                        received_only=True,
                        limit=min(_PAGE, ctx.cap - len(messages)),
                        cursor=cursor,
                    ),
                )
                messages.extend(page.items)
                total, cursor = page.total, page.next_cursor
                if cursor is None:
                    break
        return capped(self.kind, [sms_card(message) for message in messages], total, ctx.cap)
