"""News deployment admission and per-account storage bounds."""

from decimal import Decimal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings

from src.core.constants import (
    NEWS_ACCOUNT_DAILY_EUR_DEFAULT,
    NEWS_ACCOUNT_DAILY_EUR_MAX,
    NEWS_BACKGROUND_SHARE_DEFAULT,
    NEWS_CALLS_MAX_DEFAULT,
    NEWS_CLAIM_SECONDS_DEFAULT,
    NEWS_COLLECTION_BACKOFF_MAX_SECONDS_DEFAULT,
    NEWS_COLLECTION_BATCH_DEFAULT,
    NEWS_COLLECTION_TIMEOUT_SECONDS_DEFAULT,
    NEWS_COST_MARGIN_DEFAULT,
    NEWS_FEED_BODY_PAGE_RATIO_DEFAULT,
    NEWS_HTTP_MAX_BYTES_DEFAULT,
    NEWS_HTTP_TIMEOUT_SECONDS_DEFAULT,
    NEWS_LABELLING_BATCH_DEFAULT,
    NEWS_LABELLING_DAILY_MAX_DEFAULT,
    NEWS_LLM_CONCURRENCY_DEFAULT,
    NEWS_OPTIONAL_SHARE_DEFAULT,
    NEWS_RECEIPT_RETENTION_DAYS_DEFAULT,
    NEWS_REFRESH_MINUTES_DEFAULT,
    NEWS_REFRESH_MINUTES_MAX,
    NEWS_REFRESH_MINUTES_MIN,
    NEWS_RETENTION_DAYS_DEFAULT,
    NEWS_RETENTION_DAYS_MAX,
    NEWS_SAVED_MAX_BYTES_DEFAULT,
    NEWS_SAVED_MAX_DEFAULT,
    NEWS_SOURCES_MAX_DEFAULT,
    NEWS_SWEEP_SECONDS_DEFAULT,
    NEWS_SWEEP_SECONDS_MAX,
    NEWS_SWEEP_SECONDS_MIN,
    NEWS_TOMBSTONE_DAYS_DEFAULT,
    NEWS_TOPICS_MAX_BOUND,
    NEWS_TOPICS_MAX_DEFAULT,
    NEWS_TRANSLATION_RETRY_WAIT_SECONDS_MAX,
    NEWS_TRANSLATION_RETRY_WAIT_SECONDS_MIN,
    NEWS_TRANSLATION_RETRY_WAITS_MAX,
    NEWS_TRANSLATION_RETRY_WAITS_SECONDS_DEFAULT,
)


class NewsSettings(BaseSettings):
    """A disabled deployment preserves its records; consumers enforce admission at use."""

    news_enabled: bool = Field(default=False, description="Deployment ceiling for News collection.")
    news_ai_enabled: bool = Field(
        default=False, description="Deployment ceiling for optional News editorial enrichment."
    )
    news_sweep_seconds: int = Field(
        default=NEWS_SWEEP_SECONDS_DEFAULT,
        ge=NEWS_SWEEP_SECONDS_MIN,
        le=NEWS_SWEEP_SECONDS_MAX,
        description="Default account check cadence; source refresh intervals remain authoritative.",
    )
    news_collection_batch: int = Field(
        default=NEWS_COLLECTION_BATCH_DEFAULT,
        ge=1,
        description="Maximum sources read in a sweep; each is claimed only when its read can start.",
    )
    news_collection_timeout_seconds: float = Field(
        default=NEWS_COLLECTION_TIMEOUT_SECONDS_DEFAULT,
        gt=0,
        allow_inf_nan=False,
        description="Whole public-source read deadline, including robots, redirects and parsing.",
    )
    news_collection_backoff_max_seconds: int = Field(
        default=NEWS_COLLECTION_BACKOFF_MAX_SECONDS_DEFAULT,
        ge=1,
        description="Maximum local exponential backoff; a longer publisher Retry-After still wins.",
    )
    news_http_timeout_seconds: float = Field(
        default=NEWS_HTTP_TIMEOUT_SECONDS_DEFAULT,
        gt=0,
        allow_inf_nan=False,
        description="Per-request public HTTP timeout, unrelated to model timeouts.",
    )
    news_http_max_bytes: int = Field(
        default=NEWS_HTTP_MAX_BYTES_DEFAULT,
        ge=1,
        le=NEWS_HTTP_MAX_BYTES_DEFAULT,
        description="Public-source decoded-byte ceiling, no greater than the parser's hard bound.",
    )
    news_account_daily_eur: Decimal = Field(
        default=Decimal(NEWS_ACCOUNT_DAILY_EUR_DEFAULT),
        ge=0,
        le=Decimal(NEWS_ACCOUNT_DAILY_EUR_MAX),
        max_digits=20,
        decimal_places=10,
        description="Account News allowance per UTC day, including all outstanding reservations.",
    )
    news_background_share: Decimal = Field(
        default=Decimal(NEWS_BACKGROUND_SHARE_DEFAULT),
        ge=0,
        le=1,
        description="Share of the account News allowance available to all automatic work.",
    )
    news_optional_share: Decimal = Field(
        default=Decimal(NEWS_OPTIONAL_SHARE_DEFAULT),
        ge=0,
        le=1,
        description="Optional AI share, included within the automatic allowance.",
    )
    news_cost_margin: Decimal = Field(
        default=Decimal(NEWS_COST_MARGIN_DEFAULT),
        ge=1,
        description="Conservative token/framing multiplier applied to whole-plan reservations.",
    )
    news_llm_concurrency: int = Field(
        default=NEWS_LLM_CONCURRENCY_DEFAULT,
        ge=1,
        description="Maximum simultaneously dispatched News model calls across workers.",
    )
    news_claim_seconds: int = Field(
        default=NEWS_CLAIM_SECONDS_DEFAULT,
        ge=1,
        description="Pre-dispatch ownership lease only; never a model-call timeout or resend rule.",
    )
    news_calls_max: int = Field(
        default=NEWS_CALLS_MAX_DEFAULT,
        ge=1,
        description="Maximum units in a whole admitted plan; oversize documents are refused whole.",
    )
    news_receipt_retention_days: int = Field(
        default=NEWS_RECEIPT_RETENTION_DAYS_DEFAULT,
        ge=1,
        description="Operational retention after explicit call settlement; unknown calls never expire.",
    )
    news_translation_retry_waits_seconds: list[int] = Field(
        default_factory=lambda: list(NEWS_TRANSLATION_RETRY_WAITS_SECONDS_DEFAULT),
        max_length=NEWS_TRANSLATION_RETRY_WAITS_MAX,
        description=(
            "Waits before the automatic pass offers a refused translation again, one per further "
            "attempt: a refusal after the last wait is final until the rules change, and an empty "
            "list never offers a refused answer again. Env format: JSON list, e.g. [3600,86400]."
        ),
    )
    news_feed_body_page_ratio: float = Field(
        default=NEWS_FEED_BODY_PAGE_RATIO_DEFAULT,
        ge=1.0,
        le=20.0,
        description=(
            "A feed's own body is kept instead of its page's text only when it holds more than "
            "this many times the page's visible characters: a page read only in part."
        ),
    )

    @field_validator("news_translation_retry_waits_seconds")
    @classmethod
    def _bounded_waits(cls, waits: list[int]) -> list[int]:
        """Each wait lets an answer vary, and ends while the article is still kept."""
        if any(
            not NEWS_TRANSLATION_RETRY_WAIT_SECONDS_MIN
            <= wait
            <= NEWS_TRANSLATION_RETRY_WAIT_SECONDS_MAX
            for wait in waits
        ):
            raise ValueError("news_translation_retry_wait_out_of_bounds")
        return waits

    @model_validator(mode="after")
    def _nested_allowances(self) -> NewsSettings:
        """The optional allowance is a subset, never a second automatic budget."""
        if self.news_optional_share > self.news_background_share:
            raise ValueError("news_optional_share_exceeds_background")
        return self

    news_labelling_batch: int = Field(
        default=NEWS_LABELLING_BATCH_DEFAULT,
        ge=1,
        description="Maximum articles judged per account in one pass, one decision request each.",
    )
    news_labelling_daily_max: int = Field(
        default=NEWS_LABELLING_DAILY_MAX_DEFAULT,
        ge=0,
        description=(
            "Runaway guard: maximum articles judged per account and UTC day, beside the "
            "account's allowance that bounds their cost; 0 judges none."
        ),
    )
    news_sources_max: int = Field(
        default=NEWS_SOURCES_MAX_DEFAULT, ge=1, description="Maximum subscriptions per account."
    )
    news_topics_max: int = Field(
        default=NEWS_TOPICS_MAX_DEFAULT,
        ge=1,
        le=NEWS_TOPICS_MAX_BOUND,
        description="Initial maximum explicit topics per account.",
    )
    news_refresh_minutes: int = Field(
        default=NEWS_REFRESH_MINUTES_DEFAULT,
        ge=NEWS_REFRESH_MINUTES_MIN,
        le=NEWS_REFRESH_MINUTES_MAX,
        description="Default requested refresh interval; a null user preference means manual.",
    )
    news_retention_days: int = Field(
        default=NEWS_RETENTION_DAYS_DEFAULT,
        ge=1,
        le=NEWS_RETENTION_DAYS_MAX,
        description="Feed retention since first observation.",
    )
    news_tombstone_days: int = Field(
        default=NEWS_TOMBSTONE_DAYS_DEFAULT,
        ge=1,
        le=NEWS_RETENTION_DAYS_MAX,
        description="Keep wordless identities this many days after expiry and last observation.",
    )
    news_saved_max: int = Field(
        default=NEWS_SAVED_MAX_DEFAULT, ge=1, description="Maximum kept article copies per account."
    )
    news_saved_max_bytes: int = Field(
        default=NEWS_SAVED_MAX_BYTES_DEFAULT,
        ge=1,
        description="Maximum UTF-8 bytes of kept source evidence per account.",
    )
