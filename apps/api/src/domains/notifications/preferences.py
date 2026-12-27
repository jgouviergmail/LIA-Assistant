"""What a person chose for one event: its channels, each on or off (ADR-406).

A stored preference holds only what the person CHANGED — ``{event: {channel: bool}}``
— so an event added later starts with the default: push, toast and banner on (owner
decision Q1, 2026-12-07), the e-mail from LIA's own mailbox off (it is opt-in, spec
2026-12-23). Reading is tolerant by construction: a value LIA did not write (a string, a
number, an unknown channel) is ignored and the default stands. Silence is what a person
asked for, never what a malformed row produced.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import NOTIFICATION_CHANNEL_DEFAULTS
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent


class ChannelChoice(BaseModel):
    """The channels of one event, as they apply now."""

    model_config = ConfigDict(frozen=True)

    push: bool = Field(description="Outside the app: devices, the iOS relay, ntfy, Telegram.")
    toast: bool = Field(description="Inside the open app: a passing toast, on any page.")
    banner: bool = Field(description="Inside the app: the banner under the header, until read.")
    email: bool = Field(
        default=NOTIFICATION_CHANNEL_DEFAULTS[NotificationChannel.EMAIL.value],
        description="Outside the app: an e-mail from LIA's own mailbox, while it is active.",
    )

    def allows(self, channel: NotificationChannel) -> bool:
        """Whether this choice lets the event through one channel.

        Args:
            channel: The channel asked about.

        Returns:
            True when the channel is on.
        """
        return bool(getattr(self, channel.value))


def choice_from(overrides: Mapping[str, object] | None, event: NotificationEvent) -> ChannelChoice:
    """The channels of one event, from the person's stored overrides.

    Args:
        overrides: The stored ``{event: {channel: bool}}`` object, or None.
        event: The event asked about.

    Returns:
        The choice: each channel as stored when it is a boolean, else the default.
    """
    values = {
        channel.value: NOTIFICATION_CHANNEL_DEFAULTS[channel.value]
        for channel in NotificationChannel
    }
    stored = overrides.get(event.value) if overrides else None
    if isinstance(stored, Mapping):
        for channel in NotificationChannel:
            value = stored.get(channel.value)
            if isinstance(value, bool):
                values[channel.value] = value
    return ChannelChoice(**values)


def push_data_flag(enabled: bool) -> str:
    """A switch as push data carries it: FCM data values are strings.

    The toast choice travels with the push as well as with the live event, so the web
    obeys the same choice whichever arrives first (``buildNotificationFromFcm``).

    Args:
        enabled: The switch.

    Returns:
        ``"true"`` or ``"false"``.
    """
    return "true" if enabled else "false"


__all__ = ["ChannelChoice", "choice_from", "push_data_flag"]
