"""What every reading rule of the kit's judge shares (ADR-408, R60).

A rule is a function of a program's arguments and of the judgement's context: it returns
when the call only reads, and raises ``Unread`` otherwise. The context carries the
database roles that read (R64), the variables set before the command, the depth of
shells and substitutions, and the judge itself — a ``docker exec``, a ``sh -c`` or an
``xargs`` hands what it runs back to it, one level deeper.

A rule ALLOWS what a program reads with, option by option (``Grammar``, R70): a list of
refused options lets through every option it does not name — an abbreviation GNU's parser
resolves (``--outp`` for ``--output``), a word the shell computes, an option a newer
version adds. The same holds for variables: a name the environment's way is set only when
it is known to change nothing a program runs or writes.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from lia_ops.shell import DYNAMIC, OPEN, Unread

#: Deeper than this, a nesting of shells and substitutions is not read.
MAX_DEPTH = 6

#: A shell variable assignment written before a command, or alone.
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")

#: Reserved words that open or continue a construct whose commands follow.
OPENERS = frozenset({"!", "{", "if", "then", "else", "elif", "do", "while", "until"})

#: Names the environment's way that change nothing a program runs or writes: the locale,
#: the clock's zone, the terminal's size and colours, how a size or a time is shown, how a
#: database client names its server and its role (R64). Any other such name is no read:
#: the shell acts on its own (``HISTFILE`` and ``HISTFILESIZE`` empty a file), programs
#: read theirs (``PATH``, ``LD_PRELOAD``, ``PYTHONPATH``, ``LESS``, ``TAR_OPTIONS``, ``GZIP``…),
#: and no list of them is whole (R70).
_ENVIRONMENT = frozenset(
    (
        # IFS changes how a computed word splits, which the judge never trusts anyway.
        "IFS LANG LANGUAGE TZ COLUMNS LINES NO_COLOR CLICOLOR COLORTERM TIME_STYLE QUOTING_STYLE"
        " BLOCK_SIZE DF_BLOCK_SIZE DU_BLOCK_SIZE LS_BLOCK_SIZE POSIXLY_CORRECT SYSTEMD_COLORS"
        " PGUSER PGHOST PGHOSTADDR PGPORT PGPASSWORD PGCONNECT_TIMEOUT PGAPPNAME"
        " PGCLIENTENCODING PGTZ PGDATESTYLE PGSSLMODE REDISCLI_AUTH"
    ).split()
)
_ENVIRONMENT_FAMILIES = ("LC_",)
#: A script's own names are written in lower case; programs read these few: the proxies a
#: request is sent through, npm's settings.
_LOWER_READ = frozenset("http_proxy https_proxy ftp_proxy all_proxy no_proxy".split())
_LOWER_READ_FAMILIES = ("npm_config_",)


def assignable(name: str) -> None:
    """Refuse an assignment that could make a read run, write or send something else.

    A name with no lower-case letter is the environment's: set only when it is known
    (``_ENVIRONMENT``). A script's own name (``line``, ``count``) is free, but for the few
    lower-case names programs read.

    Raises:
        Unread: For a variable that could change what a program runs or writes.
    """
    if name.upper() == name:
        if name in _ENVIRONMENT or name.startswith(_ENVIRONMENT_FAMILIES):
            return
        raise Unread
    if name in _LOWER_READ or name.startswith(_LOWER_READ_FAMILIES):
        raise Unread


@dataclass(frozen=True)
class Context:
    """What a judgement carries down.

    Attributes:
        roles: The database roles a ``psql`` session reads as (``sql_reader_roles``).
        judge_words: The judge of one simple command, for what a program runs.
        judge_text: The judge of a command line, for a script a program runs.
        depth: How many shells and substitutions deep the judgement is.
        env: The variables set before the command, in order.
    """

    roles: frozenset[str]
    judge_words: Callable[[Sequence[str], Context], None]
    judge_text: Callable[[str, Context], str]
    depth: int = 0
    env: tuple[tuple[str, str], ...] = ()

    def deeper(self) -> Context:
        """The context one level down; past ``MAX_DEPTH`` nothing is a read."""
        if self.depth >= MAX_DEPTH:
            raise Unread
        return replace(self, depth=self.depth + 1)

    def var(self, name: str) -> str | None:
        """The last value set for a variable before the command, if any."""
        found = [value for key, value in self.env if key == name]
        return found[-1] if found else None

    def setting(self, name: str, value: str) -> Context:
        """The context with one more variable set."""
        return replace(self, env=(*self.env, (name, value)))

    def words(self, words: Sequence[str]) -> None:
        """Judge the command a program runs, one level down."""
        self.judge_words(words, self.deeper())

    def text(self, text: str) -> None:
        """Judge the script a program runs, one level down."""
        self.judge_text(text, self.deeper())


Validator = Callable[[list[str], Context], None]


def value(args: Sequence[str], index: int) -> str:
    """The value an option at ``index`` takes from the next word."""
    if index + 1 >= len(args):
        raise Unread
    return args[index + 1]


def attached_or_next(args: Sequence[str], index: int, attached: str) -> tuple[str, int]:
    """An option's value, written against it or as the next word; and where reading resumes."""
    return (attached, index + 1) if attached else (value(args, index), index + 2)


def any_args(_args: list[str], _context: Context) -> None:
    """A program that only reads, whatever it is asked."""


def computed(word: str) -> bool:
    """Whether the shell decides a word's text when the command runs."""
    return DYNAMIC in word or OPEN in word


def may_be_option(word: str) -> bool:
    """Whether a computed word may stand for an option: several words, or one it opens."""
    return OPEN in word or word.startswith(DYNAMIC)


@dataclass(frozen=True)
class Parsed:
    """A command line read against a program's grammar.

    Attributes:
        given: Each option given, by its name (``-x``, ``--name``, ``-#`` for a count), with
            its value.
        operands: The words that are no option, in order.
    """

    given: tuple[tuple[str, str | None], ...]
    operands: list[str]

    def has(self, *names: str) -> bool:
        """Whether one of these options was given."""
        return any(name in names for name, _ in self.given)

    def values(self, *names: str) -> list[str]:
        """The values given to these options, in order."""
        return [found for name, found in self.given if name in names and found is not None]


def _short_spec(spec: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """getopt's spelling: ``x`` takes no value, ``x:`` takes one, ``x::`` only attached."""
    flags: set[str] = set()
    valued: set[str] = set()
    attached: set[str] = set()
    index = 0
    while index < len(spec):
        letter = spec[index]
        if spec.startswith("::", index + 1):
            attached.add(letter)
            index += 3
        elif spec.startswith(":", index + 1):
            valued.add(letter)
            index += 2
        else:
            flags.add(letter)
            index += 1
    return frozenset(flags), frozenset(valued), frozenset(attached)


def _long_spec(spec: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """``name`` takes no value, ``name=`` takes one, ``name?`` takes one only after ``=``."""
    names = spec.split()
    return (
        frozenset("--" + name for name in names if name[-1] not in "=?"),
        frozenset("--" + name[:-1] for name in names if name.endswith("=")),
        frozenset("--" + name[:-1] for name in names if name.endswith("?")),
    )


class Grammar:
    """What a program reads with, option by option (R70): any other option is no read.

    Long options match whole: GNU and git resolve an abbreviation to the option it
    begins, and the judge never guesses which. A program's options are read wherever they
    stand, as GNU's parser permutes them, unless the program stops at its first operand.

    Args:
        short: getopt's spelling of the short options: ``x`` takes no value, ``x:`` takes
            one (the rest of its word, or the next word), ``x::`` takes one in its own word.
        long: The long options, space-separated: ``name`` takes no value, ``name=`` takes
            one (``--name=value`` or ``--name value``), ``name?`` takes one after ``=`` only.
        numbers: Whether ``-NUM`` is an option (``head -20``, ``grep -3``).
        permute: Whether options may follow operands (GNU); else the first operand ends them.
        closed: Whether these are ALL the program's options, each of which reads, and every
            operand reads: then whatever a computed word turns out to be, it reads.
            Otherwise a computed word that could stand for an option is no read.
        ends: The words after which nothing is an option (``--``; git's ``--end-of-options``,
            which keeps revisions revisions).
    """

    def __init__(
        self,
        short: str = "",
        long: str = "",
        *,
        numbers: bool = False,
        permute: bool = True,
        closed: bool = False,
        ends: tuple[str, ...] = ("--",),
    ) -> None:
        self._flags, self._valued, self._attached = _short_spec(short)
        # Every program reads with ``--help`` and ``--version``: they are never refused.
        self._long_flags, self._long_valued, self._long_attached = _long_spec(
            f"{long} help version"
        )
        self._numbers = numbers
        self._permute = permute
        self._ends = ends
        self.closed = closed

    def __call__(self, args: list[str], _context: Context) -> None:
        """As a rule: the call reads when every option it is given is one of these."""
        self.parse(args)

    def parse(self, args: Sequence[str]) -> Parsed:
        """Read a command line against the grammar.

        Raises:
            Unread: For an option it does not name, or a computed word that may be one.
        """
        given: list[tuple[str, str | None]] = []
        found: list[str] = []
        index = 0
        while index < len(args):
            arg = args[index]
            if found and not self._permute:
                found.extend(args[index:])
                break
            if arg in self._ends:
                found.extend(args[index + 1 :])
                break
            if not self.closed and may_be_option(arg):
                raise Unread
            if arg.startswith("--"):
                index = self._long(args, index, given)
            elif arg.startswith("-") and arg != "-":
                index = self._short(args, index, given)
            else:
                found.append(arg)
                index += 1
        return Parsed(tuple(given), found)

    def _next(self, args: Sequence[str], index: int) -> str:
        """An option's value in the next word: split by the shell, it could leave an option."""
        found = value(args, index)
        if not self.closed and OPEN in found:
            raise Unread
        return found

    def _long(self, args: Sequence[str], index: int, given: list[tuple[str, str | None]]) -> int:
        name, equal, inline = args[index].partition("=")
        if name in self._long_flags and not equal:
            given.append((name, None))
            return index + 1
        if name in self._long_attached:
            given.append((name, inline if equal else None))
            return index + 1
        if name not in self._long_valued:
            raise Unread
        if equal:
            given.append((name, inline))
            return index + 1
        given.append((name, self._next(args, index)))
        return index + 2

    def _short(self, args: Sequence[str], index: int, given: list[tuple[str, str | None]]) -> int:
        arg = args[index]
        if self._numbers and arg[1:].isdigit():
            given.append(("-#", arg[1:]))
            return index + 1
        for position, letter in enumerate(arg[1:], start=2):
            name = "-" + letter
            if letter in self._valued:
                rest = arg[position:]
                if rest:
                    given.append((name, rest))
                    return index + 1
                given.append((name, self._next(args, index)))
                return index + 2
            if letter in self._attached:
                given.append((name, arg[position:] or None))
                return index + 1
            if letter not in self._flags:
                raise Unread
            given.append((name, None))
        return index + 1


def subcommands(reads: Iterable[str], grammar: Grammar, *, bare: bool = True) -> Validator:
    """A program whose first operand names what it does: a read among ``reads``.

    Args:
        reads: The subcommands that only read.
        grammar: The options it reads with, global and of its reading subcommands: any
            other option is no read (R70).
        bare: Whether the program called with no subcommand reads.
    """
    allowed = frozenset(reads)

    def check(args: list[str], _context: Context) -> None:
        found = grammar.parse(args).operands
        if not found and not bare:
            raise Unread
        if found and found[0] not in allowed:
            raise Unread

    return check


def _wrapper_options(args: list[str], taking: frozenset[str], plain: frozenset[str]) -> int:
    """Where a wrapper's own options end; a computed word among them could be any option."""
    index = 0
    while index < len(args) and (args[index].startswith("-") or computed(args[index])):
        arg = args[index]
        name = arg.split("=", 1)[0]
        if computed(arg) or arg == "-":
            raise Unread
        if name in taking and "=" not in arg and len(arg) == len(name):
            if computed(value(args, index)):
                raise Unread
            index += 2
        elif name in taking or arg in plain or arg[:2] in taking:
            index += 1
        else:
            raise Unread
    return index


def wrapper(valued: Iterable[str], flags: Iterable[str], *, needs: int = 0) -> Validator:
    """A program that runs another: its options, ``needs`` words of its own, then the command."""
    taking = frozenset(valued)
    plain = frozenset(flags)

    def check(args: list[str], context: Context) -> None:
        index = _wrapper_options(args, taking, plain)
        if any(computed(word) for word in args[index : index + needs]):
            raise Unread
        index += needs
        if index >= len(args):
            raise Unread
        context.words(args[index:])

    return check
