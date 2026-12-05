"""Visibility leases for the optional debug panel, independent of business diagnostics."""

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
    DEBUG_OBSERVATION_MAX_PER_ACCOUNT_DEFAULT,
    DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT,
    DEBUG_OBSERVATION_RENEW_MS_DEFAULT,
)


class DebugObservationSettings(BaseSettings):
    """Bound the lifetime and capacity of visible observers, including pending ones."""

    debug_observation_lease_ms: int = Field(
        default=DEBUG_OBSERVATION_LEASE_MS_DEFAULT,
        ge=3_000,
        le=30_000,
        description="Maximum remote capture lifetime after the last visible renewal.",
    )
    debug_observation_renew_ms: int = Field(
        default=DEBUG_OBSERVATION_RENEW_MS_DEFAULT,
        ge=1_000,
        le=10_000,
        description="Visible viewer renewal interval; no timer while hidden.",
    )
    debug_observation_max_viewers: int = Field(
        default=DEBUG_OBSERVATION_MAX_VIEWERS_DEFAULT,
        ge=1,
        le=32,
        description="Instance capacity, including unattached reservations.",
    )
    debug_observation_max_per_account: int = Field(
        default=DEBUG_OBSERVATION_MAX_PER_ACCOUNT_DEFAULT,
        ge=1,
        le=4,
        description="Per-account capacity within the instance ceiling.",
    )

    @model_validator(mode="after")
    def coherent_observation_limits(self) -> DebugObservationSettings:
        """Leave room for renewal and refuse a per-account ceiling above the instance's."""
        if self.debug_observation_renew_ms * 2 >= self.debug_observation_lease_ms:
            raise ValueError("Observation renewal must be shorter than half its lease")
        if self.debug_observation_max_per_account > self.debug_observation_max_viewers:
            raise ValueError("Observation account capacity exceeds instance capacity")
        return self
