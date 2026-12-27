#!/usr/bin/env python
"""Write the migration that applies a refreshed snapshot to every instance's catalogue (ADR-244).

The correction is the same code at every refresh. What it writes is decided when it runs, for the
instance it runs on (``sync_diff.plan_correction``, ``references.models_an_instance_references``);
its statements stay in each revision, frozen with the schema they were written for. So the next
correction IS the last one under an identity of its own: this command copies the newest one on
disk, whose statements have run on PostgreSQL, and changes nothing else.

It writes one file, reads no instance and loads nothing of the application: a checkout with no
configuration writes it too. A snapshot the newest correction already applies writes nothing.

Usage:
    task llm:catalogue:correct    # from the repository root, after task llm:catalogue:fetch
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

API_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(API_ROOT))

from scripts.llm_catalogue.fetch_snapshot import OUT as SNAPSHOT  # noqa: E402

VERSIONS = API_ROOT / "alembic" / "versions"
#: What makes a revision a correction, whatever its name.
_CORRECTS = "def correct(bind: sa.engine.Connection, *, today: date) -> Outcome:"
_CREATED = r"^Create Date: (?P<value>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6})$"


def snapshot_fetched_at() -> datetime:
    """When the vendored snapshot was fetched (timezone-aware UTC)."""
    fetched = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["generated_at"]
    return datetime.fromisoformat(fetched)


def last_correction(versions: Path) -> Path:
    """The newest catalogue correction of a directory of revisions.

    Args:
        versions: The directory of the revisions.

    Returns:
        The revision's file.

    Raises:
        LookupError: When no revision corrects the catalogue.
    """
    corrections = {
        path: text
        for path in versions.glob("*.py")
        if _CORRECTS in (text := path.read_text(encoding="utf-8"))
    }
    if not corrections:
        raise LookupError(f"no catalogue correction to copy in {versions}")
    return max(corrections, key=lambda path: written_at(corrections[path]))


def chain_head(versions: Path) -> str:
    """The revision the next one follows: the chain's single head.

    Read by the repository's own hygiene check, which imports no revision. Alembic imports every
    one of them, and some load the application, which asks for an instance's secrets.

    Args:
        versions: The directory of the revisions.

    Returns:
        The head's identifier.

    Raises:
        LookupError: When the chain has no head, several, or cannot be read.
    """
    audit = str(API_ROOT.parents[1] / "scripts" / "audit")
    if audit not in sys.path:
        sys.path.append(audit)
    chain = importlib.import_module("check_code_hygiene").migration_chain(versions)
    if chain.faults or len(chain.heads) != 1:
        found = ", ".join(chain.faults or sorted(chain.heads)) or "none"
        raise LookupError(f"a revision follows the chain's single head, found: {found}")
    head: str = next(iter(chain.heads))
    return head


def _the_one(pattern: str, text: str) -> re.Match[str]:
    """The single place a pattern names, or a refusal: a half copied revision is a wrong one."""
    found = list(re.finditer(pattern, text, re.MULTILINE))
    if len(found) != 1:
        raise ValueError(
            f"the last correction must hold {pattern!r} exactly once, it holds it {len(found)} "
            "times: this command copies its shape, write this one by hand"
        )
    return found[0]


def written_at(text: str) -> datetime:
    """When a correction was written, as its docstring says (UTC)."""
    return datetime.fromisoformat(_the_one(_CREATED, text)["value"]).replace(tzinfo=UTC)


def next_correction(
    last: str, *, revision: str, parent: str, now: datetime, refreshed_on: date
) -> str:
    """The last correction under a new identity, its statements untouched.

    Args:
        last: The text of the newest correction.
        revision: The new revision's identifier.
        parent: The revision it follows.
        now: The moment it is written (timezone-aware UTC).
        refreshed_on: The day the registries it applies were fetched.

    Returns:
        The text of the new revision.

    Raises:
        ValueError: When the last correction no longer has the shape this copies.
    """
    text = last
    for pattern, value in (
        (r"^Revision ID: (?P<value>\w+)$", revision),
        (r"^Revises: (?P<value>\w+)$", parent),
        (_CREATED, f"{now:%Y-%m-%d %H:%M:%S.%f}"),
        (r"refreshed on (?P<value>\d{4}-\d{2}-\d{2})", refreshed_on.isoformat()),
        (r'^revision: str = "(?P<value>\w+)"$', revision),
        (r'^down_revision: str \| None = "(?P<value>\w+)"$', parent),
    ):
        start, end = _the_one(pattern, text).span("value")
        text = text[:start] + value + text[end:]
    return text


def write_next(versions: Path, *, parent: str, fetched_at: datetime, now: datetime) -> Path | None:
    """Write the correction a refreshed snapshot calls for.

    Args:
        versions: The directory of the revisions.
        parent: The chain's single head, which the new revision follows.
        fetched_at: When the vendored snapshot was fetched (timezone-aware UTC).
        now: The moment the revision is written (timezone-aware UTC).

    Returns:
        The file written, or ``None`` when the newest correction already applies this snapshot.
    """
    last = last_correction(versions).read_text(encoding="utf-8")
    if written_at(last) >= fetched_at:
        return None
    revision = uuid4().hex[-12:]
    text = next_correction(
        last, revision=revision, parent=parent, now=now, refreshed_on=fetched_at.date()
    )
    # The repository's own naming (``alembic.ini``, ``file_template``).
    name = f"{now:%Y_%m_%d_%H%M}-{revision}_catalogue_correction_after_a_refresh.py"
    path = versions / name
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(text)
    return path


def main() -> int:
    """Write the next correction, or say why there is none to write."""
    parent = chain_head(VERSIONS)
    fetched_at = snapshot_fetched_at()
    written = write_next(VERSIONS, parent=parent, fetched_at=fetched_at, now=datetime.now(UTC))
    if written is None:
        print(
            f"nothing to write: {last_correction(VERSIONS).name} applies the snapshot of "
            f"{fetched_at:%Y-%m-%d %H:%M} UTC. `task llm:catalogue:fetch` refreshes it."
        )
        return 0
    print(f"written: {written.relative_to(API_ROOT)}, which follows {parent}")
    print("then: read it, apply it on the dev database, and `task llm:catalogue:preflight`")
    print("says what it writes on an instance; tests/integration/test_catalogue_correction_*")
    print("runs the newest correction on PostgreSQL.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
