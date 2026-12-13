"""One run at a time, and « is a run alive? » with no stale answer.

An advisory lock on a file (``flock``). The gate takes it, then hands the open
descriptor to the detached runner it starts: the lock belongs to the open file,
so it is held without a gap for as long as the runner lives, and the kernel
releases it when the runner exits — however it ends, a crash and a host reboot
included. No pid file, no age, nothing to clean.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

#: A probe of the lock (``held``) takes it for an instant: a start that meets
#: one tries again, briefly, before answering « busy ».
_ATTEMPTS = 5
_ATTEMPT_PAUSE_SECONDS = 0.05
_PRIVATE = 0o600


def _try(path: Path) -> int | None:
    import fcntl  # POSIX only: the kit runs on a Linux host

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, _PRIVATE)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        return None
    return descriptor


def acquire(path: Path) -> int | None:
    """Take the lock.

    Args:
        path: The lock file.

    Returns:
        The open descriptor that holds it, or None when a run holds it.
    """
    for attempt in range(_ATTEMPTS):
        descriptor = _try(path)
        if descriptor is not None:
            return descriptor
        if attempt < _ATTEMPTS - 1:
            time.sleep(_ATTEMPT_PAUSE_SECONDS)
    return None


def held(path: Path) -> bool:
    """Whether a run holds the lock right now."""
    descriptor = _try(path)
    if descriptor is None:
        return True
    os.close(descriptor)
    return False
