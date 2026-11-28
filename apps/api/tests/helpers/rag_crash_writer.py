"""Disposable child process that dies without running any filesystem cleanup finalizer."""

import argparse
import asyncio
import os
from io import BytesIO
from pathlib import Path
from typing import IO, Literal
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from src.core.config import settings
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.rag_spaces import document_move_files, drive_ingest, upload_storage
from src.domains.rag_spaces.file_lifecycle import capture_file
from src.domains.rag_spaces.models import RAGDocument
from src.domains.rag_spaces.service import RAGSpaceService
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.file_transfer import LocalFileRead

CRASH_EXIT = 75


async def _write(
    owner: UUID,
    space: UUID,
    original: UUID | None,
    mode: Literal[
        "before_commit",
        "after_queue",
        "upload_before_commit",
        "move_before_commit",
        "restore_before_commit",
    ],
) -> None:
    import_all_models()
    engine = create_async_engine(str(settings.database_url), hide_parameters=True)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            if mode == "upload_before_commit":
                real_upload = upload_storage._write

                def upload_then_die(path: Path, content: bytes) -> int:
                    real_upload(path, content)
                    os._exit(CRASH_EXIT)

                upload_storage._write = upload_then_die
                await RAGSpaceService(db).upload_document(
                    space, owner, UploadFile(filename="Fixture.txt", file=BytesIO(b"candidate"))
                )
                raise AssertionError("The hard stop must run inside the upload writer")
            replaces = await db.get(RAGDocument, original) if original is not None else None
            if mode == "move_before_commit":
                assert replaces is not None
                real_copy = LocalFileRead.copy_to

                async def copy_then_die(reader: LocalFileRead, output: IO[bytes]) -> None:
                    await real_copy(reader, output)
                    output.flush()
                    os._exit(CRASH_EXIT)

                _, digest = await capture_file(replaces.filename, owner, space)
                with patch.object(LocalFileRead, "copy_to", copy_then_die):
                    await document_move_files.stage_document_file(
                        owner, space, uuid4(), replaces.filename, digest, replaces.file_size
                    )
                raise AssertionError("The hard stop must run inside the move writer")
            real_write = drive_ingest._write_stored_file

            if mode == "restore_before_commit":
                assert replaces is not None

                def partial_restore_then_die(path: Path, content: bytes) -> None:
                    real_write(path, content[:3])
                    os._exit(CRASH_EXIT)

                with patch.object(drive_ingest, "_write_stored_file", partial_restore_then_die):
                    await drive_ingest.restore_in_place(
                        db, replaces, b"restored original", user_id=owner, space_id=space
                    )
                raise AssertionError("The hard stop must run inside the restoration writer")

            def write_then_die(path: Path, content: bytes) -> None:
                real_write(path, content)
                # Deliberately bypass every Python finally and task cancellation path.
                os._exit(CRASH_EXIT)

            if mode == "before_commit":
                drive_ingest._write_stored_file = write_then_die
            await drive_ingest.create_pending_document(
                db,
                space_id=space,
                user_id=owner,
                content=b"new unpublished document",
                extension=".txt",
                original_name="Synthetic source.txt",
                content_type="text/plain",
                source_fields={"source_type": "drive"},
                replaces=replaces,
            )
            os._exit(CRASH_EXIT)
    finally:
        await engine.dispose()


def main() -> None:
    """The parent controls every argument and injects only its disposable database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=UUID, required=True)
    parser.add_argument("--space", type=UUID, required=True)
    parser.add_argument("--original", type=UUID)
    parser.add_argument("--storage", type=Path, required=True)
    parser.add_argument("--boot-evidence", type=Path, required=True)
    parser.add_argument(
        "--mode",
        choices=(
            "before_commit",
            "after_queue",
            "upload_before_commit",
            "move_before_commit",
            "restore_before_commit",
        ),
        required=True,
    )
    args = parser.parse_args()
    settings.rag_spaces_storage_path = str(args.storage)
    args.boot_evidence.write_text(str(WORKER_BOOT_ID), encoding="ascii")
    asyncio.run(_write(args.owner, args.space, args.original, args.mode))


if __name__ == "__main__":
    main()
