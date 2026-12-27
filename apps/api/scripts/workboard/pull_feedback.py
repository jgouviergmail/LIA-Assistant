"""Pull what the accounts of an instance filed in the two built-in lanes.

« Idées » and « Bugs » are on every board, and what is filed there is held by the
administration of the instance (ADR-276, amendment 2026-12-24). This command reads
those tickets — the OPEN ones, of every account — for whoever maintains the
instance: what was reported, the chat turn it is about (``created_run_id``, to
replay it) and what was already said on the ticket.

Two faces, because the application's database answers only inside its own network
while the file must land on the operator's machine (measured 2026-12-24: the host
does not resolve the database's name):

- ``--emit`` runs WHERE THE APPLICATION RUNS, in its container. It reads in ONE
  transaction opened ``READ ONLY`` — the server itself refuses a write — and prints
  one marked line of plain ASCII on standard output.
- ``--out FILE`` runs on the operator's machine. It checks the target first, asks a
  container for that line (``--container``, the development API's by default) or
  takes it from standard input (``--stdin``: a reading made on another host and
  piped here), then writes the file.

What the command holds itself to:

- **The file never lands in the repository.** It holds what people WROTE — titles,
  descriptions, comments — so a target inside the repository is refused before
  anything is read.
- **Identifiers, never people.** An account is named by its id: no name and no
  address is read, printed or written.
- **A reading that failed is said.** No line, a line that is not the document, a
  container that answered an error: nothing is written and the command fails. It
  is never turned into « nothing was reported ».
- **The whole set, counted.** Every open ticket of both lanes, oldest first (the id
  breaking ties); the count printed is the count written, per lane, and none of
  the words is printed.

Run it through its task: ``task workboard:feedback:pull -- --out <file>``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final
from uuid import UUID

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.workboard.models import WorkboardComment, WorkboardTicket

#: `apps/api`: where `src` and `scripts` are importable from.
API_ROOT: Final = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(API_ROOT))


def _repository_root() -> Path:
    """The repository this file belongs to: two levels above ``apps/api``.

    In the application's container only ``apps/api`` exists (as ``/app``) and there
    is no such level: the folder itself is answered. The reading face never asks.

    Returns:
        The repository's root.
    """
    above = API_ROOT.parents
    return above[1] if len(above) > 1 else API_ROOT


#: Nothing this command writes may land under it.
REPOSITORY_ROOT: Final = _repository_root()

#: The container the reading face is run in, unless the operator names another.
DEFAULT_CONTAINER: Final = "lia-api-dev"

#: What marks the ONE line the reading face prints, among the application's own logs.
MARKER: Final = "WORKBOARD_FEEDBACK|"

#: The module the writing face asks a container to run.
_MODULE: Final = "scripts.workboard.pull_feedback"

#: How long the server lets one statement of the reading run.
STATEMENT_TIMEOUT_MS: Final = 60_000

#: How long the writing face waits for a container to answer: the application's
#: start, then two statements bounded above.
READ_TIMEOUT_SECONDS: Final = 180


def check_target(target: Path) -> Path:
    """Accept only a file outside the repository, in a folder that exists.

    Args:
        target: Where the operator asked the tickets to be written.

    Returns:
        The absolute path to write.

    Raises:
        SystemExit: The target is inside the repository, is a folder, or its
            folder does not exist.
    """
    resolved = target.expanduser().resolve()
    if resolved.is_relative_to(REPOSITORY_ROOT):
        raise SystemExit(
            f"Refused: {resolved} is inside the repository. The file holds what people "
            "wrote: name a file outside the repository."
        )
    if resolved.is_dir():
        raise SystemExit(f"Refused: {resolved} is a folder. Name a file.")
    if not resolved.parent.is_dir():
        raise SystemExit(f"Refused: the folder {resolved.parent} does not exist.")
    return resolved


def _instant(value: datetime) -> str:
    """An instant as ISO 8601, in UTC."""
    return value.astimezone(UTC).isoformat()


def _account(value: UUID | None) -> str | None:
    """An account by its id; None for one that is gone."""
    return None if value is None else str(value)


def ticket_entry(ticket: WorkboardTicket, comments: Sequence[WorkboardComment]) -> dict[str, Any]:
    """What the file says of one ticket: what was filed, by which account, and the thread.

    Accounts are named by their id alone.

    Args:
        ticket: The ticket's row.
        comments: Its comments, in the order they were written.

    Returns:
        The ticket as the file holds it.
    """
    return {
        "id": str(ticket.id),
        "lane": ticket.feedback_lane,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_at": _instant(ticket.created_at),
        "title": ticket.title,
        "description": ticket.description,
        "author_account_id": str(ticket.owner_user_id),
        "created_run_id": ticket.created_run_id,
        "comments": [
            {
                "author_kind": comment.author_kind,
                "author_account_id": _account(comment.author_user_id),
                "created_at": _instant(comment.created_at),
                "body": comment.body,
            }
            for comment in comments
        ],
    }


async def begin_read_only(db: AsyncSession) -> None:
    """Make the session's transaction one the SERVER refuses to write in.

    Must be the transaction's first statement.

    Args:
        db: A session whose transaction has not started.
    """
    from sqlalchemy import text

    await db.execute(text("SET TRANSACTION READ ONLY"))
    await db.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))


async def pull_open_feedback(db: AsyncSession) -> list[dict[str, Any]]:
    """Read every open ticket of the two built-in lanes, with its comments.

    Every account's: this is the administration's reading, not a board's. Two
    reads whatever the number of tickets — the tickets, then all their comments.

    Args:
        db: The session to read through.

    Returns:
        One entry per ticket, oldest first, the id breaking ties.
    """
    from sqlalchemy import select

    from src.domains.workboard.constants import OPEN_STATUSES, FeedbackLane
    from src.domains.workboard.models import WorkboardComment, WorkboardTicket

    tickets = (
        (
            await db.execute(
                select(WorkboardTicket)
                .where(
                    WorkboardTicket.feedback_lane.in_([lane.value for lane in FeedbackLane]),
                    WorkboardTicket.status.in_(sorted(OPEN_STATUSES)),
                )
                .order_by(WorkboardTicket.created_at, WorkboardTicket.id)
            )
        )
        .scalars()
        .all()
    )
    if not tickets:
        return []
    comments = (
        (
            await db.execute(
                select(WorkboardComment)
                .where(WorkboardComment.ticket_id.in_([ticket.id for ticket in tickets]))
                .order_by(WorkboardComment.created_at, WorkboardComment.id)
            )
        )
        .scalars()
        .all()
    )
    thread: defaultdict[UUID, list[WorkboardComment]] = defaultdict(list)
    for comment in comments:
        thread[comment.ticket_id].append(comment)
    return [ticket_entry(ticket, thread[ticket.id]) for ticket in tickets]


async def _read() -> list[dict[str, Any]]:
    """Read the tickets in one read-only transaction, then close the pool it opened.

    Returns:
        The entries, as ``pull_open_feedback`` builds them.
    """
    from src.infrastructure.database.registry import import_all_models
    from src.infrastructure.database.session import engine, get_db_context

    import_all_models()
    try:
        async with get_db_context() as db:
            await begin_read_only(db)
            return await pull_open_feedback(db)
    finally:
        await engine.dispose()


def emitted_line(entries: list[dict[str, Any]]) -> str:
    """The ONE line the reading face prints.

    Plain ASCII on a single line: it crosses a container's pipe, an SSH session
    and any console encoding unharmed, and the mark tells it from a log line.

    Args:
        entries: The tickets read.

    Returns:
        The marked line, without its line ending.
    """
    return MARKER + json.dumps({"tickets": entries}, ensure_ascii=True, separators=(",", ":"))


def parse_emitted(printed: str) -> list[dict[str, Any]]:
    """Read the tickets back from what a reading face printed.

    Args:
        printed: Everything the reading printed, its application's logs included.

    Returns:
        The tickets.

    Raises:
        SystemExit: The marked line is absent or is not the document. A reading
            that said nothing is a failure, never an empty set.
    """
    marked = [line for line in printed.splitlines() if line.startswith(MARKER)]
    if not marked:
        raise SystemExit("The reading printed no tickets line: it failed. Nothing was written.")
    try:
        tickets = json.loads(marked[-1][len(MARKER) :])["tickets"]
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit("The tickets line cannot be read. Nothing was written.") from error
    if not isinstance(tickets, list):
        raise SystemExit("The tickets line holds no list of tickets. Nothing was written.")
    return tickets


def _ask_container(container: str) -> str:
    """Run the reading face in a container and return what it printed.

    Args:
        container: The container the application runs in.

    Returns:
        Its standard output.

    Raises:
        SystemExit: Docker is missing, the container did not answer in time, or
            the reading ended in an error.
    """
    # Fixed arguments; the one word that varies is the container the operator names.
    command = ["docker", "exec", container, "python", "-m", _MODULE, "--emit"]
    try:
        answer = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=READ_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as error:
        raise SystemExit("`docker` was not found: the reading runs in a container.") from error
    except subprocess.TimeoutExpired as error:
        raise SystemExit(
            f"{container} did not answer within {READ_TIMEOUT_SECONDS} s. Nothing was written."
        ) from error
    if answer.returncode != 0:
        raise SystemExit(
            f"The reading failed in {container} (exit {answer.returncode}). Nothing was "
            f"written. Run `{' '.join(command)}` to read why."
        )
    return answer.stdout


def _write(target: Path, tickets: list[dict[str, Any]]) -> None:
    """Write the tickets, readable as written: UTF-8, indented, one line ending.

    Args:
        target: The checked path.
        tickets: The tickets read.
    """
    document = {
        "pulled_at": datetime.now(UTC).isoformat(),
        "count": len(tickets),
        "tickets": tickets,
    }
    target.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def _summary(target: Path, tickets: list[dict[str, Any]]) -> str:
    """The line printed once the file is written: counts, and none of the words."""
    per_lane = Counter(str(ticket.get("lane")) for ticket in tickets)
    counted = ", ".join(f"{lane}: {count}" for lane, count in sorted(per_lane.items()))
    return f"{len(tickets)} open ticket(s) written to {target}" + (
        f" ({counted})" if counted else ""
    )


def main(argv: list[str] | None = None) -> int:
    """Run one face of the command.

    Args:
        argv: The arguments, the process's own when None.

    Returns:
        The exit status.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    face = parser.add_mutually_exclusive_group(required=True)
    face.add_argument(
        "--emit",
        action="store_true",
        help="read where the application runs and print the tickets line (read-only)",
    )
    face.add_argument(
        "--out",
        type=Path,
        metavar="FILE",
        help="write the tickets to FILE, outside the repository",
    )
    parser.add_argument(
        "--container",
        default=DEFAULT_CONTAINER,
        help=f"the container the reading runs in (default: {DEFAULT_CONTAINER})",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="with --out: take the tickets line from standard input instead of a container",
    )
    args = parser.parse_args(argv)

    if args.emit:
        print(emitted_line(asyncio.run(_read())))
        return 0

    target = check_target(args.out)
    tickets = parse_emitted(sys.stdin.read() if args.stdin else _ask_container(args.container))
    _write(target, tickets)
    print(_summary(target, tickets))
    return 0


if __name__ == "__main__":
    sys.exit(main())
