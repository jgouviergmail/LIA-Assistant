"""External access settings (spec 2026-11-29, Part 1): a personal key, plain text in and out.

The router stays unmounted until an operator opens ``EXTERNAL_ACCESS_ENABLED``; each person then
turns the feature on in their settings. Every bound a device meets is here: how long it waits,
how often it may call, how big its message may be. ``EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED``
(spec 2026-12-15 § 5.1) adds the Live door's key, read through
``external_access.audio_availability.audio_direct_deployed``.
"""

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED_DEFAULT,
    EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_ENABLED_DEFAULT,
    EXTERNAL_ACCESS_HANDLE_TTL_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_IDEMPOTENCY_LEASE_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_MAX_BODY_BYTES_DEFAULT,
    EXTERNAL_ACCESS_MAX_KEYS_PER_USER_DEFAULT,
    EXTERNAL_ACCESS_MAX_WAIT_SECONDS_CEILING,
    EXTERNAL_ACCESS_MAX_WAIT_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_REQUESTS_PER_DAY_PER_KEY_DEFAULT,
    EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_KEY_DEFAULT,
    EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_USER_DEFAULT,
    EXTERNAL_ACCESS_RUN_TIMEOUT_SECONDS_DEFAULT,
)


class ExternalAccessSettings(BaseSettings):
    """The deployment ceiling and the bounds of the external-access channel."""

    external_access_enabled: bool = Field(
        default=EXTERNAL_ACCESS_ENABLED_DEFAULT,
        description=(
            "Deployment ceiling of external access: a personal key lets the person's own "
            "devices talk to LIA in plain text. Each person still turns it on in their settings."
        ),
    )
    external_access_audio_direct_enabled: bool = Field(
        default=EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED_DEFAULT,
        description=(
            "Deployment ceiling of Audio Direct: a key of its own lets the person's device hold "
            "a Live direct session of the account. Offered only with LIVE_ENABLED and "
            "EXTERNAL_ACCESS_ENABLED; independent of each person's plain-text switch."
        ),
    )
    external_access_default_wait_seconds: int = Field(
        default=EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT,
        ge=0,
        le=EXTERNAL_ACCESS_MAX_WAIT_SECONDS_CEILING,
        description="How long a request waits for the answer when it names no wait.",
    )
    external_access_max_wait_seconds: int = Field(
        default=EXTERNAL_ACCESS_MAX_WAIT_SECONDS_DEFAULT,
        ge=1,
        le=EXTERNAL_ACCESS_MAX_WAIT_SECONDS_CEILING,
        description="The longest a request may wait, below the edge's read timeout.",
    )
    external_access_admission_wait_seconds: int = Field(
        default=EXTERNAL_ACCESS_ADMISSION_WAIT_SECONDS_DEFAULT,
        ge=0,
        le=30,
        description="How long a request waits for a busy account before answering busy.",
    )
    external_access_poll_interval_seconds: int = Field(
        default=EXTERNAL_ACCESS_POLL_INTERVAL_SECONDS_DEFAULT,
        ge=1,
        le=10,
        description="How often a long-poll reads the recorded facts again.",
    )
    external_access_run_timeout_seconds: int = Field(
        default=EXTERNAL_ACCESS_RUN_TIMEOUT_SECONDS_DEFAULT,
        ge=60,
        le=1800,
        description="The budget of one external turn, lifted by its model slots when longer.",
    )
    external_access_requests_per_minute_per_key: int = Field(
        default=EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_KEY_DEFAULT,
        ge=1,
        le=60,
        description="Requests one key may send in one rolling minute.",
    )
    external_access_requests_per_day_per_key: int = Field(
        default=EXTERNAL_ACCESS_REQUESTS_PER_DAY_PER_KEY_DEFAULT,
        ge=1,
        le=10000,
        description="Requests one key may send in one rolling day.",
    )
    external_access_requests_per_minute_per_user: int = Field(
        default=EXTERNAL_ACCESS_REQUESTS_PER_MINUTE_PER_USER_DEFAULT,
        ge=1,
        le=120,
        description="Requests one account's keys may send together in one rolling minute.",
    )
    external_access_max_keys_per_user: int = Field(
        default=EXTERNAL_ACCESS_MAX_KEYS_PER_USER_DEFAULT,
        ge=1,
        le=100,
        description="Active keys one account may hold.",
    )
    external_access_max_body_bytes: int = Field(
        default=EXTERNAL_ACCESS_MAX_BODY_BYTES_DEFAULT,
        ge=1024,
        le=65536,
        description="The largest plain-text message a device may send, in bytes.",
    )
    external_access_handle_ttl_seconds: int = Field(
        default=EXTERNAL_ACCESS_HANDLE_TTL_SECONDS_DEFAULT,
        ge=3600,
        le=604800,
        description="How long a request's handle stays readable.",
    )
    external_access_idempotency_ttl_seconds: int = Field(
        default=EXTERNAL_ACCESS_IDEMPOTENCY_TTL_SECONDS_DEFAULT,
        ge=60,
        le=604800,
        description="How long a replayed Idempotency-Key finds the request it named.",
    )
    external_access_idempotency_lease_seconds: int = Field(
        default=EXTERNAL_ACCESS_IDEMPOTENCY_LEASE_SECONDS_DEFAULT,
        ge=10,
        le=600,
        description="How long a claimed Idempotency-Key waits for its turn to be admitted.",
    )

    @model_validator(mode="after")
    def _default_wait_within_maximum(self) -> ExternalAccessSettings:
        """Refuse a default wait no request could keep."""
        if self.external_access_default_wait_seconds > self.external_access_max_wait_seconds:
            raise ValueError(
                "EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS must not exceed "
                "EXTERNAL_ACCESS_MAX_WAIT_SECONDS"
            )
        return self
