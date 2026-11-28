"""Immutable native multimodal usage batches and their one summary calculation."""

import hashlib
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.field_names import (
    FIELD_COST_EUR,
    FIELD_GOOGLE_API_COST_EUR,
    FIELD_GOOGLE_API_REQUESTS,
    FIELD_IMAGE_GENERATION_COST_EUR,
    FIELD_IMAGE_GENERATION_REQUESTS,
    FIELD_MESSAGE_COUNT,
    FIELD_TOKENS_CACHE,
    FIELD_TOKENS_IN,
    FIELD_TOKENS_OUT,
    FIELD_TTS_CHARACTERS,
    FIELD_TTS_COST_EUR,
)
from src.domains.chat.tracking_records import (
    GoogleApiRecord,
    ImageGenerationRecord,
    TokenUsageRecord,
    TTSUsageRecord,
)


def summarize_usage(
    nodes: Sequence[TokenUsageRecord],
    google: Sequence[GoogleApiRecord],
    images: Sequence[ImageGenerationRecord],
    tts: Sequence[TTSUsageRecord],
    messages: int,
) -> dict[str, int | float]:
    """Calculate each family's native totals from exactly the supplied immutable slice."""
    return {
        FIELD_TOKENS_IN: sum(record.prompt_tokens for record in nodes),
        FIELD_TOKENS_OUT: sum(record.completion_tokens for record in nodes),
        FIELD_TOKENS_CACHE: sum(record.cached_tokens for record in nodes),
        FIELD_COST_EUR: sum(record.cost_eur for record in nodes),
        FIELD_MESSAGE_COUNT: messages,
        FIELD_GOOGLE_API_REQUESTS: sum(record.units for record in google if not record.cached),
        FIELD_GOOGLE_API_COST_EUR: sum(float(record.cost_eur) for record in google),
        FIELD_IMAGE_GENERATION_REQUESTS: sum(record.image_count for record in images),
        FIELD_IMAGE_GENERATION_COST_EUR: sum(float(record.cost_eur) for record in images),
        FIELD_TTS_CHARACTERS: sum(record.characters for record in tts),
        FIELD_TTS_COST_EUR: sum(float(record.cost_eur) for record in tts),
    }


class UsageBatch(BaseModel):
    """Restartable accounting input; one identity always means one exact envelope."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: UUID = Field(description="Stable persistence-batch identity, distinct from the run")
    user_id: UUID = Field(description="Native billing account")
    run_id: str = Field(description="Native run identity")
    session_id: str = Field(description="Native session/surface identifier")
    conversation_id: UUID | None = Field(description="Optional native discussion association")
    received_at: datetime = Field(
        description="First local accounting instant; replay never moves the billing day"
    )
    nodes: tuple[TokenUsageRecord, ...] = Field(description="Immutable model usage facts")
    google: tuple[GoogleApiRecord, ...] = Field(description="Immutable native Google usage facts")
    images: tuple[ImageGenerationRecord, ...] = Field(
        description="Image billing facts with prompt previews removed"
    )
    tts: tuple[TTSUsageRecord, ...] = Field(description="Native speech billing facts")
    messages: int = Field(ge=0, description="Not-yet-accounted personal message count")

    def summary(self) -> dict[str, int | float]:
        """Use the same calculation as the native in-memory summary."""
        return summarize_usage(self.nodes, self.google, self.images, self.tts, self.messages)

    def digest(self) -> str:
        """Bind the exact normalized billing envelope to its idempotency identity."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()
