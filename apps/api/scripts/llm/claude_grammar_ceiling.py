"""Where Claude's grammar compiler refuses a schema, one dimension at a time (ADR-306).

A MEASUREMENT, never a gate (ADR-155): it calls the vendor's API on the instance's key and
spends money. Run it inside the API container, which holds the key (never printed)::

    docker exec -w /app lia-api-dev python -m scripts.llm.claude_grammar_ceiling \\
        --model <claude model> --budget-eur 0.05 [--families strings,arrays] \\
        [--grow SchemaName,SchemaName] [--expect-refused SchemaName] \\
        [--points strings:69,strings:70] [--dry-run] [--out /tmp/ceiling.jsonl]

With nothing selected every family of ``FAMILIES`` is searched; ``--grow`` or ``--points`` alone
ask only what they name (a point may name a family or a probe of ``PROBES``).

What it settles. The vendor publishes two ceilings of a compiled schema (optional parameters,
parameters with a union) and says there are « additional internal limits on the compiled
grammar size » that « do not reduce to a single dimension ». The admission
(``infrastructure/llm/anthropic_schema.py``) must therefore say, before a request leaves,
whether a schema will compile — and its unit must be the one the compiler refuses on. This
bench finds that unit:

* **families** — synthetic fixed-shape schemas that grow along ONE dimension (properties of
  one scalar type, names' length, arrays, nested objects, shared definitions, unions), then
  strings beside eight of ONE construct the real schemas hold; for each, the largest size
  that compiles and the smallest refused, found by doubling then bisection, and asked a second
  time. ``tests/unit/infrastructure/llm/test_anthropic_schema.py`` holds the admission's
  weight to every boundary they drew;
* **grow** — a real schema of the census, sent as the door sends it, then grown (or, when it
  is refused as it stands, shrunk) along the same dimensions: what the limit is made of at the
  sizes production actually sends;
* **points** — single sizes of a family, to ask another model generation the boundary a first
  one drew.

Every schema is sent in the form the door sends (``anthropic.transform_schema``, the function
the LangChain adapter applies), with one output token and thinking off where the generation
allows it: a refusal is an HTTP 400 before any token and costs nothing; an accepted request
costs its input. Two controls open a run, so that a request shape that skipped compilation
would be seen at once: a small schema must compile, and the census schema ``--expect-refused``
names — one an earlier measurement saw refused — must be refused here too. Each request is
priced by the platform's tariffs before it leaves, and nothing is sent once the spend plus
that estimate would pass ``--budget-eur``.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, field, fields
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from anthropic import APIStatusError, AsyncAnthropic, transform_schema

from src.core.claude_surface import claude_surface
from src.domains.agents.utils.token_utils import count_tokens
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur, refresh_pricing_cache
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.providers.adapter import configured_api_key
from tests.unit.test_output_schema_census_guard import _census

Schema = dict[str, Any]

PROMPT: Final = "Answer with the smallest valid example of the requested structure."
#: What the vendor adds to a request that carries a schema (its own instruction), and how much
#: larger than its JSON a schema counts: a run corrects the factor from the usage it reads.
PROMPT_OVERHEAD_TOKENS: Final = 400
SCHEMA_TOKEN_FACTOR: Final = 1.3
#: The vendor's two wordings of « this grammar is too large » (the documented one and the one
#: measured on 2026-11-25). The message IS the datum here: nothing else tells this refusal from
#: an unsupported keyword.
TOO_LARGE: Final = ("too large", "too complex")
#: The generations whose thinking a request can switch off (``claude_surface``).
CAN_DISABLE_THINKING: Final = frozenset({"default_on", "adaptive", "opt_in", "budget"})
#: The published ceiling on parameters carrying a union: no family goes past it.
PUBLISHED_UNIONS: Final = 16


# --------------------------------------------------------------------------- schemas


def _object(properties: Mapping[str, Schema]) -> Schema:
    """A fixed-shape object: every property required, nothing else allowed."""
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(properties),
        "additionalProperties": False,
    }


def _named(count: int, value: Callable[[], Schema], stem: str = "p") -> dict[str, Schema]:
    return {f"{stem}{index:03d}": value() for index in range(count)}


def _string() -> Schema:
    return {"type": "string"}


def _nullable() -> Schema:
    return {"anyOf": [{"type": "string"}, {"type": "null"}]}


def _leaf(size: int = 3) -> Schema:
    return _object(_named(size, _string, "f"))


def _choice(values: int) -> Schema:
    return {"type": "string", "enum": [f"{index:08d}" for index in range(values)]}


def _chain(depth: int) -> Schema:
    node = _object({"leaf": _string()})
    for _ in range(depth):
        node = _object({"leaf": _string(), "next": node})
    return node


def _leaf_reference() -> Schema:
    return {"$ref": "#/$defs/Leaf"}


def _array(items: Callable[[], Schema]) -> Callable[[], Schema]:
    return lambda: {"type": "array", "items": items()}


def _or_null(value: Callable[[], Schema]) -> Callable[[], Schema]:
    return lambda: {"anyOf": [value(), {"type": "null"}]}


def _strings_with(
    count: int,
    construct: Callable[[], Schema],
    definitions: Mapping[str, Schema] | None = None,
) -> Callable[[int], Schema]:
    """``count`` properties of ONE construct, then strings: what such a construct weighs.

    Where the strings stop compiling says it, to a fraction of a property for eight of them.
    """

    def build(strings: int) -> Schema:
        schema = _object({**_named(count, construct, "x"), **_named(strings, _string)})
        if definitions is not None:
            schema["$defs"] = copy.deepcopy(dict(definitions))
        return schema

    return build


def _own_definitions(count: int, uses: int = 1) -> Callable[[int], Schema]:
    """``count`` definitions, each referenced by ``uses`` properties of its own, then strings."""

    def build(strings: int) -> Schema:
        references = {
            f"x{index:03d}_{use}": {"$ref": f"#/$defs/Own{index:03d}"}
            for index in range(count)
            for use in range(uses)
        }
        schema = _object({**references, **_named(strings, _string)})
        schema["$defs"] = {f"Own{index:03d}": _leaf(1) for index in range(count)}
        return schema

    return build


def _references_to(definition: Schema) -> Callable[[int], Schema]:
    """``count`` properties referring to ONE definition: is a ceiling counted per reference?"""

    def build(count: int) -> Schema:
        references = _named(count, lambda: {"$ref": "#/$defs/Shared"})
        return {**_object(references), "$defs": {"Shared": copy.deepcopy(definition)}}

    return build


def _optional(count: int) -> Schema:
    """An object none of whose ``count`` strings is required."""
    return {**_object(_named(count, _string)), "required": []}


def _shared_leaves(count: int) -> Schema:
    return {**_object(_named(count, _leaf_reference)), "$defs": {"Leaf": _leaf()}}


@dataclass(frozen=True)
class Family:
    """Schemas that change along one dimension.

    Attributes:
        build: The schema of a given size.
        start: The first size asked after the origin.
        ceiling: The largest size ever asked: a family whose answer never changes up to it is
            said so.
        shrinks: True when a LARGER size is a SMALLER schema (what was removed from a real
            schema refused as it stands): the search then looks for the first size that
            compiles.
    """

    build: Callable[[int], Schema]
    start: int = 16
    ceiling: int = 512
    shrinks: bool = False


FAMILIES: Final[dict[str, Family]] = {
    "strings": Family(lambda n: _object(_named(n, _string))),
    "integers": Family(lambda n: _object(_named(n, lambda: {"type": "integer"}))),
    "booleans": Family(lambda n: _object(_named(n, lambda: {"type": "boolean"}))),
    "long_names": Family(lambda n: _object(_named(n, _string, "a_property_with_a_long_name_"))),
    "dates": Family(lambda n: _object(_named(n, lambda: {"type": "string", "format": "date"}))),
    "enums_of_8": Family(lambda n: _object(_named(n, lambda: _choice(8)))),
    "arrays": Family(lambda n: _object(_named(n, lambda: {"type": "array", "items": _string()}))),
    "objects_of_3": Family(lambda n: _object(_named(n, _leaf)), start=4),
    "refs_of_3": Family(_shared_leaves, start=4),
    "arrays_of_objects": Family(
        lambda n: _object(_named(n, lambda: {"type": "array", "items": _leaf()})), start=4
    ),
    "strings_with_8_unions": Family(_strings_with(8, _nullable)),
    "strings_with_16_unions": Family(_strings_with(PUBLISHED_UNIONS, _nullable)),
    # What the real schemas hold and the pure families do not tell apart.
    "strings_with_1_array": Family(_strings_with(1, _array(_string))),
    "strings_with_8_nested_arrays": Family(_strings_with(8, _array(_array(_string)))),
    "strings_with_8_nullable_arrays": Family(_strings_with(8, _or_null(_array(_string)))),
    "strings_with_8_arrays_of_refs": Family(
        _strings_with(8, _array(_leaf_reference), {"Leaf": _leaf()})
    ),
    "strings_with_8_nullable_refs": Family(
        _strings_with(8, _or_null(_leaf_reference), {"Leaf": _leaf()})
    ),
    "strings_with_8_enum_refs": Family(
        _strings_with(8, lambda: {"$ref": "#/$defs/Choice"}, {"Choice": _choice(8)})
    ),
    "strings_with_8_own_definitions": Family(_own_definitions(8)),
    "strings_with_8_definitions_used_twice": Family(_own_definitions(8, uses=2)),
    # A union of several alternatives that are not null: what each alternative weighs.
    "strings_with_8_two_scalar_unions": Family(
        _strings_with(8, lambda: {"anyOf": [{"type": "string"}, {"type": "integer"}]})
    ),
    "strings_with_8_three_way_unions": Family(
        _strings_with(
            8, lambda: {"anyOf": [{"type": "string"}, {"type": "integer"}, {"type": "null"}]}
        )
    ),
    "strings_with_8_object_unions": Family(
        _strings_with(
            8,
            lambda: {"anyOf": [{"$ref": "#/$defs/Leaf"}, {"$ref": "#/$defs/Other"}]},
            {"Leaf": _leaf(), "Other": _leaf()},
        )
    ),
}

#: What is asked at single sizes (``--points``) or stops on another limit than the grammar's
#: size: the two published ceilings and whether they count a definition once, the optional
#: properties the door never sends, and the depth the request's own nesting limit meets first.
PROBES: Final[dict[str, Family]] = {
    "nullables": Family(lambda n: _object(_named(n, _nullable)), ceiling=32),
    "optionals": Family(_optional, start=2, ceiling=32),
    "refs_to_2_nullables": Family(_references_to(_object(_named(2, _nullable))), ceiling=32),
    "refs_to_3_optionals": Family(_references_to(_optional(3)), ceiling=32),
    "depth": Family(_chain, start=4, ceiling=128),
}


# --------------------------------------------------------------------- real schemas


@lru_cache(maxsize=1)
def _census_by_name() -> dict[str, Any]:
    """Every schema the door is given, by its class name (one walk of the sources per run)."""
    return {schema.__name__: schema for schema in _census().schemas.values()}


def _sent(schema_name: str) -> Schema:
    """A census schema in the form the door sends Claude's native JSON.

    Raises:
        SystemExit: The name is no schema of the census.
    """
    schema = _census_by_name().get(schema_name)
    if schema is None:
        raise SystemExit(f"not a schema of the census: {schema_name}")
    return transform_schema(schema)


def _root(schema: Schema) -> Schema:
    """The object the schema's answer is (its root, read through a reference)."""
    reference = schema.get("$ref")
    if isinstance(reference, str):
        target: Schema = schema["$defs"][reference.rsplit("/", 1)[-1]]
        return target
    return schema


def _enumerations(node: object) -> Iterator[list[Any]]:
    """Every enumeration a schema writes, each definition once."""
    if isinstance(node, dict):
        values = node.get("enum")
        if isinstance(values, list):
            yield values
        for held in node.values():
            yield from _enumerations(held)
    elif isinstance(node, list):
        for held in node:
            yield from _enumerations(held)


def _grown(base: Schema, extra: Mapping[str, Schema]) -> Schema:
    schema = copy.deepcopy(base)
    root = _root(schema)
    root["properties"].update(extra)
    root["required"] = list(root["properties"])
    return schema


def _more_enum_values(base: Schema) -> Callable[[int], Schema]:
    def build(count: int) -> Schema:
        schema = copy.deepcopy(base)
        largest = max(_enumerations(schema), key=len)
        largest.extend(f"added{index:04d}" for index in range(count))
        return schema

    return build


def _fewer_enum_values(base: Schema) -> Callable[[int], Schema]:
    """Remove values, the longest enumeration first, each keeping one value."""

    def build(count: int) -> Schema:
        schema = copy.deepcopy(base)
        enumerations = list(_enumerations(schema))
        for _ in range(count):
            largest = max(enumerations, key=len)
            if len(largest) <= 1:
                break
            largest.pop()
        return schema

    return build


def _is_nullable(node: object) -> bool:
    if not isinstance(node, dict):
        return False
    branches = node.get("anyOf")
    return (
        isinstance(branches, list)
        and len(branches) == 2
        and sum(branch.get("type") == "null" for branch in branches) == 1
    )


def _plain_unions(base: Schema) -> Callable[[int], Schema]:
    """Replace the first ``count`` nullable unions by their non-null branch."""

    def build(count: int) -> Schema:
        schema = copy.deepcopy(base)
        left = count

        def walk(node: object) -> None:
            nonlocal left
            if isinstance(node, list):
                for held in node:
                    walk(held)
                return
            if not isinstance(node, dict):
                return
            for key, held in list(node.items()):
                if left > 0 and _is_nullable(held):
                    kept = next(b for b in held["anyOf"] if b.get("type") != "null")
                    node[key] = {**{k: v for k, v in held.items() if k != "anyOf"}, **kept}
                    left -= 1
                walk(node[key])

        walk(schema)
        return schema

    return build


def _without_words(base: Schema) -> Schema:
    """The schema with no description and no title: what the vendor says a grammar ignores."""

    def strip(node: object) -> object:
        if isinstance(node, list):
            return [strip(held) for held in node]
        if not isinstance(node, dict):
            return node
        # A PROPERTY named « title » holds a schema: only the annotation, a string, goes.
        return {
            key: strip(held)
            for key, held in node.items()
            if key not in ("description", "title") or isinstance(held, dict)
        }

    stripped = strip(base)
    assert isinstance(stripped, dict)
    return stripped


def grown_families(schema_name: str, compiles: bool) -> dict[str, Family]:
    """The one-dimension searches around a real schema, on the side its verdict leaves open."""
    base = _sent(schema_name)
    unions = shape_of(base).unions
    if not compiles:
        values = sum(len(values) for values in _enumerations(base))
        return {
            f"{schema_name}-enum_values": Family(
                _fewer_enum_values(base), start=4, ceiling=max(values, 4), shrinks=True
            ),
            f"{schema_name}-unions": Family(
                _plain_unions(base), start=1, ceiling=max(unions, 1), shrinks=True
            ),
        }
    grown = {
        f"{schema_name}+strings": Family(
            lambda n: _grown(base, _named(n, _string, "added_")), start=1, ceiling=256
        ),
        f"{schema_name}+enum_values": Family(_more_enum_values(base), start=4, ceiling=2048),
        f"{schema_name}+arrays": Family(
            lambda n: _grown(
                base, _named(n, lambda: {"type": "array", "items": _string()}, "added_")
            ),
            start=1,
            ceiling=128,
        ),
    }
    room = PUBLISHED_UNIONS - unions
    if room > 0:
        grown[f"{schema_name}+unions"] = Family(
            lambda n: _grown(base, _named(n, _nullable, "added_")), start=1, ceiling=room
        )
    return grown


# ----------------------------------------------------------------------------- shape


@dataclass(frozen=True)
class Shape:
    """What a sent schema is made of, references expanded unless said otherwise.

    Attributes:
        nodes: Every schema node (what the admission walks).
        shared_nodes: Every schema node, each definition counted once.
        properties: Every property of every object.
        name_bytes: The bytes of every property name.
        enum_values: Every value of every enumeration.
        enum_bytes: The bytes of every enumeration value, as JSON.
        unions: Every ``anyOf``.
        arrays: Every array.
        objects: Every object.
    """

    nodes: int
    shared_nodes: int
    properties: int
    name_bytes: int
    enum_values: int
    enum_bytes: int
    unions: int
    arrays: int
    objects: int


def _children(node: Schema) -> Iterator[Schema]:
    yield from node.get("anyOf", [])
    yield from node.get("properties", {}).values()
    items = node.get("items")
    if isinstance(items, dict):
        yield items


def _walk(node: Schema, root: Schema, *, expand: bool, seen: frozenset[str]) -> Iterator[Schema]:
    reference = node.get("$ref")
    if isinstance(reference, str):
        if expand and reference not in seen:
            target = root["$defs"][reference.rsplit("/", 1)[-1]]
            yield from _walk(target, root, expand=True, seen=seen | {reference})
        return
    yield node
    for child in _children(node):
        yield from _walk(child, root, expand=expand, seen=seen)


def shape_of(schema: Schema) -> Shape:
    """Measure a sent schema along every dimension the families separate."""
    nodes = list(_walk(schema, schema, expand=True, seen=frozenset()))
    once = list(_walk(schema, schema, expand=False, seen=frozenset()))
    for definition in schema.get("$defs", {}).values():
        once.extend(_walk(definition, schema, expand=False, seen=frozenset()))
    names = [name for node in nodes for name in node.get("properties", {})]
    values = [value for node in nodes for value in node.get("enum", [])]
    return Shape(
        nodes=len(nodes),
        shared_nodes=len(once),
        properties=len(names),
        name_bytes=sum(len(name) for name in names),
        enum_values=len(values),
        enum_bytes=sum(len(json.dumps(value)) for value in values),
        unions=sum("anyOf" in node for node in nodes),
        arrays=sum(node.get("type") == "array" for node in nodes),
        objects=sum(node.get("type") == "object" for node in nodes),
    )


# ----------------------------------------------------------------------------- probe


@dataclass
class Asked:
    """One schema sent, and what the vendor answered."""

    family: str
    size: int
    verdict: str
    detail: str
    shape: Shape
    tokens_in: int = 0
    cost_eur: float = 0.0


class BudgetReachedError(RuntimeError):
    """The next request would pass the approved envelope."""


@dataclass
class Probe:
    """One client, one model, one budget, and everything the run asked."""

    client: AsyncAnthropic
    model: str
    budget_eur: float
    out: Path | None = None
    asked: list[Asked] = field(default_factory=list)
    token_factor: float = SCHEMA_TOKEN_FACTOR

    @property
    def spent_eur(self) -> float:
        return sum(row.cost_eur for row in self.asked)

    def estimate_eur(self, schema: Schema) -> float:
        """What the request costs if it is accepted: its input, and one output token."""
        tokens = int(count_tokens(json.dumps(schema)) * self.token_factor) + PROMPT_OVERHEAD_TOKENS
        _usd, eur = get_cached_cost_usd_eur(self.model, tokens, 1)
        return eur

    async def ask(self, family: str, size: int, schema: Schema) -> Asked:
        """Send one schema; file whether it compiled. A size already asked is not asked again.

        Raises:
            BudgetReachedError: The spend plus this request's estimate passes the budget.
        """
        for row in self.asked:
            if row.family == family and row.size == size:
                return row
        # The door's own form, again: a family that edited a sent schema leaves like any other.
        schema = transform_schema(schema)
        if self.spent_eur + self.estimate_eur(schema) > self.budget_eur:
            raise BudgetReachedError(f"spent {self.spent_eur:.4f} EUR of {self.budget_eur}")
        row = Asked(family, size, "failed", "", shape_of(schema))
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1,
            "messages": [{"role": "user", "content": PROMPT}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}},
        }
        if claude_surface(self.model).thinking in CAN_DISABLE_THINKING:
            request["thinking"] = {"type": "disabled"}
        try:
            response = await self.client.messages.create(**request)
        except APIStatusError as refused:
            message = str(refused.message)
            too_large = refused.status_code == 400 and any(
                words in message.lower() for words in TOO_LARGE
            )
            row.verdict = "too_large" if too_large else "refused"
            row.detail = f"HTTP {refused.status_code}: {message[:200]}"
        else:
            usage = response.usage
            row.verdict = "compiled"
            row.detail = str(response.stop_reason)
            row.tokens_in = usage.input_tokens or 0
            _usd, row.cost_eur = get_cached_cost_usd_eur(
                self.model, row.tokens_in, usage.output_tokens or 0
            )
            self._learn(schema, row.tokens_in)
        self.asked.append(row)
        print(
            f"  {family} {size}: {row.verdict} ({row.shape.nodes} nodes) {row.detail[:110]}",
            flush=True,
        )
        if self.out is not None:
            with self.out.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"model": self.model, **asdict(row)}) + "\n")
        return row

    def _learn(self, schema: Schema, tokens_in: int) -> None:
        """Keep the largest ratio seen between a schema's real input and its JSON's tokens."""
        counted = count_tokens(json.dumps(schema))
        if counted:
            observed = max(tokens_in - PROMPT_OVERHEAD_TOKENS, 0) / counted
            self.token_factor = max(self.token_factor, observed)


@dataclass
class Boundary:
    """Where a family's answer changes: its two neighbouring sizes."""

    family: str
    compiled: Asked | None = None
    refused: Asked | None = None
    note: str = ""


async def boundary(probe: Probe, name: str, family: Family) -> Boundary:
    """The two neighbouring sizes of a family between which the compiler changes its answer.

    From the family's origin (nothing added, or nothing removed) the size doubles until the
    answer changes, then the gap is bisected.
    """
    found = Boundary(name)
    origin_answer = "too_large" if family.shrinks else "compiled"
    rows: dict[int, Asked] = {}

    async def same_as_origin(size: int) -> bool | None:
        """Whether a size answers as the origin does; None when the search must stop."""
        row = rows[size] = await probe.ask(name, size, family.build(size))
        if row.verdict not in ("compiled", "too_large"):
            found.note = f"stopped at {size}: {row.verdict} {row.detail}"
            return None
        return row.verdict == origin_answer

    def settle(low: int, high: int | None) -> Boundary:
        near = rows.get(low)
        far = rows.get(high) if high is not None else None
        found.compiled, found.refused = (far, near) if family.shrinks else (near, far)
        return found

    low, size, high = 0, max(family.start, 1), None
    if family.shrinks and not await same_as_origin(0):
        found.note = found.note or "compiles as it stands"
        return settle(0, None)
    while high is None:
        same = await same_as_origin(size)
        if same is None:
            return settle(low, None)
        if not same:
            high = size
        elif size >= family.ceiling:
            found.note = f"no change of answer up to {family.ceiling}"
            return settle(size, None)
        else:
            low, size = size, min(size * 2, family.ceiling)
    while high - low > 1:
        middle = (low + high) // 2
        same = await same_as_origin(middle)
        if same is None:
            break
        if same:
            low = middle
        else:
            high = middle
    return settle(low, high)


async def confirm(probe: Probe, name: str, family: Family, found: Boundary) -> None:
    """Ask a boundary's two sizes once more, under another name: does the answer repeat?"""
    for row in (found.compiled, found.refused):
        if row is None:
            continue
        again = await probe.ask(f"{name}#again", row.size, family.build(row.size))
        if again.verdict != row.verdict:
            found.note = f"{found.note} size {row.size} answered {again.verdict} the second time"


# ------------------------------------------------------------------------------- run


async def _client() -> AsyncAnthropic:
    """The vendor's client on the instance's key, the tariffs loaded.

    Raises:
        SystemExit: The instance holds no key for the provider.
    """
    import_all_models()
    async with get_db_context() as db:
        await LLMConfigOverrideCache.load_from_db(db)
    await refresh_pricing_cache()
    key = configured_api_key("anthropic")
    if not key:
        raise SystemExit("no key for the provider on this instance")
    return AsyncAnthropic(api_key=key)


def _selected(names: str) -> dict[str, Family]:
    """The families and probes named; every FAMILY when none is.

    Raises:
        SystemExit: A name is neither.
    """
    if not names:
        return dict(FAMILIES)
    known = {**FAMILIES, **PROBES}
    unknown = [name for name in names.split(",") if name not in known]
    if unknown:
        raise SystemExit(f"no such family: {unknown} (one of {', '.join(known)})")
    return {name: known[name] for name in names.split(",")}


def _dry_run(probe: Probe, families: Mapping[str, Family], grow: list[str]) -> None:
    """Price the largest request each search may be ACCEPTED for; ask nothing."""
    for name, family in families.items():
        largest = family.build(family.ceiling)
        print(
            f"{name}: start {family.start}, ceiling {family.ceiling} "
            f"({shape_of(largest).nodes} nodes, at most {probe.estimate_eur(largest):.5f} EUR "
            "for one accepted request)"
        )
    for schema_name in grow:
        sent = _sent(schema_name)
        print(f"{schema_name}: {shape_of(sent)}, {probe.estimate_eur(sent):.5f} EUR as it stands")


async def _controls(probe: Probe, expect_refused: str) -> None:
    """A small schema compiles and a schema known refused is refused, or the run means nothing.

    Raises:
        SystemExit: The request shape does not reach the compiler as expected.
    """
    small = await probe.ask("control", 2, FAMILIES["strings"].build(2))
    if small.verdict != "compiled":
        raise SystemExit(f"control failed: a two-property schema answered {small.detail}")
    if not expect_refused:
        return
    large = await probe.ask(f"control {expect_refused}", 0, _sent(expect_refused))
    if large.verdict != "too_large":
        raise SystemExit(f"control failed: {expect_refused} answered {large.verdict}")


async def run(args: argparse.Namespace) -> Probe:
    """Ask what the arguments name while the budget lasts.

    Raises:
        SystemExit: The model is declared without native JSON, or a control failed.
    """
    probe = Probe(await _client(), args.model, args.budget_eur, args.out)
    if not claude_surface(args.model).accepts_json_schema:
        raise SystemExit(f"{args.model} is declared without native JSON output")
    grow = [name for name in args.grow.split(",") if name]
    points = [item for item in args.points.split(",") if item]
    only_named = bool(grow or points) and not args.families
    families = {} if only_named else _selected(args.families)
    if args.dry_run:
        _dry_run(probe, families, grow)
        return probe
    boundaries: list[Boundary] = []
    try:
        await _controls(probe, args.expect_refused)
        for point in points:
            name, _, size = point.partition(":")
            await probe.ask(name, int(size), _selected(name)[name].build(int(size)))
        for schema_name in grow:
            standing = await probe.ask(schema_name, 0, _sent(schema_name))
            if standing.verdict not in ("compiled", "too_large"):
                continue
            await probe.ask(f"{schema_name} without words", 0, _without_words(_sent(schema_name)))
            families.update(grown_families(schema_name, standing.verdict == "compiled"))
        for name, family in families.items():
            print(name, flush=True)
            found = await boundary(probe, name, family)
            await confirm(probe, name, family, found)
            boundaries.append(found)
    except BudgetReachedError as reached:
        print(f"STOPPED: {reached}")
    _report(probe, boundaries)
    return probe


def _report(probe: Probe, boundaries: list[Boundary]) -> None:
    columns = [column.name for column in fields(Shape)]
    print("\nfamily | side | size | " + " | ".join(columns))
    for found in boundaries:
        for side, row in (("compiled", found.compiled), ("refused", found.refused)):
            if row is not None:
                measured = " | ".join(str(getattr(row.shape, column)) for column in columns)
                print(f"{found.family} | {side} | {row.size} | {measured}")
        if found.note:
            print(f"{found.family} | note | {found.note.strip()}")
    accepted = sum(row.verdict == "compiled" for row in probe.asked)
    print(
        f"\n{len(probe.asked)} requests, {accepted} accepted, spent {probe.spent_eur:.4f} EUR "
        f"on {probe.model}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--model", required=True, help="The Claude model asked")
    parser.add_argument("--budget-eur", type=float, required=True)
    parser.add_argument("--families", default="", help="Only these families, comma-separated")
    parser.add_argument("--grow", default="", help="Census schemas to grow or shrink (class names)")
    parser.add_argument("--points", default="", help="Single sizes: family:size,family:size")
    parser.add_argument(
        "--expect-refused", default="", help="A census schema an earlier run saw refused"
    )
    parser.add_argument("--dry-run", action="store_true", help="Price the run, ask nothing")
    parser.add_argument("--out", type=Path, help="Append every request (JSON lines)")
    asyncio.run(run(parser.parse_args()))
    sys.exit(0)


if __name__ == "__main__":
    main()
