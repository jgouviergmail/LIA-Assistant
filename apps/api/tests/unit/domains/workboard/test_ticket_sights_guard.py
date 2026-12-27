"""Every reader of tickets declares which sight it reads (ADR-276, 2026-12-24).

Two predicates answer « whose ticket is this »: the BOARD's, which shows an
administrator what the administration holds, and the person's OWN. A file
cannot say which one a new reader should take — it depends on whether the
reader shows a board or describes a person — so each module that reads through
either predicate declares it (``workboard/ticket_sights.py``), and this guard
holds the declaration to the imports:

- a module that reads through a predicate and is not declared is refused — the
  next surface that tells the person about « their » tickets cannot take the
  board's sight in silence;
- a declared module that no longer reads is refused (a stale entry);
- a module declared for one sight that imports the other is refused.

The walk is over the AST, function-level imports included: an import hidden in
a function is still an edge.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.domains.workboard.ticket_sights import TICKET_READERS, Sight

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"
PREDICATES = "src.domains.workboard.board_queries"
#: The predicate each sight is read through.
SIGHT_OF = {"visible_predicate": Sight.BOARD, "personal_predicate": Sight.PERSONAL}


def _module_name(path: Path) -> str:
    return ".".join(("src", *path.relative_to(SRC).with_suffix("").parts))


def _sights_read(tree: ast.AST) -> set[Sight]:
    """The sights a module reads: the predicates it imports, wherever it imports them."""
    read: set[Sight] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == PREDICATES:
            read |= {SIGHT_OF[alias.name] for alias in node.names if alias.name in SIGHT_OF}
        # `board_queries.visible_predicate(...)`: the same read under another spelling.
        elif isinstance(node, ast.Attribute) and node.attr in SIGHT_OF:
            read.add(SIGHT_OF[node.attr])
    return read


def _readers() -> dict[str, set[Sight]]:
    found: dict[str, set[Sight]] = {}
    for path in sorted(SRC.rglob("*.py")):
        module = _module_name(path)
        if module == PREDICATES:
            continue  # the predicates' own module
        read = _sights_read(ast.parse(path.read_text(encoding="utf-8")))
        if read:
            found[module] = read
    return found


READERS = _readers()


def test_the_walk_finds_the_readers_it_is_meant_to_find() -> None:
    """A guard that walks nothing guards nothing: the walk sees the board's own
    repository, a reader of both sights, and an import made inside a function."""
    assert READERS["src.domains.workboard.repository"] == {Sight.BOARD, Sight.PERSONAL}
    assert READERS["src.domains.workboard.portrait_source"] == {Sight.PERSONAL}
    assert READERS["src.domains.capabilities.service"] == {Sight.PERSONAL}


def test_every_reader_is_declared() -> None:
    undeclared = sorted(set(READERS) - set(TICKET_READERS))
    assert undeclared == [], (
        "These modules read tickets through a predicate of board_queries and declare no sight "
        f"in workboard/ticket_sights.py: {undeclared}"
    )


def test_no_declaration_outlives_its_reader() -> None:
    stale = sorted(set(TICKET_READERS) - set(READERS))
    assert stale == [], f"Declared in ticket_sights.py, but read through no predicate: {stale}"


@pytest.mark.parametrize("module", sorted(TICKET_READERS))
def test_a_reader_takes_exactly_the_sights_it_declares(module: str) -> None:
    declared = TICKET_READERS[module]
    assert READERS.get(module) == set(declared.sights), module
    assert declared.reason.strip(), f"{module}: a declaration says why"


def test_a_sight_read_by_no_predicate_would_be_noticed() -> None:
    """Both sights are produced AND read: a member nobody reads is no vocabulary."""
    read = set().union(*READERS.values())
    assert read == set(Sight)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "from src.domains.workboard.board_queries import visible_predicate\n",
            {Sight.BOARD},
        ),
        (
            "def probe():\n"
            "    from src.domains.workboard.board_queries import personal_predicate\n"
            "    return personal_predicate\n",
            {Sight.PERSONAL},
        ),
        (
            "from src.domains.workboard import board_queries\n"
            "clause = board_queries.visible_predicate\n",
            {Sight.BOARD},
        ),
        ("from src.domains.workboard.board_queries import BoardFilters\n", set()),
    ],
)
def test_the_reading_rule_on_fixtures(source: str, expected: set[Sight]) -> None:
    """The rule itself, on sources written for it: each spelling of a read is seen,
    and an import that reads no predicate is not one."""
    assert _sights_read(ast.parse(source)) == expected
