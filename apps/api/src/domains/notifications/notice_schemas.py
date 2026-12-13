"""Shapes of the banner's unread notices (ADR-406)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

from src.domains.shared.notification_events import NotificationEvent


class ChatNoticeTarget(BaseModel):
    """A notice about a message LIA wrote in a discussion: « open » jumps to it."""

    kind: Literal["chat"] = Field(description="The message lives in a discussion.")
    conversation_id: UUID = Field(description="The discussion holding the message.")
    main: bool = Field(description="Whether it is the main discussion (opened without its id).")
    message_id: UUID = Field(description="The message.")
    message_created_at: datetime = Field(description="When it was written: where the jump lands.")


class SmsNoticeTarget(BaseModel):
    """A notice about a received SMS: the web reads it through the SMS route."""

    kind: Literal["sms"] = Field(description="The notice is about a received SMS.")
    message_id: UUID = Field(description="The SMS.")


class NoticeSnooze(BaseModel):
    """A reminder's occurrence the banner may still postpone (ADR-268 amendment)."""

    firing_id: UUID = Field(description="The recorded occurrence that rang.")
    until: datetime = Field(description="Past this instant it can no longer be postponed.")
    short_minutes: int = Field(
        description="The instance's short « later », the one the banner offers (as the toast)."
    )


class NoticeView(BaseModel):
    """One unread notice, as the banner draws it."""

    id: UUID = Field(description="The notice.")
    event: NotificationEvent = Field(description="What it is about: its icon and its label.")
    created_at: datetime = Field(description="When it arrived.")
    preview: str | None = Field(
        description="The message as plain text, bounded; None for an SMS (read on its route)."
    )
    preview_truncated: bool = Field(description="Whether the message goes on past the preview.")
    sensitive: bool = Field(
        description="A personal subject: the folded banner shows a neutral line, never the text."
    )
    target: Annotated[ChatNoticeTarget | SmsNoticeTarget, Field(discriminator="kind")] = Field(
        description="Where « open » leads."
    )
    snooze: NoticeSnooze | None = Field(
        default=None, description="Set on a reminder that can still be postponed."
    )


class NoticePage(BaseModel):
    """The newest unread notices and how many there are in all."""

    items: list[NoticeView] = Field(description="The newest notices, newest first.")
    total: int = Field(description="Every unread notice of the account (exact).")
    as_of: datetime = Field(description="The read's instant: « mark all as read » stops there.")


class NoticeDismissal(BaseModel):
    """« Mark all as read », bounded by what the person saw."""

    up_to: AwareDatetime = Field(description="The ``as_of`` of the page the person read.")


class NoticeDismissalResult(BaseModel):
    """How many notices left the banner."""

    dismissed: int = Field(description="The notices marked as read.")


__all__ = [
    "ChatNoticeTarget",
    "NoticeDismissal",
    "NoticeDismissalResult",
    "NoticePage",
    "NoticeSnooze",
    "NoticeView",
    "SmsNoticeTarget",
]
