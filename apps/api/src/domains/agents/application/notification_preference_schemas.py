"""What the assistant may change in the person's notification grid (ADR-406).

A change is a list of switches — an event, one of its channels (push, toast, banner,
e-mail), on or off — each named once, the others keeping their value: the same unit as the
settings' own write (`PATCH /notifications/preferences`), so the assistant and the screen
change the grid the same way. The list is bounded by the grid itself (every channel of
every event once). The e-mail channel is offered only while the account has an active
mailbox for LIA: the grid says so, and the settings' own door refuses it otherwise.
"""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from pydantic.config import JsonDict

from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import RESULT_COLLECTION
from src.domains.shared.notification_events import (
    EVENT_SPECS,
    NotificationChannel,
    NotificationEvent,
    NotificationGroup,
)
from src.domains.shared.notification_grid import Grid

#: Every channel of every event, once: the most switches one change can name.
NOTIFICATION_CHANNEL_CHANGES_MAX = len(EVENT_SPECS) * len(NotificationChannel)

# Why each value names no object (the semantic census, `scripts/audit/semantic_contracts.py`).
_CHANGE = SemanticDisposition("control", "The notification switches to flip, as asked")
_SWITCHES = SemanticDisposition(
    "control", "The switches to flip; each one names its own event and channel"
)
_SWITCH = SemanticDisposition("control", "One switch of the notification grid")
_EVENT = SemanticDisposition(
    "control", "Which kind of notification a switch governs: a closed vocabulary, no object"
)
_CHANNEL = SemanticDisposition(
    "control", "Which channel of that kind: push, toast, banner or e-mail"
)
_POSITION = SemanticDisposition("control", "The switch's new position: on or off")
_ROW = SemanticDisposition("description", "One kind of notification and its channels")
_KIND = SemanticDisposition("description", "The kind of notification the row is about")
_GROUP = SemanticDisposition("description", "The grid section the kind belongs to")
_STATE = SemanticDisposition("description", "Whether this channel tells the person, as set")
_OFFERED = SemanticDisposition("description", "Whether this instance offers the banner at all")
_EMAIL_OFFERED = SemanticDisposition(
    "description", "Whether the e-mail channel is offered to this account now"
)


def _model_disposition(disposition: SemanticDisposition) -> JsonDict:
    """A model's own disposition, in the shape its JSON schema carries."""
    return {
        "x-semantic-disposition": {
            "category": disposition.category,
            "reason": disposition.reason,
        }
    }


class NotificationPreferenceField(StrEnum):
    """The key a change of the grid names in its UI invalidation hint."""

    CHANGES = "changes"


def channel_key(event: NotificationEvent, channel: NotificationChannel) -> str:
    """The name of one switch in a change's before and after (``event.channel``).

    Args:
        event: The event.
        channel: One of its channels.

    Returns:
        The switch's name, e.g. ``sms.push``.
    """
    return f"{event.value}.{channel.value}"


class NotificationChannelChange(BaseModel):
    """One switch of the grid: an event's channel turned on or off."""

    model_config = ConfigDict(extra="forbid", json_schema_extra=_model_disposition(_SWITCH))

    event: Annotated[NotificationEvent, _EVENT] = Field(
        description="The event whose channel changes."
    )
    channel: Annotated[NotificationChannel, _CHANNEL] = Field(
        description=(
            "push: outside the app (devices, ntfy, Telegram); toast: a passing bubble in the "
            "open app; banner: the strip under the header, kept until read; email: an e-mail "
            "from LIA's own mailbox to the person's address, only while email_available."
        )
    )
    enabled: Annotated[StrictBool, _POSITION] = Field(
        description="True turns the channel on, False turns it off."
    )


class NotificationPreferencesPatch(BaseModel):
    """The switches the person asked to flip; every other switch keeps its value."""

    model_config = ConfigDict(extra="forbid", json_schema_extra=_model_disposition(_CHANGE))

    changes: Annotated[list[NotificationChannelChange], _SWITCHES] = Field(
        min_length=1,
        max_length=NOTIFICATION_CHANNEL_CHANGES_MAX,
        description="Only the switches to change, each event channel named once.",
    )

    @model_validator(mode="after")
    def _each_switch_once(self) -> Self:
        """A switch named twice would be two answers to one question."""
        named = [channel_key(change.event, change.channel) for change in self.changes]
        if len(set(named)) != len(named):
            raise ValueError("changes must name each event channel once")
        return self

    def requested(self) -> dict[str, bool]:
        """The asked value of each named switch, under its name."""
        return {
            channel_key(change.event, change.channel): change.enabled for change in self.changes
        }


class NotificationGridRow(BaseModel):
    """One row of the grid as the assistant reads it: a kind and its channels."""

    model_config = ConfigDict(json_schema_extra=_model_disposition(_ROW))

    event: Annotated[NotificationEvent, _KIND] = Field(description="The kind of notification.")
    group: Annotated[NotificationGroup, _GROUP] = Field(description="Its section of the grid.")
    push: Annotated[bool, _STATE] = Field(
        description="Outside the app: devices, the iOS relay, ntfy, Telegram."
    )
    toast: Annotated[bool, _STATE] = Field(
        description="Inside the open app: a passing bubble, on any page."
    )
    banner: Annotated[bool, _STATE] = Field(
        description="Inside the app: the banner under the header, until read."
    )
    email: Annotated[bool, _STATE] = Field(
        description="Outside the app: an e-mail from LIA's own mailbox, as the person set it."
    )


class NotificationGridProjection(BaseModel):
    """The whole grid as the assistant reads it — the settings' own rows, the same JSON."""

    events: Annotated[list[NotificationGridRow], RESULT_COLLECTION] = Field(
        description="Every kind of notification this account receives, in the grid's order."
    )
    banner_enabled: Annotated[bool, _OFFERED] = Field(
        description="Whether this instance offers the banner (its switch outranks a row's)."
    )
    email_available: Annotated[bool, _EMAIL_OFFERED] = Field(
        description=(
            "Whether the e-mail channel is offered to this account now (its mailbox for LIA "
            "active): switching it on is refused otherwise."
        )
    )

    @classmethod
    def of(cls, grid: Grid) -> Self:
        """The projection of the settings' grid, row for row."""
        return cls(
            events=[
                NotificationGridRow(
                    event=row.event,
                    group=row.group,
                    push=row.push,
                    toast=row.toast,
                    banner=row.banner,
                    email=row.email,
                )
                for row in grid.events
            ],
            banner_enabled=grid.banner_enabled,
            email_available=grid.email_available,
        )


__all__ = [
    "NOTIFICATION_CHANNEL_CHANGES_MAX",
    "NotificationChannelChange",
    "NotificationGridProjection",
    "NotificationGridRow",
    "NotificationPreferenceField",
    "NotificationPreferencesPatch",
    "channel_key",
]
