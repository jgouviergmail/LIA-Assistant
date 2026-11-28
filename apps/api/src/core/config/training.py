"""Opt-in private rehearsal and bounds copied into each creation."""

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    LANGUAGE_CREATIONS_PER_DAY,
    LANGUAGE_LIVE_MAX_SECONDS,
    PRIVATE_RETENTION_MIN_SECONDS,
    TRAINING_CREATIONS_PER_DAY,
    TRAINING_MAIL_HANDOFF_SECONDS,
    TRAINING_MAIL_HANDOFFS_MAX,
    TRAINING_PRODUCERS_MAX,
    TRAINING_RETENTION_MAX_SECONDS,
    TRAINING_RETENTION_SECONDS,
    TRAINING_RUNS_PER_MINUTE,
    TRAINING_SAVED_MAX,
    TRAINING_TURNS_PER_ATTEMPT,
)


class TrainingSettings(BaseSettings):
    """New acts may be disabled without removing retained records or deletion."""

    language_quarter_enabled: bool = Field(
        default=False, description="Allow private language practice"
    )
    language_quarter_live_max_seconds: int = Field(
        default=LANGUAGE_LIVE_MAX_SECONDS,
        gt=0,
        description="Cumulative wall-clock connection budget for one immersion attempt",
    )
    language_creations_per_day: int = Field(
        default=LANGUAGE_CREATIONS_PER_DAY,
        gt=0,
        description=(
            "Per-account rolling daily limit of new language sessions, encounters and "
            "exercise sets, including deleted ones; independent of the Theatre's"
        ),
    )
    theatre_enabled: bool = Field(default=False, description="Allow private Theatre preparations")
    theatre_prompt_version: str = Field(
        default="v1", description="Version of Theatre actor, coach, research and scenario prompts"
    )
    training_retention_seconds: int = Field(
        default=TRAINING_RETENTION_SECONDS,
        ge=0,
        le=TRAINING_RETENTION_MAX_SECONDS,
        description=(
            "Retention anchored at creation, never sliding: 0 keeps a rehearsal until "
            "its owner deletes it, a positive value is its lifetime"
        ),
    )
    training_creations_per_day: int = Field(
        default=TRAINING_CREATIONS_PER_DAY,
        gt=0,
        description="Per-account rolling daily Theatre preparation limit, including deleted ones",
    )
    training_producers_max: int = Field(
        default=TRAINING_PRODUCERS_MAX,
        gt=0,
        description="Instance-wide unfinished training producers, including unknown workers",
    )
    training_runs_per_minute: int = Field(
        default=TRAINING_RUNS_PER_MINUTE,
        gt=0,
        description="Rolling per-account admission bound for actor, coach and research requests",
    )
    training_saved_max: int = Field(
        default=TRAINING_SAVED_MAX,
        gt=0,
        description="Maximum independently retained selected outcomes per account",
    )
    training_mail_handoff_seconds: int = Field(
        default=TRAINING_MAIL_HANDOFF_SECONDS,
        gt=0,
        le=TRAINING_MAIL_HANDOFF_SECONDS,
        description="Maximum lifetime of unadopted imported mail words, bounded by their source",
    )
    training_mail_handoffs_max: int = Field(
        default=TRAINING_MAIL_HANDOFFS_MAX,
        gt=0,
        description="Maximum simultaneously readable mail composition handoffs per account",
    )
    training_turns_per_attempt: int = Field(
        default=TRAINING_TURNS_PER_ATTEMPT,
        gt=0,
        le=TRAINING_TURNS_PER_ATTEMPT,
        description="Maximum admitted actor, coach and research requests in one rehearsal attempt",
    )

    @field_validator("training_retention_seconds")
    @classmethod
    def _kept_or_a_real_deadline(cls, value: int, info: ValidationInfo) -> int:
        """Refuse a retention too short to be a promise anybody could read."""
        if 0 < value < PRIVATE_RETENTION_MIN_SECONDS:
            raise ValueError(
                f"{info.field_name} is 0 (kept until deleted) or at least "
                f"{PRIVATE_RETENTION_MIN_SECONDS} seconds"
            )
        return value
