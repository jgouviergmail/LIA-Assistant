"""Where the application keeps files, and what each place owes the files kept there.

ONE declaration of every directory a setting points the application at (a
storage root), and what it owes its content:

- ``DURABLE`` — the person's data, or a cache whose loss costs every boot: it
  must survive the replacement of the container. Every deployment this
  repository ships mounts it (a volume, a bind, or a tmpfs on the throwaway
  demonstrator, whose database is a tmpfs too), and the boot refuses a
  container where it would sit on the container's own filesystem
  (``infrastructure/startup/storage.py``).
- ``EPHEMERAL`` — written, and allowed to vanish with the container, for the
  reason stated beside it.
- ``SHIPPED`` — read-only content delivered with the release.

A ``PER_ACCOUNT`` root holds ``{root}/{user_id}/...``: the account deletion
purges the account's tree from every one of them, under the count each
declares (``domains/users/account_files.purge_account_files``).

Why it exists (2026-11-19): ``/app/data/rag_uploads`` had no volume in the
production compose. The original of every knowledge-space document — 2 635 of
them — lived in the container's writable layer and was destroyed by each
deployment; the search kept answering from the passages in PostgreSQL, so
nothing looked wrong until a document was attached to a message. The account
exports were missing from the deletion's hand-written list. The guard
``tests/unit/test_storage_roots_mounted_guard.py`` discovers the roots by the
VALUE of their default (a directory under ``data/``), so a new one cannot be
added without being declared here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from src.core.config import settings

#: The directory holding ``src/`` — the image's WORKDIR (``/app``), the dev
#: container's bind mount, pytest's root. Every process runs from it, so a
#: relative storage setting lands here whichever module reads it.
APPLICATION_ROOT = Path(__file__).resolve().parents[2]


class Durability(StrEnum):
    """What a storage root owes the files written there."""

    DURABLE = "durable"
    EPHEMERAL = "ephemeral"
    SHIPPED = "shipped"


class Layout(StrEnum):
    """How a storage root is divided."""

    PER_ACCOUNT = "per_account"
    SHARED = "shared"


@dataclass(frozen=True, slots=True)
class StorageRoot:
    """One directory the application keeps files in.

    Attributes:
        setting: The ``Settings`` field naming the directory.
        durability: What the directory owes its content.
        layout: Whether it holds one tree per account.
        reason: Why it lives as it does — a durability is a decision.
        purge_count_key: The count the account deletion files this root's
            purge under; set exactly on a ``PER_ACCOUNT`` root.
    """

    setting: str
    durability: Durability
    layout: Layout
    reason: str
    purge_count_key: str | None = None


STORAGE_ROOTS: tuple[StorageRoot, ...] = (
    StorageRoot(
        setting="attachments_storage_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason=(
            "What the person put in a message and what LIA generated for them; "
            "their rows promise the files until they expire or are deleted."
        ),
        purge_count_key="attachment_directories",
    ),
    StorageRoot(
        setting="rag_spaces_storage_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason=(
            "The original of every knowledge-space document: the copy into a "
            "message, the download, the account export and a re-extraction read it."
        ),
        purge_count_key="rag_files",
    ),
    StorageRoot(
        setting="meetings_storage_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason=(
            "Meeting audio: the segments while recording, the normalised and the "
            "kept recordings the meeting rows point at (ADR-258)."
        ),
        purge_count_key="meeting_audio_files",
    ),
    StorageRoot(
        setting="skills_users_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason="The skills a person imported: their rows run from these files.",
        purge_count_key="skill_files",
    ),
    StorageRoot(
        setting="plugins_users_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason=(
            "Installed plugins, kept on disk for inspection and updates; their "
            "witness digests read the tree (ADR-225)."
        ),
        purge_count_key="plugin_files",
    ),
    StorageRoot(
        setting="exports_storage_path",
        durability=Durability.DURABLE,
        layout=Layout.PER_ACCOUNT,
        reason=(
            "A built account archive, promised for its whole download window; "
            "its rows cascade with the account, so only this purge removes it."
        ),
        purge_count_key="export_files",
    ),
    StorageRoot(
        setting="tool_embeddings_cache_dir",
        durability=Durability.DURABLE,
        layout=Layout.SHARED,
        reason=(
            "The tool-embeddings cache: lost, every worker re-embeds the whole "
            "tool catalogue at the next boot, on the instance's embedding key."
        ),
    ),
    StorageRoot(
        setting="radio_storage_path",
        durability=Durability.EPHEMERAL,
        layout=Layout.SHARED,
        reason=(
            "A live radio session's audio, swept an hour after the session; a "
            "replaced container has ended that session anyway (ADR-324)."
        ),
    ),
    StorageRoot(
        setting="skills_system_path",
        durability=Durability.SHIPPED,
        layout=Layout.SHARED,
        reason="The system skills delivered with the release, mounted read-only.",
    ),
)


def durable_roots() -> tuple[StorageRoot, ...]:
    """The roots whose files must survive the replacement of the container."""
    return tuple(root for root in STORAGE_ROOTS if root.durability is Durability.DURABLE)


def per_account_roots() -> tuple[StorageRoot, ...]:
    """The roots holding one tree per account, which the account deletion purges."""
    return tuple(root for root in STORAGE_ROOTS if root.layout is Layout.PER_ACCOUNT)


def storage_root_path(root: StorageRoot) -> Path:
    """The directory a root's setting names, made absolute.

    Args:
        root: The declared root.

    Returns:
        The setting's value as written when absolute, else under
        :data:`APPLICATION_ROOT` — never under the working directory.
    """
    configured = Path(str(getattr(settings, root.setting)))
    return configured if configured.is_absolute() else APPLICATION_ROOT / configured


__all__ = [
    "APPLICATION_ROOT",
    "STORAGE_ROOTS",
    "Durability",
    "Layout",
    "StorageRoot",
    "durable_roots",
    "per_account_roots",
    "storage_root_path",
]
