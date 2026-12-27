"""Only the documents a message is given on its own declare themselves unasked.

``retrieve_rag_context(unasked=True)`` lets a reranking leave an admitted passage out: the
one case where a JEV verdict removes a result (ADR-325). A search a turn or a person asks for has
no second chance when that verdict is wrong — measured 2026-12-23 in production, 2 of the
17 searches the turns asked for through the documents tool served no passage. The owner's
rule that day: the floor stays for the context added unasked, and for nothing else.

A behavioural test holds the caller that declares (``test_response_context.py``); this
guard holds every other one, present or to come, by reading the calls of ``src``: a call
of the search is recognised under whatever name the module imported it.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"
SEARCH = "retrieve_rag_context"
KEYWORD = "unasked"

#: Each module that may declare a search unasked, with what makes it one.
UNASKED_CONTEXTS: dict[str, str] = {
    "domains/agents/services/response_context.py": (
        "the documents a message is given on its own (fetch_user_rag_context, read by the "
        "response bundle and by the ReAct setup): the message asked for none of them"
    ),
}


def _search_names(tree: ast.AST) -> set[str]:
    """The names a module calls the search by: its own, and each alias it imports it under."""
    names = {SEARCH}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names |= {alias.asname or alias.name for alias in node.names if alias.name == SEARCH}
    return names


def declarations(source: str) -> list[tuple[int, bool]]:
    """Each call of the search that passes the keyword: its line, and whether it passes
    the constant True (a computed value would declare what no reader of the call can see).

    A call spreading a mapping (``**options``) may hold the keyword unseen: it reads as a
    declaration that is not the constant. The keyword cannot come by position (the search
    takes it by name alone, ``test_the_declaration_can_only_be_named``).
    """
    tree = ast.parse(source)
    names = _search_names(tree)
    found: list[tuple[int, bool]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        called = callee.attr if isinstance(callee, ast.Attribute) else getattr(callee, "id", None)
        if called not in names:
            continue
        for keyword in node.keywords:
            if keyword.arg is None:
                found.append((node.lineno, False))
            elif keyword.arg == KEYWORD:
                value = keyword.value
                found.append((node.lineno, isinstance(value, ast.Constant) and value.value is True))
    return found


def _declaring_modules() -> dict[str, list[tuple[int, bool]]]:
    declared: dict[str, list[tuple[int, bool]]] = {}
    for path in sorted(SRC.rglob("*.py")):
        found = declarations(path.read_text(encoding="utf-8"))
        if found:
            declared[path.relative_to(SRC).as_posix()] = found
    return declared


class TestTheReader:
    """The guard reads calls of the search, under whatever name a module uses for it."""

    def test_a_declaring_call_is_found_under_the_name_it_was_imported_as(self) -> None:
        source = (
            "async def f():\n"
            "    from src.domains.rag_spaces.retrieval import retrieve_rag_context as _search\n"
            "    await _search(user, query, unasked=True)\n"
        )
        assert declarations(source) == [(3, True)]

    def test_a_declaring_call_is_found_through_its_module(self) -> None:
        source = "async def f():\n    await retrieval.retrieve_rag_context(u, q, unasked=True)\n"
        assert declarations(source) == [(2, True)]

    def test_a_computed_declaration_is_not_the_constant(self) -> None:
        source = "async def f(flag):\n    await retrieve_rag_context(u, q, unasked=flag)\n"
        assert declarations(source) == [(2, False)]

    def test_a_search_that_says_nothing_declares_nothing(self) -> None:
        source = "async def f():\n    await retrieve_rag_context(u, q, limit=5)\n"
        assert declarations(source) == []

    def test_another_function_s_keyword_of_the_same_name_is_not_a_search(self) -> None:
        """A tasks helper has a keyword of this name: it searches no document."""
        source = "def f():\n    _refuse_an_absence(found, unasked=error)\n"
        assert declarations(source) == []

    def test_a_search_that_spreads_a_mapping_may_declare_what_nobody_can_read(self) -> None:
        """``**options`` could hold the keyword: the call says nothing a reader can check."""
        source = "async def f(options):\n    await retrieve_rag_context(u, q, **options)\n"
        assert declarations(source) == [(2, False)]


def test_the_declaration_can_only_be_named() -> None:
    """Passed by position it would declare a search unasked under no name, and this guard,
    which reads names, would see a search that says nothing."""
    from src.domains.rag_spaces.retrieval import retrieve_rag_context

    parameter = inspect.signature(retrieve_rag_context).parameters[KEYWORD]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY


def test_only_the_declared_contexts_say_a_search_is_unasked() -> None:
    declared = _declaring_modules()
    undeclared = sorted(set(declared) - set(UNASKED_CONTEXTS))
    assert not undeclared, (
        f"{undeclared} declare a search unasked: a reranking would then leave passages out "
        "of a search somebody asked for, with no second chance. Remove the keyword, or, if "
        "nobody asked for these passages, add the module to UNASKED_CONTEXTS with what "
        "makes it so (ADR-325 amendment 2026-12-23)."
    )
    stale = sorted(set(UNASKED_CONTEXTS) - set(declared))
    assert not stale, f"{stale} no longer declare anything: remove them from UNASKED_CONTEXTS"


def test_a_declaration_is_the_constant_never_a_computed_value() -> None:
    computed = {
        module: [line for line, constant in found if not constant]
        for module, found in _declaring_modules().items()
    }
    assert not {
        module: lines for module, lines in computed.items() if lines
    }, "a search is unasked by what its caller IS, said with the constant True"
