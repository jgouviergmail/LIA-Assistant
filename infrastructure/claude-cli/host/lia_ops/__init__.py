"""LIA's operations kit for the host the Claude CLI runs on.

Installed root-owned (``install.sh``) and run by a dedicated, unprivileged
account: the account that runs the CLI can change neither the code that bounds
it nor its policy. Standard library only, and no syntax newer than the oldest
Python a supported host ships (see ``MINIMUM_PYTHON``).

The kit speaks ONE protocol to LIA's API (``PROTOCOL``): the API checks it and
refuses to drive a kit that speaks another.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

#: Bumped whenever a verb, a request field or the verdict's shape changes.
PROTOCOL = 1

#: The oldest interpreter the kit runs on, proven by its whole test suite under
#: that version (Ubuntu 22.04 ships 3.10, Debian 12 ships 3.11).
MINIMUM_PYTHON = (3, 10)

#: Where the kit's own files live: the checkout in tests and in development,
#: ``/opt/lia-ops`` on a host.
KIT_ROOT = Path(__file__).resolve().parent.parent

#: The files that decide what a run may do, beside the sources and the entries.
_RULES_AND_PROMPTS = ("policy.json", "context.md", "selftest_prompt.txt")


def kit_fingerprint(root: Path = KIT_ROOT) -> str:
    """One name for the kit as installed: its rules, its prompts, its code.

    A self-test proves a kit ON a CLI. The host keeps the proof with both, so a
    kit changed since — a deployment, an edit on the host — owes a new one.
    Line endings are not the kit: a checkout and the copy the installer
    normalised name the same kit.

    Args:
        root: The kit's directory; the running kit's by default.

    Returns:
        A short hexadecimal digest.
    """
    files = [
        *(root / name for name in _RULES_AND_PROMPTS),
        *sorted((root / "lia_ops").glob("*.py")),
        *sorted(path for path in (root / "bin").iterdir() if path.is_file()),
    ]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()[:16]
