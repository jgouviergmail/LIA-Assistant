"""The notebook a resident keeps for itself (spec 2026-12-22, « The notebook »).

Private to the account: LIA does not read it, the administration shows nothing of it, and a
read-only page of the account's own settings shows it to whoever is signed in. Sealed at
rest, bounded in CHARACTERS by a setting read at every write — a model counts characters —,
read whole at every wake, numbered from 1 in the order it is read.

**A number is a rank, never a stored value.** A note keeps the position it was written at;
dropping one leaves that position unused, and the notes after it simply read one number
lower. No position is ever rewritten, so two notes are never asked to trade places under
the uniqueness the table holds.

**Whoever writes holds the account's row while it writes** (``residents``, for update):
the writers of one notebook follow one another, and an account being deleted — whose purge
removes that row FIRST — waits for a write in flight and lets none be written behind it.

The caller owns the transaction: a gesture opens a short session, writes, and commits.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.resident.models import ResidentNote
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.vocabulary import NoteCode
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NoteOutcome:
    """What became of a gesture on the notebook.

    Attributes:
        ok: Whether the notebook changed.
        code: What happened, or why nothing did.
        size: The notebook's size in characters after the gesture — or, for a write
            refused over the bound, the size it WOULD have reached, so that its author
            knows by how much to shorten.
        limit: The bound, in characters, as the setting holds it now.
        count: How many notes the notebook reads after the gesture: the number of the
            note just kept, and what a refused number is told.
    """

    ok: bool
    code: NoteCode
    size: int
    limit: int
    count: int


class Notebook:
    """One account's notebook, on its caller's session."""

    def __init__(self, db: AsyncSession, user_id: UUID) -> None:
        """Bind the notebook of one account to a session.

        Args:
            db: The caller's session; the caller commits.
            user_id: The account.
        """
        self.db = db
        self.user_id = user_id

    async def notes(self) -> list[str]:
        """The notes, in the order they are numbered.

        Returns:
            Their words; a note that can no longer be read is left out, and said in the log.
        """
        return [words for _, words in await self._read()]

    async def write(self, text: str) -> NoteOutcome:
        """Add a note at the end.

        Args:
            text: Its words; surrounding blanks are not kept.

        Returns:
            ``KEPT``, or the refusal: no notebook to write in, no words, over the bound.
        """
        words = text.strip()
        limit = settings.resident_notebook_max_chars
        if not await self._held():
            return NoteOutcome(False, NoteCode.UNAVAILABLE, 0, limit, 0)
        held = await self._read()
        size = _size(held)
        if not words:
            return NoteOutcome(False, NoteCode.EMPTY, size, limit, len(held))
        if size + len(words) > limit:
            return NoteOutcome(False, NoteCode.OVER_LIMIT, size + len(words), limit, len(held))
        last = await self.db.scalar(
            select(ResidentNote.position)
            .where(ResidentNote.user_id == self.user_id)
            .order_by(ResidentNote.position.desc())
            .limit(1)
        )
        self.db.add(
            ResidentNote(
                user_id=self.user_id,
                position=0 if last is None else last + 1,
                text_encrypted=encrypt_data(words),
            )
        )
        await self.db.flush()
        return NoteOutcome(True, NoteCode.KEPT, size + len(words), limit, len(held) + 1)

    async def rewrite(self, number: int, text: str) -> NoteOutcome:
        """Replace a note in its place.

        Args:
            number: Which note, counted from 1.
            text: Its new words; surrounding blanks are not kept.

        Returns:
            ``REWRITTEN``, or the refusal: no notebook, no such note, no words, or a
            notebook that would exceed its bound once the note is replaced.
        """
        words = text.strip()
        limit = settings.resident_notebook_max_chars
        if not await self._held():
            return NoteOutcome(False, NoteCode.UNAVAILABLE, 0, limit, 0)
        held = await self._read()
        size = _size(held)
        if not 1 <= number <= len(held):
            return NoteOutcome(False, NoteCode.NO_SUCH_NOTE, size, limit, len(held))
        if not words:
            return NoteOutcome(False, NoteCode.EMPTY, size, limit, len(held))
        note, former = held[number - 1]
        replaced = size - len(former) + len(words)
        if replaced > limit:
            return NoteOutcome(False, NoteCode.OVER_LIMIT, replaced, limit, len(held))
        note.text_encrypted = encrypt_data(words)
        await self.db.flush()
        return NoteOutcome(True, NoteCode.REWRITTEN, replaced, limit, len(held))

    async def drop(self, number: int) -> NoteOutcome:
        """Remove a note; the ones after it read one number lower.

        Args:
            number: Which note, counted from 1.

        Returns:
            ``DROPPED``, or the refusal: no notebook, no such note.
        """
        limit = settings.resident_notebook_max_chars
        if not await self._held():
            return NoteOutcome(False, NoteCode.UNAVAILABLE, 0, limit, 0)
        held = await self._read()
        size = _size(held)
        if not 1 <= number <= len(held):
            return NoteOutcome(False, NoteCode.NO_SUCH_NOTE, size, limit, len(held))
        note, former = held[number - 1]
        await self.db.delete(note)
        await self.db.flush()
        return NoteOutcome(True, NoteCode.DROPPED, size - len(former), limit, len(held) - 1)

    async def _held(self) -> bool:
        """Hold the account's row until the caller's transaction ends.

        Returns:
            False when the account has no such row: never declared lived in, or removed.
        """
        return await ResidentRepository(self.db).get(self.user_id, for_update=True) is not None

    async def _read(self) -> list[tuple[ResidentNote, str]]:
        """Every note that can be read, with its words, in the order of their numbers.

        Returns:
            Each row beside its words. A note whose seal no longer opens (the instance's
            key changed) is left out: it is counted in the log, takes no number and is
            held to no bound, so that one lost note never costs the notebook its use.
        """
        rows = await self.db.scalars(
            select(ResidentNote)
            .where(ResidentNote.user_id == self.user_id)
            .order_by(ResidentNote.position, ResidentNote.id)
        )
        read: list[tuple[ResidentNote, str]] = []
        unreadable = 0
        for row in rows.all():
            try:
                read.append((row, decrypt_data(row.text_encrypted)))
            except ValueError:
                unreadable += 1
        if unreadable:
            logger.warning("resident_notes_unreadable", user_id=str(self.user_id), count=unreadable)
        return read


def notebook_size(notes: Iterable[str]) -> int:
    """A notebook's size as its bound counts it: the characters of every note.

    Args:
        notes: The notes' words.

    Returns:
        How many characters they hold together.
    """
    return sum(len(words) for words in notes)


def _size(held: list[tuple[ResidentNote, str]]) -> int:
    """The size of the notes that were read."""
    return notebook_size(words for _, words in held)
