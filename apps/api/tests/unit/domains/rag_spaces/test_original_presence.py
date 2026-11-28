"""Whether a document's stored original is still there — asked through ONE door.

On 2026-11-19 every knowledge-space original of the production instance had
been erased (ADR-395), while the rows, their passages and the search lived on.
Each reader then told it its own way — « not found » for a row that exists, a
silent omission in the account export. The presence of an original is now
read in one place (``document_access``), and refused under one code.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import status

from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces import document_access

pytestmark = pytest.mark.unit


def _row(user_id: uuid.UUID, space_id: uuid.UUID, filename: str) -> MagicMock:
    row = MagicMock()
    row.id = uuid.uuid4()
    row.user_id = user_id
    row.space_id = space_id
    row.filename = filename
    return row


@pytest.fixture
def root(tmp_path: Path):
    with patch.object(
        document_access, "settings", MagicMock(rag_spaces_storage_path=str(tmp_path))
    ):
        yield tmp_path


def test_a_stored_original_is_present_and_an_erased_one_is_not(root: Path) -> None:
    user_id, space_id = uuid.uuid4(), uuid.uuid4()
    kept = _row(user_id, space_id, "kept.pdf")
    erased = _row(user_id, space_id, "erased.pdf")
    (root / str(user_id) / str(space_id)).mkdir(parents=True)
    (root / str(user_id) / str(space_id) / "kept.pdf").write_bytes(b"%PDF")

    presence = document_access.original_presence([kept, erased])

    assert presence == {kept.id: True, erased.id: False}


def test_a_name_escaping_its_space_is_never_present(root: Path) -> None:
    """The integrity refusal of ``document_file_path`` reads as absent, never as a crash."""
    user_id, space_id = uuid.uuid4(), uuid.uuid4()
    escaping = _row(user_id, space_id, "../../outside.pdf")
    (root / "outside.pdf").write_bytes(b"x")

    assert document_access.original_presence([escaping]) == {escaping.id: False}


def test_a_directory_is_no_original(root: Path) -> None:
    user_id, space_id = uuid.uuid4(), uuid.uuid4()
    odd = _row(user_id, space_id, "folder.pdf")
    (root / str(user_id) / str(space_id) / "folder.pdf").mkdir(parents=True)

    assert document_access.original_presence([odd]) == {odd.id: False}


async def test_a_page_is_judged_in_one_worker_thread(root: Path) -> None:
    user_id, space_id = uuid.uuid4(), uuid.uuid4()
    rows = [_row(user_id, space_id, f"{index}.txt") for index in range(3)]

    presence = await document_access.originals_present(rows)

    assert presence == {row.id: False for row in rows}


def test_the_refusal_names_its_code() -> None:
    document_id = uuid.uuid4()

    with pytest.raises(BaseAPIException) as refused:
        document_access.raise_document_file_missing(document_id)

    assert refused.value.status_code == status.HTTP_404_NOT_FOUND
    assert refused.value.detail == {"code": document_access.DOCUMENT_FILE_MISSING_CODE}
    assert document_access.DOCUMENT_FILE_MISSING_CODE == "document_file_missing"
