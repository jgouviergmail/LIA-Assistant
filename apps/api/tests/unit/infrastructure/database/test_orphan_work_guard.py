"""A death is judged at one door, and every kind of orphaned work is counted (ADR-378 amendment 2026-12-04).

``worker_liveness.dead_boots`` attests a boot's death only while the asking worker's own
life is attested and settled, and only switched on. A module that read a boot's lock
directly to decide it was dead would skip all three, so ``boot_holds_its_lock`` is called
outside its door only where a claim is CREATED, to attest its creator — the declared
list below, held equal to the code in both directions.

``OrphanWork`` labels one counter, exported at zero for every member: a member nothing
counts would be a kind of work the alert can never name, so each member reaches
``note_orphan_work_recovered`` somewhere.
"""

from __future__ import annotations

import ast

import pytest

from src.core.orphan_work import OrphanWork
from tests._repo_paths import find_apps_api_root

pytestmark = pytest.mark.unit

SRC = find_apps_api_root() / "src"
DOOR = SRC / "infrastructure" / "database" / "worker_liveness.py"

#: Where a claim is created, and the server attests its creator in the same transaction.
CLAIM_ATTESTERS = frozenset(
    {
        "domains/attachments/file_repository.py",
        "domains/conversations/execution_repository.py",
        "domains/conversations/reservation_repository.py",
        "domains/devops/repository.py",
        "domains/focus/attempts.py",
        "domains/lia_mailbox/repository.py",
        "domains/rag_spaces/file_repository.py",
        "domains/resident/repository.py",
        "domains/training/executions.py",
        "domains/users/file_writers.py",
    }
)


def _called(tree: ast.AST, name: str) -> list[ast.Call]:
    """Every call of ``name``, bare or as an attribute."""
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == name)
            or (isinstance(node.func, ast.Attribute) and node.func.attr == name)
        )
    ]


def _modules_calling(name: str) -> set[str]:
    return {
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if path != DOOR and _called(ast.parse(path.read_text(encoding="utf-8")), name)
    }


def counted_kinds(source: str) -> set[str]:
    """The ``OrphanWork`` members ``source`` counts through the one door."""
    return {
        argument.attr
        for call in _called(ast.parse(source), "note_orphan_work_recovered")
        for argument in call.args[:1]
        if isinstance(argument, ast.Attribute)
        and isinstance(argument.value, ast.Name)
        and argument.value.id == "OrphanWork"
    }


def test_only_claim_creators_read_a_boot_lock_outside_the_door() -> None:
    assert _modules_calling("boot_holds_its_lock") == CLAIM_ATTESTERS


def test_every_kind_of_orphaned_work_is_counted() -> None:
    counted: set[str] = set()
    for path in SRC.rglob("*.py"):
        counted |= counted_kinds(path.read_text(encoding="utf-8"))
    assert counted == {member.name for member in OrphanWork}


def test_the_guard_reads_a_counted_kind_and_nothing_else() -> None:
    source = (
        "note_orphan_work_recovered(OrphanWork.TRAINING, count=1)\n"
        "note_orphan_work_recovered(kind)\n"
        "other(OrphanWork.LIVE_SESSION)\n"
    )
    assert counted_kinds(source) == {"TRAINING"}


def test_the_guard_finds_a_direct_reading() -> None:
    sneaky = "async def judge(db, boot):\n    return not await boot_holds_its_lock(db, boot)\n"
    assert _called(ast.parse(sneaky), "boot_holds_its_lock")
