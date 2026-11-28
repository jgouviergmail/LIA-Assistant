"""Print this configuration's durable storage roots, one tagged absolute path per line.

Run inside the NEW API image by the production deploy, before anything is
switched, so the carry-over (``scripts/deploy/lib/deploy_volume_carry.sh``,
ADR-395) learns from the image itself which directories its compose must hold
as mounts::

    docker compose ... run --rm --no-deps -T --entrypoint "" api python -m scripts.storage_roots

Each line reads ``STORAGE_ROOT<TAB><absolute path>``: the tag lets the caller
ignore whatever else the import writes on stdout (the logging pipeline). Reads
the registry and the environment's settings only — no database, no network.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

#: The tag of every line the deploy reads.
LINE_TAG = "STORAGE_ROOT"


def main() -> int:
    """Print the durable roots; the exit status is 0 when the registry could be read."""
    from src.core.storage_roots import durable_roots, storage_root_path

    for root in durable_roots():
        print(f"{LINE_TAG}\t{storage_root_path(root).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
