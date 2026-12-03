"""Typed immutable source spans and the exact answer shape sent to a translation model."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import NEWS_METADATA_PREVIEW_CHARS, SUPPORTED_LANGUAGES
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.web_content.html import BlockKind, NewsBlock


class TranslationPart(StrEnum):
    """The preview and the complete article have separate, explicitly requested costs."""

    METADATA = "metadata"
    BODY = "body"


class TranslationState(StrEnum):
    """Publication state, separate from a model job's financial outcome."""

    WAITING = "waiting"
    READY = "ready"
    STALE = "stale"
    REFUSED = "refused"


class NewsContentRef(BaseModel):
    """Exactly one immutable article revision or one independent saved copy."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    article_id: UUID | None = Field(default=None, description="Source article identity")
    revision_id: UUID | None = Field(default=None, description="Immutable source revision")
    saved_id: UUID | None = Field(default=None, description="Independent owned saved copy")

    @model_validator(mode="after")
    def one_reference(self) -> Self:
        """A saved copy never inherits authority from an old source identifier."""
        article = self.article_id is not None and self.revision_id is not None
        saved = self.saved_id is not None and self.article_id is None and self.revision_id is None
        if not (article and self.saved_id is None or saved):
            raise ValueError("news_content_reference")
        return self


@dataclass(frozen=True, slots=True)
class NewsReadContext:
    """An authenticated owner and an explicitly resolved application language."""

    owner: UUID
    language: str

    def __post_init__(self) -> None:
        if self.language not in SUPPORTED_LANGUAGES:
            raise ValueError("news_target_language")


class TranslationPublication(BaseModel):
    """Winning immutable evidence, retained with its encrypted whole-call plan."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    ref: NewsContentRef = Field(description="Authorized original revision or saved identity")
    language: str = Field(description="Canonical target language")
    part: TranslationPart = Field(description="Explicit prepared surface")
    policy: str = Field(description="Version of preview selection and translation policy")
    preview_limit: int = Field(
        default=NEWS_METADATA_PREVIEW_CHARS,
        gt=0,
        description="Frozen source preview character ceiling",
    )
    source: NewsStoredContent = Field(
        description="Complete immutable evidence used for this result"
    )
    preserved_blocks: tuple[NewsBlock, ...] = Field(
        default=(), description="Already-local or language-neutral blocks retained verbatim"
    )


class NewsLocaleView(BaseModel):
    """Admitted local words: original where possible, translated where necessary."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(description="Language of every translated display field")
    title: str | None = Field(description="Translated title, absent if none was supplied")
    preview: str = Field(description="Translated bounded source preview")
    preview_truncated: bool = Field(
        description="The selected source preview was explicitly bounded"
    )
    blocks: tuple[NewsBlock, ...] = Field(description="Whole translated body, empty for metadata")
    content_kind: NewsContentKind = Field(description="Whether the available body is complete")
    translated_at: datetime = Field(description="UTC publication instant")
    treatment: Literal["original", "translated", "mixed"] = Field(
        default="translated", description="Whether any source words required translation"
    )


class TranslationSpan(BaseModel):
    """An exact contiguous part of one source block, with stable reconstruction order."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(description="Opaque identity of this source span")
    block_id: str = Field(description="Original immutable source block identity")
    kind: BlockKind = Field(description="Native display semantics of the original block")
    offset: int = Field(ge=0, description="Character offset in the original source block")
    text: str = Field(description="Complete original characters of this span")


class TranslationUnitSpec(BaseModel):
    """Validation authority stored beside the prompt, never reconstructed from model text."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    language: str = Field(description="Canonical application target language")
    spans: tuple[TranslationSpan, ...] = Field(description="Ordered complete unit evidence")


class TranslatedBlock(OutputSchema):
    """One faithful plain-text translation; the renderer keeps the source's native structure."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="The unchanged source span identifier")
    text: str = Field(
        description="Complete translation, preserving every fact and numeric spelling"
    )


class TranslatedUnit(OutputSchema):
    """Every requested span exactly once, in source order; never a model-authored layout."""

    model_config = ConfigDict(extra="forbid")
    language: str = Field(description="The exact requested target language code")
    blocks: list[TranslatedBlock] = Field(
        description="Every source span translated in source order"
    )
