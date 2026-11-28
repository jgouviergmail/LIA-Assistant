"""Deployment ceilings and resource bounds for private focus intervals."""

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    FOCUS_ATTEMPTS_PER_INTERVAL,
    FOCUS_ATTEMPTS_PER_MINUTE,
    FOCUS_CREATIONS_PER_DAY,
    FOCUS_EDITS_PER_RESOURCE,
    FOCUS_PRODUCERS_MAX,
    FOCUS_RESUME_SECONDS,
    FOCUS_RETENTION_MAX_SECONDS,
    FOCUS_SAVED_MAX,
    PRIVATE_RETENTION_MIN_SECONDS,
)


class FocusSettings(BaseSettings):
    """Opt-in capability; retained private records remain reachable when off."""

    focus_enabled: bool = Field(default=False, description="Allow new focus intervals and sharing")
    focus_coaching_enabled: bool = Field(
        default=False, description="Allow explicit paid focus help"
    )
    focus_resume_seconds: int = Field(
        default=FOCUS_RESUME_SECONDS,
        ge=0,
        le=FOCUS_RETENTION_MAX_SECONDS,
        description=(
            "Retention frozen at preparation: 0 keeps a session until its owner deletes "
            "it, a positive value is how long a preparation, a pause or an ended "
            "session may wait before it is erased"
        ),
    )
    focus_creations_per_day: int = Field(
        default=FOCUS_CREATIONS_PER_DAY, ge=1, description="Per-account rolling daily creation cap"
    )
    focus_edits_per_resource: int = Field(
        default=FOCUS_EDITS_PER_RESOURCE, ge=1, description="Ordinary edits per interval or rhythm"
    )
    focus_saved_max: int = Field(
        default=FOCUS_SAVED_MAX, ge=1, description="Maximum explicitly kept outcomes per account"
    )
    focus_attempts_per_interval: int = Field(
        default=FOCUS_ATTEMPTS_PER_INTERVAL, ge=1, description="Paid dispatches per interval"
    )
    focus_attempts_per_minute: int = Field(
        default=FOCUS_ATTEMPTS_PER_MINUTE,
        ge=1,
        description="Coaching submissions per account minute",
    )
    focus_producers_max: int = Field(
        default=FOCUS_PRODUCERS_MAX,
        ge=1,
        description="Maximum unclosed instance coaching producers",
    )

    @field_validator("focus_resume_seconds")
    @classmethod
    def _kept_or_a_real_deadline(cls, value: int, info: ValidationInfo) -> int:
        """Refuse a retention too short to be a promise anybody could read."""
        if 0 < value < PRIVATE_RETENTION_MIN_SECONDS:
            raise ValueError(
                f"{info.field_name} is 0 (kept until deleted) or at least "
                f"{PRIVATE_RETENTION_MIN_SECONDS} seconds"
            )
        return value
