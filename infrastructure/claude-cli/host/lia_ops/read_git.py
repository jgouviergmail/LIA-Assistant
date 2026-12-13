"""The judge's rules for git: its reading subcommands, and the options each reads with.

git resolves an abbreviated long option to the one it begins (``--outp`` for ``--output``),
as GNU does, and a reading subcommand has options that write a file (``--output``), run a
program (``--ext-diff``, ``grep -O``, ``ls-remote --upload-pack``) or change a reference.
So each subcommand reads with the options named here, exactly, and none other (R70);
``-c`` before the subcommand (a pager, an alias, a hook) is no read. The sets follow git
2.47, Debian 13's (ADR-408, R60).
"""

from __future__ import annotations

from collections.abc import Callable

from lia_ops.read_base import Context, Grammar, Parsed, Validator, computed, value
from lia_ops.shell import OPEN, Unread

_GLOBAL_VALUED = frozenset({"-C", "--git-dir", "--work-tree", "--namespace"})
_GLOBAL_FLAGS = frozenset(
    (
        "--no-pager -P --bare --no-replace-objects --literal-pathspecs --glob-pathspecs"
        " --noglob-pathspecs --icase-pathspecs --no-optional-locks --no-lazy-fetch --no-advice"
    ).split()
)

#: What a diff is shown with (log, show, diff, stash show…): never ``--output`` nor
#: ``--ext-diff``.
_DIFF_LONG = (
    " patch no-patch raw patch-with-raw patch-with-stat stat? numstat shortstat dirstat?"
    " cumulative dirstat-by-file? summary name-only name-status submodule? color? no-color"
    " color-moved? no-color-moved color-moved-ws= no-color-moved-ws word-diff? word-diff-regex="
    " color-words? no-renames rename-empty no-rename-empty check ws-error-highlight= full-index"
    " binary abbrev? break-rewrites? find-renames? find-copies? find-copies-harder"
    " irreversible-delete pickaxe-all pickaxe-regex find-object= diff-filter= orderfile="
    " skip-to= rotate-to= relative? no-relative text ignore-cr-at-eol ignore-space-at-eol"
    " ignore-space-change ignore-all-space ignore-blank-lines ignore-matching-lines="
    " inter-hunk-context= function-context exit-code quiet no-ext-diff textconv no-textconv"
    " ignore-submodules? src-prefix= dst-prefix= no-prefix default-prefix line-prefix="
    " ita-invisible-in-index ita-visible-in-index unified= minimal patience histogram anchored="
    " diff-algorithm= indent-heuristic no-indent-heuristic compact-summary stat-width="
    " stat-name-width= stat-graph-width= stat-count= output-indicator-new="
    " output-indicator-old= output-indicator-context= follow combined-all-paths diff-merges="
    " no-diff-merges remerge-diff dd cc"
)
_DIFF_SHORT = "psuDRWwbzaB::C::M::U:l::O::X::"

#: What a history is walked and shown with (log, show, whatchanged, shortlog, rev-list).
_LOG_LONG = (
    _DIFF_LONG
    + " max-count= skip= since= after= since-as-filter= until= before= author= committer="
    " grep-reflog= grep= all-match invert-grep regexp-ignore-case basic-regexp"
    " extended-regexp fixed-strings perl-regexp remove-empty merges no-merges min-parents="
    " max-parents= no-min-parents no-max-parents first-parent exclude-first-parent-only not"
    " all branches? tags? remotes? glob= exclude= exclude-hidden= reflog alternate-refs"
    " single-worktree ignore-missing bisect stdin cherry-mark cherry-pick left-only"
    " right-only cherry walk-reflogs merge boundary simplify-by-decoration show-pulls"
    " full-history dense sparse simplify-merges ancestry-path? date-order author-date-order"
    " topo-order reverse no-walk? do-walk pretty? format= abbrev-commit no-abbrev-commit"
    " oneline encoding= expand-tabs? no-expand-tabs notes? no-notes show-notes? show-signature"
    " relative-date date= parents children left-right graph show-linear-break? decorate?"
    " no-decorate decorate-refs= decorate-refs-exclude= clear-decorations source use-mailmap"
    " mailmap no-mailmap no-use-mailmap full-diff log-size count objects objects-edge"
    " no-object-names in-commit-order unpacked missing= timestamp header"
    " numbered summary email committer group= exclude-promisor-objects"
)
_LOG_SHORT = _DIFF_SHORT + "imcteEFPgn:S:G:L:"

#: After ``--end-of-options`` a computed revision stays a revision: the one way to name one.
_ENDS = ("--", "--end-of-options")
_LOG = Grammar(_LOG_SHORT, _LOG_LONG, numbers=True, ends=_ENDS)
_DIFF = Grammar(
    _DIFF_SHORT,
    _DIFF_LONG + " cached staged merge-base no-index base ours theirs",
    numbers=True,
    ends=_ENDS,
)

_GRAMMARS: dict[str, Grammar] = {
    "log": _LOG,
    "show": _LOG,
    "whatchanged": _LOG,
    "rev-list": _LOG,
    # `shortlog -s`, `-n`, `-e`, `-c`, `-w`: a summary of the same walk.
    "shortlog": Grammar(
        _LOG_SHORT.replace("n:", "") + "nsew::", _LOG_LONG, numbers=True, ends=_ENDS
    ),
    "diff": _DIFF,
    "status": Grammar(
        "sbvzu::",
        "short branch show-stash porcelain? long verbose untracked-files? ignore-submodules?"
        " ignored? column? no-column ahead-behind no-ahead-behind renames no-renames"
        " find-renames? null",
    ),
    "ls-files": Grammar(
        "cdmoiskutvfzx:X:",
        "cached deleted modified others ignored stage unmerged killed directory"
        " no-empty-directory eol deduplicate? exclude= exclude-from= exclude-per-directory="
        " exclude-standard error-unmatch with-tree= full-name recurse-submodules abbrev? debug"
        " sparse format= resolve-undo",
    ),
    "ls-tree": Grammar(
        "drtlz",
        "name-only name-status object-only full-name full-tree abbrev? format= long",
        closed=True,
    ),
    "rev-parse": Grammar(
        "q",
        "abbrev-ref? short? verify quiet sq sq-quote not symbolic symbolic-full-name all"
        " branches? tags? remotes? glob= exclude= exclude-hidden= disambiguate= local-env-vars"
        " path-format= git-dir git-common-dir is-inside-git-dir is-inside-work-tree"
        " is-bare-repository is-shallow-repository resolve-git-dir= git-path= show-toplevel"
        " show-superproject-working-tree shared-index-path absolute-git-dir show-cdup"
        " show-prefix show-object-format? show-ref-format since= after= until= before= default="
        " prefix= flags no-flags revs-only no-revs keep-dashdash stop-at-non-option stuck-long"
        " end-of-options",
        closed=True,
    ),
    "blame": Grammar(
        "bltpcfnseswhM::C::L:S:",
        "root show-stats reverse= first-parent porcelain line-porcelain incremental encoding="
        " contents= date= progress no-progress ignore-rev= ignore-revs-file= color-lines"
        " color-by-age score-debug show-name show-number show-email abbrev? minimal",
    ),
    "describe": Grammar(
        "",
        "dirty? broken? all tags contains abbrev= candidates= exact-match debug long match="
        " exclude= always first-parent",
        closed=True,
    ),
    "cat-file": Grammar(
        "tsepZ",
        "textconv filters path= batch? batch-check? batch-command? batch-all-objects buffer"
        " unordered follow-symlinks allow-unknown-type mailmap no-mailmap use-mailmap"
        " no-use-mailmap",
        closed=True,
    ),
    # `grep -O` opens the files found in a pager: a program run.
    "grep": Grammar(
        "aiIrwvhHEGPFnlLzocpWqf:e:A:B:C:m:",
        "cached no-index untracked no-exclude-standard exclude-standard recurse-submodules text"
        " textconv no-textconv ignore-case max-depth= recursive no-recursive word-regexp"
        " invert-match full-name extended-regexp basic-regexp perl-regexp fixed-strings"
        " line-number column files-with-matches name-only files-without-match null"
        " only-matching count color? no-color break heading show-function function-context"
        " threads= and or not all-match quiet max-count= after-context= before-context="
        " context=",
        numbers=True,
    ),
    "show-ref": Grammar(
        "dsq",
        "head branches tags heads dereference hash? abbrev? verify exists quiet"
        " exclude-existing?",
        closed=True,
    ),
    "for-each-ref": Grammar(
        "p",
        "count= shell perl python tcl sort= format= color? points-at= merged? no-merged?"
        " contains? no-contains? ignore-case omit-empty exclude= start-after= stdin",
        closed=True,
    ),
    "name-rev": Grammar(
        "", "tags refs= exclude= all annotate-stdin name-only no-undefined always", closed=True
    ),
    "merge-base": Grammar("a", "all octopus independent is-ancestor fork-point", closed=True),
    "cherry": Grammar("v", "abbrev?", closed=True),
    "count-objects": Grammar("vH", "verbose human-readable", closed=True),
    "version": Grammar("", "build-options", closed=True),
    "verify-commit": Grammar("v", "verbose raw"),
    "verify-tag": Grammar("v", "verbose raw format="),
    # `ls-remote -u`, `--upload-pack`: the program run on the remote side.
    "ls-remote": Grammar(
        "qto:", "heads tags branches refs get-url sort= symref quiet exit-code server-option="
    ),
}
_GRAMMARS["annotate"] = _GRAMMARS["blame"]

#: ``git branch`` lists with these; a name given without listing creates a branch.
_BRANCH = Grammar(
    "arlvi",
    "all remotes list verbose contains? no-contains? merged? no-merged? sort= format= color?"
    " no-color column? no-column points-at= show-current ignore-case omit-empty abbrev?"
    " no-abbrev",
)
_BRANCH_FILTERS = ("--contains", "--no-contains", "--merged", "--no-merged", "--points-at")
_TAG = Grammar(
    "ln::i",
    "list sort= contains? no-contains? merged? no-merged? points-at= format= color? column?"
    " no-column ignore-case omit-empty",
)
_REMOTE = Grammar("vn", "verbose push all")
_CONFIG = Grammar(
    "lzf:",
    "get get-all get-regexp get-urlmatch list show-origin show-scope name-only null type="
    " bool int bool-or-int path expiry-date default= global system local worktree file="
    " blob= includes no-includes all regexp url= value=",
)


def _listing(parsed: Parsed, *, listing: tuple[str, ...]) -> None:
    """A name given is a pattern only when the call lists; else it creates or changes."""
    if parsed.operands and not parsed.has(*listing):
        raise Unread


def _branch(args: list[str]) -> None:
    _listing(_BRANCH.parse(args), listing=("-l", "--list", *_BRANCH_FILTERS))


def _tag(args: list[str]) -> None:
    _listing(_TAG.parse(args), listing=("-l", "--list"))


def _remote(args: list[str]) -> None:
    found = _REMOTE.parse(args).operands
    if found and found[0] not in ("show", "get-url"):
        raise Unread


_CONFIG_READS = ("--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list")


def _config(args: list[str]) -> None:
    """A value read: ``--get``-style, ``list``, ``get``, or one ``section.key``; never a second
    word (a value set), nor ``edit``, ``set``, ``unset`` and the like."""
    parsed = _CONFIG.parse(args)
    found = parsed.operands
    if parsed.has(*_CONFIG_READS) or found[:1] in (["list"], ["get"]):
        return
    if len(found) > 1 or (found and "." not in found[0]):
        raise Unread


def _within(reads: frozenset[str], grammar: Grammar, *, bare: bool) -> Callable[[list[str]], None]:
    def check(args: list[str]) -> None:
        found = grammar.parse(args).operands
        if not found and bare:
            return
        if not found or found[0] not in reads:
            raise Unread

    return check


_SPECIAL: dict[str, Callable[[list[str]], None]] = {
    "branch": _branch,
    "tag": _tag,
    "remote": _remote,
    "config": _config,
    "reflog": _within(frozenset({"show", "exists"}), _LOG, bare=True),
    "stash": _within(frozenset({"list", "show"}), _LOG, bare=False),
    "worktree": _within(
        frozenset({"list"}), Grammar("vz", "porcelain verbose expire="), bare=False
    ),
    "notes": _within(frozenset({"list", "show"}), Grammar("", "ref="), bare=False),
    "submodule": _within(
        frozenset({"status", "summary"}),
        Grammar("qn:", "quiet cached recursive files summary-limit="),
        bare=True,
    ),
}


def _globals(args: list[str]) -> int:
    """Skip the options before the subcommand; ``-c`` sets a pager or an alias: refused."""
    index = 0
    while index < len(args) and args[index].startswith("-"):
        arg = args[index]
        name = arg.split("=", 1)[0]
        if name in _GLOBAL_VALUED:
            # Split by the shell, a computed value could leave `-c` (a program to run).
            if OPEN in (arg if "=" in arg else value(args, index)):
                raise Unread
            index += 1 if "=" in arg else 2
        elif arg in _GLOBAL_FLAGS:
            index += 1
        else:
            raise Unread
    return index


def _git(args: list[str], _context: Context) -> None:
    index = _globals(args)
    if index >= len(args):
        return
    sub, rest = args[index], args[index + 1 :]
    if computed(sub):
        raise Unread
    # `ls-remote` reaches the remote it names: a computed name would carry what was read.
    if sub == "ls-remote" and any(computed(word) for word in rest):
        raise Unread
    grammar = _GRAMMARS.get(sub)
    if grammar is not None:
        grammar.parse(rest)
        return
    special = _SPECIAL.get(sub)
    if special is None:
        raise Unread
    special(rest)


PROGRAMS: dict[str, Validator] = {"git": _git}
