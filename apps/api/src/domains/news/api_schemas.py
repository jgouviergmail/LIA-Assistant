"""Strict manual News commands and bounded management projections."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from src.core.constants import NEWS_DISCOVERY_RECEIPT_MAX_CHARS, NEWS_URL_MAX_BYTES
from src.domains.news.contracts import NewsSourceKind, NewsSourceState
from src.domains.news.job_state import NewsJobState
from src.domains.news.schemas import (
    NewsPreferencesPatch,
    NewsReadPatch,
    NewsSubscriptionPatch,
    NewsTopicRules,
)
from src.domains.news.sources.discovery import DiscoveryStatus
from src.domains.news.translation.schemas import NewsContentRef, TranslationPart


class NewsVersionCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(
        ge=0, description="Current row version; stale writes are refused."
    )


class NewsPreferencesCommand(NewsVersionCommand):
    patch: NewsPreferencesPatch = Field(description="Only supplied preference fields change.")


class NewsSourcePatchCommand(NewsVersionCommand):
    patch: NewsSubscriptionPatch = Field(description="Only supplied source choices change.")


class NewsTopicCommand(NewsVersionCommand):
    rules: NewsTopicRules = Field(
        description="Explicit literal topic selection, not learned memory."
    )


class NewsTopicCreateCommand(NewsTopicCommand):
    command_id: UUID = Field(
        description="Stable create gesture; scoped to the authenticated owner."
    )


class NewsStateCommand(NewsVersionCommand):
    revision_id: UUID = Field(description="Exact revision the person saw.")
    patch: NewsReadPatch = Field(description="Explicit read/hide choice.")


class NewsStateView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int = Field(ge=0, description="Current CAS version.")
    read_revision_id: UUID | None = Field(
        description="Exact revision marked read, or explicit unread."
    )
    hidden: bool = Field(description="Explicit visibility choice.")


class NewsReadAllView(BaseModel):
    """What « mark all read » changed: an exact count, zero when everything was read already."""

    marked: int = Field(ge=0, description="Articles whose state changed to read.")


class NewsDiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(
        min_length=1,
        max_length=NEWS_URL_MAX_BYTES,
        description="Public website or feed address; validated at every network hop.",
    )


class NewsDiscoverySample(BaseModel):
    url: str = Field(description="Parsed public article link; not fetched by the preview.")
    published_at: datetime | None = Field(description="Publisher date, unknown preserved as null.")


class NewsSourceCandidate(BaseModel):
    receipt: str = Field(
        description="Authenticated owner-bound proof of this verified source choice."
    )
    url: str = Field(description="Actually verified final public address.")
    kind: NewsSourceKind = Field(description="Verified source format.")
    article_count: int = Field(
        ge=0, description="Items read in this representation, not a publisher lifetime total."
    )
    samples: tuple[NewsDiscoverySample, ...] = Field(
        description="Bounded article references without untranslated publisher prose."
    )
    expires_at: datetime = Field(
        description="The preview must be verified again after this instant."
    )


class NewsDiscoveryView(BaseModel):
    status: DiscoveryStatus = Field(
        description="Explicit discovery outcome; multiple requires a choice."
    )
    candidates: tuple[NewsSourceCandidate, ...] = Field(
        description="Every verified candidate within the stated bound."
    )
    attempted_candidates: int = Field(ge=0, description="Actual candidate reads in this discovery.")
    limited: bool = Field(description="Discovery stopped at a published safety bound.")


class NewsSubscribeCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt: str = Field(
        max_length=NEWS_DISCOVERY_RECEIPT_MAX_CHARS,
        description="Owner-bound source preview receipt.",
    )
    command_id: UUID = Field(description="Stable manual command replay identity.")


class NewsReplaceCommand(NewsVersionCommand):
    receipt: str = Field(
        max_length=NEWS_DISCOVERY_RECEIPT_MAX_CHARS,
        description="Owner-bound verified replacement source.",
    )


class NewsSourceView(BaseModel):
    id: UUID = Field(description="Owned subscription identity used by filters and commands.")
    source_id: UUID = Field(description="Technical publisher identity.")
    version: int = Field(ge=1, description="CAS subscription version.")
    label: str = Field(description="Personal name or publisher hostname.")
    url: str = Field(description="Private stored source address.")
    kind: NewsSourceKind = Field(description="Verified source format.")
    paused: bool = Field(description="This subscription's collection pause.")
    frequency_minutes: int | None = Field(
        description="Source override; null inherits account interval."
    )
    state: NewsSourceState = Field(
        description="Last observed collection outcome, independent of pause."
    )
    last_attempt_at: datetime | None = Field(
        description="Actual last network-reading claim, if any."
    )
    last_success_at: datetime | None = Field(
        description="Actual last valid source response, if any."
    )
    retry_at: datetime | None = Field(description="Publisher/local backpressure boundary.")
    article_count: int = Field(ge=0, description="Exact currently retained local articles.")
    refresh_requested_at: datetime | None = Field(
        description="Unconsumed explicit refresh request, independent of automatic cadence."
    )


class NewsTopicView(BaseModel):
    id: UUID = Field(description="Owned topic identity.")
    version: int = Field(ge=1, description="CAS version.")
    rules: NewsTopicRules = Field(description="Literal user-defined inclusion/exclusion rules.")


class NewsUncertainReplacement(BaseModel):
    """An explicit new act acknowledges that the old liability cannot be released."""

    model_config = ConfigDict(extra="forbid")
    job_id: UUID = Field(description="Exact owned uncertain preparation being replaced.")
    acknowledge_extra_cost: Literal[True] = Field(
        description="The person accepted another charge while the old reservation remains open."
    )

    @field_validator("acknowledge_extra_cost", mode="before")
    @classmethod
    def explicit_boolean(cls, value: object, info: ValidationInfo) -> object:
        """Numeric and text coercions cannot acknowledge a new financial act."""
        if value is not True:
            raise ValueError(f"{info.field_name} requires true")
        return value


class NewsTranslationCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: NewsContentRef = Field(description="Owned immutable evidence.")
    part: TranslationPart = Field(description="Prepare metadata or the whole available body.")
    command_id: UUID = Field(description="Stable click identity; remounting must reuse it.")
    retry_refused: bool = Field(
        default=False,
        description="Explicit new generation only after the previous outcome is financially resolved.",
    )
    replacement: NewsUncertainReplacement | None = Field(
        default=None, description="Explicitly acknowledged new work; never an automatic retry."
    )


class NewsUsageView(BaseModel):
    """Observed provider usage and native billing are facts separate from a financial hold."""

    reported_eur: Decimal = Field(
        ge=0, description="Cost in accepted native receipts, including partial usage."
    )
    billed_eur: Decimal = Field(
        ge=0, description="Portion already applied to the native billing ledger."
    )
    input_tokens: int = Field(ge=0, description="Observed native input tokens, cache included.")
    output_tokens: int = Field(ge=0, description="Observed native output tokens.")
    cache_read_tokens: int = Field(
        ge=0, description="Observed input tokens read from provider cache."
    )
    cache_write_tokens: int = Field(
        ge=0, description="Observed input tokens written to provider cache."
    )
    final: bool = Field(
        description="Every call is explicitly settled; unknown usage never becomes zero final usage."
    )


class NewsJobView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    job_id: UUID = Field(description="Canonical owned job identity.")
    replaces_job_id: UUID | None = Field(
        description="Earlier uncertain act, whose financial liability is independent."
    )
    state: NewsJobState = Field(
        description="Execution state, not a claim that its translation was published."
    )
    call_ids: tuple[UUID, ...] = Field(description="Financial attempt identities.")
    reserved_eur: Decimal = Field(
        ge=0, description="Open maximum commitment; actual spend is independently reconciled."
    )
    usage: NewsUsageView = Field(description="Observed usage and settled billing, not an estimate.")


class NewsSavedCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article_id: UUID = Field(description="Owned source article.")
    revision_id: UUID = Field(description="Exact version to retain independently.")


class NewsSavedReceipt(BaseModel):
    id: UUID = Field(description="Independent retained-copy identity.")
    origin_revision_id: UUID = Field(
        description="Existing copy's source revision; saving twice never replaces it."
    )


class NewsRefreshCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable explicit refresh request identity.")
