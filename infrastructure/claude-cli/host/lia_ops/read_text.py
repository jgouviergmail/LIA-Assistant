"""The judge's rules for text and archive tools (ADR-408, R60).

A filter reads when it prints: ``sort`` that writes no file and runs no program,
``awk`` with no ``system()``, pipe or ``print > file``, ``sed`` with no in-place edit and
no ``w`` or ``e``. An archive reads when it is listed, tested or printed, never unpacked.
Each program reads with the options its grammar names, one by one (R70): an option left
out — ``sort -o``, ``tree -R``, ``gawk --pretty-print``, ``tar --to-command`` — is no read,
abbreviated or not. The option sets are Debian 13's, measured on its ``--help``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from lia_ops.read_base import (
    Context,
    Grammar,
    Validator,
    attached_or_next,
    computed,
    may_be_option,
    value,
)
from lia_ops.shell import SINKS, Unread

_UNIQ = Grammar(
    "cdDiuzf:s:w:",
    "count repeated all-repeated? group? ignore-case skip-fields= skip-chars= unique"
    " zero-terminated check-chars=",
    numbers=True,
)


def _uniq(args: list[str], _context: Context) -> None:
    """A second operand is the file ``uniq`` writes: one input at most, written out."""
    found = _UNIQ.parse(args).operands
    if len(found) > 1 or any(computed(operand) for operand in found):
        raise Unread


_TEE = Grammar("aip", "append ignore-interrupts output-error?")


def _tee(args: list[str], _context: Context) -> None:
    """``tee`` writes each operand: only where nothing is kept."""
    if any(operand not in SINKS for operand in _TEE.parse(args).operands):
        raise Unread


# -- awk ----------------------------------------------------------------------------

_AWK_UNSAFE = re.compile(r"\bsystem\s*\(|(?<!\|)\|(?!\|)|\b(?:print|printf)\b[^;}\n]*>")
#: gawk's source inclusion and extension loading: code from a file, sandboxed or not.
_AWK_LOADS = re.compile(r"@\s*(?:include|load|nsinclude)\b")


@dataclass(frozen=True)
class _Awk:
    """One awk: what it reads with, where its program is, what holds it to printing.

    Left out of every grammar: a program read from a file (``-f``, ``-E``, ``-i``, ``-l``:
    nobody judges it), what writes a file (``--pretty-print``, ``--profile``,
    ``--dump-variables``) and the debugger.
    """

    grammar: Grammar
    sources: tuple[str, ...] = ()
    sandbox: tuple[str, ...] = ()
    words: frozenset[str] = frozenset({"version", "usage", "help"})


_GAWK = _Awk(
    Grammar(
        "bcCgMNnOPrsStVhkIv:F:e:L::W:",
        "assign= field-separator= characters-as-bytes traditional copyright gen-pot lint?"
        " bignum use-lc-numeric non-decimal-data optimize posix re-interval no-optimize"
        " sandbox lint-old trace csv source=",
        permute=False,
    ),
    sources=("-e", "--source"),
    sandbox=("-S", "--sandbox"),
)
_MAWK = _Awk(
    Grammar("F:v:W:", permute=False),
    words=frozenset({"version", "v", "usage", "help", "dump", "posix_space", "interactive"}),
)
_NAWK = _Awk(Grammar("F:v:d::", permute=False))


def _awk_for(flavour: _Awk) -> Validator:
    def check(args: list[str], _context: Context) -> None:
        """Reads unless its program writes, pipes or runs: ``system()``, ``|``, ``print > f``."""
        parsed = flavour.grammar.parse(args)
        if not set(parsed.values("-W")) <= flavour.words:
            raise Unread
        programs = parsed.values(*flavour.sources) if flavour.sources else []
        if not programs:
            if not parsed.operands:
                raise Unread
            programs = [parsed.operands[0]]
        sandboxed = parsed.has(*flavour.sandbox) if flavour.sandbox else False
        for program in programs:
            if computed(program) or _AWK_LOADS.search(program):
                raise Unread
            if not sandboxed and _AWK_UNSAFE.search(program):
                raise Unread

    return check


# -- sed ----------------------------------------------------------------------------

_SED_LONG_FLAGS = frozenset(
    "--quiet --silent --regexp-extended --separate --unbuffered --null-data --posix --debug"
    " --sandbox --help --version".split()
)
_SED_SHORT_FLAGS = frozenset("nErsuz")


def _sed_long(args: list[str], index: int, scripts: list[str]) -> tuple[int, bool]:
    """One long option: where reading resumes, and whether it is ``--sandbox``."""
    name, equal, inline = args[index].partition("=")
    if name in ("--expression", "--line-length"):
        found = inline if equal else value(args, index)
        if name == "--expression":
            scripts.append(found)
        return index + (1 if equal else 2), False
    if name not in _SED_LONG_FLAGS:
        raise Unread
    return index + 1, name == "--sandbox"


def _sed_short(args: list[str], index: int, scripts: list[str]) -> int:
    """One cluster of short options; where reading resumes."""
    arg = args[index]
    for position, letter in enumerate(arg[1:], start=2):
        if letter in ("e", "l"):
            found, resume = attached_or_next(args, index, arg[position:])
            if letter == "e":
                scripts.append(found)
            return resume
        if letter not in _SED_SHORT_FLAGS:
            raise Unread
    return index + 1


def _sed_words(args: list[str], scripts: list[str]) -> tuple[list[str], bool]:
    """Read sed's words: its operands, and whether ``--sandbox`` holds its scripts."""
    found: list[str] = []
    sandbox = False
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            found.extend(args[index + 1 :])
            break
        # GNU sed reads its options anywhere: a computed word may be `-i`.
        if may_be_option(arg):
            raise Unread
        if arg.startswith("--"):
            index, sandboxed = _sed_long(args, index, scripts)
            sandbox = sandbox or sandboxed
        elif arg.startswith("-") and arg != "-":
            index = _sed_short(args, index, scripts)
        else:
            found.append(arg)
            index += 1
    return found, sandbox


def _sed(args: list[str], _context: Context) -> None:
    """Reads unless it edits in place, or its script writes or runs (``w``, ``W``, ``e``)."""
    scripts: list[str] = []
    found, sandbox = _sed_words(args, scripts)
    if not scripts:
        if not found:
            raise Unread
        scripts.append(found[0])
    if not sandbox and not _SedScript("\n".join(scripts)).reads():
        raise Unread


def _skip(script: str, k: int, chars: str) -> int:
    while k < len(script) and script[k] in chars:
        k += 1
    return k


def _sed_regex_end(script: str, start: int, delimiter: str) -> int:
    """Where a regular expression closed by ``delimiter`` ends, escapes and classes respected."""
    k = start
    while k < len(script) and script[k] != "\n":
        char = script[k]
        if char == "\\":
            k += 2
        elif char == "[":
            close = script.find("]", k + 2)
            k = (close + 1) if close >= 0 else len(script)
        elif char == delimiter:
            return k
        else:
            k += 1
    raise Unread


def _sed_one_address(script: str, k: int, *, first: bool) -> int:
    if k >= len(script):
        return k
    char = script[k]
    if char.isdigit():
        return _skip(script, k, "0123456789~")
    if char == "$":
        return k + 1
    if char == "/":
        return _skip(script, _sed_regex_end(script, k + 1, "/") + 1, "IM")
    if char == "\\":
        if k + 1 >= len(script):
            raise Unread
        return _skip(script, _sed_regex_end(script, k + 2, script[k + 1]) + 1, "IM")
    if char in "+~" and not first:
        return _skip(script, k + 1, "0123456789")
    return k


def _sed_address(script: str, k: int) -> int:
    """Skip the address (or two) a command starts with, and its ``!``."""
    k = _sed_one_address(script, k, first=True)
    if k < len(script) and script[k] == ",":
        k = _sed_one_address(script, k + 1, first=False)
    k = _skip(script, k, " \t")
    return k + 1 if k < len(script) and script[k] == "!" else k


def _line_end(script: str, k: int, *, semicolon: bool) -> int:
    while k < len(script) and script[k] != "\n" and not (semicolon and script[k] == ";"):
        k += 1
    return k


class _SedScript:
    """Whether a sed script only prints: no command, nor flag, that writes or runs."""

    def __init__(self, script: str) -> None:
        self.script = script
        self.k = 0
        self.depth = 0

    def reads(self) -> bool:
        while self.k < len(self.script):
            if not self._step():
                return False
        return self.depth == 0

    def _step(self) -> bool:
        char = self.script[self.k]
        if char in " \t\n;":
            self.k += 1
            return True
        if char == "#":
            self.k = _line_end(self.script, self.k, semicolon=False)
            return True
        self.k = _sed_address(self.script, self.k)
        if self.k >= len(self.script):
            return False
        command = self.script[self.k]
        self.k += 1
        handler = _SED_COMMANDS.get(command)
        return handler(self) if handler is not None else False

    def _open(self) -> bool:
        self.depth += 1
        return True

    def _close(self) -> bool:
        self.depth -= 1
        return self.depth >= 0

    def _to_line_end(self) -> bool:
        self.k = _line_end(self.script, self.k, semicolon=False)
        return True

    def _label(self) -> bool:
        self.k = _line_end(self.script, self.k, semicolon=True)
        return True

    def _number(self) -> bool:
        self.k = _skip(self.script, self.k, "0123456789")
        return True

    def _two_parts(self) -> None:
        if self.k >= len(self.script) or self.script[self.k] in "\n\\":
            raise Unread
        delimiter = self.script[self.k]
        self.k = _sed_regex_end(self.script, self.k + 1, delimiter) + 1
        self.k = _sed_regex_end(self.script, self.k, delimiter) + 1

    def _substitute(self) -> bool:
        self._two_parts()
        flags_end = self.k
        while flags_end < len(self.script) and self.script[flags_end] not in ";\n}# \t":
            flags_end += 1
        flags = self.script[self.k : flags_end]
        self.k = flags_end
        return all(flag in "gpiImM0123456789" for flag in flags)

    def _transliterate(self) -> bool:
        self._two_parts()
        return True

    @staticmethod
    def _refuse() -> bool:
        return False


_SED_COMMANDS: dict[str, Callable[[_SedScript], bool]] = {
    "{": _SedScript._open,
    "}": _SedScript._close,
    "s": _SedScript._substitute,
    "y": _SedScript._transliterate,
}
_SED_COMMANDS.update(dict.fromkeys("wWe", lambda _script: _SedScript._refuse()))
_SED_COMMANDS.update(dict.fromkeys("rRaic", _SedScript._to_line_end))
_SED_COMMANDS.update(dict.fromkeys("btT:v", _SedScript._label))
_SED_COMMANDS.update(dict.fromkeys("pPdDqQ=lLnNgGhHxzF", _SedScript._number))


# -- archives -------------------------------------------------------------------------

#: A listing's options: the archive named, names filtered, the display shaped. Left out,
#: every mode but ``-t`` and what writes (``--index-file``, ``--volno-file``,
#: ``--listed-incremental``) or runs a program (``--to-command``,
#: ``--use-compress-program``, ``--checkpoint-action``, ``--rsh-command``, ``-F``).
_TAR = Grammar(
    "tvf:zjJZaiRb:BC:T:X:H:OPhSK:N:",
    "list verbose file= gzip gunzip ungzip bzip2 xz lzma lzip lzop zstd auto-compress"
    " wildcards no-wildcards wildcards-match-slash no-wildcards-match-slash anchored"
    " no-anchored ignore-case no-ignore-case exclude= exclude-from= exclude-vcs numeric-owner"
    " full-time utc totals? block-number occurrence? ignore-zeros quoting-style="
    " show-transformed-names show-stored-names transform= xform= force-local"
    " blocking-factor= record-size= format= no-recursion recursion null files-from="
    " warning= to-stdout directory= strip-components= label= checkpoint? compare diff"
    " starting-file= newer= after-date=",
)
_TAR_VALUED = frozenset("fbCTXHKN")
#: An archive named ``host:path`` is fetched over rsh: a shell on another machine.
_REMOTE_ARCHIVE = re.compile(r"[^/=\s]+:(?!//)")


def _tar_words(args: list[str]) -> list[str]:
    """tar's old spelling, a first word of letters (``tar tvf x.tar``), spelled with dashes:
    each letter that takes a value takes the next word, in order."""
    if not args or args[0].startswith("-") or computed(args[0]):
        return args
    words: list[str] = []
    rest = list(args[1:])
    for letter in args[0]:
        words.append("-" + letter)
        if letter in _TAR_VALUED:
            if not rest:
                raise Unread
            words.append(rest.pop(0))
    return words + rest


def _tar(args: list[str], _context: Context) -> None:
    """Only a listing: ``-t`` or ``--list``, nothing unpacked, no program run, no file written."""
    parsed = _TAR.parse(_tar_words(args))
    if not parsed.has("-t", "--list"):
        raise Unread
    if parsed.has("--force-local"):
        return
    archives = parsed.values("-f", "--file")
    if any(computed(archive) or _REMOTE_ARCHIVE.match(archive) for archive in archives):
        raise Unread


#: unzip's letters that list, test or print (``-Z`` hands over to zipinfo's), and those
#: that only shape that; any other one extracts, or keeps something on the host.
_UNZIP_MODES = frozenset("lvtpcz")
_UNZIP_LETTERS = _UNZIP_MODES | frozenset("qCxh")
_ZIPINFO_LETTERS = frozenset("12smlvChMtTzx")


def _unzip(args: list[str], _context: Context) -> None:
    """A listing, a test or a print to the screen; with ``-Z``, zipinfo's listing."""
    if any(computed(arg) for arg in args):
        raise Unread
    letters = set().union(*(set(arg[1:]) for arg in args if arg.startswith("-") and arg != "-"))
    allowed = (_ZIPINFO_LETTERS | {"Z"}) if "Z" in letters else _UNZIP_LETTERS
    if not letters <= allowed or not letters & (_UNZIP_MODES | {"Z"}):
        raise Unread


def _zipinfo(args: list[str], _context: Context) -> None:
    if any(computed(arg) for arg in args):
        raise Unread
    if not all(set(arg[1:]) <= _ZIPINFO_LETTERS for arg in args if arg.startswith("-")):
        raise Unread


@dataclass(frozen=True)
class _Compressor:
    """A compressor's grammar, and the options by which it only prints, lists or tests."""

    grammar: Grammar
    shows: tuple[str, ...]

    def __call__(self, args: list[str], _context: Context) -> None:
        if not self.grammar.parse(args).has(*self.shows):
            raise Unread


_GZIP = _Compressor(
    Grammar(
        "cdfhklLnNqrtvV123456789S:",
        "stdout to-stdout decompress uncompress force keep list license no-name name quiet"
        " recursive rsyncable suffix= synchronous test verbose fast best",
    ),
    ("-c", "--stdout", "--to-stdout", "-l", "--list", "-t", "--test"),
)
_BZIP2 = _Compressor(
    Grammar(
        "cdzkfqtsvL123456789",
        "stdout decompress compress keep force quiet test small verbose license fast best",
    ),
    ("-c", "--stdout", "-t", "--test"),
)
_XZ = _Compressor(
    Grammar(
        "cdzktlfqQvhHV0123456789eT:M:F:C:S:",
        "stdout to-stdout decompress uncompress compress keep test list force quiet no-warn"
        " verbose extreme threads= memlimit= memory= format= check= suffix= single-stream"
        " no-sparse files? files0? robot block-size= block-list= flush-timeout= ignore-check"
        " no-adjust info-memory long-help fast best",
    ),
    ("-c", "--stdout", "--to-stdout", "-l", "--list", "-t", "--test"),
)
# Left out: `--rm`, `-o`, `--output-dir-*`, `--train*` and `--trace`, which write.
_ZSTD = _Compressor(
    Grammar(
        "cdtlkqvfrhHVzD:T::M::B::",
        "stdout decompress uncompress test list keep quiet verbose force recursive"
        " no-progress progress ultra fast? adapt? long? memory= threads= single-thread"
        " auto-threads= exclude-compressed format= size-hint= stream-size= rsyncable no-check"
        " check no-dictID content-size no-content-size sparse no-sparse compress",
        numbers=True,
    ),
    ("-c", "--stdout", "-l", "--list", "-t", "--test"),
)
# lz4's `-l` is its legacy format, not a listing; `-m` and `-r` write many outputs.
_LZ4 = _Compressor(
    Grammar(
        "cdtkqvfzD:B::",
        "stdout to-stdout decompress uncompress test list keep quiet verbose force best fast?"
        " favor-decSpeed content-size no-frame-crc sparse no-sparse",
        numbers=True,
    ),
    ("-c", "--stdout", "--to-stdout", "--list", "-t", "--test"),
)

#: xxd's options are words with one dash; a valued one may hold its value (``-c8``). A
#: second operand is the file it writes.
_XXD_FLAGS = frozenset(
    (
        "-a -autoskip -b -bits -C -capitalize -E -EBCDIC -e -h -help -i -include -p -ps"
        " -postscript -plain -r -revert -d -decimal -u -uppercase -v -version"
    ).split()
)
_XXD_VALUED = frozenset("-c -cols -g -groupsize -l -len -n -name -o -offset -s -seek -R".split())
_XXD_ATTACHED = re.compile(r"-[cglos][-+0-9a-fA-Fx]+")


def _xxd(args: list[str], _context: Context) -> None:
    """A dump to the screen: one input at most, every word written out."""
    found: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if computed(arg):
            raise Unread
        if arg in _XXD_VALUED:
            if computed(value(args, index)):
                raise Unread
            index += 2
            continue
        if arg in _XXD_FLAGS or _XXD_ATTACHED.fullmatch(arg):
            index += 1
            continue
        if arg.startswith("-") and arg != "-":
            raise Unread
        found.append(arg)
        index += 1
    if len(found) > 1:
        raise Unread


def _yq_grammar() -> Grammar:
    """yq as either of its two programs ships it (Python's on Debian, Go's elsewhere): the
    options both read with. Left out: an in-place edit (``-i``, ``--in-place``,
    ``--inplace``) and Go's split into files (``-s``, ``--split-exp``)."""
    return Grammar(
        "aCcejMnNPrRSyY0I:o:p:w:",
        "yaml-output yaml-roundtrip yaml-output-grammar-version= width= indentless-lists"
        " indentless explicit-start explicit-end raw-output compact-output exit-status"
        " null-input sort-keys ascii-output join-output color-output monochrome-output tab"
        " indent= arg= argjson= rawfile= slurpfile= unwrapScalar nul-output no-doc"
        " output-format= input-format= prettyPrint no-colors colors expression= from-file=",
    )


PROGRAMS: dict[str, Validator] = {
    "xxd": _xxd,
    # `file -C` compiles a magic file into the working directory; `-S` drops its sandbox.
    "file": Grammar(
        "0bcdEhiklLnNprsvzZe:F:f:m:P:",
        "apple brief checking-printout debug dereference exclude-quiet= exclude= extension"
        " files-from= keep-going list magic-file= mime mime-encoding mime-type no-buffer"
        " no-dereference no-pad parameter= preserve-date print0 raw separator= special-files"
        " uncompress uncompress-noreport",
    ),
    # `sort -o` writes, `--compress-program` runs a program.
    "sort": Grammar(
        "bcCdfghiMmnRrsuVzk:t:S:T:",
        "ignore-leading-blanks dictionary-order ignore-case general-numeric-sort"
        " ignore-nonprinting month-sort human-numeric-sort numeric-sort random-sort"
        " random-source= reverse sort= version-sort batch-size= check? debug files0-from="
        " key= merge buffer-size= field-separator= temporary-directory= parallel= stable"
        " unique zero-terminated",
    ),
    "shuf": Grammar(
        "ezi:n:r", "echo input-range= head-count= random-source= repeat zero-terminated"
    ),
    # `tree -o` writes; `tree -R` runs itself again in every directory, writing `00Tree.html`.
    "tree": Grammar(
        "acdfghilnpqrstuvxACDFJQNSUXL:P:I:H:T:",
        "gitignore gitfile= matchdirs metafirst ignore-case nolinks hintro= houtro= inodes"
        " device sort= dirsfirst filesfirst filelimit= si du prune charset= timefmt= fromfile"
        " fromtabfile fflinks info infofile= noreport hyperlink scheme= authority= opt-toggle",
    ),
    # `sdiff -o` writes the merge; `--diff-program` runs one.
    "sdiff": Grammar(
        "abBdEHiI:lstvWw:Z",
        "expand-tabs ignore-all-space ignore-blank-lines ignore-case ignore-matching-lines="
        " ignore-space-change ignore-tab-expansion ignore-trailing-space left-column minimal"
        " speed-large-files strip-trailing-cr suppress-common-lines tabsize= text width=",
    ),
    "yq": _yq_grammar(),
    "uniq": _uniq,
    "tee": _tee,
    "awk": _awk_for(_GAWK),
    "gawk": _awk_for(_GAWK),
    "mawk": _awk_for(_MAWK),
    "nawk": _awk_for(_NAWK),
    "sed": _sed,
    "tar": _tar,
    "unzip": _unzip,
    "zipinfo": _zipinfo,
    "gzip": _GZIP,
    "gunzip": _GZIP,
    "bzip2": _BZIP2,
    "bunzip2": _BZIP2,
    "xz": _XZ,
    "unxz": _XZ,
    "lzma": _XZ,
    "unlzma": _XZ,
    "zstd": _ZSTD,
    "unzstd": _ZSTD,
    "lz4": _LZ4,
}
