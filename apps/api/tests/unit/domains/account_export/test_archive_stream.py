"""Resource and cancellation contracts of a full personal archive."""

import asyncio
import json
import os
import threading
import tracemalloc
import zipfile
from uuid import uuid4

import pytest

pytestmark = pytest.mark.unit


async def test_cancel_waits_for_disk_writer_before_cleanup():
    from src.domains.account_export.archive_stream import run_disk_io

    entered, released = threading.Event(), threading.Event()

    def blocking_write():
        entered.set()
        released.wait(timeout=5)
        return 42

    task = asyncio.create_task(run_disk_io(blocking_write))
    while not entered.is_set():
        await asyncio.sleep(0)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done(), "cancellation cannot close a file another thread is still writing"
    released.set()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_large_generator_remains_complete_under_a_bounded_buffer(tmp_path):
    from src.domains.account_export.archive_stream import write_streaming_archive

    async def rows(table, owner):
        for i in range(10000):
            yield {"id": i, "body": "content" * 100}

    path = tmp_path / "archive.zip"
    tracemalloc.start()
    try:
        await write_streaming_archive(
            path, {"language": "en"}, uuid4(), ["synthetic"], rows, lambda *_: None, "en"
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000, "a full archive must not accumulate all source rows"
    with zipfile.ZipFile(path) as archive:
        exported = json.loads(archive.read("data/synthetic.json"))
    assert len(exported) == 10000 and [row["id"] for row in exported] == list(range(10000))


async def test_size_failure_closes_source_cursor_immediately(tmp_path, monkeypatch):
    import hashlib

    from src.core.config import settings
    from src.domains.account_export.archive_stream import (
        ExportTooLargeError,
        write_streaming_archive,
    )

    closed = False

    async def rows(table, owner):
        nonlocal closed
        try:
            for i in range(1000):
                yield {
                    "id": i,
                    "body": "".join(
                        hashlib.sha256(f"{i}:{part}".encode()).hexdigest() for part in range(160)
                    ),
                }
        finally:
            closed = True

    source = rows("synthetic", uuid4())
    monkeypatch.setattr(settings, "account_export_max_bytes", 1024)
    with pytest.raises(ExportTooLargeError):
        await write_streaming_archive(
            tmp_path / "partial.zip",
            {},
            uuid4(),
            ["synthetic"],
            lambda *_: source,
            lambda *_: None,
            "en",
        )
    assert closed, "a failed disk write must not leave the database cursor alive"


async def test_cancel_during_archive_acquisition_closes_its_opened_file(tmp_path, monkeypatch):
    from src.domains.account_export import archive_stream

    entered, released, closed = threading.Event(), threading.Event(), threading.Event()
    constructor = archive_stream.StreamingArchive

    def delayed_open(*args):
        sink = constructor(*args)
        original_close = sink.close

        def close():
            original_close()
            closed.set()

        sink.close = close
        entered.set()
        released.wait(timeout=5)
        return sink

    async def rows(table, owner):
        yield {"id": 1}

    monkeypatch.setattr(archive_stream, "StreamingArchive", delayed_open)
    task = asyncio.create_task(
        archive_stream.write_streaming_archive(
            tmp_path / "partial.zip", {}, uuid4(), ["synthetic"], rows, lambda *_: None, "en"
        )
    )
    while not entered.is_set():
        await asyncio.sleep(0)
    task.cancel()
    released.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (
        closed.is_set()
    ), "an acquired archive must be closed even if delivery of the handle was cancelled"


def test_attachment_owner_root_symlink_cannot_export_a_different_directory(tmp_path):
    from src.domains.account_export.archive_stream import FileSelection, StreamingArchive

    owner = uuid4()
    base = tmp_path / "attachments"
    base.mkdir()
    other = tmp_path / "another-account"
    other.mkdir()
    (other / "private.txt").write_text("OTHER ACCOUNT", encoding="utf-8")
    (base / str(owner)).symlink_to(other, target_is_directory=True)
    path = tmp_path / "archive.zip"
    sink = StreamingArchive(path, lambda *_: None, "en")
    try:
        sink.files([FileSelection("files/attachments", base / str(owner))])
    finally:
        sink.close()
    with zipfile.ZipFile(path) as archive:
        assert (
            not archive.namelist()
        ), "a user directory that is itself a symlink must not be followed"


@pytest.mark.skipif(
    os.name == "nt", reason="POSIX permissions are verified in the production Linux Docker runtime"
)
def test_plaintext_archive_is_private_to_its_process_owner(tmp_path):
    import stat

    from src.domains.account_export.archive_stream import StreamingArchive

    path = tmp_path / "private.zip"
    sink = StreamingArchive(path, lambda *_: None, "en")
    try:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        sink.close()


def test_preexisting_archive_symlink_is_never_followed_or_truncated(tmp_path):
    from src.domains.account_export.archive_stream import StreamingArchive

    target = tmp_path / "another-private-file"
    target.write_text("PRESERVE", encoding="utf-8")
    path = tmp_path / "archive.zip"
    path.symlink_to(target)
    sink = None
    try:
        with pytest.raises(FileExistsError):
            sink = StreamingArchive(path, lambda *_: None, "en")
    finally:
        if sink:
            sink.close()
    assert target.read_text(encoding="utf-8") == "PRESERVE"


async def test_an_original_the_archive_cannot_hold_is_stated_never_dropped(tmp_path):
    """ADR-395: the knowledge originals had been erased; the export said nothing.

    The archive lists every document (``data/rag_documents.json``) and copies
    the originals it finds; the ones it could not copy are now named in
    ``files/rag_documents/_missing.txt`` — the space archive's own convention.
    """
    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import (
        RAG_FILES_FOLDER,
        FileSelection,
        write_streaming_archive,
    )

    owner, space = uuid4(), uuid4()
    rag = tmp_path / "rag"
    (rag / str(owner) / str(space)).mkdir(parents=True)
    (rag / str(owner) / str(space) / "kept.pdf").write_bytes(b"%PDF kept")

    async def rows(table, owner_id):
        if table == "rag_documents":
            yield {"space_id": space, "filename": "kept.pdf", "original_filename": "Bail.pdf"}
            yield {
                "space_id": space,
                "filename": "gone.pdf",
                "original_filename": "Prise de sang.PDF",
            }

    path = tmp_path / "archive.zip"
    await write_streaming_archive(
        path,
        {"language": "fr"},
        owner,
        ["rag_documents"],
        rows,
        lambda *_: None,
        "fr",
        [FileSelection(RAG_FILES_FOLDER, rag / str(owner))],
    )

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        missing = archive.read(f"files/rag_documents/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}")
    assert f"files/rag_documents/{space}/kept.pdf" in names
    assert missing.decode("utf-8") == f"{space}/gone.pdf\tPrise de sang.PDF\n"


async def test_nothing_is_said_when_every_original_is_there(tmp_path):
    from src.domains.account_export.archive_stream import (
        RAG_FILES_FOLDER,
        FileSelection,
        write_streaming_archive,
    )

    owner, space = uuid4(), uuid4()
    rag = tmp_path / "rag"
    (rag / str(owner) / str(space)).mkdir(parents=True)
    (rag / str(owner) / str(space) / "kept.pdf").write_bytes(b"%PDF kept")

    async def rows(table, owner_id):
        if table == "rag_documents":
            yield {"space_id": space, "filename": "kept.pdf", "original_filename": "Bail.pdf"}

    path = tmp_path / "archive.zip"
    await write_streaming_archive(
        path,
        {"language": "fr"},
        owner,
        ["rag_documents"],
        rows,
        lambda *_: None,
        "fr",
        [FileSelection(RAG_FILES_FOLDER, rag / str(owner))],
    )

    with zipfile.ZipFile(path) as archive:
        assert not any(name.endswith("_missing.txt") for name in archive.namelist())


def _archive_names(tmp_path, selections):
    from src.domains.account_export.archive_stream import StreamingArchive

    path = tmp_path / "archive.zip"
    sink = StreamingArchive(path, lambda *_: None, "en")
    try:
        sink.files(selections)
    finally:
        sink.close()
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_only_the_chosen_files_of_a_tree_leave(tmp_path):
    """A meeting's kept recording leaves; the segments of one still recording do not."""
    from pathlib import PurePosixPath

    from src.domains.account_export.archive_stream import FileSelection

    account, kept, recording = tmp_path / "meetings" / "owner", uuid4(), uuid4()
    (account / str(kept) / "segments").mkdir(parents=True)
    (account / str(kept) / "segments" / "000001.bin").write_bytes(b"segment")
    (account / str(kept) / "audio.webm").write_bytes(b"recording")
    (account / str(recording) / "segments").mkdir(parents=True)
    (account / str(recording) / "segments" / "000001.bin").write_bytes(b"in flight")

    names = _archive_names(
        tmp_path,
        [
            FileSelection(
                "files/meetings", account, frozenset({PurePosixPath(f"{kept}/audio.webm")})
            )
        ],
    )

    assert names == {f"files/meetings/{kept}/audio.webm": b"recording"}


def test_a_chosen_directory_leaves_whole_and_nothing_beside_it(tmp_path):
    """The skills the person wrote leave whole; a fetched one and kept versions do not."""
    from pathlib import PurePosixPath

    from src.domains.account_export.archive_stream import FileSelection

    account = tmp_path / "skills" / "owner"
    (account / "mine" / "scripts").mkdir(parents=True)
    (account / "mine" / "SKILL.md").write_text("# mine", encoding="utf-8")
    (account / "mine" / "scripts" / "run.py").write_text("print(1)", encoding="utf-8")
    (account / "fetched").mkdir()
    (account / "fetched" / "SKILL.md").write_text("# fetched", encoding="utf-8")
    (account / ".lia-previous" / "mine").mkdir(parents=True)
    (account / ".lia-previous" / "mine" / "SKILL.md").write_text("# before", encoding="utf-8")

    names = _archive_names(
        tmp_path, [FileSelection("files/skills", account, frozenset({PurePosixPath("mine")}))]
    )

    assert set(names) == {"files/skills/mine/SKILL.md", "files/skills/mine/scripts/run.py"}


def test_a_chosen_entry_the_disk_lost_is_stated_never_dropped(tmp_path):
    from pathlib import PurePosixPath

    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import FileSelection

    account, lost = tmp_path / "meetings" / "owner", uuid4()
    account.mkdir(parents=True)

    names = _archive_names(
        tmp_path,
        [FileSelection("files/meetings", account, frozenset({PurePosixPath(f"{lost}/audio.ogg")}))],
    )

    assert names == {
        f"files/meetings/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}": f"{lost}/audio.ogg\n".encode()
    }


def test_chosen_entries_of_an_account_with_no_directory_are_all_stated(tmp_path):
    from pathlib import PurePosixPath

    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import FileSelection

    names = _archive_names(
        tmp_path,
        [
            FileSelection(
                "files/skills",
                tmp_path / "skills" / "nobody",
                frozenset({PurePosixPath("beta"), PurePosixPath("alpha")}),
            )
        ],
    )

    assert names == {f"files/skills/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}": b"alpha\nbeta\n"}


def test_a_chosen_entry_never_leads_out_of_its_account(tmp_path):
    """Neither a link nor a ``..`` takes the archive into another account's files."""
    from pathlib import PurePosixPath

    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import FileSelection

    other = tmp_path / "skills" / "another-account"
    (other / "theirs").mkdir(parents=True)
    (other / "theirs" / "SKILL.md").write_text("OTHER ACCOUNT", encoding="utf-8")
    account = tmp_path / "skills" / "owner"
    account.mkdir()
    (account / "linked").symlink_to(other / "theirs", target_is_directory=True)

    names = _archive_names(
        tmp_path,
        [
            FileSelection(
                "files/skills",
                account,
                frozenset({PurePosixPath("linked"), PurePosixPath("../another-account/theirs")}),
            )
        ],
    )

    assert names == {
        f"files/skills/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}": (
            b"../another-account/theirs\nlinked\n"
        )
    }


def test_an_entry_that_climbs_is_refused_even_when_it_lands_inside(tmp_path):
    """No member of the archive is named with a ``..`` an unzip tool could follow."""
    from pathlib import PurePosixPath

    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import FileSelection

    account = tmp_path / "skills" / "owner"
    (account / "mine").mkdir(parents=True)
    (account / "mine" / "SKILL.md").write_text("# mine", encoding="utf-8")

    names = _archive_names(
        tmp_path,
        [FileSelection("files/skills", account, frozenset({PurePosixPath("mine/../mine")}))],
    )

    assert names == {f"files/skills/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}": b"mine/../mine\n"}


def test_overlapping_entries_carry_each_file_once(tmp_path):
    from pathlib import PurePosixPath

    from src.domains.account_export.archive_stream import FileSelection

    account = tmp_path / "skills" / "owner"
    (account / "mine").mkdir(parents=True)
    (account / "mine" / "SKILL.md").write_text("# mine", encoding="utf-8")

    path = tmp_path / "archive.zip"
    from src.domains.account_export.archive_stream import StreamingArchive

    sink = StreamingArchive(path, lambda *_: None, "en")
    try:
        sink.files(
            [
                FileSelection(
                    "files/skills",
                    account,
                    frozenset({PurePosixPath("mine"), PurePosixPath("mine/SKILL.md")}),
                )
            ]
        )
    finally:
        sink.close()
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == ["files/skills/mine/SKILL.md"]


def _vanishing(monkeypatch, vanished):
    """A file ``vanished`` names is deleted between the walk that lists it and the read."""
    from pathlib import Path

    real_open = Path.open

    def open_or_vanish(self, *args, **kwargs):
        if vanished(self):
            raise FileNotFoundError(str(self))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_or_vanish)


def test_a_file_deleted_while_the_archive_is_built_never_sinks_it(tmp_path, monkeypatch):
    """The meetings' reaper, or the person, may delete a file in the middle of a build."""
    from src.domains.account_export.archive_stream import FileSelection

    account = tmp_path / "attachments" / "owner"
    account.mkdir(parents=True)
    (account / "kept.pdf").write_bytes(b"kept")
    (account / "gone.pdf").write_bytes(b"gone")
    _vanishing(monkeypatch, lambda path: path.name == "gone.pdf")

    names = _archive_names(tmp_path, [FileSelection("files/attachments", account)])

    assert names == {"files/attachments/kept.pdf": b"kept"}


def test_a_chosen_file_deleted_during_the_build_is_stated(tmp_path, monkeypatch):
    from pathlib import PurePosixPath

    from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
    from src.domains.account_export.archive_stream import FileSelection

    account, kept, purged = tmp_path / "meetings" / "owner", uuid4(), uuid4()
    for meeting in (kept, purged):
        (account / str(meeting)).mkdir(parents=True)
        (account / str(meeting) / "audio.webm").write_bytes(str(meeting).encode())
    _vanishing(monkeypatch, lambda path: path.parent.name == str(purged))
    chosen = frozenset(PurePosixPath(f"{meeting}/audio.webm") for meeting in (kept, purged))

    names = _archive_names(tmp_path, [FileSelection("files/meetings", account, chosen)])

    assert names == {
        f"files/meetings/{kept}/audio.webm": str(kept).encode(),
        f"files/meetings/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}": f"{purged}/audio.webm\n".encode(),
    }
