"""Where an argument's value is read from — every reference form the executor resolves.

The executor's resolver reads a step's result (``$steps.<step>.<path>``), a card of
the conversation (``$context.contacts[0].x``, ``$contexts.``, ``context.``, or the
bare ``contacts[0].x``) and a registry item by position (``items[0].x``), through
indexes and list selectors (``[*]``, ``[?(@.f=='v')]``); it joins step references
written with commas and resolves references embedded in a text. The Jinja evaluator
then renders templates over the steps. The semantic layer used to parse the first
form only: a value chained through the others reached a role-bearing parameter
unjudged (ADR-335 amendment 2026-12-06). Every reader of « where does this value
come from » parses here: the pre-execution check, the runtime selection and the
guard. ``test_reference_site_agreement.py`` holds this parser to the resolver.

Parsing only: what a site MEANS is judged in ``site_meaning``.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from jinja2 import Environment, TemplateSyntaxError, nodes

from src.domains.agents.registry.semantic_schema_inventory import property_path
from src.domains.agents.semantic.schema_paths import SchemaBudget

_REFERENCE = re.compile(r"\$(steps|context)\.([A-Za-z_][A-Za-z_0-9]*)(\..+)")
_PATH_PART = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)((?:\[\d+\])*)")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
# The resolver's other forms (``condition_evaluator.ReferenceResolver``), exactly.
_CONTEXT_SITE = re.compile(
    r"(?:\$contexts|\$context|context)\.([A-Za-z_][A-Za-z_0-9]*)(?:\[(\d+)\]|\.(\d+))\.(.+)"
)
_ITEMS_SITE = re.compile(r"items\[(\d+)\]\.(.+)")
_DOMAIN_SITE = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\[(\d+)\]\.(.+)")
# A selector reads a list's items (``[*]`` all, ``[?(@.f=='v')]`` the matching one):
# the same declared field as an index, so ``[0]`` stands for it in the MEANING.
_SELECTOR = re.compile(r"\[(?:\*|\?\(@\.[A-Za-z_][A-Za-z_0-9]*==['\"][^'\"]+['\"]\))\]")
# The resolver's composed forms (``ReferenceResolver``): step references joined by
# commas, and references embedded in a text — parenthesized, or inline past the start.
_WHOLE_PREFIXES = ("$steps.", "$contexts.", "$context.", "context.")
_COMMA_JOINED = re.compile(r",\s*(?=\$steps\.)")
_EMBEDDED_PARENTHESIZED = re.compile(r"\((\$(?:steps|contexts?|context)\.[^)]+)\)")
_EMBEDDED_INLINE = re.compile(
    r"(\$(?:steps|contexts?|context)\.[a-zA-Z_][a-zA-Z0-9_]*"
    r"(?:\.[a-zA-Z_][a-zA-Z0-9_]*|\[\d+\]|\[\*\])*)"
)
# What one template may contribute: the parser stops past these, never the executor.
_MAX_TEMPLATE_REFERENCES = 64
_MAX_PARTS = 48
# Parses, never renders. Escaping is on all the same: it changes nothing a parse returns,
# and an environment that could emit raw markup would be one reuse away from doing it.
_REFERENCE_PARSER = Environment(autoescape=True)


def _access_suffix(node: nodes.Getattr | nodes.Getitem) -> str | None:
    """Translate only access forms the existing reference resolver represents exactly."""
    key = (
        node.attr
        if isinstance(node, nodes.Getattr)
        else (node.arg.value if isinstance(node.arg, nodes.Const) else None)
    )
    if isinstance(key, str) and _FIELD.fullmatch(key):
        return "." + key
    if type(key) is int and key >= 0:
        return f"[{key}]"
    return None


def _single_template_expression(value: str) -> nodes.Expr | None:
    """Read one Jinja expression with the library parser, without evaluating it."""
    if not (value.startswith("{{") and value.endswith("}}")):
        return None
    try:
        parsed = _REFERENCE_PARSER.parse(value)
    except TemplateSyntaxError:
        return None  # The existing template evaluator owns syntax refusals.
    if len(parsed.body) != 1 or not isinstance(parsed.body[0], nodes.Output):
        return None
    output = parsed.body[0]
    if len(output.nodes) != 1:
        return None
    return output.nodes[0]


def template_reference(value: str) -> tuple[bool, str | None]:
    """Classify a pure access without evaluating Jinja or reading any source value.

    Args:
        value: A text, possibly one Jinja expression.

    Returns:
        (pure, reference): whether the text is ONE access to ``steps`` or ``context``,
        and that access as a ``$`` reference when every step of it is representable.
    """
    node = _single_template_expression(value)
    suffixes: list[str | None] = []
    budget = SchemaBudget()
    while isinstance(node, nodes.Getattr | nodes.Getitem):
        budget.visit(len(suffixes))
        suffixes.append(_access_suffix(node))
        node = node.node
    if not isinstance(node, nodes.Name) or node.name not in {"steps", "context"}:
        return False, None
    if not suffixes or any(part is None for part in suffixes):
        return True, None
    return True, "$" + node.name + "".join(part for part in reversed(suffixes) if part)


def _raw_reference(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    pure, reference = template_reference(value)
    return reference if pure else value if value.startswith("$") else None


def _plain_path(path: str) -> bool:
    parts = path.split(".")
    return len(parts) <= _MAX_PARTS and all(_PATH_PART.fullmatch(part) for part in parts)


def plain_reference(value: object) -> str | None:
    """Canonicalize only a direct field/index reference, never a Jinja transformation."""
    reference = _raw_reference(value)
    match = _REFERENCE.fullmatch(reference) if reference is not None else None
    if match is None or not _plain_path(match[3].removeprefix(".")):
        return None
    return reference


def reference_leaves(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Every plain ``$steps``/``$context`` reference in an argument tree, at its leaf's path.

    The runtime selection reads references here; ``reference_site_leaves`` reads every
    form the resolver accepts.

    Args:
        value: An argument value, possibly nested.
        path: The path of ``value`` (``""`` at the root).

    Yields:
        (consumer path, canonical ``$steps``/``$context`` reference) pairs.
    """
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                yield from reference_leaves(child, property_path(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from reference_leaves(child, f"{path}[{index}]")
    elif (reference := plain_reference(value)) is not None:
        yield path, reference


def split_step_reference(reference: str) -> tuple[str, str] | None:
    """The step id and the field path a plain ``$steps`` reference names.

    Args:
        reference: A canonical reference (``$steps.step_1.locations[0].locality``).

    Returns:
        (``step_1``, ``locations[0].locality``), or None for a ``$context`` reference
        or anything that is not a plain step reference.
    """
    match = _REFERENCE.fullmatch(reference)
    if match is None or match[1] != "steps":
        return None
    return match[2], match[3].removeprefix(".")


@dataclass(frozen=True)
class ReferenceSite:
    """Where one chained value is read.

    Attributes:
        origin: ``steps`` (a step's result), ``context`` (a card of the conversation)
            or ``items`` (a registry item by position, whatever its kind).
        head: The step id, or the card key; empty for ``items``.
        path: For ``steps``, the path in the step's result (``events[0].location``);
            otherwise the path inside one card (``addresses[0].city``).
        index: The card's position for ``context`` and ``items``; None for ``steps``.
        reference: The site as one canonical text, for a message.
    """

    origin: Literal["steps", "context", "items"]
    head: str
    path: str
    index: int | None
    reference: str


def _card_site(
    origin: Literal["context", "items"], head: str, index: str, path: str
) -> ReferenceSite | None:
    if not _plain_path(path):
        return None
    prefix = f"$context.{head}" if origin == "context" else "items"
    return ReferenceSite(origin, head, path, int(index), f"{prefix}[{index}].{path}")


def _whole_site(text: str) -> ReferenceSite | None:
    """The site of one whole reference, every index plain."""
    if (canonical := plain_reference(text)) is not None and (
        located := split_step_reference(canonical)
    ) is not None:
        return ReferenceSite("steps", located[0], located[1], None, canonical)
    if match := _CONTEXT_SITE.fullmatch(text):
        return _card_site("context", match[1], match[2] or match[3], match[4])
    if match := _ITEMS_SITE.fullmatch(text):
        return _card_site("items", "", match[1], match[2])
    if (match := _DOMAIN_SITE.fullmatch(text)) and match[1] != "items":
        return _card_site("context", match[1], match[2], match[3])
    return None


def reference_site(value: object) -> ReferenceSite | None:
    """The site one whole reference reads, in any form the resolver accepts, or None.

    A list selector (``[*]``, ``[?(@.f=='v')]``) reads the field an index reads: the
    site's path holds ``[0]`` in its place, its ``reference`` the text as written.

    Args:
        value: One argument value.

    Returns:
        The site, or None for a literal, a composed text or an unsupported path.
    """
    text = _raw_reference(value)
    if text is None and isinstance(value, str):
        text = value.strip()
    if text is None:
        return None
    meaning = _SELECTOR.sub("[0]", text)
    site = _whole_site(meaning)
    if site is None or meaning == text:
        return site
    return replace(site, reference=text)


def _resolved_whole(value: str) -> bool:
    """Whether the resolver reads ``value`` as ONE reference (``is_reference``)."""
    return (
        value.startswith(_WHOLE_PREFIXES)
        or _ITEMS_SITE.fullmatch(value) is not None
        or _DOMAIN_SITE.fullmatch(value) is not None
    )


def _embedded_sites(value: str) -> Iterator[ReferenceSite]:
    """The references a text embeds, in the resolver's order: parenthesized, then inline."""
    for match in _EMBEDDED_PARENTHESIZED.finditer(value):
        if (site := reference_site(match[1])) is not None:
            yield site
    # The resolver substitutes the parenthesized ones first, then reads the rest.
    rest = _EMBEDDED_PARENTHESIZED.sub("()", value)
    for match in _EMBEDDED_INLINE.finditer(rest):
        if match.start() > 0 and (site := reference_site(match[1])) is not None:
            yield site


def _template_access(node: nodes.Node, aliases: Mapping[str, str]) -> str | None:
    """The ``$`` reference one Jinja access chain reads, any index read as ``[0]``.

    The evaluator renders over ``steps`` and over every step id at the root
    (``jinja_evaluator.evaluate_parameters``); a loop variable or a ``set`` alias
    reads what it was bound to.
    """
    suffixes: list[str] = []
    while isinstance(node, nodes.Getattr | nodes.Getitem) and len(suffixes) < _MAX_PARTS:
        key = node.attr if isinstance(node, nodes.Getattr) else None
        if isinstance(node, nodes.Getitem) and isinstance(node.arg, nodes.Const):
            key = node.arg.value if isinstance(node.arg.value, str) else None
        if key is not None and not _FIELD.fullmatch(key):
            return None
        suffixes.append("." + key if key is not None else "[0]")
        node = node.node
    if not isinstance(node, nodes.Name):
        return None
    tail = "".join(reversed(suffixes))
    if node.name in aliases:
        return aliases[node.name] + tail
    if node.name == "steps":
        return "$steps" + tail if tail else None
    # Any other root is a step id: the evaluator exposes no ``context``.
    return f"$steps.{node.name}{tail}"


def _template_values(node: nodes.Node | None, aliases: Mapping[str, str]) -> Iterator[str]:
    """The references whose VALUE one output expression renders (never a test or argument)."""
    if node is None:
        return
    if (reference := _template_access(node, aliases)) is not None:
        yield reference
    elif isinstance(node, nodes.Getattr | nodes.Getitem):
        # ``x.split(',')[0]``: what is rendered is read from the call's object.
        yield from _template_values(node.node, aliases)
    elif isinstance(node, nodes.Filter):
        yield from _template_values(node.node, aliases)
    elif isinstance(node, nodes.Call) and isinstance(node.node, nodes.Getattr):
        yield from _template_values(node.node.node, aliases)
    elif isinstance(node, nodes.Concat | nodes.List | nodes.Tuple):
        for child in node.nodes if isinstance(node, nodes.Concat) else node.items:
            yield from _template_values(child, aliases)
    elif isinstance(node, nodes.BinExpr):
        yield from _template_values(node.left, aliases)
        yield from _template_values(node.right, aliases)
    elif isinstance(node, nodes.CondExpr):
        yield from _template_values(node.expr1, aliases)
        yield from _template_values(node.expr2, aliases)


def _template_body(body: list[nodes.Node], aliases: Mapping[str, str]) -> Iterator[str]:
    """The references a template's statements render, loop and ``set`` aliases followed."""
    scope = dict(aliases)
    for node in body:
        if isinstance(node, nodes.Output):
            for expression in node.nodes:
                yield from _template_values(expression, scope)
        elif isinstance(node, nodes.For):
            inner = dict(scope)
            iterated = next(_template_values(node.iter, scope), None)
            if iterated is not None and isinstance(node.target, nodes.Name):
                inner[node.target.name] = iterated + "[0]"
            yield from _template_body(node.body, inner)
            yield from _template_body(node.else_, scope)
        elif isinstance(node, nodes.If):
            yield from _template_body(node.body, scope)
            yield from _template_body(list(node.elif_), scope)
            yield from _template_body(node.else_, scope)
        elif isinstance(node, nodes.Assign) and isinstance(node.target, nodes.Name):
            bound = next(_template_values(node.node, scope), None)
            if bound is not None:
                scope[node.target.name] = bound
        else:
            yield from _template_body(
                [child for child in node.iter_child_nodes() if isinstance(child, nodes.Stmt)],
                scope,
            )


def _template_sites(value: str) -> Iterator[ReferenceSite]:
    """The references a composed template renders, as the Jinja evaluator reads them."""
    try:
        parsed = _REFERENCE_PARSER.parse(value)
    except TemplateSyntaxError:
        return  # The existing template evaluator owns syntax refusals.
    for count, reference in enumerate(_template_body(parsed.body, {})):
        if count >= _MAX_TEMPLATE_REFERENCES:
            return
        if (site := reference_site(reference)) is not None:
            yield site


def value_sites(value: object) -> tuple[ReferenceSite, ...]:
    """Every site one argument value reads, in every form the executor resolves.

    A whole reference; step references joined by commas; references embedded in a
    text; the accesses a composed template renders. A text the resolver reads as
    ONE reference but cannot parse fails at execution: it reads nothing here.

    Args:
        value: One argument value (a leaf).

    Returns:
        Its sites, in reading order; empty for a literal.
    """
    if not isinstance(value, str):
        return ()
    if value.startswith("$steps.") and _COMMA_JOINED.search(value):
        parts = (reference_site(part) for part in _COMMA_JOINED.split(value))
        return tuple(site for site in parts if site is not None)
    if (site := reference_site(value)) is not None:
        return (site,)
    sites: list[ReferenceSite] = []
    if not _resolved_whole(value):
        sites.extend(_embedded_sites(value))
    if "{{" in value or "{%" in value:
        sites.extend(_template_sites(value))
    return tuple(sites)


def reference_site_leaves(value: object, path: str = "") -> Iterator[tuple[str, ReferenceSite]]:
    """Every chained value in an argument tree, with its site, at its leaf's path.

    Args:
        value: An argument value, possibly nested.
        path: The path of ``value`` (``""`` at the root).

    Yields:
        (consumer path, site) pairs; a composed leaf yields one pair per site.
    """
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                yield from reference_site_leaves(child, property_path(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from reference_site_leaves(child, f"{path}[{index}]")
    else:
        for site in value_sites(value):
            yield path, site


def _read_part(value: object, part: re.Match[str]) -> object:
    if not isinstance(value, dict):
        return None
    child = value.get(part[1])
    for raw_index in re.findall(r"\[(\d+)\]", part[2]):
        index = int(raw_index)
        if not isinstance(child, list) or index >= len(child):
            return None
        child = child[index]
    return child


def _canonical_leaf_reference(value: object, path: str) -> str | None:
    parts = path.removeprefix(".").split(".")
    if len(parts) > _MAX_PARTS:
        return None
    identity: str | None = None
    tail: list[str] = []
    for field in parts:
        part = _PATH_PART.fullmatch(field)
        if part is None:
            return None
        if isinstance(value, dict) and isinstance(value.get("_registry_id"), str):
            identity = value["_registry_id"]
            tail = []
        if identity:
            tail.append(field)
        value = _read_part(value, part)
    return f"$registry.{identity}.{'.'.join(tail)}" if identity and tail else None


def selected_reference_sources(
    arguments: Mapping[str, object],
    completed_steps: Mapping[str, object],
    context: Mapping[str, object],
) -> dict[str, str]:
    """Only plain references retain provenance; transformed text is not a typed fact."""
    selected: dict[str, str] = {}
    for path, reference in reference_leaves(arguments):
        match = _REFERENCE.fullmatch(reference)
        if match is None:
            continue
        root = completed_steps if match[1] == "steps" else context
        canonical = _canonical_leaf_reference(root.get(match[2]), match[3])
        if canonical is not None:
            selected[path] = canonical
    return selected
