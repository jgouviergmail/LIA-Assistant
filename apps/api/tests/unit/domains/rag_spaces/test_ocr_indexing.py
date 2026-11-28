"""A space's reading, OCR billed to the document's owner (owner request 2026-11-26).

The door is a double here (its own tests read real bytes): what is judged is the accounting
around it and the indexing's verdicts — who is billed, under which route and ``source``, that a
refusal after a paid call is billed ``failed``, that a ceiling defers and an outage retries, and
that every refusal the door can give is mapped to what the person is told.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.exceptions import UsageLimitExceededError
from src.domains.rag_spaces import ocr_accounting, ocr_indexing
from src.domains.rag_spaces.document_reading import DocumentReading, OcrBilling, ReadingRefusal
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentErrorCode
from src.domains.rag_spaces.ocr_accounting import OutOfTurnOcr, billed_reading
from src.domains.rag_spaces.ocr_indexing import (
    PERMANENT_REFUSALS,
    OcrUnavailable,
    read_for_indexing,
)
from src.infrastructure.proactive import tracking

pytestmark = pytest.mark.unit


def _kwargs(mock: AsyncMock) -> dict[str, Any]:
    """The keywords of a double's last awaited call (it must have been awaited)."""
    call = mock.await_args
    assert call is not None
    return dict(call.kwargs)


def _args(mock: AsyncMock) -> tuple[Any, ...]:
    """The positional arguments of a double's last awaited call."""
    call = mock.await_args
    assert call is not None
    return tuple(call.args)


@pytest.fixture
def ledger() -> Iterator[AsyncMock]:
    """The out-of-turn funnel, as the accountant calls it."""
    with (
        patch.object(ocr_accounting, "bill_captured_usage", new_callable=AsyncMock) as bill,
        patch.object(ocr_accounting, "slot_model", return_value="ocr-model"),
    ):
        yield bill


def _document(source_type: str = "upload", *, owner: bool = True) -> RAGDocument:
    return RAGDocument(
        id=uuid4(), space_id=uuid4(), user_id=uuid4() if owner else None, source_type=source_type
    )


def _reading(**fields: Any) -> AsyncMock:
    return AsyncMock(return_value=DocumentReading(**fields))


class TestBilledReading:
    async def test_the_reading_is_billed_to_the_owner_under_the_callers_route(
        self, ledger: AsyncMock
    ) -> None:
        owner = uuid4()
        seen: list[OcrBilling] = []

        async def read(billing: OcrBilling) -> DocumentReading:
            seen.append(billing)
            return DocumentReading("words", ocr_read=(1,))

        request = OutOfTurnOcr(
            owner=owner, task_type="space_ocr", target_id="doc", source="user", page_limit=7
        )
        reading, spend = await billed_reading(request, read)

        assert reading.text == "words"
        (billing,) = seen
        assert billing.user_id == owner and billing.page_limit == 7
        assert not billing.cut_past_limit
        assert billing.config is not None and billing.config.get("callbacks")
        kwargs = _kwargs(ledger)
        assert kwargs["user_id"] == owner
        assert kwargs["task_type"] == "space_ocr"
        assert kwargs["source"] == "user"
        assert kwargs["llm_type"] == "document_ocr"
        assert kwargs["failed"] is False
        assert spend.tokens == 0 and spend.cost_eur == 0.0

    async def test_a_refusal_after_paid_calls_is_billed_failed(self, ledger: AsyncMock) -> None:
        request = OutOfTurnOcr(
            owner=uuid4(), task_type="space_ocr", target_id="d", source="user", page_limit=1
        )
        await billed_reading(request, _reading(refusal=ReadingRefusal.OCR_REFUSED))
        assert _kwargs(ledger)["failed"] is True

    async def test_a_reading_that_raises_bills_what_it_paid_then_raises(
        self, ledger: AsyncMock
    ) -> None:
        request = OutOfTurnOcr(
            owner=uuid4(), task_type="space_ocr", target_id="d", source="user", page_limit=1
        )
        # ``capture_spend_on_failure`` bills through the funnel's own reference.
        with (
            patch.object(tracking, "bill_captured_usage", new_callable=AsyncMock) as on_failure,
            pytest.raises(RuntimeError),
        ):
            await billed_reading(request, AsyncMock(side_effect=RuntimeError("boom")))
        on_failure.assert_awaited_once()
        assert _kwargs(on_failure)["failed"] is True
        assert _kwargs(on_failure)["task_type"] == "space_ocr"
        ledger.assert_not_awaited()


class TestReadForIndexing:
    async def _index(self, document: RAGDocument, reading: DocumentReading) -> Any:
        with patch.object(ocr_indexing, "read_document_file", AsyncMock(return_value=reading)):
            return await read_for_indexing(
                document, Path("doc.pdf"), "application/pdf", max_inflated_mb=100
            )

    async def test_an_upload_is_the_persons_and_a_drive_file_a_scheduled_read(
        self, ledger: AsyncMock
    ) -> None:
        await self._index(_document("upload"), DocumentReading("text"))
        assert _kwargs(ledger)["source"] == "user"
        await self._index(_document("drive"), DocumentReading("text"))
        assert _kwargs(ledger)["source"] == "scheduled"

    async def test_a_space_refuses_past_its_bound_never_cuts(self, ledger: AsyncMock) -> None:
        document = _document()
        reader = AsyncMock(return_value=DocumentReading("text"))
        with patch.object(ocr_indexing, "read_document_file", reader):
            await read_for_indexing(document, Path("d.pdf"), "application/pdf", max_inflated_mb=9)
        billing = _kwargs(reader)["billing"]
        assert billing.cut_past_limit is False
        assert billing.page_limit == ocr_indexing.settings.document_ocr_max_pages
        assert _kwargs(reader)["max_inflated_mb"] == 9

    async def test_the_rows_figures_say_what_was_read_and_left(self, ledger: AsyncMock) -> None:
        indexed = await self._index(
            _document(), DocumentReading("t", ocr_read=(1, 3), ocr_refused=(2,), ocr_failed=(4,))
        )
        assert indexed.refusal is None
        columns = indexed.columns()
        assert columns["ocr_pages"] == 2
        assert columns["ocr_unread_pages"] == 2

    async def test_a_ceiling_defers_the_document(self, ledger: AsyncMock) -> None:
        with pytest.raises(UsageLimitExceededError):
            await self._index(_document(), DocumentReading(refusal=ReadingRefusal.QUOTA))

    async def test_an_outage_is_retried_by_the_durable_job(self, ledger: AsyncMock) -> None:
        with pytest.raises(OcrUnavailable):
            await self._index(_document(), DocumentReading(refusal=ReadingRefusal.OCR_FAILED))

    async def test_a_refusal_is_told_by_its_code(self, ledger: AsyncMock) -> None:
        indexed = await self._index(
            _document(), DocumentReading(refusal=ReadingRefusal.TOO_MANY_PAGES)
        )
        assert indexed.refusal is not None
        assert indexed.refusal[1] is RAGDocumentErrorCode.OCR_TOO_MANY_PAGES

    async def test_a_system_document_is_read_without_ocr_and_bills_nobody(
        self, ledger: AsyncMock
    ) -> None:
        reader = AsyncMock(return_value=DocumentReading("shipped markdown"))
        with patch.object(ocr_indexing, "read_document_file", reader):
            indexed = await read_for_indexing(
                _document(owner=False), Path("faq.md"), "text/markdown", max_inflated_mb=9
            )
        assert _kwargs(reader)["billing"] is None
        ledger.assert_not_awaited()
        assert indexed.text == "shipped markdown"


def test_every_refusal_is_either_told_or_handled_apart() -> None:
    """A refusal the mapping forgot would end in a retried KeyError instead of its sentence."""
    handled_apart = {ReadingRefusal.QUOTA, ReadingRefusal.OCR_FAILED}
    assert set(PERMANENT_REFUSALS) | handled_apart == set(ReadingRefusal)
    assert not set(PERMANENT_REFUSALS) & handled_apart
