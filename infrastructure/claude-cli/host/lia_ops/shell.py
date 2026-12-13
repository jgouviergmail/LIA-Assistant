"""Splitting a shell command as a POSIX shell would, for the read judge (ADR-408, R60).

``split`` returns the simple commands a command line runs, the commands its
substitutions would run (each judged in turn), and the SKELETON the hard list reads on a
proven read: every quoted string and literal here-document blanked (R61). Whatever it
does not follow raises ``Unread``: what cannot be parsed is never a read.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field


class Unread(Exception):
    """What the judge cannot read as a read."""


#: A value a substitution or an expansion produces: unknown before the shell runs.
DYNAMIC = "\x00"
#: Ends a word the shell may turn into several words, or none, each of them anything: an
#: unquoted expansion, glob or brace. A quoted expansion stays ONE word (``DYNAMIC`` alone),
#: and an option only when the expansion opens the word (R70).
OPEN = "\x01"

#: A redirection to one of these writes no file.
SINKS = frozenset({"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/fd/1", "/dev/fd/2", "-"})

_REDIRECTION = re.compile(r"&>>|&>|<<<|<<-|<<|<>|<&|>>|>\||>&|<|>")
_WRITING = frozenset({">", ">>", ">|", "&>", "&>>", "<>"})
_DESCRIPTOR = re.compile(r"(?:[0-9]+-?|-)(?=$|[\s;&|)<>])")
_PARAMETER = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|[0-9?#@*$!-])")
#: ``${NAME=…}`` and ``${NAME:=…}`` assign NAME, quoted or not.
_ASSIGNING_BRACES = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(?:\[[^\]]*\])?:?=")
_ASSIGNING_IN_TEXT = re.compile(r"\$\{" + _ASSIGNING_BRACES.pattern)
#: An arithmetic assignment (``=`` but no comparison, ``+=``, ``<<=``…) or step (``++``).
_ARITHMETIC_ASSIGNMENT = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\]\s*)?(?:<<|>>|[-+*/%&^|])?=(?!=)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*(?:\+\+|--)|(?:\+\+|--)\s*([A-Za-z_][A-Za-z0-9_]*)"
)
#: Unquoted, these make a word a pattern the shell expands into the names it matches.
_GLOB = re.compile(r"[*?]|\[.*\]|\{[^{}]*(?:,|\.\.)[^{}]*\}")


@dataclass
class Simple:
    """One simple command: its words, and whether a redirection of it writes a file."""

    words: list[str] = field(default_factory=list)
    writes: bool = False


@dataclass(frozen=True)
class Split:
    """A command line, split.

    Attributes:
        simples: Its simple commands, in order.
        nested: The commands its substitutions would run.
        skeleton: The line with every quoted string and literal here-document blanked.
        assigned: The variables its expansions assign (``${NAME:=…}``, ``$((NAME=…))``).
    """

    simples: tuple[Simple, ...]
    nested: tuple[str, ...]
    skeleton: str
    assigned: tuple[str, ...] = ()


def split(text: str) -> Split:
    """Split a command line into what it runs.

    Args:
        text: The command line.

    Returns:
        Its simple commands, the commands its substitutions run, its skeleton.

    Raises:
        Unread: For a form this module does not follow.
    """
    scanner = _Scanner(text)
    scanner.scan()
    return Split(
        tuple(scanner.simples),
        tuple(scanner.nested),
        "".join(scanner.skeleton),
        tuple(scanner.assigned),
    )


class _Scanner:
    """One pass over a command line: words, redirections, operators, substitutions."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0
        self.simples: list[Simple] = []
        self.current = Simple()
        self.word: list[str] = []
        self.in_word = False
        self.quoted = False
        self.pending: str | None = None
        self.heredocs: list[tuple[str, bool, bool]] = []
        self.nested: list[str] = []
        self.skeleton: list[str] = []
        self.assigned: list[str] = []
        #: The current word's unquoted characters, and whether it holds an unquoted expansion.
        self.unquoted: list[str] = []
        self.expanded = False

    # -- building ------------------------------------------------------------------

    def _add(self, text: str) -> None:
        self.word.append(text)
        self.in_word = True

    def _keep(self, text: str) -> None:
        self.skeleton.append(text)

    def _end_word(self) -> None:
        if not self.in_word:
            return
        value = "".join(self.word)
        if self.expanded or _GLOB.search("".join(self.unquoted)):
            value += OPEN
        if self.pending is not None:
            operator, self.pending = self.pending, None
            if operator in ("<<", "<<-"):
                self.heredocs.append((value, self.quoted, operator == "<<-"))
            elif operator in _WRITING and value not in SINKS:
                self.current.writes = True
        else:
            self.current.words.append(value)
        self.word, self.in_word, self.quoted = [], False, False
        self.unquoted, self.expanded = [], False

    def _end_simple(self) -> None:
        self._end_word()
        if self.pending is not None:
            raise Unread
        if self.current.words or self.current.writes:
            self.simples.append(self.current)
        self.current = Simple()

    # -- reading -------------------------------------------------------------------

    def scan(self) -> None:
        handlers = self._handlers()
        while self.i < len(self.text):
            handlers.get(self.text[self.i], self._literal)()
        if self.heredocs:
            raise Unread
        self._end_simple()

    def _handlers(self) -> dict[str, Callable[[], None]]:
        table: dict[str, Callable[[], None]] = {
            " ": self._blank,
            "\t": self._blank,
            "\n": self._newline,
            "#": self._hash,
            "\\": self._escape,
            "'": self._single_quoted,
            '"': self._double_quoted,
            "`": self._backtick,
            "$": self._dollar_here,
            "<": self._angle,
            ">": self._angle,
            "&": self._ampersand,
        }
        for char in "|;()":
            table[char] = self._operator
        return table

    def _literal(self) -> None:
        char = self.text[self.i]
        self._add(char)
        self.unquoted.append(char)
        self._keep(char)
        self.i += 1

    def _blank(self) -> None:
        self._end_word()
        self._keep(self.text[self.i])
        self.i += 1

    def _newline(self) -> None:
        self._end_simple()
        self._keep("\n")
        self.i += 1
        self._here_documents()

    def _hash(self) -> None:
        if self.in_word:
            self._literal()
            return
        end = self.text.find("\n", self.i)
        self.i = len(self.text) if end < 0 else end

    def _escape(self) -> None:
        text = self.text
        if self.i + 1 >= len(text):
            raise Unread
        following = text[self.i + 1]
        if following != "\n":
            self._add(following)
            self._keep(text[self.i : self.i + 2])
        self.i += 2

    def _single_quoted(self) -> None:
        end = self.text.find("'", self.i + 1)
        if end < 0:
            raise Unread
        self._add(self.text[self.i + 1 : end])
        self.quoted = True
        self._keep("''")
        self.i = end + 1

    def _backtick(self) -> None:
        end = self._backtick_end(self.i)
        self.nested.append(self.text[self.i + 1 : end])
        self._add(DYNAMIC)
        self.expanded = True
        self._keep("``")
        self.i = end + 1

    def _dollar_here(self) -> None:
        self.i, value = self._dollar(self.i, quoted=False)
        self._add(value)
        self.expanded = self.expanded or DYNAMIC in value

    def _angle(self) -> None:
        """A redirection, or a process substitution ``<(…)`` / ``>(…)``."""
        text = self.text
        if not text.startswith("(", self.i + 1):
            self._redirection()
            return
        end = self._closing_paren(self.i + 2)
        self.nested.append(text[self.i + 2 : end])
        # A process substitution is one path, ``/dev/fd/N``: never an option, never two.
        self._add("/dev/fd/" + DYNAMIC)
        self._keep(text[self.i : self.i + 2] + ")")
        self.i = end + 1

    def _ampersand(self) -> None:
        if self.text.startswith("&>", self.i):
            self._redirection()
        else:
            self._operator()

    def _operator(self) -> None:
        text = self.text
        if text.startswith(";;", self.i):
            raise Unread
        size = 2 if text[self.i : self.i + 2] in ("&&", "||", "|&") else 1
        self._end_simple()
        self._keep(text[self.i : self.i + size])
        self.i += size

    def _redirection(self) -> None:
        text = self.text
        if self.in_word and not self.quoted and "".join(self.word).isdigit():
            self.word, self.in_word, self.unquoted = [], False, []
        else:
            self._end_word()
        if self.pending is not None:
            raise Unread
        match = _REDIRECTION.match(text, self.i)
        if match is None:
            raise Unread
        operator = match.group(0)
        self._keep(operator)
        self.i = match.end()
        while self.i < len(text) and text[self.i] in " \t":
            self.i += 1
        if operator in ("<&", ">&"):
            copied = _DESCRIPTOR.match(text, self.i)
            if copied is not None:
                self._keep(copied.group(0))
                self.i = copied.end()
                return
            if operator == "<&":
                raise Unread
            operator = ">"
        self.pending = operator

    def _double_quoted(self) -> None:
        text = self.text
        j = self.i + 1
        value: list[str] = []
        while True:
            if j >= len(text):
                raise Unread
            char = text[j]
            if char == '"':
                break
            if char == "\\" and j + 1 < len(text) and text[j + 1] in '$`"\\\n':
                value.append("" if text[j + 1] == "\n" else text[j + 1])
                j += 2
            elif char == "`":
                end = self._backtick_end(j)
                self.nested.append(text[j + 1 : end])
                value.append(DYNAMIC)
                j = end + 1
            elif char == "$":
                j, part = self._dollar(j, quoted=True)
                value.append(part)
            else:
                value.append(char)
                j += 1
        self._add("".join(value))
        self.quoted = True
        self._keep('""')
        self.i = j + 1

    # -- what a ``$`` opens ----------------------------------------------------------

    def _dollar(self, j: int, *, quoted: bool) -> tuple[int, str]:
        """Read what a ``$`` opens at ``j``; returns where it ends and its word value."""
        text = self.text
        if text.startswith("$((", j):
            return self._arithmetic(j)
        if text.startswith("$(", j):
            return self._command_substitution(j, quoted)
        if text.startswith("${", j):
            return self._braces(j, quoted)
        if not quoted and text.startswith("$'", j):
            return self._ansi_c(j)
        return self._parameter(j, quoted)

    def _arithmetic(self, j: int) -> tuple[int, str]:
        end = self._arithmetic_end(j + 3)
        body = self.text[j + 3 : end]
        if "$(" in body or "`" in body:
            raise Unread
        self.assigned.extend(_arithmetic_assignments(body))
        self._keep(self.text[j : end + 2])
        return end + 2, DYNAMIC

    def _command_substitution(self, j: int, quoted: bool) -> tuple[int, str]:
        end = self._closing_paren(j + 2)
        self.nested.append(self.text[j + 2 : end])
        if not quoted:
            self._keep("$()")
        return end + 1, DYNAMIC

    def _braces(self, j: int, quoted: bool) -> tuple[int, str]:
        end = self.text.find("}", j + 2)
        body = self.text[j + 2 : end] if end >= 0 else ""
        if end < 0 or any(mark in body for mark in ("$(", "`", "{")):
            raise Unread
        assigning = _ASSIGNING_BRACES.match(body)
        if assigning is not None:
            self.assigned.append(assigning.group(1))
        if not quoted:
            self._keep(self.text[j : end + 1])
        return end + 1, DYNAMIC

    def _ansi_c(self, j: int) -> tuple[int, str]:
        text, k = self.text, j + 2
        while k < len(text) and text[k] != "'":
            k += 2 if text[k] == "\\" else 1
        if k >= len(text):
            raise Unread
        self.quoted = True
        self._keep("$''")
        return k + 1, text[j + 2 : k]

    def _parameter(self, j: int, quoted: bool) -> tuple[int, str]:
        if self.text.startswith("$[", j):
            # bash's old arithmetic: it assigns as ``$((…))`` does; not followed.
            raise Unread
        parameter = _PARAMETER.match(self.text, j)
        if parameter is None:
            if not quoted:
                self._keep("$")
            return j + 1, "$"
        if not quoted:
            self._keep(parameter.group(0))
        return parameter.end(), DYNAMIC

    # -- where things end --------------------------------------------------------------

    def _backtick_end(self, start: int) -> int:
        text, k = self.text, start + 1
        while k < len(text):
            if text[k] == "\\":
                k += 2
            elif text[k] == "`":
                return k
            else:
                k += 1
        raise Unread

    def _closing_paren(self, k: int) -> int:
        """Where the parenthesis opened just before ``k`` closes, quotes respected."""
        text, depth = self.text, 1
        while k < len(text):
            char = text[k]
            if char == "\\":
                k += 2
                continue
            if char == "'":
                end = text.find("'", k + 1)
                if end < 0:
                    raise Unread
                k = end + 1
                continue
            if char == '"':
                k = self._after_double(k)
                continue
            depth += {"(": 1, ")": -1}.get(char, 0)
            if depth == 0:
                return k
            k += 1
        raise Unread

    def _after_double(self, k: int) -> int:
        text = self.text
        k += 1
        while k < len(text):
            char = text[k]
            if char == "\\":
                k += 2
            elif char == '"':
                return k + 1
            elif text.startswith("$(", k):
                k = self._closing_paren(k + 2) + 1
            elif char == "`":
                k = self._backtick_end(k) + 1
            else:
                k += 1
        raise Unread

    def _arithmetic_end(self, k: int) -> int:
        text, depth = self.text, 0
        while k < len(text):
            if text[k] == "(":
                depth += 1
            elif text[k] == ")" and depth > 0:
                depth -= 1
            elif text[k] == ")":
                if text.startswith("))", k):
                    return k
                raise Unread
            k += 1
        raise Unread

    def _here_documents(self) -> None:
        """Consume the bodies the line just ended opened, in order."""
        for delimiter, literal, strip_tabs in self.heredocs:
            self._here_document(delimiter, literal, strip_tabs)
        self.heredocs = []

    def _here_document(self, delimiter: str, literal: bool, strip_tabs: bool) -> None:
        text = self.text
        while True:
            if self.i >= len(text):
                raise Unread
            end = text.find("\n", self.i)
            line = text[self.i : len(text) if end < 0 else end]
            self.i = len(text) if end < 0 else end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                self._keep(line + "\n")
                return
            # An unquoted delimiter: the body is expanded, its substitutions run and its
            # expansions assign.
            if not literal and any(mark in line for mark in ("$(", "`", "$[")):
                raise Unread
            if not literal:
                self.assigned.extend(found.group(1) for found in _ASSIGNING_IN_TEXT.finditer(line))


def _arithmetic_assignments(body: str) -> list[str]:
    """The variables an arithmetic expression assigns or steps."""
    return [
        next(name for name in match.groups() if name)
        for match in _ARITHMETIC_ASSIGNMENT.finditer(body)
    ]
