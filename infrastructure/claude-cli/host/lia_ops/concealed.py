"""What a command hides from whoever reads it: the program it runs, computed (ADR-408, R67).

A program named by a variable or a substitution (``$x -rf …``, ``"$(…)" …``), code handed
to ``eval`` or to a shell as a computed string, a shell reading its commands from its
input (``… | base64 -d | sh``): what runs is known only once it runs, so neither a rule
of the hard list nor the person reading the card can judge it beforehand. The policy
refuses it whatever was approved (``policy.json``'s ``computed-program``); the CLI names
the program instead.

Only what the kit parses is judged here. A form ``shell.split`` does not follow is no read
either: it reaches the person's card as typed.
"""

from __future__ import annotations

from collections.abc import Sequence

from lia_ops.read_base import ASSIGNMENT, MAX_DEPTH, OPENERS
from lia_ops.shell import DYNAMIC, OPEN, Unread, split

#: Programs that run their arguments as shell code.
_EVALUATORS = frozenset({"eval"})
#: Shells: code from ``-c``, from a script file, or from their input.
_SHELLS = frozenset({"sh", "bash", "dash", "ash", "zsh", "ksh", "mksh"})
#: A shell's options that take a value, which is no script.
_SHELL_VALUED = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
#: A shell asked for what it is runs no code.
_SHELL_INFO = frozenset({"--version", "--help"})
#: Prefixes that run the next word as the program, with no option of their own that
#: takes a value.
_PREFIXES = frozenset({"exec", "command", "builtin", "nohup", "env"})


def computed_program(command: str) -> bool:
    """Whether a command runs a program, or shell code, computed when it runs.

    Args:
        command: The command line as the CLI would run it.

    Returns:
        True when what runs cannot be read off the command; False otherwise, and for a
        command the kit cannot parse (it reaches the person's card as typed).
    """
    try:
        return _computed(command, 0)
    except (Unread, RecursionError):
        return False


def _decided_later(word: str) -> bool:
    """A word the shell makes when the command runs: computed, globbed or brace-expanded."""
    return DYNAMIC in word or OPEN in word


def _computed(text: str, depth: int) -> bool:
    if depth > MAX_DEPTH:
        return False
    parts = split(text)
    if any(_computed(nested, depth + 1) for nested in parts.nested):
        return True
    return any(_hides(simple.words, depth) for simple in parts.simples)


def _past_assignments(words: Sequence[str]) -> list[str]:
    index = 0
    while index < len(words) and ASSIGNMENT.match(words[index]):
        index += 1
    return list(words[index:])


def _program_words(words: Sequence[str]) -> list[str]:
    """The words from the program on: past the variables set and the opening keywords, in
    either order (``while IFS= read``)."""
    rest = _past_assignments(words)
    while rest and (rest[0] in OPENERS or rest[0] == "time"):
        rest = rest[1:]
        if rest[:1] == ["-p"]:
            rest = rest[1:]
    return _past_assignments(rest)


def _past_prefix(rest: list[str]) -> list[str]:
    """The words from the program a prefix runs: past its own options and variables."""
    index = 1
    while index < len(rest) and rest[index].startswith("-") and rest[index] != "-":
        index += 1
    return _program_words(rest[index:])


def _hides(words: Sequence[str], depth: int) -> bool:
    rest = _program_words(words)
    while rest and rest[0] in _PREFIXES:
        rest = _past_prefix(rest)
    if not rest:
        return False
    program = rest[0]
    if _decided_later(program):
        return True
    name = program.rsplit("/", 1)[-1]
    if name in _EVALUATORS:
        return any(_decided_later(word) for word in rest[1:]) or _computed(
            " ".join(rest[1:]), depth + 1
        )
    if name in _SHELLS:
        return _shell_hides(rest[1:], depth)
    return False


def _shell_hides(args: Sequence[str], depth: int) -> bool:
    """A shell runs computed code from a computed ``-c`` script, or from its input."""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _SHELL_INFO:
            return False
        if arg in _SHELL_VALUED:
            index += 2
            continue
        if arg[:1] == "-" and arg[1:2] not in ("", "-"):
            if "c" in arg[1:]:
                script = args[index + 1] if index + 1 < len(args) else ""
                return _decided_later(script) or _computed(script, depth + 1)
            if "s" in arg[1:]:
                return True
        elif arg[:1] != "+" and not arg.startswith("--"):
            # A script file: what it holds is the person's to read on the card.
            return False
        index += 1
    return True
