"""The Live door's contract with a person's own device (spec 2026-12-15 § 5.2).

JSON in, JSON out; a refusal leaves in the plain-text door's form (``live_router.LiveDoorRoute``).
These shapes are the device's own, built from the Live service's: the browser's schemas
(``live/schemas.py``, mirrored by the web types) never move for a device. Every duration is
RELATIVE, in seconds: a device does not always have the right time.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from src.core.constants import (
    CHAT_MESSAGE_MAX_LENGTH,
    LIVE_DEVICE_WIRES_MAX,
    LIVE_END_DETAIL_MAX_CHARS,
)
from src.domains.agents.expressivity.activity import ActivityFamily, ActivityOutcome
from src.domains.live.providers import device_wire_names, provider_by_id
from src.domains.live.schemas import (
    PROVIDER_CONVERSATION_ID_PATTERN,
    LiveOutcome,
    LiveRates,
    LiveToolCallRequest,
    LiveVendorBill,
)


class DeviceLiveStartRequest(BaseModel):
    """``POST /assistant/live/sessions``: the wires the device speaks, and where the words go.

    A device that declares its ``wires`` is opened on the account's Live choice, on the first of
    them the chosen model runs on (design 2026-12-17); one that names its ``provider`` alone (a
    firmware of before) is opened on that connector, on that provider's own wire.
    """

    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(
        None,
        max_length=32,
        description=(
            "A Live provider (fishaudio, gemini, elevenlabs): the session opens on that "
            "connector of the account, whatever its choice. Absent with `wires`: the account's "
            "choice. A provider joined through an exchanged offer is not served on this door."
        ),
    )
    wires: list[str] | None = Field(
        None,
        min_length=1,
        max_length=LIVE_DEVICE_WIRES_MAX,
        description=(
            "The wires the device's firmware speaks, in its order of preference (the names "
            "the providers declare, of a token connection): the session opens on the first one "
            "the chosen model runs on, or is refused `device_wire_unsupported`."
        ),
    )
    discussion: str | None = Field(
        None,
        max_length=500,
        description="Main when absent, else a discussion's id or name, as on the text door.",
    )
    create: StrictBool = Field(False, description="Make a missing annex by that name.")

    @field_validator("provider")
    @classmethod
    def _joined_with_the_answer_alone(cls, value: str | None) -> str | None:
        """A device joins with what the start answers: a token connection, never an offer."""
        if value is None:
            return None
        provider = provider_by_id(value)
        if provider is None or provider.connection != "token":
            raise ValueError("a provider this door serves")
        return value

    @field_validator("wires")
    @classmethod
    def _the_wires_this_door_serves(cls, value: list[str] | None) -> list[str] | None:
        """Each name once, then those a device may join here, in the device's order.

        A name this server does not serve to a device (a newer firmware's wire, an exchanged
        offer's) is left aside, never refused: a device ahead of its server opens on the wires
        both speak, and one sharing none is told its model is unsupported (design 2026-12-17).
        """
        if value is None:
            return None
        if len(set(value)) != len(value):
            raise ValueError("each wire once")
        served = device_wire_names()
        return [name for name in value if name in served]

    @model_validator(mode="after")
    def _says_what_it_speaks(self) -> DeviceLiveStartRequest:
        """A device names its provider or its wires: with neither, nothing says what it speaks."""
        if self.provider is None and self.wires is None:
            raise ValueError("a provider or the wires the device speaks")
        return self


class DeviceLiveCredential(BaseModel):
    """How the device joins the provider: once, within the window, as the start or an extension
    answered."""

    connection: Literal["token", "offer"] = Field(
        ..., description="token: the device connects with the credential itself."
    )
    audio_transport: Literal["websocket", "webrtc"] = Field(
        ..., description="The audio wire the session runs on."
    )
    credential: str = Field(..., description="Single use: the provider's credential.")
    connect_within_seconds: int = Field(
        ..., description="Seconds left to open the connection with this credential."
    )
    setup: dict[str, Any] = Field(
        ..., description="The provider setup the device replays verbatim, when its wire has one."
    )


class DeviceLiveStartResponse(DeviceLiveCredential):
    """The session the device now holds, and the bounds it honours."""

    session_id: str = Field(..., description="The session, named in every later request.")
    provider: str = Field(..., description="The provider the session runs on.")
    wire: str = Field(
        ..., description="The declared wire the session runs on: the protocol the device speaks."
    )
    expires_in_seconds: int = Field(..., description="Seconds left before the session's cap.")
    session_max_minutes: int = Field(..., description="This model's cap, 0 = unlimited.")
    extension_minutes: int = Field(..., description="Minutes one extension adds to the cap.")
    extension_prompt_seconds: int = Field(
        ..., description="Seconds before the cap at which an extension is offered."
    )
    turn_text_max_chars: int = Field(..., description="The longest text a turn keeps per role.")
    lookup_failed_line: str = Field(
        ...,
        description="What the device hands the voice as a tool result when the door is out of "
        "reach.",
    )
    rates: LiveRates | None = Field(
        None,
        description=(
            "The model's tariff, for the device's own meter as the page's (design 2026-12-17 "
            "§ 3.6): None on a vendor-billed provider, whose bill the end answers."
        ),
    )
    session_budget_eur: float | None = Field(
        None,
        description=(
            "The connector's per-session ceiling (euros), if the person set one: the device "
            "ends the session when its meter reaches it (`budget_reached`), as the page does."
        ),
    )


class DeviceLiveToolRequest(LiveToolCallRequest):
    """``POST …/sessions/{id}/tools``: the function call the voice made, as the vendor relayed
    it."""

    model_config = ConfigDict(extra="forbid")


class DeviceActivity(BaseModel):
    """What the lookup was, in the activity's closed vocabulary; never its arguments or result."""

    family: ActivityFamily = Field(..., description="The kind of work the lookup was.")
    outcome: ActivityOutcome | None = Field(..., description="How it ended; null if unknown.")


class DeviceLiveToolResponse(BaseModel):
    """What the voice reads back."""

    text: str = Field(..., description="The projected result, or the sentence the voice says.")
    ok: bool = Field(..., description="False when the lookup was refused or failed.")
    activity: DeviceActivity | None = Field(None, description="The lookup's activity, if any.")


class DeviceLiveTurnRequest(BaseModel):
    """``POST …/sessions/{id}/turns``: one exchange, timestamped by the server."""

    model_config = ConfigDict(extra="forbid")

    user_text: str | None = Field(
        None,
        max_length=CHAT_MESSAGE_MAX_LENGTH,
        description="The person's words, as the provider transcribed them.",
    )
    assistant_text: str | None = Field(
        None,
        max_length=CHAT_MESSAGE_MAX_LENGTH,
        description="What the voice said, as the provider transcribed it.",
    )


class DeviceLiveExtendResponse(BaseModel):
    """The cap moved by one extension."""

    expires_in_seconds: int = Field(..., description="Seconds left before the new cap.")
    credential: DeviceLiveCredential | None = Field(
        None,
        description=(
            "A fresh credential when the provider closes an open connection at its credential's "
            "expiry (a token connection on a socket): the device reconnects on it at once."
        ),
    )


class DeviceLiveEndRequest(BaseModel):
    """``POST …/sessions/{id}/end``: how the session ended, as the device saw it."""

    model_config = ConfigDict(extra="forbid")

    outcome: LiveOutcome = Field(..., description="Why the session ended.")
    detail: str | None = Field(
        None,
        max_length=LIVE_END_DETAIL_MAX_CHARS,
        description="Why, in the device's technical words (a close code); logged, never shown.",
    )
    provider_conversation_id: str | None = Field(
        None,
        max_length=128,
        pattern=PROVIDER_CONVERSATION_ID_PATTERN,
        description="The provider's own id of the conversation, when its wire names one.",
    )


class DeviceLiveEndResponse(BaseModel):
    """The closed books, as a device needs them."""

    relay: str | None = Field(
        ...,
        description=(
            "The words' fate: scheduled (becoming the person's own turn) or empty (nothing "
            "was said)."
        ),
    )
    duration_seconds: int = Field(..., description="The time the session spent awake.")
    vendor_bill: LiveVendorBill | None = Field(
        None,
        description=(
            "A vendor-billed session's own bill, read on the person's key: shown by the device "
            "as the page shows it, recorded nowhere (design 2026-12-17 § 3.6)."
        ),
    )
