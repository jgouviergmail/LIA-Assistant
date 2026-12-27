"""What becomes of a model's reply, and who asks again, read in the syntax of a source tree.

A reply is what a model call returns, or each chunk it streams. It is followed by name, through
an assignment, a loop, a function that returns it and a function that is handed it, in the same
module or imported from ``src``, until a DOOR takes it: a function that reads the provider's own
verdict before a word of it. What the walk cannot follow (an attribute, a container, a callback)
is reported as unread rather than passed over.

A model is asked again when a handler around a call that reaches one calls one too, or lets the
code go on to a second call, by none of the rules that say whether it may. Two things escape this
reading: a failure carried as a VALUE (a result object, ``None``), which leaves no handler, and a
method called on an object whose class the call does not name.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field

#: How a library's model is asked. A graph, an agent or a tool answers to the same names: the
#: guard says which places those are.
_LIBRARY = frozenset({"ainvoke", "invoke", "astream"})
#: Our own functions that hand a raw reply back.
_OURS = frozenset({"invoke_with_instrumentation"})
#: The structured door, which asks and reads: its answer is an object, never a reply.
_STRUCTURED = frozenset({"get_structured_output", "get_structured_output_with_retry"})
_ASKING = _LIBRARY | _OURS | _STRUCTURED
#: Whether a failed call may be asked again, in the same form or in another one (ADR-221).
RELAUNCH_RULES = frozenset(
    {"caller_may_relaunch", "may_be_asked_again", "may_send_in_another_form"}
)
_WORDS = frozenset({"text", "content", "content_blocks"})
#: A name a module calls, or imports under another name; and the modules it imports from.
_MENTIONED = re.compile(r"\b(\w+)(?=\(| as )")
_IMPORTED = re.compile(r"^[ \t]*from[ \t]+(\.*)([\w.]*)[ \t]+import\b", re.MULTILINE)

type _Function = ast.FunctionDef | ast.AsyncFunctionDef


def _called(call: ast.Call) -> str:
    return call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", "")


def _own(node: ast.AST) -> Iterator[ast.AST]:
    """The nodes under one, without the bodies of the functions written inside it."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        each = stack.pop()
        yield each
        if not isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            stack.extend(ast.iter_child_nodes(each))


def _source(path: str, dots: int, module: str) -> str:
    """The module an import of ``path`` names, relative to ``src`` and without its suffix."""
    if not dots:
        return module.removeprefix("src.").replace(".", "/") if module.startswith("src.") else ""
    return "/".join([*path.split("/")[:-dots], *filter(None, module.split("."))])


class _Module:
    """One parsed module: its functions by name, its classes, where its imported names live."""

    def __init__(self, path: str, source: str) -> None:
        self.functions: dict[str, list[_Function]] = {}
        self.classes: set[str] = set()
        self.imports: dict[str, tuple[str, str]] = {}
        self.calls: set[str] = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                self.functions.setdefault(node.name, []).append(node)
            elif isinstance(node, ast.ClassDef):
                self.classes.add(node.name)
            elif isinstance(node, ast.Call):
                self.calls.add(_called(node))
            elif isinstance(node, ast.ImportFrom):
                home = _source(path, node.level, node.module or "")
                for alias in node.names:
                    self.imports[alias.asname or alias.name] = (home, alias.name)


class SourceTree:
    """The modules of ``src`` by relative path, each parsed when something leads to it.

    A place is a function of one of them, written ``path/to/module.py::function``.
    """

    def __init__(self, sources: Mapping[str, str]) -> None:
        """Keep the text of each module, by its path relative to ``src``."""
        self._sources = sources
        self._mentioned = {p: frozenset(_MENTIONED.findall(t)) for p, t in sources.items()}
        self._parsed: dict[str, _Module] = {}
        self._importers: dict[str, set[str]] = {}
        for path, text in sources.items():
            for dots, module in _IMPORTED.findall(text):
                self._importers.setdefault(_source(path, len(dots), module), set()).add(path)

    def _module(self, path: str) -> _Module:
        if path not in self._parsed:
            self._parsed[path] = _Module(path, self._sources[path])
        return self._parsed[path]

    def functions(self, place: str) -> list[_Function]:
        """The function a place names, or the methods that share its name."""
        path, name = place.split("::")
        return self._module(path).functions.get(name, [])

    def places(self, path: str) -> list[str]:
        """Every place of a module."""
        return [f"{path}::{name}" for name in self._module(path).functions]

    def calling(self, names: Collection[str]) -> set[str]:
        """The modules that call one of these names."""
        return {path for path, said in self._mentioned.items() if not said.isdisjoint(names)}

    def callers(self, places: Iterable[str]) -> set[str]:
        """The modules one of these places can be called from by its name, its own included."""
        found: set[str] = set()
        for place in places:
            path, name = place.split("::")
            importing = set(self._importers.get(path.removesuffix(".py"), ()))
            for package in [each for each in importing if each.endswith("/__init__.py")]:
                importing |= self._importers.get(package.removesuffix("/__init__.py"), set())
            found |= {path, *(each for each in importing if name in self._mentioned[each])}
        return found

    def _home(self, path: str, name: str) -> tuple[str, str] | None:
        """The module that defines a name another one uses, and the name it has there."""
        seen: set[tuple[str, str]] = set()
        while (path, name) not in seen:
            seen.add((path, name))
            module = self._module(path)
            if name in module.functions or name in module.classes:
                return path, name
            source, name = module.imports.get(name, ("", name))
            homes = [
                each for each in (f"{source}.py", f"{source}/__init__.py") if each in self._sources
            ]
            if not homes:
                return None
            path = homes[0]
        return None

    def target(self, path: str, call: ast.Call) -> str | None:
        """The place a call reaches, when it names it: a function, or a method and its class."""
        match call.func:
            case ast.Name(id=name):
                home = self._home(path, name)
                name = home[1] if home else name
            case ast.Attribute(value=ast.Name(id="self" | "cls"), attr=name):
                home = (path, name)
            case ast.Attribute(value=ast.Name(id=owner), attr=name) | ast.Attribute(
                value=ast.Call(func=ast.Name(id=owner)), attr=name
            ):
                home = self._home(path, owner)
            case _:
                return None
        if home is None or name not in self._module(home[0]).functions:
            return None
        return f"{home[0]}::{name}"

    def asks(self, path: str, call: ast.Call) -> bool:
        """Whether a call hands a raw reply back, as a model answers it."""
        name = _called(call)
        return name in _OURS or (name in _LIBRARY and self.target(path, call) is None)

    def lent_models(self) -> set[str]:
        """The modules that take a model from the factory and never ask it anything themselves."""
        return {
            path
            for path in self.calling({"get_llm"})
            if "get_llm" in self._module(path).calls
            and self._module(path).calls.isdisjoint(_ASKING)
        }


@dataclass
class Replies:
    """The places that do not take a reply to a door.

    Attributes:
        by_hand: Reads the words of a reply itself.
        unread: Asks, and neither it nor the caller it returns the reply to takes it to a door.
    """

    by_hand: set[str] = field(default_factory=set)
    unread: set[str] = field(default_factory=set)


class _Walk:
    """The fixed point: what is handed a reply, what returns one, what takes it to a door."""

    def __init__(self, tree: SourceTree, doors: frozenset[str]) -> None:
        self._tree = tree
        self._doors = doors
        self.handed: dict[str, set[str]] = {}
        self.returning: set[str] = set()
        self.heard: set[str] = set()
        self.judged: set[str] = set()

    def is_reply(self, path: str, value: ast.AST | None, names: set[str]) -> bool:
        """Whether an expression IS a reply: a name that holds one, or a call that returns one."""
        match value:
            case ast.Await(value=inner) | ast.NamedExpr(value=inner):
                return self.is_reply(path, inner, names)
            case ast.IfExp(body=body, orelse=orelse):
                return any(self.is_reply(path, branch, names) for branch in (body, orelse))
            case ast.BoolOp(values=values):
                return any(self.is_reply(path, each, names) for each in values)
            case ast.Name(id=name):
                return name in names
            case ast.Call():
                target = self._tree.target(path, value)
                if self._tree.asks(path, value) or target in self.returning:
                    return True
                # ``asyncio.wait_for(model.ainvoke(...))``: the coroutine passes through.
                return target is None and any(
                    isinstance(given, ast.Call) and self.is_reply(path, given, names)
                    for given in value.args
                )
        return False

    def replies(self, place: str, function: _Function) -> set[str]:
        """The names of a function that hold a reply."""
        path = place.split("::")[0]
        names = set(self.handed.get(place, ()))
        size = -1
        while size != len(names):
            size = len(names)
            for node in _own(function):
                match node:
                    case (
                        ast.Assign(targets=[ast.Name(id=name)], value=value)
                        | ast.AnnAssign(target=ast.Name(id=name), value=value)
                        | ast.NamedExpr(target=ast.Name(id=name), value=value)
                        | ast.For(target=ast.Name(id=name), iter=value)
                        | ast.AsyncFor(target=ast.Name(id=name), iter=value)
                        | ast.comprehension(target=ast.Name(id=name), iter=value)
                    ) if self.is_reply(path, value, names):
                        names.add(name)
        return names

    def _hand_over(self, place: str, call: ast.Call, names: set[str]) -> bool:
        """Follow a reply into the function it is handed to; whether anything was learnt."""
        path = place.split("::")[0]
        target = self._tree.target(path, call)
        if target is None:
            return False
        learnt = False
        for function in self._tree.functions(target):
            parameters = [each.arg for each in (*function.args.posonlyargs, *function.args.args)]
            if parameters[:1] in (["self"], ["cls"]):
                parameters = parameters[1:]
            given = [*zip(parameters, call.args, strict=False)]
            given += [(each.arg, each.value) for each in call.keywords if each.arg]
            for parameter, value in given:
                if not self.is_reply(path, value, names):
                    continue
                if (target in self._doors or target in self.judged) and place not in self.judged:
                    self.judged.add(place)
                    learnt = True
                if target not in self._doors and parameter not in self.handed.get(target, ()):
                    self.handed.setdefault(target, set()).add(parameter)
                    learnt = True
        return learnt

    def visit(self, place: str) -> bool:
        """Read one place again with what is known by now; whether anything was learnt."""
        path, learnt = place.split("::")[0], False
        for function in self._tree.functions(place):
            names = self.replies(place, function)
            for node in _own(function):
                if isinstance(node, ast.Call):
                    learnt |= self._hand_over(place, node, names)
                    target = self._tree.target(path, node)
                    if target in self.returning and target not in self.heard:
                        self.heard.add(str(target))
                        learnt = True
                elif isinstance(node, ast.Return | ast.Yield) and place not in self.returning:
                    if self.is_reply(path, node.value, names):
                        self.returning.add(place)
                        learnt = True
        return learnt

    def reads_by_hand(self, place: str) -> bool:
        """Whether a place takes the words of a reply itself."""
        path = place.split("::")[0]
        for function in self._tree.functions(place):
            names = self.replies(place, function)
            for node in _own(function):
                match node:
                    case ast.Attribute(value=said, attr=word) if word in _WORDS:
                        pass
                    case ast.FormattedValue(value=said):
                        pass
                    case ast.Call(func=ast.Name(id="str" | "repr"), args=[said, *_]):
                        pass
                    case ast.Call(func=ast.Name(id="getattr"), args=[said, ast.Constant(word), *_]):
                        if word not in _WORDS:
                            continue
                    case _:
                        continue
                if self.is_reply(path, said, names):
                    return True
        return False

    def asks(self, place: str) -> bool:
        """Whether a place asks a model itself."""
        path = place.split("::")[0]
        return any(
            isinstance(node, ast.Call) and self._tree.asks(path, node)
            for function in self._tree.functions(place)
            for node in _own(function)
        )


def follow_replies(
    tree: SourceTree, *, doors: Collection[str], not_a_model: Collection[str] = ()
) -> Replies:
    """Follow every reply of a source tree to a door.

    Args:
        tree: The source tree.
        doors: The places that judge a reply: the walk stops there, what a door calls is its own.
        not_a_model: The places that ask something else by the same name (a tool, a graph).

    Returns:
        The places that read a reply by hand, and those whose reply no door takes.
    """
    walk = _Walk(tree, frozenset(doors))
    skipped = {*doors, *not_a_model}
    places: list[str] = []
    learnt = True
    while learnt:
        learnt = False
        paths = {place.split("::")[0] for place in walk.handed}
        paths |= tree.calling(_LIBRARY | _OURS) | tree.callers(walk.returning)
        places = [each for path in sorted(paths) for each in tree.places(path)]
        places = [place for place in places if place not in skipped]
        for place in places:
            learnt |= walk.visit(place)
    found = Replies(by_hand={place for place in places if walk.reads_by_hand(place)})
    for place in places:
        left_to_a_caller = place in walk.returning and place in walk.heard
        if walk.asks(place) and place not in walk.judged and not left_to_a_caller:
            found.unread.add(place)
    return found


class _Reach:
    """Which calls end at a model, through functions called by their name."""

    def __init__(self, tree: SourceTree, not_a_model: Collection[str]) -> None:
        self._tree = tree
        self.places: set[str] = set()
        paths = tree.calling(_ASKING)
        while more := {
            place
            for path in paths
            for place in tree.places(path)
            if place not in self.places
            and place not in not_a_model
            and any(self.asks(path, function.body) for function in tree.functions(place))
        }:
            self.places |= more
            paths = tree.callers(more)

    def asks(self, path: str, block: Iterable[ast.stmt]) -> bool:
        """Whether a block reaches a model."""
        return any(
            isinstance(node, ast.Call)
            and (
                _called(node) in _STRUCTURED
                or self._tree.asks(path, node)
                or self._tree.target(path, node) in self.places
            )
            for statement in block
            for node in (statement, *_own(statement))
        )

    def again(self, path: str, block: list[ast.stmt], looping: bool = False) -> bool:
        """Whether a block asks a model again after a failure, by no rule."""
        for index, statement in enumerate(block):
            if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                continue
            if isinstance(statement, ast.Try) and self.asks(path, statement.body):
                goes_on = looping or self.asks(path, block[index + 1 :])
                if any(self._asks_again(path, each, goes_on) for each in statement.handlers):
                    return True
            loops = looping or isinstance(statement, ast.For | ast.AsyncFor | ast.While)
            inside = [getattr(statement, part, None) for part in ("body", "orelse", "finalbody")]
            inside += [each.body for each in getattr(statement, "handlers", [])]
            inside += [each.body for each in getattr(statement, "cases", [])]
            if any(isinstance(each, list) and self.again(path, each, loops) for each in inside):
                return True
        return False

    def _asks_again(self, path: str, handler: ast.ExceptHandler, goes_on: bool) -> bool:
        if any(_called(n) in RELAUNCH_RULES for n in ast.walk(handler) if isinstance(n, ast.Call)):
            return False
        leaves = isinstance(handler.body[-1], ast.Raise | ast.Return | ast.Break)
        return self.asks(path, handler.body) or (goes_on and not leaves)


def asked_again(tree: SourceTree, *, not_a_model: Collection[str] = ()) -> set[str]:
    """The places that ask a model again after a failure, by none of :data:`RELAUNCH_RULES`.

    Args:
        tree: The source tree.
        not_a_model: The places that ask something else by the same name (a tool).

    Returns:
        The places holding a handler, around a call that reaches a model, after which a model is
        asked again: in the handler, by the loop around it, or further down the same block.
    """
    reach = _Reach(tree, not_a_model)
    return {
        place
        for place in reach.places
        if any(reach.again(place.split("::")[0], each.body) for each in tree.functions(place))
    }


__all__ = ["RELAUNCH_RULES", "Replies", "SourceTree", "asked_again", "follow_replies"]
