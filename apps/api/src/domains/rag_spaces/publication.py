"""Mutable managed sources validate and settle inside the document publication transaction."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.models import RAGDocumentSourceType
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.startup.errors import StartupCompletenessError


class DocumentPublication(Protocol):
    """The source owns its facts; the RAG transaction owns their publication."""

    @property
    def fallback_text(self) -> str | None:
        """A captured authoritative rendering when its projected file is missing."""
        ...

    async def validate(self, db: AsyncSession) -> None:
        """Lock the live source and refuse a candidate that no longer describes it."""
        ...

    async def publish(self, db: AsyncSession) -> None:
        """Validate and settle the source in the caller's uncommitted transaction."""
        ...

    async def failed(self) -> None:
        """Close only this source version after the document claim has been released."""
        ...


PublicationFactory = Callable[[UUID, UUID, UUID, Path], Awaitable[DocumentPublication]]

# Uploads have no mutable local source; Drive/mail use their source lease and
# versioned replacement. A kept answer is immutable. Minutes remain editable.
_REQUIRED = {
    RAGDocumentSourceType.UPLOAD: False,
    RAGDocumentSourceType.DRIVE: False,
    RAGDocumentSourceType.MAIL: False,
    RAGDocumentSourceType.BOOKMARK: False,
    RAGDocumentSourceType.MEETING: True,
}
_FACTORIES: dict[str, PublicationFactory] = {}
logger = structlog.get_logger(__name__)


def install_publication(source_type: str, factory: PublicationFactory) -> None:
    """Install a mutable source's validator without inverting the domain dependency."""
    if not _REQUIRED.get(source_type):
        raise ValueError("This source has no managed publication")
    existing = _FACTORIES.get(source_type)
    if existing is not None and existing is not factory:
        raise ValueError("A publication validator is already installed")
    _FACTORIES[source_type] = factory


def assert_publications_complete() -> None:
    """Refuse a boot that could publish a mutable source without its validator."""
    sources = {
        value
        for name, value in vars(RAGDocumentSourceType).items()
        if name.isupper() and isinstance(value, str)
    }
    required = {key for key, value in _REQUIRED.items() if value}
    if sources != _REQUIRED.keys() or _FACTORIES.keys() != required:
        raise StartupCompletenessError("RAG source publication validators are incomplete")


async def capture_publication(
    source_type: str,
    document_id: UUID,
    user_id: UUID,
    space_id: UUID,
    path: Path,
    *,
    allow_source_fallback: bool = True,
) -> DocumentPublication | None:
    """Capture the actual candidate after its document claim, with no transaction held."""
    if source_type not in _REQUIRED:
        raise StartupCompletenessError("Undeclared RAG source publication policy")
    if not _REQUIRED[source_type]:
        return None
    factory = _FACTORIES.get(source_type)
    if factory is None:
        raise StartupCompletenessError("RAG source publication validator is unavailable")
    captured = await factory(document_id, user_id, space_id, path)
    if not allow_source_fallback and captured.fallback_text is not None:
        raise FileNotFoundError("A staged revision must retain its complete candidate file")
    return captured


async def close_publication(publication: DocumentPublication | None, *, published: bool) -> None:
    """Join a source's conditional failure settlement without changing a published result."""
    if publication is None or published:
        return
    try:
        await finish_owned_task(asyncio.create_task(publication.failed()))
    except Exception:
        logger.exception("rag_source_publication_settlement_pending")
