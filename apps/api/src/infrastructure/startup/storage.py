"""The boot refuses a durable storage root left on the container's own filesystem.

A durable root (``core/storage_roots.py``) written into the container's
writable layer is lost at every replacement of the container, and on a
read-only root it cannot be written at all. Measured in production on
2026-11-19: ``/proc/self/mountinfo`` told them apart cleanly — the four mounted
roots were held by their ``ext4`` volumes; ``rag_uploads``, ``plugins/users``,
``exports`` and ``radio`` by ``/``, the ``overlay`` writable layer — and
2 635 knowledge-space originals had been lost that way, deployment after
deployment, with nothing saying so.

The compose files this repository ships are pinned by a static guard; this
check covers what that guard cannot see — an operator's own compose, a moved
``*_STORAGE_PATH``, an orchestrator without a volume. Outside a container (a
host install) there is no writable layer to fear and nothing is judged; with no
mount table (Windows, macOS) there is no verdict either.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from src.core.storage_roots import (
    Durability,
    StorageRoot,
    durable_roots,
    storage_root_path,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.startup.errors import StartupCompletenessError

logger = get_logger(__name__)

MOUNTINFO_PATH = Path("/proc/self/mountinfo")

#: What a container runtime leaves at the root of the filesystem it starts:
#: Docker, then Podman. containerd (Kubernetes) leaves none — its overlay root
#: says it instead.
CONTAINER_MARKERS: tuple[Path, ...] = (Path("/.dockerenv"), Path("/run/.containerenv"))

#: The filesystems a container's own root is made of (its image + writable layer).
CONTAINER_ROOT_FILESYSTEMS = frozenset({"overlay", "aufs", "fuse-overlayfs"})

_ROOT = PurePosixPath("/")
_ESCAPED = re.compile(r"\\([0-7]{3})")


@dataclass(frozen=True, slots=True)
class Mount:
    """One mount of the process's mount table.

    Attributes:
        point: Where it is mounted.
        fstype: Its filesystem type.
        read_only: Whether it is mounted read-only.
    """

    point: PurePosixPath
    fstype: str
    read_only: bool


def _decode(field: str) -> str:
    """Undo the kernel's octal escapes (``\\040`` is a space)."""
    return _ESCAPED.sub(lambda match: chr(int(match.group(1), 8)), field)


def parse_mountinfo(text: str) -> list[Mount]:
    """Read ``/proc/self/mountinfo``: mount point, options, then fstype after `` - ``.

    Args:
        text: The file's content.

    Returns:
        The mounts in file order; a line of another shape is skipped, never guessed.
    """
    mounts: list[Mount] = []
    for line in text.splitlines():
        head, separator, tail = line.partition(" - ")
        fields, described = head.split(), tail.split()
        if not separator or len(fields) < 6 or not described:
            continue
        mounts.append(
            Mount(
                point=PurePosixPath(_decode(fields[4])),
                fstype=described[0],
                read_only="ro" in fields[5].split(","),
            )
        )
    return mounts


def holding_mount(path: PurePosixPath, mounts: Sequence[Mount]) -> Mount | None:
    """The mount a path lives on: the deepest mount point covering it, the last one stacked.

    Args:
        path: An absolute path.
        mounts: The mount table, in file order (a later mount hides an earlier one).

    Returns:
        The holding mount, or None when not even ``/`` is listed.
    """
    held: Mount | None = None
    for mount in mounts:
        covers = mount.point == path or mount.point in path.parents
        if covers and (held is None or len(mount.point.parts) >= len(held.point.parts)):
            held = mount
    return held


def runs_in_container(*, marker_exists: bool, root: Mount | None) -> bool:
    """Whether this process runs inside a container.

    Args:
        marker_exists: Whether a runtime marker file exists.
        root: The mount holding ``/``.

    Returns:
        True on a runtime marker or a container-layer root filesystem.
    """
    return marker_exists or (root is not None and root.fstype in CONTAINER_ROOT_FILESYSTEMS)


def unpersisted_roots(
    mounts: Sequence[Mount], roots: Iterable[tuple[StorageRoot, PurePosixPath]]
) -> list[tuple[StorageRoot, PurePosixPath]]:
    """The durable roots held by the container's own root filesystem.

    Args:
        mounts: The mount table.
        roots: Each declared root with the absolute path it resolves to.

    Returns:
        The durable roots no mount of their own covers.
    """
    found: list[tuple[StorageRoot, PurePosixPath]] = []
    for root, path in roots:
        if root.durability is not Durability.DURABLE:
            continue
        held = holding_mount(path, mounts)
        if held is not None and held.point == _ROOT:
            found.append((root, path))
    return found


def _resolved_durable_roots() -> list[tuple[StorageRoot, PurePosixPath]]:
    """Every durable root at the path the process will write (links followed)."""
    return [
        (root, PurePosixPath(storage_root_path(root).resolve().as_posix()))
        for root in durable_roots()
    ]


def verify_storage_persistence(
    *,
    mountinfo_path: Path = MOUNTINFO_PATH,
    markers: Sequence[Path] = CONTAINER_MARKERS,
    roots: Sequence[tuple[StorageRoot, PurePosixPath]] | None = None,
) -> None:
    """Refuse to boot when a durable storage root sits on the container's own filesystem.

    Args:
        mountinfo_path: The process's mount table.
        markers: The files a container runtime leaves behind.
        roots: The roots to judge; every durable root of the registry when None.

    Raises:
        StartupCompletenessError: When a durable root would be lost at the next
            replacement of the container (writable layer) or cannot be written
            (read-only root). The message names each setting and its path.
    """
    if not mountinfo_path.is_file():
        logger.debug("storage_persistence_not_judged", reason="no_mount_table")
        return
    in_marked_container = any(marker.exists() for marker in markers)
    try:
        mounts = parse_mountinfo(mountinfo_path.read_text(encoding="utf-8"))
    except OSError as exc:
        # Unreadable: no verdict either way — said, never read as « persisted ».
        logger.warning("storage_persistence_unverifiable", reason="unreadable", errno=exc.errno)
        return
    root_mount = holding_mount(_ROOT, mounts)
    if root_mount is None:
        if in_marked_container:
            logger.warning("storage_persistence_unverifiable", reason="no_root_mount")
        return
    if not runs_in_container(marker_exists=in_marked_container, root=root_mount):
        logger.debug("storage_persistence_not_judged", reason="not_a_container")
        return
    judged = _resolved_durable_roots() if roots is None else list(roots)
    found = unpersisted_roots(mounts, judged)
    if not found:
        logger.info("storage_roots_persisted", durable_roots=len(judged))
        return
    read_only = root_mount.read_only
    for root, path in found:
        logger.error(
            "storage_root_on_container_filesystem",
            setting=root.setting,
            path=str(path),
            read_only=read_only,
        )
    consequence = (
        "the container's root is read-only: nothing could be written there"
        if read_only
        else "everything written there is lost when the container is replaced"
    )
    named = ", ".join(f"{root.setting.upper()}={path}" for root, path in found)
    raise StartupCompletenessError(
        f"Durable storage on the container's own filesystem ({named}): {consequence}. "
        "Mount a volume at each path (docker-compose.prod.yml declares them); "
        "see docs/architecture/ADR-395-Storage-Roots-Declared-And-Mounted.md."
    )


__all__ = [
    "CONTAINER_MARKERS",
    "MOUNTINFO_PATH",
    "Mount",
    "holding_mount",
    "parse_mountinfo",
    "runs_in_container",
    "unpersisted_roots",
    "verify_storage_persistence",
]
