"""A drive's file attached to the chat goes in through the upload's own door (owner, 2026-12-03).

What must hold: the file is read through the Tools' own download, then handed WHOLE to the
upload door — its name and the type the drive declared, never decided here: the door decides by
what the file is —, the discussion it joins resolved only once the bytes are here (ADR-304: no
session held while the drive answers), and the answer is the upload's.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import UploadFile

from src.domains.workbench import files_to_chat
from src.domains.workbench.files_service import DriveDownload
from src.domains.workbench.files_to_chat import DriveChatAttachment, attach_drive_file
from src.domains.workbench.schemas.files import DownloadQuery

pytestmark = pytest.mark.unit

USER = uuid4()
DISCUSSION = uuid4()
QUOTE = DriveDownload(b"%PDF-1.7\n%quote\n", "Devis cuisine.pdf", "application/pdf")


async def test_the_drive_s_bytes_enter_as_the_person_s_upload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    seen: dict[str, Any] = {}

    async def download(user_id: Any, query: DownloadQuery) -> DriveDownload:
        order.append("download")
        assert (user_id, query) == (USER, DownloadQuery(id="drive-1"))
        return QUOTE

    @asynccontextmanager
    async def session() -> AsyncIterator[object]:
        order.append("session")
        yield object()

    async def resolve(db: object, owner: Any, selection: DriveChatAttachment) -> str:
        assert (owner, selection.conversation_id) == (USER, DISCUSSION)
        return "the-discussion"

    class Uploads:
        def __init__(self, db: object) -> None:
            self.db = db

        async def upload(self, *, user_id: Any, file: UploadFile, target: object) -> object:
            seen.update(
                user=user_id,
                name=file.filename,
                declared=file.content_type,
                data=await file.read(),
                target=target,
            )
            return SimpleNamespace(
                id=uuid4(),
                original_filename=file.filename,
                mime_type="application/pdf",
                file_size=len(QUOTE.data),
                content_type="document",
                created_at=datetime.now(UTC),
            )

    monkeypatch.setattr(files_to_chat.files_service, "download_file", download)
    monkeypatch.setattr(files_to_chat, "get_db_context", session)
    monkeypatch.setattr(
        files_to_chat, "resolve_conversation_source", AsyncMock(side_effect=resolve)
    )
    monkeypatch.setattr(files_to_chat, "AttachmentService", Uploads)

    answer = await attach_drive_file(
        USER,
        DriveChatAttachment(file_id="drive-1", conversation_id=DISCUSSION, conversation_revision=3),
    )

    # The drive first, the database after: nothing is held while the drive answers.
    assert order == ["download", "session"]
    assert seen == {
        "user": USER,
        "name": "Devis cuisine.pdf",
        "declared": "application/pdf",
        "data": QUOTE.data,
        "target": "the-discussion",
    }
    assert (answer.original_filename, answer.file_size) == ("Devis cuisine.pdf", len(QUOTE.data))


async def test_a_refusal_of_the_drive_reaches_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.core.exceptions import BaseAPIException
    from src.domains.workbench.errors import TOO_LARGE, refuse

    async def too_large(user_id: Any, query: DownloadQuery) -> DriveDownload:
        refuse(TOO_LARGE, max_bytes=1)

    opened = AsyncMock()
    monkeypatch.setattr(files_to_chat.files_service, "download_file", too_large)
    monkeypatch.setattr(files_to_chat, "get_db_context", opened)

    with pytest.raises(BaseAPIException):
        await attach_drive_file(USER, DriveChatAttachment(file_id="drive-1"))

    opened.assert_not_called()
