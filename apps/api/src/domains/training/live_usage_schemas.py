"""Personal-key indicative usage, separate from every platform billing record."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import TRAINING_LIVE_TOKEN_MAX


class LiveUsageObservation(BaseModel):
    """Cumulative counters of ONE connection; retries never add them a second time."""

    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "description": (
                "Cumulative counters for one connection. "
                f"Their combined token total must not exceed {TRAINING_LIVE_TOKEN_MAX}."
            )
        },
    )
    reports: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Provider reports received"
    )
    text_in: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Cumulative text input tokens"
    )
    audio_in: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Cumulative audio input tokens"
    )
    text_out: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Cumulative text output tokens"
    )
    audio_out: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Cumulative audio output tokens"
    )
    thoughts: int = Field(
        ge=0, le=TRAINING_LIVE_TOKEN_MAX, strict=True, description="Cumulative thinking tokens"
    )
    cached_text_in: int = Field(
        default=0,
        ge=0,
        le=TRAINING_LIVE_TOKEN_MAX,
        strict=True,
        description="The share of text_in the provider read from its cache (0 from an older page)",
    )
    cached_audio_in: int = Field(
        default=0,
        ge=0,
        le=TRAINING_LIVE_TOKEN_MAX,
        strict=True,
        description="The share of audio_in the provider read from its cache (0 from an older page)",
    )
    seconds: float = Field(ge=0, description="Provider duration, or elapsed connected duration")

    @property
    def token_total(self) -> int:
        """The total persisted in one PostgreSQL BIGINT, including every modality.

        A cached token is one of its modality's tokens: it is counted there once.
        """
        return self.text_in + self.audio_in + self.text_out + self.audio_out + self.thoughts

    @model_validator(mode="after")
    def total_fits_storage(self) -> LiveUsageObservation:
        """Refuse a sum whose individually representable counters overflow storage."""
        if self.token_total > TRAINING_LIVE_TOKEN_MAX:
            raise ValueError(f"Combined token counters must not exceed {TRAINING_LIVE_TOKEN_MAX}")
        return self

    @model_validator(mode="after")
    def cached_within_their_modality(self) -> LiveUsageObservation:
        """Refuse a cached share larger than the tokens it is a share of."""
        if self.cached_text_in > self.text_in or self.cached_audio_in > self.audio_in:
            raise ValueError("A cached token count cannot exceed its modality's input count")
        return self


class TrainingLiveUsageReport(BaseModel):
    """A free observation cannot choose an owner, a tariff or an amount."""

    model_config = ConfigDict(extra="forbid")
    generation: int = Field(gt=0, strict=True, description="Native connection generation")
    observation: LiveUsageObservation = Field(description="Cumulative connection counters")


class PersonalLiveUsage(BaseModel):
    """Saved indicative figures for one connection on the person's own key."""

    session_id: UUID = Field(description="Connection identity, unique across retries")
    provider: str = Field(description="Native Live provider")
    tokens: int | None = Field(description="Known token total, absent when not reported")
    cost_eur: Decimal | None = Field(description="Indicative personal cost; never a platform bill")
    cost_partial: bool = Field(
        default=False,
        description="The cost is the LLM's share alone: the provider stated no total",
    )
    seconds: float = Field(ge=0, description="Last observed duration")
    finalized: bool = Field(description="An explicit transport close settled this observation")
