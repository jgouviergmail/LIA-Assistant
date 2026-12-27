"""A model is told the present on the person's clock, never on the server's (ADR-381).

Six places wrote ``{current_datetime}`` without the person's zone — the ReAct loop, the
initiative, every sub-loop, the relay of a contact's message, the journal's consolidation,
the reading of a confirmation's answer — while functions giving the person's hour stood
beside them. What fills that placeholder is now a clock declared here, and each call of it
names whose zone it reads: a clock nobody declared, or one called without a zone, is refused.

The guard reads the call. That the hour written is the person's is proven where the prompts
are rendered (``domains/agents/prompts/test_every_step_reads_the_persons_clock.py``).
"""

from __future__ import annotations

import ast
import inspect
from collections.abc import Iterator
from pathlib import Path
from typing import Final, NamedTuple

import pytest

from src.core import time_utils
from src.domains.agents import prompts
from src.infrastructure.llm import message_view

pytestmark = pytest.mark.unit

_SRC: Final = Path(__file__).resolve().parents[2] / "src"
_PRESENT: Final = "current_datetime"

#: What may write a prompt's present, and the argument saying whose clock it reads: its
#: position, and the names it may be given under.
CLOCKS: Final[dict[str, tuple[int, frozenset[str]]]] = {
    # Two namesakes: the prompts' (with the ISO instant a tool needs) and the core's.
    "get_current_datetime_context": (0, frozenset({"user_timezone", "timezone_str"})),
    "present_label": (0, frozenset({"zone"})),
    "now_in_timezone": (0, frozenset({"user_timezone"})),
    "format_datetime_for_display": (1, frozenset({"user_timezone"})),
    # These find the zone in what they are handed.
    "message_clock": (0, frozenset({"context"})),
    "_person_clock": (0, frozenset({"runtime"})),
    "_resolve_prompt_datetime": (1, frozenset({"user_timezone"})),
}

type _Scope = ast.FunctionDef | ast.AsyncFunctionDef | ast.Module


class _Site(NamedTuple):
    """One place that says the present to a model."""

    line: int
    value: ast.expr
    scope: _Scope


def _called(call: ast.Call) -> str:
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")


def _own_nodes(scope: _Scope) -> Iterator[ast.AST]:
    """The scope's nodes, without those of the functions defined inside it."""
    waiting: list[ast.AST] = list(ast.iter_child_nodes(scope))
    while waiting:
        node = waiting.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            waiting.extend(ast.iter_child_nodes(node))


def _names(target: ast.expr) -> set[str]:
    return {node.id for node in ast.walk(target) if isinstance(node, ast.Name)}


def _is_present_key(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and node.value == _PRESENT


def _values_given(node: ast.AST) -> Iterator[ast.expr]:
    """What this node gives as the present, in any of the ways a prompt receives it."""
    if isinstance(node, ast.keyword) and node.arg == _PRESENT:
        yield node.value
    elif isinstance(node, ast.Dict):
        yield from (v for k, v in zip(node.keys, node.values, strict=True) if _is_present_key(k))
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            keyed = isinstance(target, ast.Subscript) and _is_present_key(target.slice)
            if keyed or (not isinstance(target, ast.Subscript) and _PRESENT in _names(target)):
                yield node.value
    elif isinstance(node, ast.Call) and _called(node) == "replace" and len(node.args) == 2:
        old = node.args[0]
        if isinstance(old, ast.Constant) and old.value == f"{{{_PRESENT}}}":
            yield node.args[1]


def _sites(tree: ast.Module) -> list[_Site]:
    functions = (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef))
    return [
        _Site(value.lineno, value, scope)
        for scope in (tree, *functions)
        for node in _own_nodes(scope)
        for value in _values_given(node)
    ]


def _is_utc(zone: ast.expr) -> bool:
    named = getattr(zone, "id", None) or getattr(zone, "attr", None) or getattr(zone, "value", None)
    return isinstance(named, str) and named.upper() == "UTC"


def _reads_a_persons_clock(value: ast.expr) -> bool:
    """A declared clock, told whose, its result perhaps formatted (``….isoformat()``)."""
    while isinstance(value, ast.Call) and _called(value) not in CLOCKS:
        if not isinstance(value.func, ast.Attribute):
            return False
        value = value.func.value
    if not isinstance(value, ast.Call):
        return False
    position, names = CLOCKS[_called(value)]
    given = next((k.value for k in value.keywords if k.arg in names), None)
    if given is None and len(value.args) > position:
        given = value.args[position]
    return given is not None and not _is_utc(given)


def _is_told_by_a_clock(site: _Site) -> bool:
    """The value is a clock's, or a name standing for one: assigned here, or handed in."""
    value = site.value
    if isinstance(value, ast.Attribute):
        return value.attr == _PRESENT  # ``request.current_datetime``: its writer is a site
    if not isinstance(value, ast.Name):
        return _reads_a_persons_clock(value)
    written = [
        node.value
        for node in _own_nodes(site.scope)
        if isinstance(node, ast.Assign) and any(value.id in _names(t) for t in node.targets)
    ]
    if written:
        return all(_reads_a_persons_clock(one) for one in written)
    # A parameter called otherwise would hide its writer from this guard.
    return value.id == _PRESENT and not isinstance(site.scope, ast.Module)


def _refused(source: str) -> list[int]:
    return [site.line for site in _sites(ast.parse(source)) if not _is_told_by_a_clock(site)]


def test_every_prompt_is_told_the_persons_present() -> None:
    offenders: list[str] = []
    speaking: set[str] = set()
    for path in sorted(_SRC.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if _PRESENT not in source:
            continue
        name = path.relative_to(_SRC).as_posix()
        if _sites(ast.parse(source)):
            speaking.add(name)
        offenders.extend(f"{name}:{line}" for line in _refused(source))

    assert not offenders, (
        "A model is told the present here without the person's zone; write it with a clock "
        f"declared in CLOCKS and hand it their zone: {offenders}"
    )
    # A scan that finds nobody would accept everything.
    assert {
        "domains/agents/nodes/react_prompt.py",
        "domains/agents/nodes/initiative_node.py",
        "domains/agents/tools/react_runner.py",
        "domains/agents/services/hitl_classifier.py",
        "domains/journals/consolidation_service.py",
        "infrastructure/scheduler/peer_message_delivery.py",
    } <= speaking


@pytest.mark.parametrize(
    "body",
    [
        'render(current_datetime=datetime.now(UTC).strftime("%H:%M"))',
        "render(current_datetime=get_prompt_datetime_formatted())",
        "render(current_datetime=get_current_datetime_context())",
        "render(current_datetime=get_current_datetime_context(language=lang))",
        "render(current_datetime=present_label(UTC))",
        'render(current_datetime=get_current_datetime_context("UTC", lang))',
        "render(current_datetime=format_datetime_for_display(now))",
        "render(current_datetime=now_in_timezone().isoformat())",
        "said = datetime.now(UTC).isoformat()\n    render(current_datetime=said)",
        'values = {"current_datetime": now_utc().isoformat()}',
        'values["current_datetime"] = now_utc().isoformat()',
        'text.replace("{current_datetime}", now_utc().isoformat())',
        "render(current_datetime=stamp)",
    ],
)
def test_a_present_without_the_persons_zone_is_refused(body: str) -> None:
    assert _refused(f"def step(text, lang, now, stamp):\n    {body}\n")


@pytest.mark.parametrize(
    "body",
    [
        "render(current_datetime=get_current_datetime_context(user_timezone, lang))",
        "render(current_datetime=get_current_datetime_context(timezone_str=tz))",
        "render(current_datetime=present_label(zone, now))",
        "render(current_datetime=now_in_timezone(ctx.user_timezone).isoformat())",
        "render(current_datetime=format_datetime_for_display(now, tz, lang))",
        "said, name = message_clock(context)\n    render(current_datetime=said)",
        "render(current_datetime=current_datetime)",
        "render(current_datetime=request.current_datetime)",
    ],
)
def test_the_persons_present_passes(body: str) -> None:
    source = f"def step(current_datetime, zone, tz, lang, now, ctx):\n    {body}\n"
    assert _sites(ast.parse(source))
    assert not _refused(source)


@pytest.mark.parametrize(
    "clock",
    [
        prompts.get_current_datetime_context,
        time_utils.get_current_datetime_context,
        message_view.present_label,
    ],
)
def test_a_prompts_clock_has_no_zone_of_its_own(clock: object) -> None:
    """Forgetting whose hour it is must fail, not read somebody else's."""
    zone = next(iter(inspect.signature(clock).parameters.values()))  # type: ignore[arg-type]
    assert zone.default is inspect.Parameter.empty
