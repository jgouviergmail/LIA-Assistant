"""Whether a shell command only reads: the kit's own judgement, on its structure (R60).

The hook ALLOWS what this module proves is a read; anything else goes on to the
administrator's card, or to the hard list. A read is a command each of whose simple
commands — in a pipeline, a list, a substitution ``$(…)`` or a backtick, a process
substitution, a ``docker exec``, a ``sh -c`` script, an ``xargs``, a ``find -exec`` — is a
read-only program called a read-only way, and none of whose redirections writes a file.
Reading anything is allowed: the owner's rule (2026-12-09) frees reads and credentials, on
every brick of the environment.

What this module cannot parse is not a read: an unknown is shown to the person, never run
unasked. It never decides a refusal either: the hard list does, on the raw command, or on
the SKELETON of a command proven to be a read — every quoted string and literal
here-document blanked, so a ``grep 'DROP TABLE'`` is not read as an act (R61).

The splitting lives in ``shell``, the grammar in ``read_base``, the rules by family in
``read_core``, ``read_text``, ``read_system``, ``read_network``, ``read_services`` and
``read_git``; this module holds the shell's own words and puts the families together, one
rule per program. Every program refuses an option it does not name (R70).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from lia_ops import (
    read_core,
    read_git,
    read_network,
    read_services,
    read_system,
    read_text,
)
from lia_ops.read_base import (
    ASSIGNMENT,
    OPENERS,
    Context,
    Grammar,
    Validator,
    any_args,
    assignable,
    computed,
    value,
    wrapper,
)
from lia_ops.shell import DYNAMIC, OPEN, Unread, split

#: Every way a judgement ends in « no read ». A tuple named rather than written in the
#: ``except``: a formatter for a newer Python drops the parentheses the oldest one needs.
_NOT_A_READ = (Unread, IndexError, ValueError, RecursionError)

#: Where a program named by its path is the one its name says.
_SYSTEM_DIRS = ("/bin/", "/usr/bin/", "/sbin/", "/usr/sbin/", "/usr/local/bin/", "/usr/local/sbin/")

#: Programs that reach another machine. A computed argument would carry what was read to
#: whoever names the destination (a URL, a hostname resolved, a server that answers): no
#: read sends what it read (third salvo, 2026-12-09, R69).
_REACHING = frozenset(
    (
        "curl wget dig host nslookup ping ping6 traceroute tracepath openssl redis-cli"
        " valkey-cli psql pg_dump pg_dumpall tailscale chronyc logcli amtool promtool cloudflared"
        " npm pnpm pip pip3 ollama apt snap"
    ).split()
)

#: Reserved words that close a construct (``OPENERS``), alone in their simple command.
_CLOSERS = frozenset({"fi", "done", "}"})
#: Constructs this judge does not follow.
_UNFOLLOWED = frozenset({"case", "esac", "select", "function", "coproc", "in"})


@dataclass(frozen=True)
class Reading:
    """The judgement of one command.

    Attributes:
        read: Whether the command only reads, proven on its structure.
        skeleton: For a read, the command with every quoted string and literal
            here-document blanked; otherwise the command as given.
    """

    read: bool
    skeleton: str


def _judge_text(text: str, context: Context) -> str:
    """Judge a whole command line; returns its skeleton, raises ``Unread`` for no read."""
    parts = split(text)
    if not parts.simples:
        raise Unread
    for name in parts.assigned:
        assignable(name)
    for nested in parts.nested:
        if nested.strip():
            context.text(nested)
    for simple in parts.simples:
        if simple.writes:
            raise Unread
        _judge_words(simple.words, context)
    return parts.skeleton


def _assignments(words: Sequence[str], context: Context) -> tuple[list[str], Context]:
    """Strip the variables set before a command, each one checked."""
    index = 0
    while index < len(words) and ASSIGNMENT.match(words[index]):
        name, _, setting = words[index].partition("=")
        assignable(name.rstrip("+"))
        context = context.setting(name.rstrip("+"), setting)
        index += 1
    return list(words[index:]), context


def _past_keywords(rest: list[str]) -> list[str]:
    while rest and rest[0] in OPENERS:
        rest = rest[1:]
    if rest and rest[0] == "time":
        rest = rest[2:] if rest[1:2] == ["-p"] else rest[1:]
    return rest


def _for_loop(rest: list[str]) -> None:
    """``for NAME [in WORDS]``: the words are data, their substitutions judged already; NAME
    is assigned, so it is a name a read may set."""
    if len(rest) < 2 or not ASSIGNMENT.match(rest[1] + "=") or rest[2:3] not in ([], ["in"]):
        raise Unread
    assignable(rest[1])


def _judge_words(words: Sequence[str], context: Context) -> None:
    """Judge one simple command."""
    rest, context = _assignments(words, context)
    rest = _past_keywords(rest)
    # A keyword may open the line before its variables: `while IFS= read -r line`.
    rest, context = _assignments(rest, context)
    if not rest or (rest[0] in _CLOSERS and len(rest) == 1):
        return
    if rest[0] == "for":
        _for_loop(rest)
        return
    if rest[0] in _UNFOLLOWED:
        raise Unread
    name = _program(rest[0])
    validator = PROGRAMS.get(name)
    if validator is None:
        raise Unread
    if name in _REACHING and any(computed(word) for word in rest[1:]):
        raise Unread
    validator(rest[1:], context)


def _program(word: str) -> str:
    if word in ("[", "[["):
        return word
    if not word or computed(word) or any(mark in word for mark in "*?[]{}~"):
        raise Unread
    if "/" in word:
        if not word.startswith(_SYSTEM_DIRS) or ".." in word:
            raise Unread
        return word.rsplit("/", 1)[1]
    return word


# -- the shell's own words, and the programs that run another --------------------------

#: The shell's own letters a read may set: no ``-k`` (an argument that looks like an
#: assignment becomes one), no login or interactive shell (startup files run).
_SET_LETTERS = frozenset("abeEfhHmnpPtTuvxBC")
#: ``set -o``'s names a read may set: what makes a script stop on an error, or trace itself.
_SET_NAMES = frozenset(
    "errexit nounset pipefail xtrace verbose noglob noclobber errtrace functrace braceexpand"
    " hashall physical posix monitor notify".split()
)
#: ``shopt``'s names a read may set: how patterns match, how a pipeline's last part runs.
_SHOPT_NAMES = frozenset(
    "nullglob extglob globstar dotglob nocaseglob nocasematch failglob lastpipe inherit_errexit"
    " globasciiranges".split()
)


def _declaration(args: list[str], _context: Context) -> None:
    """``export``, ``declare`` and their kin: no function, no name reference, a known name."""
    for arg in args:
        if computed(arg.split("=", 1)[0]):
            raise Unread
        if arg.startswith(("-", "+")) and len(arg) > 1:
            if not set(arg[1:]) <= set("aAgilrtuxpF"):
                raise Unread
        else:
            assignable(arg.split("=", 1)[0].rstrip("+"))


_READ = Grammar("a:d:ei:n:N:p:rst:u:", permute=False)


def _read(args: list[str], _context: Context) -> None:
    """``read`` assigns the variables it names: each one a known name."""
    parsed = _READ.parse(args)
    for name in (*parsed.operands, *parsed.values("-a")):
        if computed(name):
            raise Unread
        assignable(name)


_PRINTF = Grammar("v:", permute=False)


def _printf(args: list[str], _context: Context) -> None:
    """``printf -v NAME`` assigns a variable: a known name. Its format and data are data."""
    for name in _PRINTF.parse(args).values("-v"):
        if computed(name):
            raise Unread
        assignable(name)


def _set(args: list[str], _context: Context) -> None:
    """``set``: the letters and ``-o`` names that stop or trace a script; then its data."""
    index = 0
    while index < len(args):
        arg = args[index]
        if computed(arg):
            raise Unread
        if arg in ("--", "-", "+") or not arg.startswith(("-", "+")):
            return
        letters = arg[1:]
        if "o" in letters:
            if not letters.endswith("o") or not set(letters[:-1]) <= _SET_LETTERS:
                raise Unread
            if index + 1 < len(args) and args[index + 1] not in _SET_NAMES:
                raise Unread
            index += 2
            continue
        if not set(letters) <= _SET_LETTERS:
            raise Unread
        index += 1


_SHOPT = Grammar("pqsuo", permute=False)


def _shopt(args: list[str], _context: Context) -> None:
    """``shopt``: shown freely; set (``-s``, ``-u``) for the names a read may set."""
    parsed = _SHOPT.parse(args)
    if any(computed(name) for name in parsed.operands):
        raise Unread
    if parsed.has("-s", "-u") and not set(parsed.operands) <= (_SHOPT_NAMES | _SET_NAMES):
        raise Unread


_ULIMIT = Grammar("SHabcdefiklmnpqrstuvxPRT", permute=False)


def _ulimit(args: list[str], _context: Context) -> None:
    """``ulimit`` shows a limit; given a value, it sets one."""
    if _ULIMIT.parse(args).operands:
        raise Unread


def _history(args: list[str], _context: Context) -> None:
    """``history`` and ``history N`` show; every option of it changes or writes a list."""
    found = Grammar(permute=False).parse(args).operands
    if len(found) > 1 or not all(word.isdigit() for word in found):
        raise Unread


def _env(args: list[str], context: Context) -> None:
    index = 0
    while index < len(args) and (args[index].startswith("-") or computed(args[index])):
        arg = args[index]
        if computed(arg):
            raise Unread
        if arg == "--":
            index += 1
            break
        if arg in ("-u", "--unset", "-C", "--chdir"):
            if computed(value(args, index)):
                raise Unread
            index += 2
        elif arg in ("-i", "--ignore-environment", "-0", "--null", "-v", "--debug"):
            index += 1
        elif arg.startswith(("--unset=", "--chdir=", "-u", "-C")):
            index += 1
        else:
            raise Unread
    rest, context = _assignments(args[index:], context)
    if rest:
        context.words(rest)


_XARGS = Grammar(
    "0a:d:E:e::I:i::L:l::n:oP:rs:tx",
    "null arg-file= delimiter= eof? replace? max-lines? max-args= open-tty max-procs="
    " no-run-if-empty max-chars= verbose exit show-limits",
    permute=False,
)


def _replace_string(given: tuple[tuple[str, str | None], ...]) -> str | None:
    """The string ``xargs -I`` (or ``-i``, ``--replace``) puts each input line in place of."""
    for name, found in given:
        if name == "-I":
            return found
        if name in ("-i", "--replace"):
            return found or "{}"
    return None


def _xargs(args: list[str], context: Context) -> None:
    """The command ``xargs`` runs gets its input as arguments: words judged computed."""
    parsed = _XARGS.parse(args)
    command = list(parsed.operands) or ["echo"]
    replace = _replace_string(parsed.given)
    if replace:
        # Each input line stands where the replace string does: one word, any text.
        command = [command[0], *(word.replace(replace, DYNAMIC) for word in command[1:])]
    else:
        command.append(DYNAMIC + OPEN)
    context.words(command)


#: ``find``'s words that take no value, and those that take one; ``-exec`` and its kin hand
#: their command back to the judge. Left out: ``-delete``, the ``-fprint`` family and
#: ``-fls`` (they write), ``-files0-from`` (starting points nobody reads here).
_FIND_FLAGS = frozenset(
    (
        "-H -L -P -daystart -depth -d -follow -ignore_readdir_race -noignore_readdir_race -mount"
        " -noleaf -xdev -warn -nowarn -empty -executable -false -nogroup -nouser -readable"
        " -true -writable -prune -quit -print -print0 -ls -not -a -and -o -or ! ( ) ,"
    ).split()
)
_FIND_VALUED = frozenset(
    (
        "-D -maxdepth -mindepth -regextype -amin -anewer -atime -cmin -cnewer -ctime -fstype"
        " -gid -group -ilname -iname -inum -ipath -iregex -iwholename -links -lname -mmin"
        " -mtime -name -newer -path -perm -regex -samefile -size -type -uid -used -user"
        " -wholename -xtype -context -printf"
    ).split()
)
#: ``-newerXY REFERENCE`` takes a value, ``-O3`` none.
_FIND_NEWER = re.compile(r"-newer[aBcmt][aBcmt]")
_FIND_LEVEL = re.compile(r"-O[0-3]")


def _find_exec(args: list[str], index: int, context: Context) -> int:
    """Judge the command of an ``-exec``; returns where the expression resumes."""
    end = index + 1
    while end < len(args) and args[end] not in (";", "+"):
        end += 1
    if end >= len(args) or end == index + 1:
        raise Unread
    many = args[end] == "+"
    # Each path find hands over starts with a starting point: never an option. Ended by
    # `+`, they are several words.
    path = "/" + DYNAMIC + (OPEN if many else "")
    words = [word if word != "{}" else path for word in args[index + 1 : end]]
    context.words([words[0], *(word.replace("{}", DYNAMIC) for word in words[1:])])
    return end + 1


def _find(args: list[str], context: Context) -> None:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("-exec", "-execdir", "-ok", "-okdir"):
            index = _find_exec(args, index, context)
        elif computed(arg):
            raise Unread
        elif arg in _FIND_VALUED or _FIND_NEWER.fullmatch(arg):
            if OPEN in value(args, index):
                raise Unread
            index += 2
        elif arg in _FIND_FLAGS or _FIND_LEVEL.fullmatch(arg) or not arg.startswith("-"):
            index += 1
        else:
            raise Unread


#: A shell's letters a read may set, ``c`` for the script; no ``-k``, no login shell, no
#: interactive one, no script read from the input.
_SHELL_LETTERS = re.compile(r"[-+][euxvfnhBCHPTabmpc]+")


def _shell(args: list[str], context: Context) -> None:
    """``sh -c SCRIPT``: the script is judged as a command line. Any other form runs a file."""
    index = 0
    while index < len(args):
        arg = args[index]
        if computed(arg):
            raise Unread
        if arg in ("-o", "+o", "-O", "+O"):
            if value(args, index) not in (_SET_NAMES if arg[1] == "o" else _SHOPT_NAMES):
                raise Unread
            index += 2
        elif arg in ("--norc", "--noprofile", "--posix"):
            index += 1
        elif _SHELL_LETTERS.fullmatch(arg):
            if arg.startswith("-") and "c" in arg:
                context.text(value(args, index))
                return
            index += 1
        else:
            break
    raise Unread


_WATCH_FLAGS = frozenset(
    ("--differences --no-title --beep --errexit --chgexit --color --precise --no-wrap").split()
)
_WATCH_SHORT = re.compile(r"-n[0-9.]+|--interval=[0-9.]+|-[dtbegcpw]+")


def _watch(args: list[str], context: Context) -> None:
    executing = False
    index = 0
    while index < len(args) and (args[index].startswith("-") or computed(args[index])):
        arg = args[index]
        if computed(arg):
            raise Unread
        if arg in ("-x", "--exec"):
            executing = True
            index += 1
        elif arg in ("-n", "--interval", "-q", "--equexit"):
            if computed(value(args, index)):
                raise Unread
            index += 2
        elif _WATCH_SHORT.fullmatch(arg) or arg in _WATCH_FLAGS:
            index += 1
        else:
            raise Unread
    rest = args[index:]
    if not rest:
        raise Unread
    if executing:
        context.words(rest)
    else:
        context.text(" ".join(rest))


def _command(args: list[str], context: Context) -> None:
    if args[:1] in (["-v"], ["-V"]):
        return
    wrapper((), ("-p",))(args, context)


def _exec(args: list[str], context: Context) -> None:
    if args:
        wrapper(("-a",), ("-c", "-l"))(args, context)


#: Shell words whose arguments are data: what they print, ignore or test.
_DATA = "echo true false test [ [[ :"

_SHELL_WORDS: dict[str, Validator] = {
    "export": _declaration,
    "declare": _declaration,
    "typeset": _declaration,
    "local": _declaration,
    "readonly": _declaration,
    "read": _read,
    "printf": _printf,
    "set": _set,
    "shopt": _shopt,
    "ulimit": _ulimit,
    "history": _history,
    "cd": Grammar("eLP@", permute=False, closed=True),
    "pushd": Grammar("n", numbers=True, permute=False, closed=True),
    "popd": Grammar("n", numbers=True, permute=False, closed=True),
    "pwd": Grammar("LP", "logical physical", permute=False, closed=True),
    "type": Grammar("afptP", permute=False, closed=True),
    "unset": Grammar("fvn", permute=False, closed=True),
    "umask": Grammar("pS", permute=False, closed=True),
    # `hash -p` names the file a program name runs; `wait -p` and `jobs -x` assign and run.
    "hash": Grammar("dlrt", permute=False),
    "wait": Grammar("fn", permute=False),
    "jobs": Grammar("lnprs", permute=False),
    "env": _env,
    "xargs": _xargs,
    "find": _find,
    "sh": _shell,
    "bash": _shell,
    "dash": _shell,
    "ash": _shell,
    "zsh": _shell,
    "watch": _watch,
    "command": _command,
    "exec": _exec,
    # `/usr/bin/time -o FILE` writes the report: left out.
    "time": wrapper(
        ("-f", "--format"), ("-p", "--portability", "-v", "--verbose", "-q", "--quiet")
    ),
    "timeout": wrapper(
        ("-s", "--signal", "-k", "--kill-after"),
        ("--preserve-status", "--foreground", "-v", "--verbose"),
        needs=1,
    ),
    "nice": wrapper(("-n", "--adjustment"), ()),
    "ionice": wrapper(("-c", "--class", "-n", "--classdata"), ("-t", "--ignore")),
    "nohup": wrapper((), ()),
    "stdbuf": wrapper(("-i", "--input", "-o", "--output", "-e", "--error"), ()),
    "builtin": wrapper((), ()),
}


def _together(families: Iterable[Mapping[str, Validator]]) -> dict[str, Validator]:
    """One rule per program: a program two families name is a kit that does not start."""
    programs: dict[str, Validator] = {}
    for family in families:
        twice = set(programs) & set(family)
        if twice:
            raise RuntimeError(f"programs ruled twice: {sorted(twice)}")
        programs.update(family)
    return programs


PROGRAMS: dict[str, Validator] = _together(
    (
        dict.fromkeys(_DATA.split(), any_args),
        _SHELL_WORDS,
        read_core.PROGRAMS,
        read_text.PROGRAMS,
        read_system.PROGRAMS,
        read_network.PROGRAMS,
        read_services.PROGRAMS,
        read_git.PROGRAMS,
    )
)


def judge(command: str, reader_roles: Iterable[str] = ()) -> Reading:
    """Whether a command only reads, proven on its structure.

    Args:
        command: The command as the CLI would run it, compound or not.
        reader_roles: The database roles the policy names readers (``sql_reader_roles``).

    Returns:
        The judgement: a read and its skeleton, or no read and the command as given.
    """
    context = Context(frozenset(reader_roles), _judge_words, _judge_text)
    try:
        skeleton = _judge_text(command, context)
    except _NOT_A_READ:
        return Reading(read=False, skeleton=command)
    return Reading(read=True, skeleton=skeleton)


def published() -> tuple[str, ...]:
    """The programs this judge reads, as the gate publishes what runs with no approval."""
    return tuple(sorted(PROGRAMS))
