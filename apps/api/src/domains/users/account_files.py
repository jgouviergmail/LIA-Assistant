"""Joined, explicit account tree removal after durable producers have stopped."""

import asyncio
import shutil
from pathlib import Path
from uuid import UUID

from src.core.storage_roots import per_account_roots, storage_root_path
from src.infrastructure.async_utils import finish_owned_task


def _remove_tree(owner: UUID, root: str) -> int:
    """Resolve the exact configured child before recursive I/O; failures propagate."""
    base = Path(root).resolve()
    child = base / str(owner)
    resolved = child.resolve()
    if child.is_symlink() or resolved.parent != base or resolved.name != str(owner):
        raise ValueError("Account directory escapes its owner boundary")
    if not child.exists():
        return 0
    shutil.rmtree(child)
    return 1


async def remove_account_tree(owner: UUID, root: str) -> int:
    """A cancelled request still joins its disk worker; failed deletion stays retryable."""
    return await finish_owned_task(
        asyncio.create_task(asyncio.to_thread(_remove_tree, owner, root))
    )


async def purge_account_files(owner: UUID) -> dict[str, int]:
    """Remove the account's tree from EVERY per-account storage root, one count each.

    The roots come from ``core/storage_roots.py``, never from a list kept here:
    the hand-written one forgot the account exports, whose rows cascade with the
    account while the sweep reads rows only (2026-11-19).

    Args:
        owner: The account being deleted.

    Returns:
        Each root's purge count (``1`` removed, ``0`` nothing there), keyed as
        the root declares it.
    """
    counts: dict[str, int] = {}
    for root in per_account_roots():
        if root.purge_count_key is None:
            raise ValueError(f"per-account storage root {root.setting} declares no purge count")
        counts[root.purge_count_key] = await remove_account_tree(
            owner, str(storage_root_path(root))
        )
    return counts
