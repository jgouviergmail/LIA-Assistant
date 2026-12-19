"""What the archive carries of each per-account storage root (ADR-145 amendment 2026-12-16).

``core/storage_roots.py`` declares every directory the application keeps files in, and the
account deletion purges each per-account one. Here the archive says what it carries of
each, or why it carries nothing: a per-account root reaches the person's export, or stays
out of it, by a decision (``tests/unit/domains/account_export/test_file_roots.py``), never
by accident or silence. Until then two roots were written by hand in the archive writer,
and the meetings' kept recordings and the skills the person wrote never left.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy import and_, func, or_, select

from src.core.config import settings
from src.domains.account_export.archive_stream import RAG_FILES_FOLDER, FileSelection
from src.domains.meetings.models import Meeting, MeetingStatus
from src.domains.skills.models import Skill, SkillProvenance
from src.infrastructure.database.session import get_db_context

#: The files or directories of one account's tree a root gives the archive, relative to it.
Choose = Callable[[UUID], Awaitable[frozenset[PurePosixPath]]]


@dataclass(frozen=True, slots=True)
class Carried:
    """A root whose files reach the archive: every one, or those ``choose`` names."""

    folder: str
    reason: str
    choose: Choose | None = None


@dataclass(frozen=True, slots=True)
class Withheld:
    """A root the archive carries nothing of, and why."""

    reason: str


async def _kept_recordings(owner: UUID) -> frozenset[PurePosixPath]:
    """Each meeting's kept recording.

    A ready meeting keeps its recording until the date the person chose; a failed one keeps
    it until it is deleted, since a retry needs it (ADR-258). A recording past its date, or
    one of a meeting still recording or processing, is not carried. One that is carried does
    not shorten the archive: it is the person's own copy, kept for the archive's download
    window like every other file (owner decision 2026-12-16).

    Args:
        owner: The account.

    Returns:
        The recordings, relative to the account's tree.
    """
    async with get_db_context() as db:
        stored_paths = (
            await db.scalars(
                select(Meeting.audio_path).where(
                    Meeting.user_id == owner,
                    Meeting.audio_path.is_not(None),
                    Meeting.audio_purged_at.is_(None),
                    or_(
                        Meeting.status == MeetingStatus.FAILED,
                        and_(
                            Meeting.status == MeetingStatus.READY,
                            Meeting.keep_audio_until > func.now(),
                        ),
                    ),
                )
            )
        ).all()
    paths: set[PurePosixPath] = set()
    for audio_path in stored_paths:
        if audio_path is None:  # the statement asked for set ones; the column type does not know
            continue
        stored = PurePosixPath(audio_path)
        # Stored relative to the root, under the account's own directory (``audio_store``):
        # anything else is not this archive's to carry.
        if len(stored.parts) < 2 or stored.parts[0] != str(owner):
            continue
        paths.add(PurePosixPath(*stored.parts[1:]))
    return frozenset(paths)


async def _written_skills(owner: UUID) -> frozenset[PurePosixPath]:
    """The skills the person wrote: uploaded, or generated with them (ADR-327 ``authored``).

    A skill fetched from an address, a plugin, a library or a peer is someone else's
    writing; the ``skills`` rows, exported, say which the person installed.

    Args:
        owner: The account.

    Returns:
        Each written skill's directory, relative to the account's tree.
    """
    async with get_db_context() as db:
        names = (
            await db.scalars(
                select(Skill.name).where(
                    Skill.owner_id == owner, Skill.provenance == SkillProvenance.AUTHORED.value
                )
            )
        ).all()
    return frozenset(PurePosixPath(name) for name in names)


FILE_ROOTS: dict[str, Carried | Withheld] = {
    "attachments_storage_path": Carried(
        "files/attachments",
        "What the person put in a message and what LIA generated for them (ADR-145 A5).",
    ),
    "rag_spaces_storage_path": Carried(
        RAG_FILES_FOLDER, "The originals of the person's knowledge documents (ADR-145 A5)."
    ),
    "meetings_storage_path": Carried(
        "files/meetings",
        "Each meeting's kept recording, the person's like its transcript; their copy keeps "
        "the archive's own download window (owner decision 2026-12-16).",
        _kept_recordings,
    ),
    "skills_users_path": Carried(
        "files/skills",
        "The skills the person wrote; another's writing stays out (owner decision 2026-12-16).",
        _written_skills,
    ),
    "plugins_users_path": Withheld(
        "Third-party packages the person installed, not their data; the exported "
        "``user_plugins`` and ``skills`` rows say which."
    ),
    "exports_storage_path": Withheld("The account's archives themselves."),
}


async def file_selections(owner: UUID) -> list[FileSelection]:
    """What the archive carries of each root for this account.

    Args:
        owner: The account.

    Returns:
        One selection per carried root, in the registry's order.
    """
    selections: list[FileSelection] = []
    for setting, root in FILE_ROOTS.items():
        if isinstance(root, Withheld):
            continue
        directory = Path(getattr(settings, setting)) / str(owner)
        chosen = None if root.choose is None else await root.choose(owner)
        selections.append(FileSelection(root.folder, directory, chosen))
    return selections
