"""The pull of the two built-in lanes (ADR-276 amendment 2026-12-24).

What the command owes whoever runs it, each a way it would otherwise do harm: the
file holds what people WROTE, so it never lands in the repository; it names an
account by its id, never by a name or an address; a read that failed is said, never
written as « nothing was reported »; and the count it prints is the count it wrote,
with none of the words.

The command has two faces, because the database answers only inside the
application's network: ``--emit`` reads there and prints ONE marked line,
``--out`` runs on the host, asks a container for that line and writes the file.

What the reading KEEPS — the open tickets of both lanes, of every account, in one
read-only transaction — is proven on PostgreSQL
(``tests/integration/domains/workboard/test_feedback_pull_pg.py``).
"""

from __future__ import annotations

import io
import json
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from scripts.workboard import pull_feedback
from scripts.workboard.pull_feedback import (
    DEFAULT_CONTAINER,
    MARKER,
    REPOSITORY_ROOT,
    check_target,
    emitted_line,
    main,
    parse_emitted,
    pull_open_feedback,
    ticket_entry,
)
from src.domains.workboard.constants import ActorKind, AssigneeKind, FeedbackLane, TicketStatus
from src.domains.workboard.models import WorkboardComment, WorkboardTicket

pytestmark = pytest.mark.unit

AUTHOR = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
ADMIN = uuid.UUID("00000000-0000-4000-8000-0000000000a2")
FILED = datetime(2026, 12, 24, 6, 30, tzinfo=UTC)

#: What an application prints around the line when it starts: structured logs.
LOG_LINE = '{"event": "tracing_configured", "level": "info"}'


def _ticket(**overrides: Any) -> WorkboardTicket:
    """A report filed in a built-in lane, as the table holds it."""
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "owner_user_id": AUTHOR,
        "title": "The reminder never rang",
        "description": "It stayed silent this morning.",
        "status": TicketStatus.TODO.value,
        "priority": "medium",
        "assignee_kind": AssigneeKind.ADMIN.value,
        "assignee_user_id": None,
        "feedback_lane": FeedbackLane.BUGS.value,
        "created_run_id": "run-42",
        "created_at": FILED,
        **overrides,
    }
    return WorkboardTicket(**values)


def _comment(ticket: WorkboardTicket, body: str, **overrides: Any) -> WorkboardComment:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "ticket_id": ticket.id,
        "author_kind": ActorKind.ADMIN.value,
        "author_user_id": ADMIN,
        "body": body,
        "created_at": FILED + timedelta(hours=1),
        **overrides,
    }
    return WorkboardComment(**values)


class _Scalars:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return self._rows


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> _Scalars:
        return _Scalars(self._rows)


class _Reads:
    """A session that answers each read in turn and counts them."""

    def __init__(self, *answers: list[Any]) -> None:
        self._answers = list(answers)
        self.count = 0

    async def execute(self, _statement: Any) -> _Result:
        self.count += 1
        return _Result(self._answers.pop(0))


def _entries() -> list[dict[str, Any]]:
    """Two reports as the reading returns them, one of them not in ASCII."""
    return [
        ticket_entry(_ticket(), []),
        ticket_entry(
            _ticket(title="Idée : un thème sombre à l'heure du coucher", feedback_lane="ideas"),
            [],
        ),
    ]


def _refuse_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a container was asked")

    monkeypatch.setattr(subprocess, "run", run)


def _answer_docker(
    monkeypatch: pytest.MonkeyPatch, *, stdout: str, returncode: int = 0
) -> list[list[str]]:
    """Stand in for the container: record what it is asked, answer `stdout`."""
    asked: list[list[str]] = []

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        asked.append(command)
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    return asked


class TestTheTarget:
    @pytest.mark.parametrize(
        "inside",
        [
            REPOSITORY_ROOT / "retours.json",
            REPOSITORY_ROOT / "docs" / "audit" / "retours.json",
            REPOSITORY_ROOT / "apps" / ".." / "retours.json",
        ],
    )
    def test_the_pull_refuses_a_target_inside_the_repository(self, inside: Path) -> None:
        with pytest.raises(SystemExit) as refusal:
            check_target(inside)

        assert "outside the repository" in str(refusal.value)

    def test_a_relative_target_is_read_from_where_the_command_runs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The task runs in `apps/api`: a bare file name would land in the repository.
        monkeypatch.chdir(REPOSITORY_ROOT / "apps" / "api")

        with pytest.raises(SystemExit):
            check_target(Path("retours.json"))

    def test_it_refuses_a_folder_and_a_file_in_a_folder_that_does_not_exist(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(SystemExit):
            check_target(tmp_path)
        with pytest.raises(SystemExit):
            check_target(tmp_path / "nowhere" / "retours.json")

    def test_it_takes_a_file_outside_the_repository(self, tmp_path: Path) -> None:
        assert not tmp_path.resolve().is_relative_to(REPOSITORY_ROOT)

        assert check_target(tmp_path / "retours.json") == (tmp_path / "retours.json").resolve()


class TestWhatATicketSays:
    def test_it_says_what_was_filed_and_names_accounts_by_their_id(self) -> None:
        ticket = _ticket()
        first = _comment(ticket, "Which phone is it?")
        second = _comment(
            ticket,
            "A Pixel 9.",
            author_kind=ActorKind.USER.value,
            author_user_id=AUTHOR,
            created_at=FILED + timedelta(hours=2),
        )

        entry = ticket_entry(ticket, [first, second])

        assert entry == {
            "id": str(ticket.id),
            "lane": "bugs",
            "status": "todo",
            "priority": "medium",
            "created_at": "2026-12-24T06:30:00+00:00",
            "title": "The reminder never rang",
            "description": "It stayed silent this morning.",
            "author_account_id": str(AUTHOR),
            "created_run_id": "run-42",
            "comments": [
                {
                    "author_kind": "admin",
                    "author_account_id": str(ADMIN),
                    "created_at": "2026-12-24T07:30:00+00:00",
                    "body": "Which phone is it?",
                },
                {
                    "author_kind": "user",
                    "author_account_id": str(AUTHOR),
                    "created_at": "2026-12-24T08:30:00+00:00",
                    "body": "A Pixel 9.",
                },
            ],
        }

    def test_it_keeps_what_is_absent_absent(self) -> None:
        ticket = _ticket(description=None, created_run_id=None)
        gone = _comment(ticket, "Thanks.", author_user_id=None)

        entry = ticket_entry(ticket, [gone])

        assert entry["description"] is None
        # Filed on the board, not from a chat turn: there is no turn to replay.
        assert entry["created_run_id"] is None
        # The account that wrote it is gone: the comment stays, nobody is invented.
        assert entry["comments"][0]["author_account_id"] is None


class TestTheReading:
    async def test_each_ticket_carries_its_own_comments_in_their_order(self) -> None:
        bug = _ticket(title="A bug")
        idea = _ticket(title="An idea", feedback_lane=FeedbackLane.IDEAS.value)
        reads = _Reads(
            [bug, idea],
            [_comment(bug, "first"), _comment(idea, "about the idea"), _comment(bug, "second")],
        )

        pulled = await pull_open_feedback(reads)  # type: ignore[arg-type]

        assert [entry["title"] for entry in pulled] == ["A bug", "An idea"]
        assert [comment["body"] for comment in pulled[0]["comments"]] == ["first", "second"]
        assert [comment["body"] for comment in pulled[1]["comments"]] == ["about the idea"]
        # ONE read for the tickets and ONE for every comment, whatever their number.
        assert reads.count == 2

    async def test_no_ticket_asks_for_no_comment(self) -> None:
        reads = _Reads([])

        assert await pull_open_feedback(reads) == []  # type: ignore[arg-type]
        assert reads.count == 1


class TestTheLineBetweenTheTwoFaces:
    def test_it_crosses_any_console_and_comes_back_whole(self) -> None:
        entries = _entries()

        line = emitted_line(entries)

        # One line of plain ASCII after the mark: no console encoding can damage it.
        assert line.startswith(MARKER)
        assert line.isascii() and "\n" not in line
        assert parse_emitted(f"{LOG_LINE}\n{line}\n{LOG_LINE}\n") == entries

    def test_no_report_is_an_answer_too(self) -> None:
        assert parse_emitted(emitted_line([])) == []

    @pytest.mark.parametrize(
        "printed",
        ["", f"{LOG_LINE}\n", f"{MARKER}not json", f'{MARKER}{{"tickets": "none"}}'],
    )
    def test_a_reading_that_said_nothing_is_never_an_empty_set(self, printed: str) -> None:
        # « The read failed » must not become « nothing was reported ».
        with pytest.raises(SystemExit):
            parse_emitted(printed)


class TestTheReadingFace:
    def test_it_prints_the_marked_line_and_nothing_of_its_own_around_it(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        entries = _entries()

        async def read() -> list[dict[str, Any]]:
            return entries

        monkeypatch.setattr(pull_feedback, "_read", read)
        _refuse_docker(monkeypatch)

        assert main(["--emit"]) == 0

        assert capsys.readouterr().out == emitted_line(entries) + "\n"

    def test_it_is_one_face_or_the_other(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            main([])
        with pytest.raises(SystemExit):
            main(["--emit", "--out", str(tmp_path / "retours.json")])


class TestTheWritingFace:
    def test_it_writes_the_tickets_and_prints_counts_never_words(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        entries = _entries()
        asked = _answer_docker(monkeypatch, stdout=f"{LOG_LINE}\n{emitted_line(entries)}\n")
        target = tmp_path / "retours.json"

        assert main(["--out", str(target)]) == 0

        # The reading face, in the development API's container unless told otherwise.
        assert asked == [
            [
                "docker",
                "exec",
                DEFAULT_CONTAINER,
                "python",
                "-m",
                "scripts.workboard.pull_feedback",
                "--emit",
            ]
        ]
        written = json.loads(target.read_text(encoding="utf-8"))
        assert written["count"] == 2
        assert written["tickets"] == entries
        assert datetime.fromisoformat(written["pulled_at"]).utcoffset() == timedelta(0)
        # Written to be READ: the words are in the file as people wrote them.
        assert "Idée : un thème sombre" in target.read_text(encoding="utf-8")
        said = capsys.readouterr().out
        # The exact count, per lane — and none of what people wrote.
        assert "2" in said and "bugs: 1" in said and "ideas: 1" in said
        assert "The reminder never rang" not in said
        assert "thème sombre" not in said

    def test_it_asks_the_container_it_is_given(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked = _answer_docker(monkeypatch, stdout=emitted_line([]) + "\n")

        assert main(["--out", str(tmp_path / "retours.json"), "--container", "lia-api"]) == 0

        assert asked[0][:3] == ["docker", "exec", "lia-api"]

    def test_it_takes_the_line_from_standard_input_and_asks_no_container(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A reading made elsewhere — another host, over SSH — piped into the writer.
        entries = _entries()
        _refuse_docker(monkeypatch)
        monkeypatch.setattr("sys.stdin", io.StringIO(f"{LOG_LINE}\n{emitted_line(entries)}\n"))
        target = tmp_path / "retours.json"

        assert main(["--out", str(target), "--stdin"]) == 0

        assert json.loads(target.read_text(encoding="utf-8"))["tickets"] == entries

    def test_it_reads_nothing_when_the_target_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _refuse_docker(monkeypatch)

        with pytest.raises(SystemExit):
            main(["--out", str(REPOSITORY_ROOT / "retours.json")])

    @pytest.mark.parametrize(
        ("stdout", "returncode"),
        [(emitted_line([]) + "\n", 1), (f"{LOG_LINE}\n", 0)],
    )
    def test_a_failed_reading_is_said_and_writes_no_file(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        stdout: str,
        returncode: int,
    ) -> None:
        _answer_docker(monkeypatch, stdout=stdout, returncode=returncode)
        target = tmp_path / "retours.json"

        with pytest.raises(SystemExit) as failure:
            main(["--out", str(target)])

        assert failure.value.code not in (0, None)
        assert not target.exists()

    @pytest.mark.parametrize(
        "cannot",
        [FileNotFoundError("docker"), subprocess.TimeoutExpired(cmd="docker", timeout=1)],
        ids=["docker is missing", "the container never answers"],
    )
    def test_a_container_that_cannot_be_asked_is_said_and_writes_no_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cannot: Exception
    ) -> None:
        def run(*_args: Any, **_kwargs: Any) -> None:
            raise cannot

        monkeypatch.setattr(subprocess, "run", run)
        target = tmp_path / "retours.json"

        with pytest.raises(SystemExit) as said:
            main(["--out", str(target)])

        assert said.value.code not in (0, None)
        assert not target.exists()

    def test_the_reading_is_given_a_bounded_time(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Without a bound a container that hangs would hold the command for ever,
        # and the « never answers » case above could not happen at all.
        bounds: list[Any] = []

        def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            bounds.append(kwargs.get("timeout"))
            return subprocess.CompletedProcess(
                command, 0, stdout=emitted_line([]) + "\n", stderr=""
            )

        monkeypatch.setattr(subprocess, "run", run)

        assert main(["--out", str(tmp_path / "retours.json")]) == 0
        assert len(bounds) == 1 and isinstance(bounds[0], int | float) and bounds[0] > 0
