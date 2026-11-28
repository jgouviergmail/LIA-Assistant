"""A synced document is read again when it changed, or when reading it again may succeed.

Every failed document of a followed folder is read again at the next sync (a transient fault
may have passed). One refusal is the exception: a scan none of whose pages came back
transcribed (``ocr_unreadable``, ADR-400) — reading the SAME file again pays for every page
again, at every sync, for the same refusal. It stands until the file changes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.domains.rag_spaces.drive_ingest import is_unchanged
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentErrorCode, RAGDocumentStatus

pytestmark = pytest.mark.unit

STAMP = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)


def _document(status: str, error_code: str | None = None) -> RAGDocument:
    return RAGDocument(status=status, error_code=error_code, drive_modified_time=STAMP)


def _file(stamp: datetime) -> dict[str, str]:
    return {"id": "f-1", "modifiedTime": stamp.isoformat().replace("+00:00", "Z")}


def test_a_ready_document_of_an_unchanged_file_is_current() -> None:
    assert is_unchanged(_document(RAGDocumentStatus.READY), _file(STAMP))


def test_an_unreadable_scan_of_an_unchanged_file_is_not_read_and_paid_again() -> None:
    refused = _document(RAGDocumentStatus.ERROR, RAGDocumentErrorCode.OCR_UNREADABLE.value)
    assert is_unchanged(refused, _file(STAMP))


def test_an_unreadable_scan_whose_file_changed_is_read_again() -> None:
    refused = _document(RAGDocumentStatus.ERROR, RAGDocumentErrorCode.OCR_UNREADABLE.value)
    assert not is_unchanged(refused, _file(STAMP + timedelta(minutes=5)))


@pytest.mark.parametrize(
    "code",
    [
        RAGDocumentErrorCode.SCANNED_PDF_NO_TEXT_LAYER,
        RAGDocumentErrorCode.RETRIES_EXHAUSTED,
        RAGDocumentErrorCode.OCR_DISABLED,
        RAGDocumentErrorCode.EXTRACTION_FAILED,
    ],
)
def test_any_other_failure_is_read_again(code: RAGDocumentErrorCode) -> None:
    """A scan refused before OCR existed, an outage, OCR switched off: a new reading may succeed."""
    assert not is_unchanged(_document(RAGDocumentStatus.ERROR, code.value), _file(STAMP))
