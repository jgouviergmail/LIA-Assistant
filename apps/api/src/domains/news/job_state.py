"""Typed immutable work envelopes and the two independent publication/finance authorities."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.llm_agent_config import LLMAgentConfig
from src.domains.news.ai.schemas import NewsAssistSnapshot
from src.domains.news.translation.schemas import TranslationPublication, TranslationUnitSpec


class NewsWorkClass(StrEnum):
    """Immutable attribution of a reservation, independent of later UI requests."""

    INTERACTIVE = "interactive"
    AUTOMATIC = "automatic"
    OPTIONAL = "optional"


class NewsOperation(StrEnum):
    """The News producers; no arbitrary executable work or provider tool calls."""

    TRANSLATE_METADATA = "translate_metadata"
    TRANSLATE_BODY = "translate_body"
    DIGEST = "digest"
    CLASSIFY = "classify"
    GROUP = "group"
    SUMMARIZE = "summarize"
    EXPLAIN = "explain"
    QUESTION = "question"
    COMPARE = "compare"
    CLAIMS = "claims"
    FACT_CHECK = "fact_check"


class NewsJobState(StrEnum):
    """A job's publication state; billing is never derived from this value."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNCERTAIN = "uncertain"
    ALIAS = "alias"


class NewsCallState(StrEnum):
    """An unacknowledged provider act cannot return to RESERVED."""

    RESERVED = "reserved"
    DISPATCHED = "dispatched"
    RECEIVED = "received"
    APPLIED = "applied"
    RELEASED = "released"
    UNKNOWN = "unknown"


class NewsJobRequest(BaseModel):
    """Server-produced identity excludes mutable model configuration and client surfaces.

    The producer hashes owner-visible immutable references, locale, policy and any
    question. A deliberate regeneration adds a nonce to that identity. Command IDs
    are also recorded for requests joining an existing job, so replay cannot change
    meaning after a join. Words live only in the encrypted plan.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    command_id: UUID = Field(description="Caller replay identity")
    operation: NewsOperation = Field(description="Closed producer vocabulary")
    identity: str = Field(
        pattern=r"^[0-9a-f]{64}$", description="Full server-computed operation digest"
    )
    work_class: NewsWorkClass = Field(description="Funding class assigned by the producer")
    replaces_job_id: UUID | None = Field(
        default=None,
        description="Explicitly acknowledged uncertain predecessor; its debt remains open",
    )


class NewsUnit(BaseModel):
    """One fully prepared, encrypted unit; no user-controlled executable schema."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    system: str = Field(description="Rendered versioned instruction")
    user: str = Field(description="Untrusted source envelope and exact immutable references")
    input_tokens: int = Field(
        ge=0, description="Measured request including structured-output framing"
    )
    reading_tokens: int | None = Field(
        default=None,
        ge=0,
        description=(
            "The whole request as the native tokenizer reads it, framing included: what its "
            "hold is sized on. Absent on a plan frozen before holds were sized on a reading."
        ),
    )
    translation: TranslationUnitSpec | None = Field(
        default=None, description="Typed translation evidence; absent for another operation"
    )
    assist: NewsAssistSnapshot | None = Field(
        default=None, description="Typed immutable evidence for a requested News assistance"
    )

    @model_validator(mode="after")
    def exclusive_evidence(self) -> Self:
        """One provider call cannot have two incompatible answer contracts."""
        if self.translation is not None and self.assist is not None:
            raise ValueError("news_unit_ambiguous_evidence")
        return self


class NewsCallPlan(BaseModel):
    """The first successful admission freezes all units and their effective model."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    config: LLMAgentConfig | None = Field(
        description="Effective slot; absent for literal publication"
    )
    units: tuple[NewsUnit, ...] = Field(
        description="Whole paid operation; empty only for entirely preserved local evidence"
    )
    publication: TranslationPublication | None = Field(
        default=None, description="Immutable publication authority for a translation operation"
    )

    @model_validator(mode="after")
    def one_execution_path(self) -> Self:
        """Zero-call work cannot pretend to have a model or omit its local evidence."""
        if self.units:
            if self.config is None:
                raise ValueError("news_model_required")
        elif (
            self.config is not None
            or self.publication is None
            or not self.publication.preserved_blocks
        ):
            raise ValueError("news_original_evidence_required")
        return self


class NewsUnitResults(BaseModel):
    """Validated unit outputs at their original ordinal; missing work is explicit."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    values: tuple[str | None, ...] = Field(
        description="Encrypted structured output, or not yet available"
    )


@dataclass(frozen=True, slots=True)
class NewsJobClaim:
    """Only this owner token and fence may publish a result or dispatch a reserved unit."""

    job_id: UUID
    user_id: UUID
    token: UUID
    fence: int


@dataclass(frozen=True, slots=True)
class NewsJobReceipt:
    """An alias resolves to its canonical work identity; money is never reserved twice."""

    job_id: UUID
    state: NewsJobState
    call_ids: tuple[UUID, ...]
    reserved_eur: Decimal


@dataclass(frozen=True, slots=True)
class NewsCallPermit:
    """Commit this mark before the one-attempt provider door, outside the DB session."""

    call_id: UUID
    job_id: UUID
    user_id: UUID
    ordinal: int
    maximum_eur: Decimal
    work_class: NewsWorkClass = NewsWorkClass.INTERACTIVE
