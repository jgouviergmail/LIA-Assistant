#!/usr/bin/env python3
"""What the server's code declares, read by syntax (``architecture_measure.py``).

``scan`` parses every Python file of ``apps/api/src`` ONCE and keeps, per file, the
few facts the plan counts: the routes it declares, the tables its models name, the
manifests and semantic types it builds, the jobs it schedules. Nothing is matched
as text: a name in a comment or in a docstring declares nothing.

The other functions each read ONE source LIA keeps a list in (the startup steps,
the middlewares, the model slots, the Redis key families…). When such a source
stops looking the way its reader expects, the reader says so in ``problems``:
the generation then stops, and the function to adapt is the one that names it.

Standard library only.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from architecture_readers import (
    REGISTERED,
    Tree,
    constructor_calls,
    declared_routes,
    enum_members,
    keyword_values,
    parsed,
    registry_keys,
    syntax_of,
    table_classes,
    text_of,
)

API = "apps/api/src/"
AGENTS = API + "domains/agents/"
# The constructors whose calls the plan counts.
BUILT = ("ToolManifest", "AgentManifest", "SemanticType")
# How a table of Redis key families is typed: every table so typed is read.
SCOPED_TABLE = "dict[str, KeyScope]"
# Labels of the administration screen that sit beside the model slots without being one.
SLOT_LABELS_APART = frozenset(
    {"title", "description", "overridden", "default", "maxTokensAboveCap"}
)


@dataclass
class FileFacts:
    """What one Python file of the server declares, as far as the plan counts it.

    Attributes:
        endpoints: How many routes it declares.
        tables: The tables its model classes name, each with the tables it references.
        built: How many times it calls each counted constructor.
        jobs: The identifiers of the jobs it schedules.
    """

    endpoints: int = 0
    tables: list[tuple[str, list[str]]] = field(default_factory=list)
    built: dict[str, int] = field(default_factory=dict)
    jobs: list[str] = field(default_factory=list)


def _jobs(module: ast.AST, where: str, constants: dict[str, str], problems: list[str]) -> list[str]:
    """The ids of the ``add_job`` calls: a literal, or a constant of ``core/constants``."""
    ids: list[str] = []
    for line, value in keyword_values(module, "add_job", "id"):
        read = text_of(value, constants)
        if read is None:
            # APScheduler would draw a random id, or the id is computed: no label can match it.
            problems.append(f"{where}: the id of the job scheduled at line {line} was not read")
        else:
            ids.append(read)
    return ids


def read_file(source: str, where: str, constants: dict[str, str], problems: list[str]) -> FileFacts:
    """Read what one Python file declares.

    Args:
        source: The text of the file.
        where: Its repository path, for a sentence.
        constants: The string constants a job id may name.
        problems: Receives what could not be read.

    Returns:
        The facts of the file; none at all when it is not valid Python (and it is said).
    """
    module = parsed(source, where, problems)
    if module is None:
        return FileFacts()
    return FileFacts(
        endpoints=len(declared_routes(module, where, problems)),
        tables=table_classes(source, module, where, problems) if "__tablename__" in source else [],
        built=constructor_calls(module, BUILT),
        jobs=_jobs(module, where, constants, problems) if "add_job" in source else [],
    )


def scan(tree: Tree, constants: dict[str, str], problems: list[str]) -> dict[str, FileFacts]:
    """Read every Python file of the server once.

    Args:
        tree: The files of the repository.
        constants: The string constants of ``core/constants.py``.
        problems: Receives what could not be read.

    Returns:
        The facts of each file, by repository path.
    """
    return {
        path: read_file(tree.text(path), path, constants, problems)
        for path in tree.under(API, (".py",))
    }


# ------------------------------------------------------- one source, one list


def _lifespan(module: ast.AST) -> ast.AsyncFunctionDef | None:
    for node in ast.walk(module):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "lifespan":
            return node
    return None


def _call_of(statement: ast.stmt) -> str | None:
    """The ``module.function`` a statement calls, when calling it is what the statement does."""
    value = getattr(statement, "value", None)
    if isinstance(value, ast.Await):
        value = value.value
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Attribute):
        return None
    owner = value.func.value
    return f"{owner.id}.{value.func.attr}" if isinstance(owner, ast.Name) else None


def _statements(body: list[ast.stmt]) -> list[ast.stmt]:
    """The statements a block runs, in the order of the text, nested blocks included.

    A function or a class defined on the way is one statement: its body runs
    where it is called, not there.
    """
    found: list[ast.stmt] = []
    pending: list[ast.AST] = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.stmt):
            found.append(node)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                continue
        # The blocks of a statement, and those of its handlers and cases.
        pending += [
            child
            for child in ast.iter_child_nodes(node)
            if isinstance(child, ast.stmt | ast.ExceptHandler | ast.match_case)
        ]
    return sorted(found, key=lambda statement: (statement.lineno, statement.col_offset))


def startup_steps(main_source: str, problems: list[str]) -> list[str]:
    """The steps of the lifespan, in order, up to the point where the application serves.

    A step is a statement that calls ``module.function(...)``, awaited or not,
    assigned or not, behind a switch or not. A call that is only an argument of
    another is no step, and a log line is none either.

    Args:
        main_source: The text of ``main.py``.
        problems: Receives a lifespan that was not found.

    Returns:
        The ``module.function`` of each step.
    """
    module = parsed(main_source, "main.py", problems)
    lifespan = _lifespan(module) if module else None
    if lifespan is None:
        problems.append("startup steps: the lifespan of main.py was not read")
        return []
    steps: list[str] = []
    for statement in _statements(lifespan.body):
        value = getattr(statement, "value", None)
        if isinstance(value, ast.Yield):
            return steps
        called = _call_of(statement)
        if called and not called.startswith("logger."):
            steps.append(called)
    problems.append("startup steps: the lifespan of main.py never yields")
    return steps


def _added_middlewares(body: list[ast.stmt]) -> list[str | None]:
    """In order: each middleware a block adds, and ``None`` where it calls ``setup_middleware``."""
    added: list[str | None] = []
    for statement in _statements(body):
        value = getattr(statement, "value", None)
        if not isinstance(value, ast.Call):
            continue
        if isinstance(value.func, ast.Name) and value.func.id == "setup_middleware":
            added.append(None)
        elif isinstance(value.func, ast.Attribute) and value.func.attr == "add_middleware":
            first = value.args[0] if value.args else None
            if isinstance(first, ast.Name):
                added.append(first.id)
    return added


def middlewares(main_source: str, middleware_source: str, problems: list[str]) -> list[str]:
    """The middlewares in the order a request meets them: the last one added runs first.

    Args:
        main_source: The text of ``main.py``, which calls ``setup_middleware`` and may add more.
        middleware_source: The text of the module that defines ``setup_middleware``.
        problems: Receives a setup that was not found, or that nothing calls.

    Returns:
        The middleware classes, outermost first.
    """
    main_module = parsed(main_source, "main.py", problems)
    setup_module = parsed(middleware_source, "core/middleware.py", problems)
    setup = next(
        (
            node
            for node in ast.walk(setup_module or ast.Module(body=[], type_ignores=[]))
            if isinstance(node, ast.FunctionDef) and node.name == "setup_middleware"
        ),
        None,
    )
    inner = [name for name in _added_middlewares(setup.body if setup else []) if name]
    added: list[str] = []
    called = False
    for name in _added_middlewares(main_module.body if main_module else []):
        called = called or name is None
        added += inner if name is None else [name]
    if not inner or not called:
        problems.append("middlewares: setup_middleware, or its call in main.py, was not read")
    return list(reversed(added))


def chat_routes(router_source: str, problems: list[str]) -> list[str]:
    """The routes of the chat router, as ``METHOD /path``."""
    module = parsed(router_source, "agents/api/router.py", problems)
    routes = declared_routes(module, "agents/api/router.py", problems) if module else []
    unread = [method for method, path in routes if not path or method == REGISTERED]
    if unread or not routes:
        problems.append("chat routes: a route of agents/api/router.py was not read")
    return [f"{method} {path}" for method, path in routes if path and method != REGISTERED]


def model_slots(
    source: str, labelled: set[str], constants: dict[str, str], problems: list[str]
) -> list[str]:
    """The model slots, held to the labels the administration screen gives them.

    Args:
        source: The text of ``llm_config/constants.py``.
        labelled: The keys of the administration screen's slot labels.
        constants: The string constants a slot may be named by.
        problems: Receives a registry read in part, or a disagreement with the labels.

    Returns:
        The slots, sorted.
    """
    unread: list[str] = []
    slots = sorted(key for key, _ in registry_keys(source, "LLM_TYPES_REGISTRY", constants, unread))
    problems.extend(f"model slots: {problem}" for problem in unread)
    named = labelled - SLOT_LABELS_APART
    if set(slots) != named or len(set(slots)) != len(slots):
        apart = sorted(set(slots) ^ named)[:6]
        problems.append(
            f"model slots: the registry ({len(slots)}) and the administration labels "
            f"({len(named)}) disagree: {apart}"
        )
    return slots


def _scoped_tables(module: ast.Module) -> tuple[list[str], list[str]]:
    """The module-level tables of key families: those typed as one, and those only filled as one.

    Returns:
        The names annotated ``dict[str, KeyScope]``, in the order of the text, then
        the other module-level names assigned a dict that values a ``KeyScope.X``.
    """
    typed: list[str] = []
    untyped: list[str] = []
    for node in module.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if ast.unparse(node.annotation) == SCOPED_TABLE:
                typed.append(node.target.id)
                continue
            names, value = [node.target.id], node.value
        elif isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            value = node.value
        else:
            continue
        scoped = isinstance(value, ast.Dict) and any(
            isinstance(held, ast.Attribute) and ast.unparse(held.value) == "KeyScope"
            for held in value.values
        )
        if scoped:
            untyped += names
    return typed, untyped


def key_families(
    source: str, constants: dict[str, str], problems: list[str]
) -> tuple[list[tuple[str, str]], list[str]]:
    """The Redis key families with their scope, and the scopes in declared order.

    A family is an entry of ANY module-level table typed ``dict[str, KeyScope]``:
    LIA keeps two, the prefixes that end at a colon and the bare ones. A table
    that holds scoped entries without being typed as one is said, never skipped.
    """
    typed, untyped = _scoped_tables(syntax_of(source))
    unread = [
        f"table {name} holds scoped entries and is not typed {SCOPED_TABLE}" for name in untyped
    ]
    families: list[tuple[str, str]] = []
    for table in typed:
        families += registry_keys(source, table, constants, unread)
    problems.extend(f"Redis key families: {problem}" for problem in unread)
    scopes = [member.upper() for member in enum_members(source, "KeyScope")]
    undeclared = sorted({scope for _, scope in families} - set(scopes))
    if undeclared:
        problems.append(f"Redis key families: undeclared scopes {undeclared}")
    return families, scopes


def storage_roots(source: str, problems: list[str]) -> list[list[str]]:
    """One row per ``StorageRoot(...)`` declaration: setting, durability, layout."""
    rows: list[list[str]] = []
    for node in ast.walk(syntax_of(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != "StorageRoot":
            continue
        given = {kw.arg: kw.value for kw in node.keywords}
        setting, durability, layout = (
            given.get("setting"),
            given.get("durability"),
            given.get("layout"),
        )
        if (
            isinstance(setting, ast.Constant)
            and isinstance(durability, ast.Attribute)
            and isinstance(layout, ast.Attribute)
        ):
            rows.append([str(setting.value), durability.attr.lower(), layout.attr.lower()])
        else:
            problems.append(f"storage roots: declaration not read at line {node.lineno}")
    if not rows:
        problems.append("storage roots: nothing read")
    return rows


def stream_chunk_types(source: str, problems: list[str]) -> list[str]:
    """The values the ``type`` of a chat stream chunk may take, from its annotation."""
    types: list[str] = []
    chunk = next(
        (
            node
            for node in ast.walk(syntax_of(source))
            if isinstance(node, ast.ClassDef) and node.name == "ChatStreamChunk"
        ),
        None,
    )
    for item in chunk.body if chunk else []:
        if (
            isinstance(item, ast.AnnAssign)
            and isinstance(item.target, ast.Name)
            and item.target.id == "type"
            and isinstance(item.annotation, ast.Subscript)
        ):
            inner = item.annotation.slice
            elements = inner.elts if isinstance(inner, ast.Tuple) else [inner]
            types = [str(c.value) for c in elements if isinstance(c, ast.Constant)]
    if not types:
        problems.append("chat stream chunk types: nothing read")
    return types
