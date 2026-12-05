#!/usr/bin/env python3
"""A PromQL reader for what the dashboards and the rule files write.

The dashboard guard has to know what an expression READS — which series, under
which matchers, grouped by which labels, joined how — and it runs where no
Prometheus does (the unit suite, the CI ``observability`` job with nothing but
PyYAML). A regular expression cannot answer: it reads ``sum by (le) (...)`` and
a label matcher the same way. This module parses the language instead, and keeps
each node's position in the source so that a rule can rewrite exactly the token
it means.

Grafana's variables are part of the language here: ``$__rate_interval`` inside a
range, ``$var`` inside a string. They are read as they stand, never substituted.

Proven against Prometheus' own parser (``/api/v1/parse_query``) on every
expression of the tree — ``apps/api/tests/unit/test_promql_reader.py`` holds the
constructs that comparison covered.

Standard library only.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

AGGREGATIONS = frozenset(
    {
        "sum", "min", "max", "avg", "group", "stddev", "stdvar", "count", "count_values",
        "bottomk", "topk", "quantile", "limitk", "limit_ratio",
    }
)  # fmt: skip
#: Aggregations whose first argument is a parameter, not the vector.
PARAMETRIZED = frozenset({"count_values", "bottomk", "topk", "quantile", "limitk", "limit_ratio"})
SET_OPERATORS = frozenset({"and", "or", "unless"})
COMPARISONS = frozenset({"==", "!=", "<=", "<", ">=", ">"})
_PRECEDENCE = {
    "or": 1,
    "and": 2, "unless": 2,
    "==": 3, "!=": 3, "<=": 3, "<": 3, ">=": 3, ">": 3,
    "+": 4, "-": 4,
    "*": 5, "/": 5, "%": 5, "atan2": 5,
    "^": 6,
}  # fmt: skip
_KEYWORD_OPERATORS = frozenset({"and", "or", "unless", "atan2"})


class PromQLError(ValueError):
    """An expression this reader cannot parse."""


# --------------------------------------------------------------------------- nodes


@dataclass
class Node:
    """A parsed expression; ``start``/``end`` are offsets into the source."""

    start: int = field(default=0, kw_only=True)
    end: int = field(default=0, kw_only=True)


@dataclass(frozen=True)
class Matcher:
    """One ``label <op> "value"`` of a selector."""

    name: str
    op: str
    value: str


@dataclass
class Number(Node):
    text: str = ""


@dataclass
class String(Node):
    value: str = ""


@dataclass
class Selector(Node):
    """A vector selector, or a matrix selector when ``range`` is set."""

    name: str | None = None
    matchers: tuple[Matcher, ...] = ()
    range: str | None = None
    #: Offsets of the range text between its brackets, for a rewrite.
    range_span: tuple[int, int] | None = None
    offset: str | None = None


@dataclass
class Subquery(Node):
    expr: Node = field(default_factory=Node)
    range: str = ""
    step: str = ""
    range_span: tuple[int, int] | None = None


@dataclass
class Call(Node):
    func: str = ""
    args: list[Node] = field(default_factory=list)


@dataclass
class Aggregation(Node):
    op: str = ""
    grouping: tuple[str, ...] = ()
    without: bool = False
    param: Node | None = None
    expr: Node = field(default_factory=Node)


@dataclass
class Binary(Node):
    op: str = ""
    lhs: Node = field(default_factory=Node)
    rhs: Node = field(default_factory=Node)
    return_bool: bool = False
    #: ``on``, ``ignoring`` or None when the operator carries no matching clause.
    matching: str | None = None
    matching_labels: tuple[str, ...] = ()
    #: ``left``, ``right`` or None.
    group: str | None = None
    include: tuple[str, ...] = ()
    #: Offsets of the operator token itself.
    op_span: tuple[int, int] = (0, 0)


@dataclass
class Unary(Node):
    op: str = ""
    expr: Node = field(default_factory=Node)


@dataclass
class Paren(Node):
    expr: Node = field(default_factory=Node)


# ----------------------------------------------------------------------- tokenizer

_TOKEN = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<comment>\#[^\n]*)
  | (?P<string>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`]*`)
  | (?P<var>\$\{[^}]*\}|\[\[\w+\]\]|\$\w+)
  | (?P<number>0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?(?![a-zA-Z_]))
  | (?P<duration>\d+(?:ms|[smhdwy])(?:\d+(?:ms|[smhdwy]))*(?![a-zA-Z0-9_]))
  | (?P<ident>[a-zA-Z_:][a-zA-Z0-9_:.]*)
  | (?P<op>=~|!~|==|!=|<=|>=|[-+*/%^<>=(){}\[\],@:])
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    start: int
    end: int


def _tokens(source: str) -> list[_Token]:
    found: list[_Token] = []
    position = 0
    while position < len(source):
        match = _TOKEN.match(source, position)
        if match is None:
            raise PromQLError(f"unexpected character {source[position]!r} at offset {position}")
        kind = match.lastgroup or ""
        if kind not in ("ws", "comment"):
            found.append(_Token(kind, match.group(), match.start(), match.end()))
        position = match.end()
    found.append(_Token("eof", "", len(source), len(source)))
    return found


def _unquote(text: str) -> str:
    if text[0] == "`":
        return text[1:-1]
    return re.sub(
        r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text[1:-1]
    )


# -------------------------------------------------------------------------- parser


class _Parser:
    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens = _tokens(source)
        self.index = 0

    # token helpers
    @property
    def current(self) -> _Token:
        return self.tokens[self.index]

    def _peek(self, ahead: int = 1) -> _Token:
        return self.tokens[min(self.index + ahead, len(self.tokens) - 1)]

    def _advance(self) -> _Token:
        token = self.current
        self.index += 1
        return token

    def _is(self, text: str) -> bool:
        return self.current.kind in ("op", "ident") and self.current.text == text

    def _expect(self, text: str) -> _Token:
        if not self._is(text):
            raise PromQLError(
                f"expected {text!r} at offset {self.current.start}, found {self.current.text!r}"
            )
        return self._advance()

    # grammar
    def parse(self) -> Node:
        node = self._expression(0)
        if self.current.kind != "eof":
            raise PromQLError(f"unexpected {self.current.text!r} at offset {self.current.start}")
        return node

    def _binary_operator(self) -> str | None:
        token = self.current
        if token.kind == "op" and token.text in _PRECEDENCE:
            return token.text
        if token.kind == "ident" and token.text in _KEYWORD_OPERATORS:
            return token.text
        return None

    def _expression(self, minimum: int) -> Node:
        lhs = self._unary()
        while True:
            op = self._binary_operator()
            if op is None or _PRECEDENCE[op] < minimum:
                return lhs
            op_token = self._advance()
            node = Binary(op=op, lhs=lhs, start=lhs.start, op_span=(op_token.start, op_token.end))
            if self._is("bool"):
                self._advance()
                node.return_bool = True
            if self._is("on") or self._is("ignoring"):
                node.matching = self._advance().text
                node.matching_labels = self._label_list()
                if self._is("group_left") or self._is("group_right"):
                    node.group = self._advance().text.removeprefix("group_")
                    if self._is("("):
                        node.include = self._label_list()
            # ``^`` is right-associative, every other operator left-associative.
            node.rhs = self._expression(_PRECEDENCE[op] + (0 if op == "^" else 1))
            node.end = node.rhs.end
            lhs = node

    def _unary(self) -> Node:
        if self.current.kind == "op" and self.current.text in "+-":
            token = self._advance()
            # Unary minus binds looser than ``^`` and tighter than ``*``.
            operand = self._expression(_PRECEDENCE["^"])
            return Unary(op=token.text, expr=operand, start=token.start, end=operand.end)
        return self._postfix(self._primary())

    def _postfix(self, node: Node) -> Node:
        while True:
            if self._is("["):
                node = self._range(node)
            elif self._is("offset"):
                self._advance()
                sign = (
                    self._advance().text
                    if self.current.text in "+-" and self.current.kind == "op"
                    else ""
                )
                token = self._advance()
                if isinstance(node, Selector):
                    node.offset = sign + token.text
                node.end = token.end
            elif self._is("@"):
                self._advance()
                token = self._advance()
                if self._is("("):  # start() / end()
                    self._advance()
                    token = self._expect(")")
                node.end = token.end
            else:
                return node

    def _range(self, node: Node) -> Node:
        self._expect("[")
        begin = self.current.start
        while not self._is("]"):
            if self.current.kind == "eof":
                raise PromQLError("unterminated range")
            self._advance()
        finish = self.current.start
        closing = self._expect("]")
        # Read from the source, not from the tokens: `:5m` is a legal identifier,
        # so the step of `[1h:5m]` reaches here glued to its colon. A colon inside
        # `${var:format}` belongs to the variable.
        inner = self.source[begin:finish]
        colon = re.search(r":(?![^{}]*\})", inner)
        parts = (
            [inner.strip()]
            if colon is None
            else [inner[: colon.start()].strip(), inner[colon.end() :].strip()]
        )
        if len(parts) == 1 and isinstance(node, Selector) and node.range is None:
            node.range = parts[0]
            node.range_span = (begin, finish)
            node.end = closing.end
            return node
        return Subquery(
            expr=node,
            range=parts[0],
            step=parts[1] if len(parts) > 1 else "",
            range_span=(begin, begin + len(parts[0])),
            start=node.start,
            end=closing.end,
        )

    def _label_list(self) -> tuple[str, ...]:
        self._expect("(")
        labels: list[str] = []
        while not self._is(")"):
            token = self._advance()
            if token.kind == "string":
                labels.append(_unquote(token.text))
            elif token.kind in ("ident", "var"):
                labels.append(token.text)
            else:
                raise PromQLError(
                    f"unexpected {token.text!r} in a label list at offset {token.start}"
                )
            if self._is(","):
                self._advance()
        self._expect(")")
        return tuple(labels)

    def _primary(self) -> Node:
        token = self.current
        if token.kind == "number" or (
            token.kind == "ident" and token.text in ("Inf", "NaN", "inf", "nan")
        ):
            self._advance()
            return Number(text=token.text, start=token.start, end=token.end)
        if token.kind == "duration":
            # Prometheus 3 reads a duration where a number is expected.
            self._advance()
            return Number(text=token.text, start=token.start, end=token.end)
        if token.kind == "var":
            # A bare Grafana variable stands for a number (``> $threshold``).
            self._advance()
            return Number(text=token.text, start=token.start, end=token.end)
        if token.kind == "string":
            self._advance()
            return String(value=_unquote(token.text), start=token.start, end=token.end)
        if self._is("("):
            self._advance()
            inner = self._expression(0)
            closing = self._expect(")")
            return Paren(expr=inner, start=token.start, end=closing.end)
        if self._is("{"):
            return self._selector(None, token.start)
        if token.kind == "ident":
            following = self._peek()
            if token.text in AGGREGATIONS and (
                following.text == "(" or following.text in ("by", "without")
            ):
                return self._aggregation()
            if following.kind == "op" and following.text == "(":
                return self._call()
            self._advance()
            return self._selector(token.text, token.start, name_end=token.end)
        raise PromQLError(f"unexpected {token.text!r} at offset {token.start}")

    def _selector(self, name: str | None, start: int, name_end: int | None = None) -> Selector:
        matchers: list[Matcher] = []
        end = name_end if name_end is not None else start
        if self._is("{"):
            self._advance()
            while not self._is("}"):
                label = self._advance()
                if label.kind == "string":  # the UTF-8 form: {"metric.name", ...}
                    if self._is(",") or self._is("}"):
                        name = _unquote(label.text)
                        if self._is(","):
                            self._advance()
                        continue
                    label_name = _unquote(label.text)
                elif label.kind == "ident":
                    label_name = label.text
                else:
                    raise PromQLError(
                        f"unexpected {label.text!r} in a selector at offset {label.start}"
                    )
                op = self._advance()
                if op.text not in ("=", "!=", "=~", "!~"):
                    raise PromQLError(
                        f"unexpected matcher operator {op.text!r} at offset {op.start}"
                    )
                value = self._advance()
                if value.kind != "string":
                    raise PromQLError(f"a matcher value must be a string at offset {value.start}")
                if label_name == "__name__" and op.text == "=":
                    name = _unquote(value.text)
                else:
                    matchers.append(Matcher(label_name, op.text, _unquote(value.text)))
                if self._is(","):
                    self._advance()
            end = self._expect("}").end
        return Selector(name=name, matchers=tuple(matchers), start=start, end=end)

    def _call(self) -> Call:
        name = self._advance()
        self._expect("(")
        args: list[Node] = []
        while not self._is(")"):
            args.append(self._expression(0))
            if self._is(","):
                self._advance()
        closing = self._expect(")")
        return Call(func=name.text, args=args, start=name.start, end=closing.end)

    def _aggregation(self) -> Aggregation:
        name = self._advance()
        node = Aggregation(op=name.text, start=name.start)

        def clause() -> None:
            node.without = self._advance().text == "without"
            node.grouping = self._label_list()

        if self._is("by") or self._is("without"):
            clause()
        self._expect("(")
        args: list[Node] = []
        while not self._is(")"):
            args.append(self._expression(0))
            if self._is(","):
                self._advance()
        node.end = self._expect(")").end
        if self._is("by") or self._is("without"):
            clause()
            node.end = self.tokens[self.index - 1].end
        if name.text in PARAMETRIZED:
            if len(args) != 2:
                raise PromQLError(f"{name.text} takes a parameter and a vector")
            node.param, node.expr = args
        else:
            if len(args) != 1:
                raise PromQLError(f"{name.text} takes one vector")
            node.expr = args[0]
        return node


def parse(source: str) -> Node:
    """Parse one PromQL expression.

    Args:
        source: The expression, Grafana variables left as written.

    Returns:
        The root node.

    Raises:
        PromQLError: The expression is not PromQL this reader knows.
    """
    return _Parser(source).parse()


def walk(node: Node) -> Iterator[Node]:
    """Every node of a tree, the root first."""
    yield node
    if isinstance(node, (Paren, Unary, Subquery)):
        yield from walk(node.expr)
    elif isinstance(node, Call):
        for arg in node.args:
            yield from walk(arg)
    elif isinstance(node, Aggregation):
        if node.param is not None:
            yield from walk(node.param)
        yield from walk(node.expr)
    elif isinstance(node, Binary):
        yield from walk(node.lhs)
        yield from walk(node.rhs)


def selectors(node: Node) -> list[Selector]:
    """Every selector an expression reads."""
    return [found for found in walk(node) if isinstance(found, Selector)]
