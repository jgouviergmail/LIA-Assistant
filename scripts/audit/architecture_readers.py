#!/usr/bin/env python3
"""Readers for the architecture plan (``architecture_measure.py``).

Two kinds of readers, and none imports the application: no setting, no secret, no
side effect.

* ``Tree`` answers "which files does the repository hold". Git decides it, never a
  walk of the disk: a folder left behind with nothing but caches, or a local file
  git ignores, is not part of the repository and is never counted.
* The others take the TEXT of one file and return what it declares, read by
  syntax (``ast``) wherever the file is Python: the members of an enum, the keys
  of a registry, the routes of a module, the tables of its models. A name in a
  comment or in a docstring declares nothing.

A reader that meets a construct it cannot follow SAYS so (a sentence in
``problems``, or ``None``) instead of returning a partial list: a count is exact,
or it does not exist.

Standard library only.
"""

from __future__ import annotations

import ast
import bisect
import json
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

# JSON-shaped data: the living maps, the plan files and the rows built from them.
Json = dict[str, Any]

DOCSTRING_RE = re.compile(r'^\s*(?:#[^\n]*\n\s*)*[rRuU]?("""|\'\'\')(.*?)\1', re.S)
FK_RE = re.compile(r"ForeignKey\(\s*[\"']([a-z0-9_]+)\.[a-z0-9_]+[\"']")
FK_CONSTRAINT_RE = re.compile(r"ForeignKeyConstraint\(\s*\[[^\]]*\]\s*,\s*\[([^\]]*)\]")
FK_TARGET_RE = re.compile(r"[\"']([a-z0-9_]+)\.[a-z0-9_]+[\"']")
# The methods that change a dict without an assignment this module could follow.
UNFOLLOWED_DICT_CALLS = frozenset({"update", "setdefault", "pop"})
# How a FastAPI module declares a route: a decorator named after its method, a
# decorator that takes its methods as an argument, or a registering call.
ROUTE_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options", "trace", "websocket"}
)
ROUTE_DECORATORS = frozenset({"api_route", "websocket_route", "route"})
ROUTE_CALLS = frozenset({"add_api_route", "add_websocket_route"})
# The method a registering call reads as: the call names its methods in an argument.
REGISTERED = "ROUTE"
GIT_FILES = ("ls-files", "-z", "--cached", "--others", "--exclude-standard")


# ------------------------------------------------------------------- the files


class Unreadable(ValueError):
    """A source the plan is built from could not be read; the sentence names it."""


def _short(path: Path) -> str:
    """A file by its folder and its name: enough to tell two ``plan.json`` apart."""
    return f"{path.parent.name}/{path.name}"


def read_text(path: Path, named: str | None = None) -> str:
    """A source file as text; an undecodable byte never stops a measurement.

    Args:
        path: The file.
        named: How a sentence names it; its folder and its name by default.

    Returns:
        Its text.

    Raises:
        Unreadable: The file is not there, or cannot be opened.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as failure:
        raise Unreadable(
            f"{named or _short(path)} could not be read ({failure.strerror})"
        ) from failure


def load_json(path: Path, named: str | None = None) -> Json:
    """A JSON object read from a file.

    Args:
        path: The file.
        named: How a sentence names it; its folder and its name by default.

    Returns:
        The object.

    Raises:
        Unreadable: The file is missing, is not JSON, or is not an object.
    """
    name = named or _short(path)
    try:
        data = json.loads(read_text(path, name))
    except json.JSONDecodeError as failure:
        raise Unreadable(f"{name} is not valid JSON: {failure}") from failure
    if not isinstance(data, dict):
        raise Unreadable(f"{name} is not a JSON object")
    return data


class Tree:
    """The files of the repository, as a commit of the whole working tree would hold them.

    That is: the files git tracks that are still there, plus the new files it does
    not ignore. A folder exists when it holds such a file.

    Attributes:
        root: The repository root.
        files: Every file, as a repository path, sorted.
    """

    def __init__(self, root: Path, files: Iterable[str]) -> None:
        self.root = root
        self.files = sorted(set(files))
        self._held = frozenset(self.files)

    @classmethod
    def of_repository(cls, root: Path) -> Tree:
        """Ask git which files the repository holds.

        Args:
            root: The repository root.

        Returns:
            The tree of the working copy.

        Raises:
            Unreadable: git is not there, or the folder is not a repository.
        """
        try:
            listed = subprocess.run(
                # -z: one raw path per NUL. Without it git quotes and escapes a name that
                # holds a non-ASCII character, and its first folder would read `"docs`.
                ["git", "-C", str(root), *GIT_FILES],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as failure:
            said = getattr(failure, "stderr", "") or str(failure)
            raise Unreadable(
                f"git did not list the files of the repository: {said.strip()}"
            ) from failure
        # A file git still tracks but the working copy deleted is gone.
        present = [p for p in listed.stdout.split("\0") if p and (root / p).is_file()]
        return cls(root, present)

    def under(self, folder: str, suffixes: tuple[str, ...] = ("",)) -> list[str]:
        """Every file below a folder, at any depth, ending in one of the suffixes."""
        prefix = folder.rstrip("/") + "/"
        # Sorted paths: those below a folder stand together, before `folder0`.
        start = bisect.bisect_left(self.files, prefix)
        end = bisect.bisect_left(self.files, prefix[:-1] + "0")
        return [p for p in self.files[start:end] if p.endswith(suffixes)]

    def own(self, folder: str, suffixes: tuple[str, ...] = ("",)) -> list[str]:
        """The NAMES of the files directly inside a folder, ending in one of the suffixes."""
        prefix = folder.rstrip("/") + "/"
        names = (p[len(prefix) :] for p in self.under(folder, suffixes))
        return [name for name in names if "/" not in name]

    def folders(self, folder: str) -> list[str]:
        """The folders directly inside a folder; a private one (``__name``) is left out."""
        prefix = folder.rstrip("/") + "/"
        inside = (p[len(prefix) :] for p in self.under(folder))
        names = {rest.split("/", 1)[0] for rest in inside if "/" in rest}
        return sorted(name for name in names if not name.startswith("__"))

    def has(self, path: str) -> bool:
        """Whether a repository path is a file, or a folder that holds one."""
        target = path.rstrip("/")
        at = bisect.bisect_left(self.files, target)
        if at < len(self.files) and self.files[at] == target:
            return True
        at = bisect.bisect_left(self.files, target + "/")
        return at < len(self.files) and self.files[at].startswith(target + "/")

    def is_file(self, path: str) -> bool:
        """Whether a repository path is a file of the repository."""
        return path in self._held

    def text(self, path: str) -> str:
        """The text of one file of the repository, and of no other file.

        A file git does not hold is never read, even when the disk has it: a local
        file an ignore rule hides must not reach a page the site publishes.

        Raises:
            Unreadable: The file is not one of the repository, or is gone; the
                sentence names its repository path.
        """
        if not self.is_file(path):
            raise Unreadable(f"{path} is not a file of the repository")
        return read_text(self.root / path, path)

    def json(self, path: str) -> Json:
        """The JSON object one file of the repository holds.

        Raises:
            Unreadable: The file is not one of the repository, or holds no JSON object.
        """
        if not self.is_file(path):
            raise Unreadable(f"{path} is not a file of the repository")
        return load_json(self.root / path, path)


def zones_of(files: Iterable[str]) -> dict[str, int]:
    """Group the files of the repository by zone.

    A zone is a top-level folder, or its sub-folder when it has one; ``apps/api``
    goes one level deeper, because its source, its tests and its migrations are
    three different things. A file at the root of the repository belongs to no zone.

    Args:
        files: Repository paths, as ``Tree.files`` holds them.

    Returns:
        The number of files of each zone.
    """
    zones: dict[str, int] = {}
    for path in files:
        parts = path.split("/")
        if len(parts) < 2:
            continue
        deep = parts[:2] == ["apps", "api"] and len(parts) > 3
        depth = 3 if deep else 2 if len(parts) > 2 else 1
        zone = "/".join(parts[:depth])
        zones[zone] = zones.get(zone, 0) + 1
    return zones


def docline(source: str, limit: int = 170) -> str:
    """The first sentence a module says of itself, verbatim, or nothing."""
    match = DOCSTRING_RE.match(source[:6000])
    if not match:
        return ""
    text = " ".join(match.group(2).strip().split())
    cut = re.search(r"(?<=[.!?])\s", text)
    if cut and cut.start() <= limit:
        text = text[: cut.start()]
    return text[:limit].rstrip()


def leaves(node: object) -> int:
    """The number of values a nested JSON object holds."""
    return sum(leaves(value) for value in node.values()) if isinstance(node, dict) else 1


def between(source: str, start: str, end: str | None) -> str | None:
    """The text from one marker up to the next occurrence of another.

    Args:
        source: The text to cut.
        start: Where the part begins (kept).
        end: Where it stops (left out), looked for AFTER ``start``; ``None`` runs
            to the end of the text.

    Returns:
        The part, or ``None`` when a marker is missing: the caller says which.
    """
    begin = source.find(start)
    if begin < 0:
        return None
    if end is None:
        return source[begin:]
    stop = source.find(end, begin + len(start))
    return None if stop < 0 else source[begin:stop]


# ------------------------------------------------------- Python read by syntax


def parsed(source: str, where: str, problems: list[str]) -> ast.Module | None:
    """The syntax tree of a Python source, or nothing and a sentence that names it."""
    try:
        return ast.parse(source)
    except SyntaxError as failure:
        problems.append(f"{where}: not valid Python at line {failure.lineno}")
        return None


def syntax_of(source: str) -> ast.Module:
    """The syntax tree of a Python source; an empty one when it is not valid Python.

    A file somebody is in the middle of editing declares nothing: the reader of
    one of its lists then finds none and says so, and ``parsed`` (which the scan
    of the server runs over every file) names the file and the line.
    """
    try:
        return ast.parse(source)
    except SyntaxError:
        return ast.Module(body=[], type_ignores=[])


def _named(node: ast.AST) -> str:
    """The name an expression is: ``Literal`` for ``Literal`` and for ``typing.Literal``."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _class_named(source: str, class_name: str) -> ast.ClassDef | None:
    for node in ast.walk(syntax_of(source)):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return node
    return None


def enum_members(source: str, class_name: str) -> list[str]:
    """The members of an Enum class: each one's text, or its name when it has none.

    Args:
        source: The text of the module.
        class_name: The Enum class.

    Returns:
        One entry per member, in order; nothing when the class is not there.
    """
    found = _class_named(source, class_name)
    members: list[str] = []
    for node in found.body if found else []:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or not target.id.isupper():
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            members.append(value.value)
        else:
            members.append(target.id)
    return members


def class_fields(source: str, class_name: str) -> list[str]:
    """The annotated attributes a class declares in its body, in order.

    Args:
        source: The text of the module.
        class_name: The class (a dataclass, a Pydantic model).

    Returns:
        The attribute names; nothing when the class is not there.
    """
    found = _class_named(source, class_name)
    return [
        node.target.id
        for node in (found.body if found else [])
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    ]


def keys_built_by(source: str, call_name: str) -> list[str]:
    """The text keys of every dict literal whose value is a call to one name.

    Args:
        source: The text of the module.
        call_name: The class or function the values are built by.

    Returns:
        The keys, in the order of the text.
    """
    keys: list[str] = []
    for node in ast.walk(syntax_of(source)):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if (
                isinstance(key, ast.Constant)
                and isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == call_name
            ):
                keys.append(str(key.value))
    return keys


def literal_alias(source: str, name: str) -> list[str]:
    """The texts of a module-level ``NAME = Literal["a", "b"]`` alias, in order.

    Args:
        source: The text of the module.
        name: The alias.

    Returns:
        The texts; nothing when the alias is not there or is not such a ``Literal``.
    """
    for node in syntax_of(source).body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        named = any(isinstance(target, ast.Name) and target.id == name for target in targets)
        if named and isinstance(value, ast.Subscript) and _named(value.value) == "Literal":
            inner = value.slice
            items = inner.elts if isinstance(inner, ast.Tuple) else [inner]
            return [str(item.value) for item in items if isinstance(item, ast.Constant)]
    return []


def constructor_calls(module: ast.AST, names: Iterable[str]) -> dict[str, int]:
    """How many times a module calls each of these names: ``Name(...)``, never its mention.

    Args:
        module: The syntax tree of the module.
        names: The classes or functions whose calls are counted.

    Returns:
        The number of calls of each name the module calls at least once.
    """
    wanted = frozenset(names)
    counted: dict[str, int] = {}
    for node in ast.walk(module):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in wanted:
                counted[node.func.id] = counted.get(node.func.id, 0) + 1
    return counted


def method_calls(module: ast.AST, method: str) -> int:
    """How many times a module calls a method of that name: ``anything.method(...)``."""
    return sum(
        1
        for node in ast.walk(module)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == method
    )


def _method_on_a_name(call: ast.AST) -> tuple[str, str, str] | None:
    """For ``owner.method(first, ...)``: the owner, the method and the first text argument."""
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
        return None
    if not isinstance(call.func.value, ast.Name):
        return None
    first = call.args[0] if call.args else None
    path = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else ""
    return call.func.value.id, call.func.attr, path


def declared_routes(module: ast.AST, where: str, problems: list[str]) -> list[tuple[str, str]]:
    """The routes a module declares, as (METHOD, path) pairs in the order of the text.

    A route is a decorator ``@router.get("/x")`` on a function, where the object is
    ``app`` or carries ``router`` in its name, or a registering call
    ``router.add_api_route("/x", handler)``. A decorator that takes its methods as
    an argument (``api_route``) and a registering call read ``ROUTE``. A path that
    is not a literal reads as an empty text: the route still counts.

    Args:
        module: The syntax tree of the module.
        where: The module's path, for a sentence.
        problems: Receives a route decorator on an object this reader does not know.

    Returns:
        One pair per declared route.
    """
    routes: list[tuple[int, str, str]] = []
    for node in ast.walk(module):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for decorator in node.decorator_list:
                found = _method_on_a_name(decorator)
                if found is None or found[1] not in ROUTE_METHODS | ROUTE_DECORATORS:
                    continue
                owner, method, path = found
                if owner == "app" or "router" in owner:
                    named = REGISTERED if method in ROUTE_DECORATORS else method.upper()
                    routes.append((decorator.lineno, named, path))
                else:
                    problems.append(
                        f"{where}: line {decorator.lineno} declares {owner}.{method}(...) on an "
                        "object this reader does not know as a router"
                    )
        else:
            found = _method_on_a_name(node)
            if found is not None and found[1] in ROUTE_CALLS:
                routes.append((getattr(node, "lineno", 0), REGISTERED, found[2]))
    return [(method, path) for _, method, path in sorted(routes)]


def keyword_values(module: ast.AST, method: str, keyword: str) -> list[tuple[int, ast.expr | None]]:
    """For every call ``x.method(...)``: its line, and the value given to one keyword or nothing."""
    values: list[tuple[int, ast.expr | None]] = []
    for node in ast.walk(module):
        if isinstance(node, ast.Call) and _named(node.func) == method:
            given = [kw.value for kw in node.keywords if kw.arg == keyword]
            values.append((node.lineno, given[0] if given else None))
    return sorted(values, key=lambda value: value[0])


# ------------------------------------------------- registries read by syntax


def str_constants(source: str) -> dict[str, str]:
    """The module-level ``NAME = "text"`` assignments of a source file."""
    constants: dict[str, str] = {}
    for node in syntax_of(source).body:
        if isinstance(node, ast.Assign):
            names = [t for t in node.targets if isinstance(t, ast.Name)]
            value: ast.expr | None = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names, value = [node.target], node.value
        else:
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            for name in names:
                constants[name.id] = value.value
    return constants


def text_of(node: ast.AST | None, constants: dict[str, str]) -> str | None:
    """The text an expression is: a literal, or a known string constant; else nothing."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return constants.get(node.id) if isinstance(node, ast.Name) else None


class _Registry:
    """One module-level dict registry being read: its entries, and what was not followed."""

    def __init__(self, name: str, constants: dict[str, str], problems: list[str]) -> None:
        self.name = name
        self.constants = constants
        self.problems = problems
        self.found: list[tuple[str, str]] = []

    def take(self, key: ast.AST | None, value_name: str, what: str, line: object) -> None:
        """Keep one entry, or say that its key was not read."""
        read = text_of(key, self.constants)
        if read is None:
            self.problems.append(f"{self.name}: {what} not read at line {line}")
        else:
            self.found.append((read, value_name))

    def literal_of(self, node: ast.stmt) -> ast.expr | None:
        """The value assigned to the registry by this statement, if it assigns it."""
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            return node.value if node.target.id == self.name else None
        if isinstance(node, ast.Assign):
            named = any(isinstance(t, ast.Name) and t.id == self.name for t in node.targets)
            return node.value if named else None
        return None

    def stores(self, node: ast.AST) -> list[ast.Subscript]:
        """The ``REGISTRY[key] = ...`` writes a statement holds."""
        return [
            sub
            for sub in ast.walk(node)
            if isinstance(sub, ast.Subscript)
            and isinstance(sub.value, ast.Name)
            and sub.value.id == self.name
            and isinstance(sub.ctx, ast.Store)
        ]

    def read_literal(self, literal: ast.expr, line: int) -> None:
        """``REGISTRY = {key: value, ...}``."""
        if not isinstance(literal, ast.Dict):
            self.problems.append(f"{self.name}: not a dict literal at line {line}")
            return
        for key, value in zip(literal.keys, literal.values, strict=True):
            self.take(key, _named(value), "key", getattr(key, "lineno", "?"))

    def read_loop(self, loop: ast.For, write: ast.Subscript) -> None:
        """``for key, ... in (literal items): REGISTRY[key] = ...``."""
        target = loop.target
        first = target.elts[0] if isinstance(target, ast.Tuple) else target
        index = write.slice
        by_loop_name = (
            isinstance(first, ast.Name) and isinstance(index, ast.Name) and index.id == first.id
        )
        if not by_loop_name or not isinstance(loop.iter, ast.Tuple | ast.List):
            self.problems.append(f"{self.name}: loop not read at line {loop.lineno}")
            return
        for item in loop.iter.elts:
            head = item.elts[0] if isinstance(item, ast.Tuple | ast.List) else item
            self.take(head, "", "loop item", item.lineno)

    def read_statement(self, node: ast.stmt) -> None:
        """Follow one module-level statement."""
        literal = self.literal_of(node)
        if literal is not None:
            self.read_literal(literal, node.lineno)
            return
        writes = self.stores(node)
        if isinstance(node, ast.For) and writes:
            self.read_loop(node, writes[0])
            return
        for write in writes:
            self.take(write.slice, "", "assignment", write.lineno)
        for call in ast.walk(node):
            found = _method_on_a_name(call)
            if found is not None and found[0] == self.name and found[1] in UNFOLLOWED_DICT_CALLS:
                line = getattr(call, "lineno", "?")
                self.problems.append(f"{self.name}: {found[1]}() not read at line {line}")


def registry_keys(
    source: str, name: str, known: dict[str, str], problems: list[str]
) -> list[tuple[str, str]]:
    """Read the keys of a module-level dict registry, and the name each value carries.

    Follows the three ways such a registry is filled: its literal, a loop over a
    literal tuple that assigns into it, and direct assignments. Anything else is
    reported: a registry read in part would give a count that looks exact.

    Args:
        source: The text of the module.
        name: The registry's variable name.
        known: String constants a key may name instead of a literal.
        problems: Receives what could not be followed.

    Returns:
        One ``(key, value name)`` pair per entry; the value name is the attribute
        or variable a value is (``KeyScope.GLOBAL`` gives ``GLOBAL``), or nothing.
    """
    registry = _Registry(name, {**known, **str_constants(source)}, problems)
    for node in syntax_of(source).body:
        registry.read_statement(node)
    if not registry.found:
        problems.append(f"{name}: nothing read")
    return registry.found


# ------------------------------------------------------ models and Compose files


def foreign_keys(block: str, own_table: str, problems: list[str]) -> list[str]:
    """The tables a model class references, composite constraints included.

    Args:
        block: The text of ONE model class.
        own_table: The table the class declares; a self-reference is left out.
        problems: Receives a foreign key written in a form this reader does not know.

    Returns:
        The referenced tables, sorted.
    """
    named = set(FK_RE.findall(block))
    for targets in FK_CONSTRAINT_RE.findall(block):
        named |= set(FK_TARGET_RE.findall(targets))
    written = len(re.findall(r"ForeignKey(?:Constraint)?\(", block))
    read = len(FK_RE.findall(block)) + len(FK_CONSTRAINT_RE.findall(block))
    if written != read:
        problems.append(f"table {own_table}: {written - read} foreign key(s) not read")
    return sorted(named - {own_table})


def _table_name(node: ast.ClassDef) -> str | None:
    """The table a model class names: its text, "" when it is no literal, or nothing."""
    for item in node.body:
        if isinstance(item, ast.Assign):
            targets, value = item.targets, item.value
        elif isinstance(item, ast.AnnAssign) and item.value is not None:
            targets, value = [item.target], item.value
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in targets):
            return text_of(value, {}) or ""
    return None


def table_classes(
    source: str, module: ast.AST, where: str, problems: list[str]
) -> list[tuple[str, list[str]]]:
    """The tables the model classes of a module declare, each with the tables it references.

    Args:
        source: The text of the module.
        module: Its syntax tree.
        where: The module's path, for a sentence.
        problems: Receives a table name or a foreign key that could not be read.

    Returns:
        One ``(table, referenced tables)`` pair per model class, in the order of the text.
    """
    classes = sorted(
        (node for node in ast.walk(module) if isinstance(node, ast.ClassDef)),
        key=lambda node: node.lineno,
    )
    tables: list[tuple[str, list[str]]] = []
    for node in classes:
        name = _table_name(node)
        if name is None:
            continue
        if not name:
            problems.append(f"{where}: a table name is not a text at line {node.lineno}")
            continue
        block = ast.get_source_segment(source, node) or ""
        tables.append((name, foreign_keys(block, name, problems)))
    return tables


def _service_setting(service: Json, key: str, value: str) -> None:
    """Keep the one-line settings of a Compose service this plan shows."""
    if key == "image":
        # The default of `${VAR:-image}`, without the digest that pins it.
        service["image"] = re.sub(r"^\$\{[A-Z_]+:-([^}]+)\}$", r"\1", value.split("@")[0])
    elif key == "profiles":
        service["profiles"] = re.findall(r'"([^"]+)"', value)


def compose_services(text: str) -> list[Json]:
    """The services of a Compose file: image, profiles, networks, published ports.

    Args:
        text: The text of the Compose file.

    Returns:
        One row per service: ``n``, ``image``, ``profile`` (its profiles, joined;
        empty for a service every start runs), ``nets`` and ``ports``.
    """
    services: list[Json] = []
    current: Json | None = None
    section: str | None = None
    inside = False
    for line in text.splitlines():
        if re.match(r"^services:\s*$", line):
            inside = True
            continue
        inside = inside and not re.match(r"^[a-zA-Z]", line)
        if not inside:
            continue
        header = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
        if header:
            current = {"n": header.group(1), "image": "", "profiles": [], "nets": [], "ports": []}
            services.append(current)
            section = None
            continue
        if current is None:
            continue
        key = re.match(r"^    ([a-z_]+):\s*(.*)$", line)
        if key:
            section = key.group(1)
            _service_setting(current, section, key.group(2).split("#")[0].strip())
            continue
        item = re.match(r"^      -\s*\"?([^\"#]+?)\"?\s*(#.*)?$", line)
        if item and section in ("networks", "profiles"):
            current["nets" if section == "networks" else "profiles"].append(item.group(1).strip())
        elif item and section == "ports":
            current["ports"].append(re.sub(r"\$\{[A-Z_]+:-(\d+)\}", r"\1", item.group(1).strip()))
    return [
        {
            "n": service["n"],
            "image": service["image"],
            "profile": ", ".join(service["profiles"]),
            "nets": service["nets"],
            "ports": service["ports"],
        }
        for service in services
    ]
