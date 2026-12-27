"""A search of the person's documents states its coverage, and one module writes its words.

Measured in production on 2026-12-23: a page asked on « every line of every invoice » was
built on six to nine excerpts of thirteen documents, and nothing told the loop that what
it held was a sample. A search now says what its passages cover of what matched and of what
their spaces hold (``rag_spaces/coverage.py``), in the block a message is given and in the
documents tool alike.

Behavioural tests hold what a search states (``test_retrieval_coverage.py``). This guard
holds the two ways a result could come to say nothing, or to say two things, by reading
the calls of ``src``:

- a retrieved context is BUILT by the search itself and CUT to its budget there alone: a
  cut context states no coverage until its search counts it again on what it serves, so a
  context built or cut anywhere else would reach a model as passages with no coverage;
- the coverage is put into WORDS by one module, read by the context's own two renderings
  (the block, the tool's header): a second wording, or a second reader of the labels,
  would say two different things of the same search.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"
CONTEXT = "RAGContext"
CUT = "truncate_to_token_budget"
WORDINGS = frozenset({"coverage_statement", "statement_lines", "place_lines"})
WORDS_MODULE = "src.domains.rag_spaces.coverage"
LABELS_FILE = "rag_context_format"

#: The search: the one place that builds a retrieved context, cuts it, then counts it.
THE_SEARCH = "domains/rag_spaces/retrieval.py"
#: The context: the one reader of the labels and of the module that words a coverage.
THE_CONTEXT = "domains/rag_spaces/retrieved_context.py"


def _called(node: ast.Call) -> str | None:
    """The name a call is made by: a function's, or the attribute's of a method."""
    callee = node.func
    return callee.attr if isinstance(callee, ast.Attribute) else getattr(callee, "id", None)


def _context_names(tree: ast.AST) -> set[str]:
    """The names a module builds a retrieved context by: its own, and each import alias."""
    names = {CONTEXT}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names |= {alias.asname or alias.name for alias in node.names if alias.name == CONTEXT}
    return names


def builds(source: str) -> list[int]:
    """The lines where a module builds a retrieved context."""
    tree = ast.parse(source)
    names = _context_names(tree)
    return sorted(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _called(node) in names
    )


def cuts(source: str) -> list[int]:
    """The lines where a module cuts a retrieved context to a budget."""
    return sorted(
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and _called(node) == CUT
    )


def _takes_the_wording(node: ast.AST) -> bool:
    """Whether an import takes a wording function of the coverage module, or the module
    whole (its wording functions are then reachable under a name no reader can follow)."""
    if isinstance(node, ast.Import):
        return any(alias.name == WORDS_MODULE for alias in node.names)
    if not isinstance(node, ast.ImportFrom):
        return False
    if node.module == WORDS_MODULE:
        return any(alias.name in WORDINGS or alias.name == "*" for alias in node.names)
    package, _, module = WORDS_MODULE.rpartition(".")
    return node.module == package and any(alias.name == module for alias in node.names)


def _reads_the_labels(node: ast.AST) -> bool:
    """Whether a call is handed the name of the labels file."""
    return isinstance(node, ast.Call) and any(
        isinstance(argument, ast.Constant) and argument.value == LABELS_FILE
        for argument in (*node.args, *(keyword.value for keyword in node.keywords))
    )


def words(source: str) -> list[int]:
    """The lines where a module takes what puts a coverage into words: a wording function
    of the coverage module, that module whole, or the labels file itself."""
    return sorted(
        node.lineno  # type: ignore[attr-defined]
        for node in ast.walk(ast.parse(source))
        if _takes_the_wording(node) or _reads_the_labels(node)
    )


def _census(reader: Callable[[str], list[int]], *needles: str) -> dict[str, list[int]]:
    """What a reader finds in each module of ``src`` whose text holds one of some words.

    A module that writes none of them cannot hold what the reader looks for: it is not
    parsed (the whole of ``src`` parsed three times is most of a minute).
    """
    found: dict[str, list[int]] = {}
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        lines = reader(text) if any(needle in text for needle in needles) else []
        if lines:
            found[path.relative_to(SRC).as_posix()] = lines
    return found


class TestTheReaders:
    """Each reader sees the fault it is there for, on a module that commits it."""

    def test_a_context_built_under_another_name_is_found(self) -> None:
        source = (
            "from src.domains.rag_spaces.retrieved_context import RAGContext as Found\n"
            "def f(chunks):\n"
            "    return Found(chunks=chunks)\n"
        )
        assert builds(source) == [3]

    def test_a_context_built_through_its_module_is_found(self) -> None:
        assert builds("def f():\n    return retrieved_context.RAGContext(chunks=[])\n") == [2]

    def test_a_module_that_only_names_the_type_builds_nothing(self) -> None:
        source = (
            "from src.domains.rag_spaces.retrieved_context import RAGContext\n"
            "def f(found: RAGContext | None) -> str:\n"
            "    return found.to_prompt_context() if found else ''\n"
        )
        assert builds(source) == []

    def test_a_cut_is_found_wherever_it_is_called(self) -> None:
        source = "def f(found):\n    return found.truncate_to_token_budget(500)\n"
        assert cuts(source) == [2]

    def test_the_definition_of_the_cut_is_no_call(self) -> None:
        source = "class C:\n    def truncate_to_token_budget(self, n):\n        return self\n"
        assert cuts(source) == []

    def test_a_wording_function_imported_under_another_name_is_found(self) -> None:
        source = "from src.domains.rag_spaces.coverage import coverage_statement as said\n"
        assert words(source) == [1]

    def test_the_facts_of_a_coverage_are_no_wording(self) -> None:
        # The documents tool carries a coverage's COUNTS in its data: numbers, not words.
        source = "from src.domains.rag_spaces.coverage import CoveredPassage, SearchCoverage\n"
        assert words(source) == []

    @pytest.mark.parametrize(
        "source",
        [
            "from src.domains.rag_spaces import coverage\n",
            "import src.domains.rag_spaces.coverage\n",
            "from src.domains.rag_spaces.coverage import *\n",
        ],
    )
    def test_the_coverage_module_taken_whole_is_found(self, source: str) -> None:
        # Its wording functions would then be called under a name no reader can follow.
        assert words(source) == [1]

    def test_a_second_reader_of_the_labels_is_found(self) -> None:
        source = "def f():\n    return parse(read_prompt_file('rag_context_format'), 2)\n"
        assert words(source) == [2]

    def test_naming_the_labels_file_in_a_declaration_reads_nothing(self) -> None:
        source = "PromptName = Literal['rag_context_format', 'response']\n"
        assert words(source) == []


def test_the_search_alone_builds_a_retrieved_context() -> None:
    found = _census(builds, CONTEXT)

    assert sorted(found) == [THE_SEARCH], (
        f"{sorted(set(found) - {THE_SEARCH})} build a retrieved context: only the search "
        "counts what its passages cover, so a context built elsewhere reaches a model "
        "with passages and no coverage. Go through retrieve_rag_context."
    )


def test_the_search_alone_cuts_a_context_to_its_budget() -> None:
    found = _census(cuts, CUT)

    assert sorted(found) == [THE_SEARCH], (
        f"{sorted(set(found) - {THE_SEARCH})} cut a retrieved context: a cut context states "
        "no coverage until its search counts it again. Ask the search for the budget "
        "(max_context_tokens) instead."
    )


def test_the_context_alone_reads_what_words_a_coverage() -> None:
    found = _census(words, "rag_spaces", LABELS_FILE)

    assert sorted(found) == [THE_CONTEXT], (
        f"{sorted(set(found) - {THE_CONTEXT})} take a wording of the coverage or its labels: "
        "a second rendering would say something else of the same search. Read "
        "RAGContext.to_prompt_context() or RAGContext.coverage_statement()."
    )
