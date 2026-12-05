"""Private observation controls, independent of chat requests and cancellation."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.conversation_selection import ConversationSelection


class ObservationRequest(ConversationSelection):
    """Reserve capacity without capturing until a stream attaches."""

    model_config = ConfigDict(extra="forbid")
    operation_id: UUID = Field(description="Client operation id for lost-response idempotence.")
    kind: Literal["chat", "jev"] = Field(
        default="chat", description="Discussion or account-wide JEV view."
    )


class ObservationReservation(BaseModel):
    """Ephemeral viewer coordinates. The nonce must never enter storage or a URL."""

    id: UUID = Field(description="Server-created viewer identity, new on reconnect.")
    token: str = Field(
        description="Private capability nonce in an authenticated request header only."
    )
    conversation_id: UUID | None = Field(
        description="Resolved discussion; null for account-wide JEV."
    )
    conversation_revision: int | None = Field(description="Resolved generation; null for JEV.")
    lease_ms: int = Field(description="Maximum server visibility lease without renewal.")
    renew_ms: int = Field(description="Renewal interval while effectively visible.")
    event_bytes: int = Field(description="Maximum encoded observation event bytes.")


class ObservationRenewal(BaseModel):
    """A repeated renewal never advances its original deadline."""

    model_config = ConfigDict(extra="forbid")
    sequence: int = Field(
        strict=True,
        gt=1,
        le=9_007_199_254_740_991,
        description="Strictly increasing viewer sequence.",
    )


class ObservationAcknowledgement(BaseModel):
    """Control acknowledgement, not a business execution result."""

    phase: Literal["active", "closed"] = Field(description="Acknowledged diagnostic state.")
    max_remote_stop_ms: int = Field(
        description="Conservative bound during lost control notifications."
    )
