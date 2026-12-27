"""A notification dispatcher over scripted channels, with the real verdict (audit AC-003).

Five consumers wrote « delivered » without reading what ``dispatch`` returned, and
their tests could not have caught it: every double answered ``None``. This double
runs the REAL ``NotificationDispatcher.dispatch`` — its channel order, its archive
commit, its durable predicate — over channels each test scripts, so a consumer is
proven against what a dispatch actually answers.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID

from src.core.field_names import FIELD_CONVERSATION_ID, FIELD_RUN_ID
from src.core.llm_usage import LLMUsage
from src.domains.notifications.preferences import ChannelChoice
from src.domains.shared.notification_events import NotificationEvent
from src.infrastructure.proactive.channel_decisions import NotificationChannels, event_of_task_type
from src.infrastructure.proactive.notification import NotificationDispatcher

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.core.conversation_target import ConversationOrigin
    from src.domains.users.models import User
    from src.infrastructure.proactive.base import DeliveryTraits


@dataclass(frozen=True)
class SentNotification:
    """What one dispatch carried, as the SSE channel received it.

    ``run_id`` is the run the archived message names — what the chat meter
    joins the spend on — or None when the dispatch named none; ``discussion``
    the annex the live event names, or None for Main.
    """

    user_id: UUID
    content: str
    title: str
    task_type: str
    target_id: str
    run_id: str | None = None
    discussion: str | None = None
    toast: bool = True


@dataclass
class ScriptedChannels:
    """What each channel answers, and what the dispatches carried.

    Attributes:
        archived: Whether the conversation archive accepts the message.
        fcm_success: Push deliveries the FCM channel reports.
        sse: Whether the SSE publish succeeds.
        channel_sent: Messages the external channels (Telegram…) report sent.
        archive_error: Raised by the archive step instead of answering.
        annex: The annex an origin resolves to (None: Main, or retired).
        sent: Every dispatch that reached the SSE step, in order.
        origins: The origin every archive was asked to publish on.
        push_links: The annex every push was asked to open.
        choice: The person's switches for the event (ADR-406); every one on by default.
        notices: The banner notices queued, as (event, message id).
        message_id: The id the archive answers for the archived message.
        push_toasts: The toast flag every push carried.
        administration_notices: Whether each archive was declared a notice of the
            instance's administration (ADR-416).
        email_delivered: Whether LIA's own mailbox reports the e-mail left.
        emails: Every e-mail asked of that mailbox, as (title, content, run id, language).
        email_usages: What each of those e-mails was handed as the figures held at the
            sending (None: its run's own cost row is to be read).
    """

    archived: bool = True
    fcm_success: int = 0
    sse: bool = True
    channel_sent: int = 0
    archive_error: BaseException | None = None
    annex: UUID | None = None
    sent: list[SentNotification] = field(default_factory=list)
    origins: list[ConversationOrigin | None] = field(default_factory=list)
    push_links: list[UUID | None] = field(default_factory=list)
    choice: ChannelChoice = field(
        default_factory=lambda: ChannelChoice(push=True, toast=True, banner=True)
    )
    notices: list[tuple[NotificationEvent, UUID]] = field(default_factory=list)
    message_id: UUID | None = None
    push_toasts: list[bool] = field(default_factory=list)
    administration_notices: list[bool] = field(default_factory=list)
    email_delivered: bool = True
    emails: list[tuple[str, str, str | None, str]] = field(default_factory=list)
    email_usages: list[LLMUsage | None] = field(default_factory=list)


def sse_only() -> ScriptedChannels:
    """Channels where only the SSE publish succeeds: not a durable delivery."""
    return ScriptedChannels(archived=False, fcm_success=0, sse=True, channel_sent=0)


class ScriptedDispatcher(NotificationDispatcher):
    """The real dispatcher whose channels answer what a test scripted."""

    def __init__(self, channels: ScriptedChannels, **flags: bool) -> None:
        super().__init__(**flags)
        self.channels = channels

    async def _archive_message(
        self,
        user: User,
        content: str,
        metadata: Mapping[str, object],
        db: AsyncSession,
        conversation_id: UUID | None = None,
        origin: ConversationOrigin | None = None,
        *,
        administration_notice: bool = False,
    ) -> dict[str, object]:
        self.channels.origins.append(origin)
        self.channels.administration_notices.append(administration_notice)
        if self.channels.archive_error is not None:
            raise self.channels.archive_error
        return {
            "archived": self.channels.archived,
            "conversation_id": None,
            "message_id": self.channels.message_id,
        }

    async def _resolve_channels(
        self, db: AsyncSession, user_id: UUID, task_type: str
    ) -> NotificationChannels:
        return NotificationChannels(event_of_task_type(task_type), self.channels.choice)

    async def _queue_notice(
        self, db: AsyncSession, user_id: UUID, event: NotificationEvent, message_id: UUID
    ) -> bool:
        self.channels.notices.append((event, message_id))
        return True

    async def _annex_of(
        self, db: AsyncSession, owner_id: UUID, origin: ConversationOrigin | None
    ) -> UUID | None:
        return self.channels.annex if origin is not None else None

    async def _send_fcm(
        self,
        user: User,
        title: str,
        body: str,
        task_type: str,
        target_id: str,
        db: AsyncSession,
        run_id: str | None = None,
        discussion: UUID | None = None,
        toast: bool = True,
        delivery: DeliveryTraits | None = None,
    ) -> dict[str, int]:
        self.channels.push_links.append(discussion)
        self.channels.push_toasts.append(toast)
        return {"success": self.channels.fcm_success, "failed": 0}

    async def _publish_sse(
        self,
        user_id: UUID,
        content: str,
        title: str,
        task_type: str,
        target_id: str,
        metadata: Mapping[str, object],
        toast: bool = True,
    ) -> None:
        run_id = metadata.get(FIELD_RUN_ID)
        discussion = metadata.get(FIELD_CONVERSATION_ID)
        self.channels.sent.append(
            SentNotification(
                user_id,
                content,
                title,
                task_type,
                target_id,
                run_id if isinstance(run_id, str) else None,
                discussion if isinstance(discussion, str) else None,
                toast,
            )
        )
        if not self.channels.sse:
            raise ConnectionError("SSE unavailable")

    async def _send_channels(
        self, user_id: UUID, title: str, body: str, task_type: str, target_id: str, language: str
    ) -> int:
        return self.channels.channel_sent

    async def _send_email(
        self,
        user_id: UUID,
        title: str,
        body: str,
        run_id: str | None,
        language: str,
        usage_at_send: LLMUsage | None,
    ) -> bool:
        self.channels.emails.append((title, body, run_id, language))
        self.channels.email_usages.append(usage_at_send)
        return self.channels.email_delivered


def scripted_dispatcher(channels: ScriptedChannels) -> Callable[..., ScriptedDispatcher]:
    """What a test installs in place of the class: the consumer builds its own.

    Args:
        channels: The answers every dispatcher the consumer builds will give.

    Returns:
        A callable taking the dispatcher's own flags, like the real constructor.
    """

    def build(**flags: bool) -> ScriptedDispatcher:
        return ScriptedDispatcher(channels, **flags)

    return build
