"""The command that writes the next catalogue correction (ADR-244).

The correction is the same code at every refresh of the registries: the command copies the newest
one on disk under an identity of its own. What must hold is that the copy runs the very statements
the last one ran, that it joins the chain as its single head, and that a snapshot already applied
writes nothing.
"""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory

from scripts.llm_catalogue import write_correction
from scripts.llm_catalogue.write_correction import (
    VERSIONS,
    last_correction,
    next_correction,
    write_next,
    written_at,
)
from src.infrastructure.llm.catalogue.snapshot_loader import snapshot_generated_at
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REVISION = "0123456789ab"
PARENT = "ba9876543210"
NOW = datetime(2027, 1, 25, 6, 10, tzinfo=UTC)


def _assigned(text: str) -> dict[str, object]:
    """The literals a revision assigns to its identity."""
    return {
        node.target.id: ast.literal_eval(node.value)
        for node in ast.parse(text).body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value
    }


def _statements(text: str) -> list[str]:
    """What a revision runs: everything but its docstring and its identity."""
    body = ast.parse(text).body[1:]
    return [ast.dump(node) for node in body if not isinstance(node, ast.AnnAssign)]


def _a_correction(revision: str, parent: str, day: str) -> str:
    """The newest correction on disk, under another identity."""
    return next_correction(
        last_correction(VERSIONS).read_text(encoding="utf-8"),
        revision=revision,
        parent=parent,
        now=datetime.fromisoformat(f"{day}T22:00:00+00:00"),
        refreshed_on=date.fromisoformat(day),
    )


def test_the_next_correction_runs_what_the_last_one_ran_under_its_own_identity() -> None:
    last = last_correction(VERSIONS).read_text(encoding="utf-8")

    text = next_correction(
        last, revision=REVISION, parent=PARENT, now=NOW, refreshed_on=date(2027, 1, 24)
    )

    assert _statements(text) == _statements(last)
    assert _assigned(text)["revision"] == REVISION
    assert _assigned(text)["down_revision"] == PARENT
    said = ast.get_docstring(ast.parse(text)) or ""
    assert f"Revision ID: {REVISION}\nRevises: {PARENT}\nCreate Date: 2027-01-25 06:10:00" in said
    assert "refreshed on 2027-01-24" in said


def test_the_next_correction_says_nothing_of_the_last_one_s_identity() -> None:
    last = last_correction(VERSIONS).read_text(encoding="utf-8")
    former = _assigned(last)

    text = next_correction(last, revision=REVISION, parent=PARENT, now=NOW, refreshed_on=NOW.date())

    assert str(former["revision"]) not in text
    assert str(former["down_revision"]) not in text
    assert f"{written_at(last):%Y-%m-%d}" not in text


@pytest.mark.parametrize("times", [0, 2])
@pytest.mark.parametrize("said", ["Revises: ", "refreshed on ", "revision: str = "])
def test_a_correction_whose_shape_changed_is_refused_never_half_copied(
    said: str, times: int
) -> None:
    lines = last_correction(VERSIONS).read_text(encoding="utf-8").splitlines(keepends=True)
    (place,) = [index for index, line in enumerate(lines) if said in line]

    with pytest.raises(ValueError, match=f"exactly once, it holds it {times} times"):
        next_correction(
            "".join([*lines[:place], *[lines[place]] * times, *lines[place + 1 :]]),
            revision=REVISION,
            parent=PARENT,
            now=NOW,
            refreshed_on=NOW.date(),
        )


def test_the_last_correction_is_found_by_what_it_does(tmp_path: Path) -> None:
    """And by the moment it states: a revision's file may be named without its date."""
    older = tmp_path / "2027_01_02_0800-aaaaaaaaaaaa_a_correction.py"
    newer = tmp_path / "0bbbbbbbbbbb_named_by_somebody_else.py"
    older.write_text(_a_correction("aaaaaaaaaaaa", PARENT, "2027-01-02"), encoding="utf-8")
    newer.write_text(_a_correction("bbbbbbbbbbbb", PARENT, "2027-02-02"), encoding="utf-8")
    other = tmp_path / "2027_03_02_0800-cccccccccccc_a_catalogue_correction_of_two_rows.py"
    other.write_text("def upgrade() -> None: ...\n", encoding="utf-8")

    assert last_correction(tmp_path) == newer


def test_the_command_reads_the_vendored_snapshot_and_nothing_of_the_application() -> None:
    """A checkout with no configuration writes it too: importing ``src`` asks for the secrets."""
    tree = ast.parse(Path(write_correction.__file__).read_text(encoding="utf-8"))
    imported = {
        name
        for node in ast.walk(tree)
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        )
    }

    assert not {name for name in imported if name.split(".")[0] == "src"}
    assert write_correction.snapshot_fetched_at() == snapshot_generated_at()


def _a_chain(directory: Path, *revisions: tuple[str, str | None]) -> Path:
    """A directory holding these revisions, each with the parent it names."""
    repo_root_or_skip()
    for position, (revision, parent) in enumerate(revisions):
        text = f"revision = {revision!r}\ndown_revision = {parent!r}\n"
        (directory / f"{position}.py").write_text(text, encoding="utf-8")
    return directory


def test_the_next_correction_follows_the_chain_s_single_head(tmp_path: Path) -> None:
    chain = _a_chain(tmp_path, ("aaa", None), ("bbb", "aaa"))

    assert write_correction.chain_head(chain) == "bbb"


@pytest.mark.parametrize(
    ("revisions", "said"),
    [
        ([], "none"),
        ([("aaa", None), ("bbb", None)], "aaa, bbb"),
        ([("aaa", None), ("aaa", None)], "duplicate revision id: aaa"),
    ],
)
def test_a_chain_without_one_readable_head_is_refused(
    tmp_path: Path, revisions: list[tuple[str, str | None]], said: str
) -> None:
    with pytest.raises(LookupError, match=said):
        write_correction.chain_head(_a_chain(tmp_path, *revisions))


def test_a_directory_with_no_correction_is_said(tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="no catalogue correction"):
        last_correction(tmp_path)


@pytest.mark.parametrize("ahead", [timedelta(0), timedelta(minutes=1)])
def test_a_snapshot_the_last_correction_applies_writes_nothing(
    tmp_path: Path, ahead: timedelta
) -> None:
    last = tmp_path / "2027_01_02_2200-aaaaaaaaaaaa_a_correction.py"
    last.write_text(_a_correction("aaaaaaaaaaaa", PARENT, "2027-01-02"), encoding="utf-8")
    fetched_at = written_at(last.read_text(encoding="utf-8")) - ahead

    assert write_next(tmp_path, parent="aaaaaaaaaaaa", fetched_at=fetched_at, now=NOW) is None
    assert list(tmp_path.iterdir()) == [last]


def test_a_refreshed_snapshot_is_written_as_the_single_head_of_the_chain(tmp_path: Path) -> None:
    versions = tmp_path / "versions"
    versions.mkdir()
    first = "revision = 'aaaaaaaaaaaa'\ndown_revision = None\n"
    (versions / "2026_01_01_0000-aaaaaaaaaaaa_first.py").write_text(first, encoding="utf-8")
    last = versions / "2027_01_02_2200-bbbbbbbbbbbb_a_correction.py"
    last.write_text(_a_correction("bbbbbbbbbbbb", "aaaaaaaaaaaa", "2027-01-02"), encoding="utf-8")
    fetched_at = datetime(2027, 1, 24, 23, 30, tzinfo=UTC)

    written = write_next(versions, parent="bbbbbbbbbbbb", fetched_at=fetched_at, now=NOW)

    assert written is not None
    head = ScriptDirectory(str(tmp_path)).get_current_head()
    assert head == _assigned(written.read_text(encoding="utf-8"))["revision"]
    assert head not in {"aaaaaaaaaaaa", "bbbbbbbbbbbb"}
    # The repository's own naming (``alembic.ini``, ``file_template``): files read in their order.
    assert written.name.startswith(f"2027_01_25_0610-{head}_")
    assert "refreshed on 2027-01-24" in written.read_text(encoding="utf-8")
    assert last_correction(versions) == written
    # The same command run twice: the snapshot is applied, nothing more is written.
    assert write_next(versions, parent=str(head), fetched_at=fetched_at, now=NOW) is None
