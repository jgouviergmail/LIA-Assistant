"""Missing mutable-source wiring fails closed; cancellation joins its settlement."""

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces import publication
from src.domains.rag_spaces.models import RAGDocumentSourceType
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


class _Publication:
    fallback_text: str | None = None

    async def validate(self, db: AsyncSession) -> None:
        raise AssertionError("No database call is expected by a wiring test")

    async def publish(self, db: AsyncSession) -> None:
        raise AssertionError("No database call is expected by a wiring test")

    async def failed(self) -> None:
        raise AssertionError("No settlement is expected by a wiring test")


async def _factory(
    document_id: UUID, user_id: UUID, space_id: UUID, path: Path
) -> publication.DocumentPublication:
    return _Publication()


def test_boot_refuses_a_missing_validator_and_an_undeclared_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(publication, "_FACTORIES", {})
    with pytest.raises(StartupCompletenessError):
        publication.assert_publications_complete()
    publication.install_publication(RAGDocumentSourceType.MEETING, _factory)
    publication.assert_publications_complete()
    monkeypatch.setattr(RAGDocumentSourceType, "NEW_SOURCE", "new-source", raising=False)
    with pytest.raises(StartupCompletenessError):
        publication.assert_publications_complete()


@pytest.mark.parametrize("source_type", [RAGDocumentSourceType.MEETING, "unknown"])
async def test_unwired_source_cannot_fall_back_to_unguarded_publication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_type: str
) -> None:
    monkeypatch.setattr(publication, "_FACTORIES", {})
    with pytest.raises(StartupCompletenessError):
        await publication.capture_publication(source_type, uuid4(), uuid4(), uuid4(), tmp_path)


async def test_immutable_source_needs_no_mutable_record_access(tmp_path: Path) -> None:
    assert (
        await publication.capture_publication(
            RAGDocumentSourceType.BOOKMARK, uuid4(), uuid4(), uuid4(), tmp_path
        )
        is None
    )


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_cancelled_request_joins_its_source_settlement(cancellations: int) -> None:
    entered, release, settled = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class ClosingPublication(_Publication):
        async def failed(self) -> None:
            entered.set()
            await release.wait()
            settled.set()

    task = asyncio.create_task(publication.close_publication(ClosingPublication(), published=False))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        for _ in range(cancellations):
            task.cancel()
            await asyncio.sleep(0)
        assert not task.done() and not settled.is_set()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert settled.is_set()


async def test_a_published_result_is_not_replaced_by_failure_settlement() -> None:
    await publication.close_publication(_Publication(), published=True)
