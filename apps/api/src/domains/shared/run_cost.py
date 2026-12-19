"""What one act cost the platform, in the chat meter's own figures (owner rule, ADR-272).

Every euro the platform pays for a person is traced, attributed AND shown: a surface that reads
a billed provider beside its own records (the feed's weather, 2026-12-14) carries what the read
cost to the screen that shows what it read. The five figures are the chat meter's (🟠 IN, 🟢 OUT,
🔵 CACHE, 🟣 GOOGLE, then the euros), read from the act's tracker through the ONE consolidation
the chat's meter uses (``TokenSummaryDTO.to_metadata``): never summed again here.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

from src.core.field_names import (
    FIELD_COST_EUR,
    FIELD_GOOGLE_API_REQUESTS,
    FIELD_TOKENS_CACHE,
    FIELD_TOKENS_IN,
    FIELD_TOKENS_OUT,
)


class RunCost(BaseModel):
    """One act's bill: the tokens, the billed Google requests and every euro it cost."""

    model_config = ConfigDict(frozen=True)

    tokens_in: int = Field(ge=0, description="Prompt tokens billed for the act.")
    tokens_out: int = Field(ge=0, description="Completion tokens billed for the act.")
    tokens_cache: int = Field(ge=0, description="Cached prompt tokens billed for the act.")
    google_requests: int = Field(
        ge=0, description="Google Maps Platform requests billed (a cached answer is not)."
    )
    cost_eur: float = Field(
        ge=0, allow_inf_nan=False, description="Everything the platform paid for the act, in euros."
    )

    @classmethod
    def from_meter(cls, meter: Mapping[str, object]) -> RunCost:
        """Read the chat meter's consolidated summary (``TokenSummaryDTO.to_metadata``).

        Args:
            meter: The summary, keyed by the meter's field names; its ``cost_eur`` is the
                consolidated total (models, Google, images, speech).

        Returns:
            The act's five figures; a figure the summary lacks is zero.

        Raises:
            pydantic.ValidationError: A figure is not a non-negative number.
        """
        return cls.model_validate(
            {
                "tokens_in": meter.get(FIELD_TOKENS_IN, 0),
                "tokens_out": meter.get(FIELD_TOKENS_OUT, 0),
                "tokens_cache": meter.get(FIELD_TOKENS_CACHE, 0),
                "google_requests": meter.get(FIELD_GOOGLE_API_REQUESTS, 0),
                "cost_eur": meter.get(FIELD_COST_EUR, 0.0),
            }
        )
