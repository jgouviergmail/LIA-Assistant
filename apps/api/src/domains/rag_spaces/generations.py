"""Complete embedding identities and the durable authority for a space rebuild."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.config import settings


class EmbeddingGeneration(BaseModel):
    """Vectors are comparable only when both their model and dimensions agree."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str = Field(min_length=1, description="The embedding model that produced the vectors")
    dimensions: int = Field(gt=0, description="The full precision vector's dimensionality")


class SpaceRebuild(BaseModel):
    """A committed target and its last good serving identities survive worker death."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID = Field(description="Unique authority for this rebuild attempt")
    target: EmbeddingGeneration = Field(
        description="Immutable target of every participating worker"
    )
    serving: tuple[EmbeddingGeneration, ...] = Field(
        description="Identities that remain readable until every document has published the target"
    )


def configured_generation() -> EmbeddingGeneration:
    """Capture the configured pair together, before any provider await."""
    return EmbeddingGeneration(
        model=settings.rag_spaces_embedding_model,
        dimensions=settings.rag_spaces_embedding_dimensions,
    )


def rebuild_of(value: dict[str, object] | None) -> SpaceRebuild | None:
    """Invalid durable metadata is an error, never permission to withdraw the serving data."""
    return SpaceRebuild.model_validate(value) if value is not None else None
