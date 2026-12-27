"""Request and response shapes of the per-event notification channels (ADR-406)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from src.domains.shared.notification_events import (
    NotificationChannel,
    NotificationEvent,
    NotificationGroup,
)


class EventChannelsView(BaseModel):
    """One row of the grid: an event and its channels as the person set them."""

    event: NotificationEvent = Field(description="The event the row is about.")
    group: NotificationGroup = Field(description="The grid section it belongs to.")
    push: bool = Field(description="Outside the app: devices, the iOS relay, ntfy, Telegram.")
    toast: bool = Field(description="Inside the open app: a passing toast, on any page.")
    banner: bool = Field(description="Inside the app: the banner under the header, until read.")
    email: bool = Field(
        description="Outside the app: an e-mail from LIA's own mailbox, as the person set it."
    )


class NotificationPreferencesView(BaseModel):
    """The whole grid, in its order, for the authenticated account."""

    events: list[EventChannelsView] = Field(
        description="Every event this account can receive, in the grid's order."
    )
    banner_enabled: bool = Field(
        description="Whether this instance offers the banner at all (its switch outranks the row's)."
    )
    email_available: bool = Field(
        description=(
            "Whether the e-mail channel is offered to this account now: the capability on "
            "and its mailbox for LIA active (the column is shown only then)."
        )
    )


class NotificationChannelUpdate(BaseModel):
    """One switch flipped: never the whole grid, so two devices never undo each other."""

    model_config = ConfigDict(extra="forbid")

    event: NotificationEvent = Field(description="The event switched.")
    channel: NotificationChannel = Field(description="The channel switched.")
    enabled: StrictBool = Field(description="The channel's new state.")


__all__ = ["EventChannelsView", "NotificationChannelUpdate", "NotificationPreferencesView"]
