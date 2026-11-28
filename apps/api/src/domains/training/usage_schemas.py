"""Native recorded consumption for one repetition, with explicit unresolved bills."""

from decimal import Decimal

from pydantic import BaseModel, Field

from src.domains.training.live_usage_schemas import PersonalLiveUsage


class AttemptUsage(BaseModel):
    """Recorded amounts are a subtotal while any run remains unresolved."""

    personal_live: list[PersonalLiveUsage] = Field(
        default_factory=list,
        description="Indicative personal-key connections; excluded from platform totals",
    )

    recorded_runs: int = Field(default=0, ge=0, description="Runs with a native usage summary")
    pending_runs: int = Field(default=0, ge=0, description="Runs awaiting final usage persistence")
    unavailable_runs: int = Field(default=0, ge=0, description="Runs whose full usage is unknown")
    prompt_tokens: int = Field(
        default=0, ge=0, description="Recorded input tokens, including cache"
    )
    completion_tokens: int = Field(default=0, ge=0, description="Recorded output tokens")
    cached_tokens: int = Field(
        default=0, ge=0, description="Cached subset of recorded input tokens"
    )
    cost_eur: Decimal = Field(
        default=Decimal(0), ge=0, description="Recorded platform bill for this repetition alone"
    )
