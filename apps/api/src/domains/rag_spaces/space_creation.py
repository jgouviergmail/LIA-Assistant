"""Source normalization and uncommitted insertion.

How many spaces exist is counted in the database by the periodic sync
(:mod:`src.domains.rag_spaces.census`), never by this module.
"""

from dataclasses import dataclass
from uuid import UUID

from src.domains.rag_spaces.models import RAGSpace
from src.domains.rag_spaces.repository import RAGSpaceRepository
from src.domains.rag_spaces.schemas import RAGSpaceCreate


@dataclass(frozen=True)
class SpaceCreationScope:
    request: RAGSpaceCreate
    owned_count: int
    max_spaces: int


def normalize_creation(name: str, description: str | None) -> RAGSpaceCreate:
    """Validate the normalized source values, so whitespace cannot evade name bounds."""
    return RAGSpaceCreate(
        name=name.strip(), description=description.strip() if description else None
    )


async def create_space_row(
    repo: RAGSpaceRepository,
    user_id: UUID,
    request: RAGSpaceCreate,
    *,
    space_id: UUID | None = None,
) -> RAGSpace:
    values: dict[str, object] = {"user_id": user_id, **request.model_dump()}
    if space_id is not None:
        values["id"] = space_id
    return await repo.create(values)
