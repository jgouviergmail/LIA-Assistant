"""Every schema the structured-output door is given is an ``OutputSchema`` (ADR-306, 2026-11-24).

A provider compiling the schema into a grammar refuses it past limits it only partly publishes,
and any slot may be set to such a provider: the cure is at the schema's source — sent fixed-shape,
read leniently (``infrastructure/llm/output_schema.py``). This guard finds every schema reaching
the door, through the functions that relay one (found by the AST, a relay of a relay included),
the sites that choose one at run time and the callable objects that carry one (both DECLARED
below: what a file cannot say lives in a table the guard holds complete), and holds each one to
the base. ``LEGACY`` is the shrink-only list of schemas not yet migrated (emptied by LS-2).
"""

from __future__ import annotations

import ast
import importlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pytest
from pydantic import BaseModel

from src.infrastructure.llm.output_schema import OutputSchema

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[2] / "src"
#: The door's own module: its examples and helpers are the door, not callers.
_DOOR_MODULES = frozenset({"infrastructure/llm/structured_output.py"})
#: The door, and the position of its schema argument.
_DOORS: dict[str, int] = {"get_structured_output": 2, "get_structured_output_with_retry": 2}

#: A schema chosen at run time: the site, and every schema it can be (``module:Name``, a
#: mapping's values when the name is a dict).
DYNAMIC_SITES: dict[str, tuple[str, ...]] = {
    "domains/document_generation/service.py": (
        "src.domains.document_generation.schemas:SCHEMA_BY_DOC_TYPE",
    ),
    "domains/writing/assist_model.py": (
        "src.domains.writing.assist_model:ModelSummary",
        "src.domains.writing.assist_model:WordPassageProposal",
        "src.domains.writing.assist_model:ModelProposal",
    ),
    # A transcription answers in a schema BUILT from the set's record type: text fields
    # on the base every built schema inherits (its own tests hold the built shape).
    "domains/rag_spaces/datasets/transcription.py": (
        "src.domains.rag_spaces.datasets.record_type:TranscriptAnswer",
    ),
    # The initiative asks its suggestion's provider category only in a turn in which some
    # category is unserved (ADR-062 amendment 2026-12-26 (b)).
    "domains/agents/nodes/initiative_node.py": (
        "src.domains.agents.nodes.initiative_schemas:InitiativeDecision",
        "src.domains.agents.nodes.initiative_schemas:InitiativeDecisionWithCategory",
    ),
}

#: A relay nested in another function and handed on as a callable OBJECT: the directory its
#: users live in, the names they call it by, the position of the schema argument. Radio's
#: ``bound_call`` returns a ``writing.StructuredCall``.
OPAQUE_RELAYS: dict[str, tuple[str, frozenset[str], int]] = {
    "domains/radio/adapters.py:call": (
        "domains/radio/",
        frozenset({"call", "_call", "quick_call"}),
        1,
    ),
}

#: Schemas the door is given that are not ``OutputSchema`` yet. Shrink-only: LS-2 empties it.
LEGACY: frozenset[str] = frozenset()

_Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class _Site:
    """A call, in the function that makes it."""

    file: str
    call: ast.Call
    function: _Function | None
    nested: bool


@dataclass(frozen=True)
class _Relay:
    """A function that hands its own schema parameter to the door."""

    file: str
    name: str
    index: int
    private: bool
    nested: bool


@dataclass
class _Census:
    """What the walk found."""

    relays: dict[str, _Relay] = field(default_factory=dict)
    schemas: dict[str, type[BaseModel]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    opaque_found: set[str] = field(default_factory=set)


def _module_name(file: str) -> str:
    return "src." + file.removesuffix(".py").replace("/", ".")


def _positional(function: _Function) -> list[str]:
    names = [arg.arg for arg in function.args.posonlyargs + function.args.args]
    return [name for name in names if name not in {"self", "cls"}]


def _parameters(function: _Function | None) -> frozenset[str]:
    if function is None:
        return frozenset()
    return frozenset(_positional(function)) | {arg.arg for arg in function.args.kwonlyargs}


def _calls(file: str, tree: ast.Module) -> Iterator[_Site]:
    """Every call of a module, with its innermost enclosing function."""

    def visit(node: ast.AST, function: _Function | None, depth: int) -> Iterator[_Site]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                yield from visit(child, child, depth + 1)
                continue
            if isinstance(child, ast.Call):
                yield _Site(file, child, function, depth > 1)
            yield from visit(child, function, depth)

    yield from visit(tree, None, 0)


@cache
def _sites() -> tuple[_Site, ...]:
    found: list[_Site] = []
    for path in _SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        file = path.relative_to(_SRC).as_posix()
        if file in _DOOR_MODULES:
            continue
        found.extend(_calls(file, ast.parse(path.read_text(encoding="utf-8"))))
    return tuple(found)


def _callee(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _argument(node: ast.Call, index: int) -> ast.expr | None:
    keyword = next((kw.value for kw in node.keywords if kw.arg == "schema"), None)
    if keyword is not None:
        return keyword
    return node.args[index] if 0 <= index < len(node.args) else None


def _targets(site: _Site, relays: dict[str, _Relay]) -> list[int]:
    """The schema positions a call takes: the door, a relay called by name, an opaque relay."""
    callee = _callee(site.call)
    if callee is None:
        return []
    if callee in _DOORS:
        return [_DOORS[callee]]
    by_name = [
        relay.index
        for relay in relays.values()
        if relay.name == callee
        and not relay.nested
        and (not relay.private or relay.file == site.file)
    ]
    opaque = [
        spec[2]
        for spec in OPAQUE_RELAYS.values()
        if site.file.startswith(spec[0]) and callee in spec[1]
    ]
    return by_name + opaque


def _find_relays(sites: tuple[_Site, ...]) -> dict[str, _Relay]:
    """Every function handing its own schema parameter on to the door, to a fixpoint."""
    relays: dict[str, _Relay] = {}
    while True:
        before = len(relays)
        for site in sites:
            function = site.function
            if function is None or f"{site.file}:{function.name}" in relays:
                continue
            for position in _targets(site, relays):
                arg = _argument(site.call, position)
                if (
                    isinstance(arg, ast.Name)
                    and arg.id == "schema"
                    and "schema" in (_parameters(function))
                ):
                    positional = _positional(function)
                    relays[f"{site.file}:{function.name}"] = _Relay(
                        site.file,
                        function.name,
                        positional.index("schema") if "schema" in positional else -1,
                        function.name.startswith("_"),
                        site.nested,
                    )
                    break
        if len(relays) == before:
            return relays


def _resolve(spec: str) -> list[type[BaseModel]]:
    module_name, _, attribute = spec.partition(":")
    value = getattr(importlib.import_module(module_name), attribute)
    values = list(value.values()) if isinstance(value, dict) else [value]
    return [item for item in values if isinstance(item, type) and issubclass(item, BaseModel)]


def _keep(census: _Census, schema: type[BaseModel]) -> None:
    census.schemas[f"{schema.__module__}:{schema.__qualname__}"] = schema


@cache
def _census() -> _Census:
    sites = _sites()
    census = _Census(relays=_find_relays(sites))
    for site in sites:
        callee = _callee(site.call)
        for key, spec in OPAQUE_RELAYS.items():
            if site.file.startswith(spec[0]) and callee in spec[1]:
                census.opaque_found.add(key)
        for position in _targets(site, census.relays):
            arg = _argument(site.call, position)
            if arg is None or (isinstance(arg, ast.Name) and arg.id in _parameters(site.function)):
                continue  # a relay's own parameter: its callers are walked
            if isinstance(arg, ast.Name):
                value = getattr(importlib.import_module(_module_name(site.file)), arg.id, None)
                if isinstance(value, type) and issubclass(value, BaseModel):
                    _keep(census, value)
                    continue
            if site.file not in DYNAMIC_SITES:
                census.unresolved.append(f"{site.file}:{site.call.lineno} {ast.unparse(arg)}")
    for declared in DYNAMIC_SITES.values():
        for path in declared:
            for schema in _resolve(path):
                _keep(census, schema)
    return census


def test_every_schema_the_door_is_given_is_found_and_none_is_guessed() -> None:
    census = _census()
    assert not census.unresolved, (
        "A schema chosen at run time: declare the site and every schema it can be in "
        f"DYNAMIC_SITES: {census.unresolved}"
    )
    assert {"ask_slot", "ask_slot_on_image"} <= {relay.name for relay in census.relays.values()}
    # A relay handed on as an object is declared, and every declared one is still used.
    nested = {key for key, relay in census.relays.items() if relay.nested}
    assert nested == set(OPAQUE_RELAYS), nested
    assert census.opaque_found == set(OPAQUE_RELAYS)
    assert len(census.schemas) >= 30


def test_every_schema_the_door_is_given_is_sent_fixed_shape() -> None:
    census = _census()
    legacy = {
        name for name, schema in census.schemas.items() if not issubclass(schema, OutputSchema)
    }
    added = sorted(legacy - LEGACY)
    assert not added, (
        "A schema given to the door must inherit OutputSchema (sent fixed-shape, read "
        f"leniently): {added}"
    )
    stale = sorted(LEGACY - legacy)
    assert not stale, f"Migrated or gone: remove from LEGACY (shrink-only): {stale}"


#: What a provider's grammar refused when the census was SENT to each family (LS-2 proof,
#: 2026-11-25): OpenAI's strict mode « 'oneOf' is not permitted » and « array schema missing
#: items », Gemini « items: missing field »; Claude documents neither ``oneOf`` nor
#: ``prefixItems``, and ``discriminator`` is an annotation no grammar reads.
_REFUSED_BY_A_GRAMMAR = frozenset({"oneOf", "discriminator", "prefixItems"})


def _keywords_of(schema: dict[str, object]) -> set[str]:
    """Every key of every mapping of a JSON schema."""
    found: set[str] = set()
    stack: list[object] = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            found.update(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def test_no_schema_is_sent_with_a_construct_a_grammar_refused() -> None:
    refused = {
        name: sorted(_keywords_of(schema.model_json_schema()) & _REFUSED_BY_A_GRAMMAR)
        for name, schema in _census().schemas.items()
    }
    assert not {name: found for name, found in refused.items() if found}


def test_a_public_relay_has_one_name_in_src() -> None:
    census = _census()
    defined: dict[str, set[str]] = {}
    for site in _sites():
        if site.function is not None:
            defined.setdefault(site.function.name, set()).add(site.file)
    for relay in census.relays.values():
        if relay.private or relay.nested:
            continue
        assert defined.get(relay.name) == {relay.file}, (relay.name, defined.get(relay.name))
