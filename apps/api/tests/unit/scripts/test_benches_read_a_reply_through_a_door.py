"""A bench reads a model's reply through a door, like the code it measures (ADR-285).

A provider says how its reply ended beside the reply: finished, cut, declined. A measurement
that reads ``response.content`` by hand files a declined or a cut answer as an answer, and its
figure then describes what production no longer does (2026-12-22: the loop's benches were
aligned with the door, eight others kept reading by hand). So a bench hands the reply whole
to a door (``answer_text``, ``scripts.llm_families.not_kept``) and reads the words from it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
#: How a bench asks a model, or a chain that ends on one.
_ASKS = frozenset({"ainvoke", "invoke"})
#: The words of a reply, read without its verdict.
_WORDS = frozenset({"content", "text", "content_blocks"})

#: A bench that still reads by hand, with the reason it is left as it is.
_DECLARED: dict[str, str] = {
    "measure_extraction_selectivity.py": (
        "held by a change in progress on memory admission (2026-12-22): to align when it lands"
    ),
    "measure_journal_themes.py": (
        "held by a change in progress on the journal's consolidation (2026-12-22): to align "
        "when it lands"
    ),
}


def _asks(value: ast.expr | None) -> bool:
    call = value.value if isinstance(value, ast.Await) else value
    return (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr in _ASKS
    )


def _replies(function: ast.AST) -> set[str]:
    """The names a function binds to what a model answered."""
    names: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and _asks(node.value):
            names |= {target.id for target in node.targets if isinstance(target, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and _asks(node.value):
            if isinstance(node.target, ast.Name):
                names.add(node.target.id)
    return names


def hand_reads(source: str) -> list[str]:
    """``function: reply.words`` for every reply whose words a function reads itself.

    Args:
        source: A module's text.

    Returns:
        The readings, sorted; a reply handed whole to another function is not one.
    """
    found: set[str] = set()
    functions = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]
    for function in functions:
        replies = _replies(function)
        for node in ast.walk(function):
            match node:
                case ast.Attribute(value=ast.Name(id=name), attr=words) if (
                    name in replies and words in _WORDS
                ):
                    found.add(f"{function.name}: {name}.{words}")
                case ast.Call(
                    func=ast.Name(id="getattr"),
                    args=[ast.Name(id=name), ast.Constant(value=str(words)), *_],
                ) if (
                    name in replies and words in _WORDS
                ):
                    found.add(f"{function.name}: getattr({name}, {words!r})")
    return sorted(found)


_BENCHES = {
    path.relative_to(_SCRIPTS).as_posix(): path.read_text(encoding="utf-8")
    for path in sorted(_SCRIPTS.rglob("*.py"))
}


def test_a_reading_by_hand_is_seen() -> None:
    """The guard sees what it guards: three spellings of the same reading, and no other."""
    source = (
        "async def one(llm, messages):\n"
        "    response = await llm.ainvoke(messages)\n"
        "    return coerce_content_to_text(response.content)\n"
        "\n"
        "async def two(llm, prompt):\n"
        "    answer = await llm.ainvoke(prompt)\n"
        '    return getattr(answer, "text", None) or str(answer.content)\n'
        "\n"
        "async def through_the_door(llm, messages):\n"
        "    response = await llm.ainvoke(messages)\n"
        "    sizes = [len(str(message.content)) for message in messages]\n"
        "    return answered_text(response), price_response(response, 'm'), sizes\n"
        "\n"
        "async def a_graph(app, state):\n"
        "    final = await app.ainvoke(state)\n"
        '    return final["messages"][-1]\n'
    )

    assert hand_reads(source) == [
        "one: response.content",
        "two: answer.content",
        "two: getattr(answer, 'text')",
    ]


def test_the_benches_that_ask_a_model_are_read() -> None:
    """An empty walk would guard nothing."""
    asking = [name for name, text in _BENCHES.items() if ".ainvoke(" in text]

    assert len(asking) >= 10


def test_no_bench_reads_a_reply_by_hand() -> None:
    found = {name: reads for name, text in _BENCHES.items() if (reads := hand_reads(text))}
    undeclared = {name: reads for name, reads in found.items() if Path(name).name not in _DECLARED}
    stale = sorted(set(_DECLARED) - {Path(name).name for name in found})

    assert undeclared == {}, (
        "Hand the reply to a door (answer_text.answered_text, llm_families.not_kept) and read "
        f"its words from it: {undeclared}"
    )
    assert stale == [], f"declared for nothing: {stale}"
