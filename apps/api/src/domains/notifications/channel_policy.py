"""THE door every delivery chain asks: which channels may this event take now? (ADR-406)

Five chains deliver notifications — the dispatcher, the reminders, the proactive
discussions, the SMS and the routines — and they used to decide their channels each on
its own. They now ask here, once per notification, so a person's switch means the same
thing whatever chain carries the event; the answer travels with the notification (the
live event's and the push's ``toast`` flag) so every surface obeys ONE decision.

A fourth channel, the e-mail from LIA's own mailbox (spec 2026-12-23), is decided here
like the others, and exists only while that mailbox is active.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.lia_mailbox.accounts import email_channel_available
from src.domains.notifications.preference_repository import NotificationPreferenceRepository
from src.domains.notifications.preferences import ChannelChoice, choice_from
from src.domains.shared.notification_events import NotificationEvent

#: What a notification declared outside the grid takes: it is said live and pushed as
#: its caller decides; it is no event a person queues to read later.
OUTSIDE_GRID_CHOICE = ChannelChoice(push=True, toast=True, banner=False)


async def channels_for(
    db: AsyncSession, user_id: UUID, event: NotificationEvent | None
) -> ChannelChoice:
    """The channels one event may take for one account, as switched now.

    Read fresh at every notification (one primary-key lookup): a switch flipped a second
    ago governs the next notification. The instance's banner switch outranks the person's,
    and an e-mail switched on leaves only while the account's mailbox for LIA is active
    (``lia_mailbox.accounts.email_channel_available``): the stored switch is kept.

    Args:
        db: A session to read with; nothing is written.
        user_id: The account notified.
        event: The event, or None for a notification declared outside the grid.

    Returns:
        The channels this notification may take.
    """
    if event is None:
        return OUTSIDE_GRID_CHOICE
    overrides = await NotificationPreferenceRepository(db).overrides_for(user_id)
    choice = choice_from(overrides, event)
    withheld: dict[str, bool] = {}
    if choice.banner and not settings.notification_banner_enabled:
        withheld["banner"] = False
    # Asked only for an event the person switched to e-mail: nobody else pays the read.
    if choice.email and not await email_channel_available(db, user_id):
        withheld["email"] = False
    return choice.model_copy(update=withheld) if withheld else choice


__all__ = ["OUTSIDE_GRID_CHOICE", "channels_for"]
