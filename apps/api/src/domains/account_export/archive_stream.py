"""Bounded ZIP writer: one partition and one row's readable rendering in RAM."""

import asyncio
import json
import os
import tempfile
import zipfile
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterator, Sequence
from contextlib import ExitStack, aclosing, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Final, ParamSpec, TypeVar
from uuid import UUID

from src.core.config import settings
from src.core.constants import RAG_SPACES_ARCHIVE_MISSING_MEMBER
from src.core.i18n_treatments import render_chain_attestation

Row = dict[str, object]
RowStream = Callable[[str, UUID], AsyncGenerator[Row]]
Markdown = Callable[[str, list[Row], str | None], str | None]

#: The table whose rows promise a knowledge-space original, and where they go.
_RAG_DOCUMENTS_TABLE = "rag_documents"
RAG_FILES_FOLDER: Final = "files/rag_documents"


@dataclass(frozen=True, slots=True)
class FileSelection:
    """One storage root's share of an account's archive (``file_roots``, ADR-145).

    Attributes:
        folder: Where its files go in the archive (``files/…``).
        directory: The account's own tree in that root.
        chosen: The files or directories of that tree the archive carries, relative to
            it; ``None`` carries the whole tree. One that cannot be carried is said in
            the folder's missing list, never silently dropped.
    """

    folder: str
    directory: Path
    chosen: frozenset[PurePosixPath] | None = None


class ExportTooLargeError(Exception):
    """The complete compressed archive cannot fit the existing export cap."""


class StreamingArchive:
    def __init__(self, path: Path, render: Markdown, language: str) -> None:
        self.path = path
        self.render = render
        self.language = language
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        self.raw = os.fdopen(descriptor, "w+b")
        try:
            self.archive = zipfile.ZipFile(self.raw, "w", compression=zipfile.ZIP_DEFLATED)
        except BaseException:
            self.raw.close()
            raise
        self._entry: IO[bytes] | None = None
        self._readable: IO[bytes] | None = None
        self._first = True
        self._table = ""
        self._count = 0
        self._last: Row | None = None
        # The originals the exported knowledge documents promise, as
        # ``(relative path in files/rag_documents, display name)``.
        self._rag_originals: list[tuple[str, str]] = []

    def check_size(self) -> None:
        if self.raw.tell() > settings.account_export_max_bytes:
            raise ExportTooLargeError("export_too_large")

    def profile(self, profile: Row) -> None:
        self.archive.writestr(
            "profile.json", json.dumps(profile, ensure_ascii=False, default=_scalar)
        )
        self.check_size()

    def begin_table(self, table: str) -> None:
        self._table, self._first, self._count, self._last = table, True, 0, None
        entry = self.archive.open(f"data/{table}.json", "w")
        self._entry = entry
        entry.write(b"[\n")
        self._readable = tempfile.TemporaryFile(mode="w+b")

    def rows(self, rows: list[Row]) -> None:
        if self._entry is None or self._readable is None:
            raise RuntimeError("export_table_not_open")
        for row in rows:
            if self._table == _RAG_DOCUMENTS_TABLE:
                self._rag_originals.append(
                    (
                        f"{row.get('space_id')}/{row.get('filename')}",
                        str(row.get("original_filename")),
                    )
                )
            data = json.dumps(row, ensure_ascii=False, default=_scalar).encode("utf-8")
            self._entry.write((b"" if self._first else b",\n") + data)
            if self._table != "ledger_chain":
                markdown = self.render(self._table, [row], self.language)
                if markdown is not None:
                    text = markdown if self._first else markdown.partition("\n")[2]
                    self._readable.write(text.encode("utf-8"))
            self._first = False
            self._count += 1
            self._last = row
            self.check_size()

    def end_table(self) -> None:
        if self._entry is None or self._readable is None:
            raise RuntimeError("export_table_not_open")
        self._entry.write(b"\n]\n")
        self._entry.close()
        self._entry = None
        self.check_size()
        if self._table == "ledger_chain":
            self._readable.write(_chain(self._count, self._last, self.language).encode("utf-8"))
        elif self._first:
            markdown = self.render(self._table, [], self.language)
            if markdown is not None:
                self._readable.write(markdown.encode("utf-8"))
        if self._readable.tell():
            self._readable.seek(0)
            with self.archive.open(f"readable/{self._table}.md", "w") as destination:
                _copy_chunks(self._readable, destination, self.check_size)
        self._readable.close()
        self._readable = None
        self.check_size()

    def files(self, selections: Sequence[FileSelection]) -> None:
        written = {selection.folder: self._carry(selection) for selection in selections}
        self._state_missing_originals(written.get(RAG_FILES_FOLDER, set()))

    def _carry(self, selection: FileSelection) -> set[str]:
        """Copy one selection's files; say every chosen entry the archive does not hold.

        Never through a link and never out of the account's own tree: the tree itself,
        a chosen entry and every file under one are refused when they are links, and a
        chosen entry whose real place is outside the tree is not carried. A file deleted
        between the walk and its read (the meetings' reaper, the person) is no failure of
        the archive: a chosen one is said with the others, a whole tree goes on without it.
        """
        chosen = sorted(selection.chosen or (), key=PurePosixPath.as_posix)
        written: set[str] = set()
        for start in _starts(selection, chosen):
            for path in _regular_files(start):
                relative = path.relative_to(selection.directory).as_posix()
                # Two chosen entries may hold the same file; a deleted one is not held.
                if relative not in written and self._copy(path, f"{selection.folder}/{relative}"):
                    written.add(relative)
        self._state_missing_chosen(selection.folder, chosen, written)
        return written

    def _state_missing_chosen(
        self, folder: str, chosen: Sequence[PurePosixPath], written: set[str]
    ) -> None:
        """Say every chosen entry the archive does not hold, beside the selection's files."""
        missing = [entry.as_posix() for entry in chosen if not _holds(written, entry)]
        if not missing:
            return
        self.archive.writestr(
            f"{folder}/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}", "\n".join(missing) + "\n"
        )
        self.check_size()

    def _copy(self, path: Path, member: str) -> bool:
        """Copy one file into the archive; False when it was deleted since the walk listed it."""
        try:
            source = path.open("rb")
        except FileNotFoundError:
            return False
        info = zipfile.ZipInfo(member)
        info.compress_type = zipfile.ZIP_STORED
        with source, self.archive.open(info, "w") as destination:
            _copy_chunks(source, destination, self.check_size)
        self.check_size()
        return True

    def _state_missing_originals(self, written: set[str]) -> None:
        """Name every listed knowledge document whose original the archive could not hold.

        ``data/rag_documents.json`` lists each document; an original erased from
        the disk (ADR-395) is said in ``files/rag_documents/_missing.txt`` — the
        space archive's convention — never silently dropped from a complete export.
        """
        missing = [
            f"{relative}\t{name}"
            for relative, name in self._rag_originals
            if relative not in written
        ]
        if not missing:
            return
        self.archive.writestr(
            f"{RAG_FILES_FOLDER}/{RAG_SPACES_ARCHIVE_MISSING_MEMBER}", "\n".join(missing) + "\n"
        )
        self.check_size()

    def close(self) -> None:
        with ExitStack() as stack:
            stack.callback(self.raw.close)
            stack.callback(self.archive.close)
            if self._readable is not None:
                stack.callback(self._readable.close)
            if self._entry is not None:
                stack.callback(self._entry.close)


def _scalar(value: object) -> str:
    return value.hex() if isinstance(value, bytes) else str(value)


def _starts(selection: FileSelection, chosen: Sequence[PurePosixPath]) -> list[Path]:
    """Where a selection's walk starts: its whole tree, its carriable chosen entries, or nowhere.

    Nowhere when the tree itself is a link or no directory; the whole tree when nothing was
    chosen (``chosen is None``); else each chosen entry the tree may carry.
    """
    directory = selection.directory
    if directory.is_symlink() or not directory.is_dir():
        return []
    if selection.chosen is None:
        return [directory]
    return [directory / entry for entry in chosen if _carriable(directory, entry)]


def _carriable(directory: Path, entry: PurePosixPath) -> bool:
    """A chosen entry names its place plainly, exists, is no link, and lies in the tree.

    Plainly: no ``..`` and no absolute path, even one that lands inside — the archive's
    member names are built from it, and an unzip tool may follow what they climb.
    """
    if entry.is_absolute() or ".." in entry.parts:
        return False
    start = directory / entry
    return (
        not start.is_symlink()
        and start.exists()
        and start.resolve().is_relative_to(directory.resolve())
    )


def _holds(written: set[str], entry: PurePosixPath) -> bool:
    """Whether the archive holds a chosen entry: the file itself, or a file under it."""
    name = entry.as_posix()
    return name in written or any(path.startswith(f"{name}/") for path in written)


def _regular_files(start: Path) -> Iterator[Path]:
    """Every regular file at or under ``start``, never through a link, in a stable order."""
    if start.is_file():
        yield start
        return
    for current, dirs, files in os.walk(start, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (Path(current) / d).is_symlink())
        for filename in sorted(files):
            path = Path(current) / filename
            if not path.is_symlink() and path.is_file():
                yield path


def _copy_chunks(source: IO[bytes], destination: IO[bytes], check: Callable[[], None]) -> None:
    while chunk := source.read(65536):
        destination.write(chunk)
        check()


def _chain(count: int, last: Row | None, language: str) -> str:
    row = last or {}
    return render_chain_attestation(
        language,
        entries=count,
        sealed_until=str(row.get("occurred_at", "")),
        head_hash=str(row.get("entry_hash", "")),
    )


async def write_streaming_archive(
    path: Path,
    profile: Row,
    owner: UUID,
    tables: list[str],
    rows: RowStream,
    render: Markdown,
    language: str,
    files: Sequence[FileSelection] = (),
) -> None:
    async with _open_sink(path, render, language) as sink:
        await run_disk_io(sink.profile, profile)
        for table in tables:
            await run_disk_io(sink.begin_table, table)
            batch: list[Row] = []
            async with aclosing(rows(table, owner)) as source:
                async for row in source:
                    batch.append(row)
                    if len(batch) == 64:
                        await run_disk_io(sink.rows, batch)
                        batch = []
            if batch:
                await run_disk_io(sink.rows, batch)
            await run_disk_io(sink.end_table)
        await run_disk_io(sink.files, files)
    if (await run_disk_io(path.stat)).st_size > settings.account_export_max_bytes:
        raise ExportTooLargeError("export_too_large")


_P = ParamSpec("_P")
_T = TypeVar("_T")


async def run_disk_io(function: Callable[_P, _T], *args: _P.args, **kwargs: _P.kwargs) -> _T:
    """Wait out native cancellation before closing or removing a worker's file."""
    worker = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    cancelled = False
    while not worker.done():
        try:
            await asyncio.shield(worker)
        except asyncio.CancelledError:
            cancelled = True
    result = worker.result()
    if cancelled:
        raise asyncio.CancelledError()
    return result


@asynccontextmanager
async def _open_sink(
    path: Path, render: Markdown, language: str
) -> AsyncIterator[StreamingArchive]:
    acquired: list[StreamingArchive] = []

    def open_sink() -> None:
        acquired.append(StreamingArchive(path, render, language))

    try:
        await run_disk_io(open_sink)
        yield acquired[0]
    finally:
        # The acquisition thread records ownership before cancellation is raised.
        if acquired:
            await run_disk_io(acquired[0].close)
