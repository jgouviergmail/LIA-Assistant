"""The judge's rules for the instance's services: containers, databases, the stack's tools.

The owner's rule (2026-12-09) holds for every brick of the environment: each one is read
through its own tools — ``docker inspect``, ``psql`` as a reader role (R64), ``redis-cli``
read commands, ``alembic current``, ``promtool``, ``amtool``, ``logcli`` — and acted on
through none of them without a card (ADR-408, R60). Each reads with the options its
grammar names, one by one (R70). git has a module of its own (``read_git``).
"""

from __future__ import annotations

import re

from lia_ops.read_base import (
    Context,
    Grammar,
    Validator,
    assignable,
    attached_or_next,
    computed,
    subcommands,
    value,
)
from lia_ops.shell import Unread

# -- docker ----------------------------------------------------------------------------

_DOCKER_READS = frozenset(
    "ps logs inspect top port diff history images version info events stats search".split()
)
_DOCKER_OBJECT_READS: dict[str, frozenset[str]] = {
    "container": frozenset("ls list ps inspect logs top port diff stats".split()),
    "image": frozenset("ls list inspect history".split()),
    "network": frozenset("ls list inspect".split()),
    "volume": frozenset("ls list inspect".split()),
    "system": frozenset("df info events".split()),
    "context": frozenset("ls list inspect show".split()),
    "node": frozenset("ls list inspect ps".split()),
    "service": frozenset("ls list inspect ps logs".split()),
    "stack": frozenset("ls list ps services".split()),
    "secret": frozenset("ls list inspect".split()),
    "config": frozenset("ls list inspect".split()),
    "plugin": frozenset("ls list inspect".split()),
    "manifest": frozenset({"inspect"}),
    "buildx": frozenset("ls du inspect version".split()),
}
#: What docker's reading subcommands read with. None writes, runs or acts, and docker
#: takes its own options (another daemon, another configuration) before the subcommand
#: only (measured, CLI 29.10: « unknown flag: --context »): whatever a computed word turns
#: out to be after it, it reads. ``buildx inspect --bootstrap`` starts a builder: left out.
_DOCKER_READING = Grammar(
    "afHlnqstv",
    "all filter= format= last= latest no-trunc quiet size details follow since= tail="
    " timestamps until= type= digests tree no-stream human? platform= limit= verbose insecure"
    " builder= no-trunc",
    closed=True,
)
_DOCKER_TOP = Grammar(permute=False, closed=True)
#: ``--env-file`` is left out: a file's variables are judged by nobody (``LD_PRELOAD``…).
_EXEC_VALUED = frozenset("-e --env -u --user -w --workdir --detach-keys --index".split())
_EXEC_PLAIN = frozenset({"--interactive", "--tty", "--detach", "--no-TTY"})
_ROOT = ("root", "0")


def _exec_valued(args: list[str], index: int) -> tuple[str, str, int]:
    """A valued option of ``docker exec``: its name, its value, where reading resumes."""
    arg = args[index]
    if arg.startswith("--"):
        name, equal, inline = arg.partition("=")
        if name not in _EXEC_VALUED:
            raise Unread
        return name, (inline if equal else value(args, index)), index + (1 if equal else 2)
    if arg[:2] in ("-e", "-u", "-w"):
        found, resume = attached_or_next(args, index, arg[2:])
        return arg[:2], found, resume
    raise Unread


def _exec_setting(name: str, found: str, context: Context) -> Context:
    if computed(found):
        raise Unread
    if name in ("-u", "--user") and found.split(":", 1)[0] in _ROOT:
        raise Unread
    if name in ("-e", "--env") and "=" in found:
        key, _, setting = found.partition("=")
        assignable(key)
        return context.setting(key, setting)
    if name in ("-e", "--env"):
        assignable(found)
    return context


def _exec_options(args: list[str], context: Context, flags: str) -> tuple[int, Context]:
    """Read the options of a ``docker exec``; returns where they end and the variables set.

    The container is named plainly: a computed word there could be an option (``-u root``,
    ``--privileged``) as well as a name.
    """
    index = 0
    while index < len(args) and (args[index].startswith("-") or computed(args[index])):
        arg = args[index]
        if computed(arg) or arg == "--privileged":
            raise Unread
        if arg in _EXEC_PLAIN or (not arg.startswith("--") and set(arg[1:]) <= set(flags)):
            index += 1
            continue
        name, found, index = _exec_valued(args, index)
        context = _exec_setting(name, found, context)
    return index, context


def _docker_exec(args: list[str], context: Context) -> None:
    index, context = _exec_options(args, context, "dit")
    command = args[index + 1 :]
    if index >= len(args) or not command:
        raise Unread
    context.words(command)


def _docker_container(rest: list[str], context: Context) -> None:
    if rest[:1] == ["exec"]:
        _docker_exec(rest[1:], context)
    elif not rest or rest[0] not in _DOCKER_OBJECT_READS["container"]:
        raise Unread
    else:
        _DOCKER_READING.parse(rest[1:])


def _docker_cp(rest: list[str], _context: Context) -> None:
    """Only to the screen: a container's file as an archive on stdout."""
    if any(computed(word) for word in rest):
        raise Unread
    found = Grammar("aLq", "archive follow-link quiet").parse(rest).operands
    if len(found) != 2 or found[1] != "-" or ":" not in found[0]:
        raise Unread


_COMPOSE_GLOBAL_VALUED = frozenset(
    (
        "-f --file -p --project-name --project-directory --env-file --profile --ansi --progress"
        " --parallel"
    ).split()
)
_COMPOSE_READS: dict[str, Grammar] = {
    sub: Grammar(
        "afnqt",
        "all filter= format= quiet services status= follow tail= timestamps since= until="
        " no-color no-log-prefix index= short json protocol= orphans? dry-run",
        closed=True,
    )
    for sub in "ls ps logs top images version port events".split()
}
# `config --output FILE` writes the resolved file: left out.
_COMPOSE_READS["config"] = Grammar(
    "q",
    "services volumes images profiles format= hash= quiet resolve-image-digests no-interpolate"
    " no-normalize no-path-resolution no-consistency variables environment networks"
    " lock-image-digests dry-run",
)
#: Subcommands that ask a registry, which a computed name could carry what was read to.
_DOCKER_REGISTRY = frozenset({"search", "manifest"})


def _compose_globals(args: list[str]) -> int:
    index = 0
    while index < len(args) and (args[index].startswith("-") or computed(args[index])):
        arg = args[index]
        name = arg.split("=", 1)[0]
        if computed(arg):
            raise Unread
        if name in _COMPOSE_GLOBAL_VALUED:
            if "=" not in arg and computed(value(args, index)):
                raise Unread
            index += 1 if "=" in arg else 2
        elif arg in ("--compatibility", "--dry-run", "--all-resources"):
            index += 1
        else:
            raise Unread
    return index


def _compose(args: list[str], context: Context) -> None:
    index = _compose_globals(args)
    if index >= len(args):
        raise Unread
    sub, rest = args[index], args[index + 1 :]
    grammar = _COMPOSE_READS.get(sub)
    if grammar is not None:
        grammar.parse(rest)
        return
    if sub != "exec":
        raise Unread
    start, context = _exec_options(rest, context, "dT")
    command = rest[start + 1 :]
    if start >= len(rest) or not command:
        raise Unread
    context.words(command)


_DOCKER_HANDLERS: dict[str, Validator] = {
    "exec": _docker_exec,
    "container": _docker_container,
    "compose": _compose,
    "cp": _docker_cp,
}


def _docker(args: list[str], context: Context) -> None:
    if not args or args[0].startswith("-") or computed(args[0]):
        raise Unread
    sub, rest = args[0], args[1:]
    if sub in _DOCKER_REGISTRY and any(computed(arg) for arg in rest):
        raise Unread
    if sub == "top":
        # `docker top CONTAINER [ps OPTIONS]`: what follows the container goes to `ps`.
        _DOCKER_TOP.parse(rest)
        return
    if sub in _DOCKER_READS:
        _DOCKER_READING.parse(rest)
        return
    handler = _DOCKER_HANDLERS.get(sub)
    if handler is not None:
        handler(rest, context)
        return
    reads = _DOCKER_OBJECT_READS.get(sub)
    if reads is None or not rest or rest[0] not in reads:
        raise Unread
    if sub == "buildx":
        Grammar("", "builder= filter= verbose all", closed=True).parse(rest[1:])
        return
    _DOCKER_READING.parse(rest[1:])


# -- PostgreSQL ------------------------------------------------------------------------

#: psql reads with these. Left out: what writes a file (``-o``, ``-L``), reads a script
#: nobody judges (``-f``), waits on the person (``-s``).
_PSQL = Grammar(
    "aAbeEHlnqStVwWxXz01c:d:h:p:U:F:R:P:v:T:",
    "echo-all no-align echo-errors echo-queries echo-hidden html list no-readline quiet"
    " single-line tuples-only no-password password expanded no-psqlrc field-separator-zero"
    " record-separator-zero single-transaction csv command= dbname= host= port= username="
    " field-separator= record-separator= pset= set= variable= table-attr=",
)
_PSQL_SAFE_META = re.compile(
    r"\\(?:d[A-Za-z]*\+?|l\+?|list\+?|conninfo|encoding|timing|x|echo|qecho|pset|a|t|H"
    r"|copyright|errverbose)(?:\s|$)"
)
#: A database named plainly. A connection string or a URI is never read: what it carries
#: (a user, a service, options) is resolved by the server, beyond what `-U` says.
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _plain(name: str) -> str:
    """A database or role named plainly, else no read."""
    if not _PLAIN_NAME.fullmatch(name):
        raise Unread
    return name


def _client_command(command: str) -> None:
    """A ``-c`` text: SQL with no backslash, or ONE of the client's commands that only show.

    A backslash anywhere else may be a client command (``\\g file`` writes, ``\\!`` runs a
    shell): what the judge cannot tell apart from SQL is no read.
    """
    written = command.strip()
    if "\\" not in written:
        return
    if written.count("\\") != 1 or not _PSQL_SAFE_META.match(written):
        raise Unread


def _psql(args: list[str], context: Context) -> None:
    """A reader role's session reads whatever its SQL (R64); its client stays read-only."""
    parsed = _PSQL.parse(args)
    roles = [_plain(role) for role in parsed.values("-U", "--username")]
    for name in parsed.values("-d", "--dbname"):
        _plain(name)
    found = parsed.operands
    if len(found) > 2:
        raise Unread
    if found:
        _plain(found[0])
    if len(found) == 2:
        roles.append(_plain(found[1]))
    role = roles[-1] if roles else context.var("PGUSER")
    if role is None or role not in context.roles:
        raise Unread
    commands = parsed.values("-c", "--command")
    if not commands and not parsed.has("-l", "--list"):
        raise Unread
    for command in commands:
        _client_command(command)


#: pg_dump and pg_dumpall read the database to the screen; `-f` writes the dump to a file.
#: Their grammars differ: pg_dump's `-t` names a table, pg_dumpall's takes no value (its
#: tablespaces) — one grammar for both took `pg_dumpall -t -f FILE`'s `-f` for a table.
_PG_DUMP_COMMON = (
    "verbose no-sync data-only clean schema-only no-owner no-privileges binary-upgrade"
    " column-inserts disable-dollar-quoting disable-triggers if-exists inserts"
    " load-via-partition-root no-comments no-publications no-security-labels"
    " no-subscriptions no-table-access-method no-tablespaces no-toast-compression"
    " no-unlogged-table-data on-conflict-do-nothing quote-all-identifiers"
    " use-set-session-authorization no-password password encoding= superuser="
    " extra-float-digits= filter= restrict-key= rows-per-insert= dbname= host= port="
    " username= role= lock-wait-timeout="
)
_PG_DUMP = Grammar(
    "vaBbcCOsxwWF:j:Z:e:E:n:N:S:t:T:d:h:p:U:",
    _PG_DUMP_COMMON
    + " format= jobs= compress= sync-method= large-objects blobs no-large-objects no-blobs"
    " create extension= schema= exclude-schema= table= exclude-table= enable-row-security"
    " exclude-extension= exclude-table-and-children= exclude-table-data="
    " exclude-table-data-and-children= include-foreign-data= section="
    " serializable-deferrable snapshot= strict-names table-and-children=",
)
_PG_DUMPALL = Grammar(
    "acgOrstvxwWE:S:d:h:l:p:U:",
    _PG_DUMP_COMMON
    + " globals-only roles-only tablespaces-only no-role-passwords exclude-database="
    " database=",
)


# -- Redis -----------------------------------------------------------------------------

#: redis-cli reads with these, and stops at the command. Left out: what sends a file or the
#: input (``--eval``, ``--pipe``, ``-x``, ``-X``), writes one (``--rdb``,
#: ``--functions-rdb``), writes keys (``--lru-test``), acts on a cluster or follows a
#: primary (``--cluster``, ``--replica``), debugs a script (``--ldb``).
_REDIS = Grammar(
    "h:p:t:s:a:u:r:i:n:d:D:23ce46",
    "user= pass= askpass tls sni= cacert= cacertdir= insecure cert= key= tls-ciphers="
    " tls-ciphersuites= raw no-raw quoted-input csv json quoted-json show-pushes= stat latency"
    " latency-history latency-dist bigkeys memkeys memkeys-samples= keystats"
    " keystats-samples= cursor= top= hotkeys scan pattern= quoted-pattern= count="
    " intrinsic-latency= verbose no-auth-warning resp2 resp3",
    permute=False,
)
_REDIS_MODES = (
    "--scan --bigkeys --memkeys --hotkeys --keystats --stat --latency --latency-history"
    " --latency-dist --intrinsic-latency"
).split()
_REDIS_READS = frozenset(
    (
        "GET MGET STRLEN GETRANGE EXISTS TYPE TTL PTTL KEYS SCAN HGET HGETALL HKEYS HVALS HLEN"
        " HMGET HEXISTS HSCAN LRANGE LLEN LINDEX SCARD SMEMBERS SISMEMBER SSCAN SRANDMEMBER"
        " ZRANGE ZRANGEBYSCORE ZREVRANGE ZCARD ZSCORE ZRANK ZSCAN ZCOUNT XLEN XRANGE XREVRANGE"
        " INFO DBSIZE PING TIME ROLE LASTSAVE ECHO MONITOR"
    ).split()
)
_REDIS_READ_PAIRS: dict[str, frozenset[str]] = {
    "CONFIG": frozenset({"GET"}),
    "CLIENT": frozenset("LIST INFO GETNAME ID".split()),
    "MEMORY": frozenset("USAGE STATS DOCTOR".split()),
    "SLOWLOG": frozenset("GET LEN".split()),
    "OBJECT": frozenset("ENCODING FREQ IDLETIME REFCOUNT".split()),
    "PUBSUB": frozenset("CHANNELS NUMSUB NUMPAT".split()),
    "LATENCY": frozenset("LATEST HISTORY DOCTOR".split()),
    "COMMAND": frozenset("COUNT INFO DOCS LIST".split()),
    "XINFO": frozenset("STREAM GROUPS CONSUMERS".split()),
    "ACL": frozenset("LIST WHOAMI USERS CAT".split()),
}


def _redis(args: list[str], _context: Context) -> None:
    parsed = _REDIS.parse(args)
    words = parsed.operands
    if not words:
        if not parsed.has(*_REDIS_MODES):
            raise Unread
        return
    command = words[0].upper()
    if command in _REDIS_READS:
        return
    pair = _REDIS_READ_PAIRS.get(command)
    if pair is None or len(words) < 2 or words[1].upper() not in pair:
        raise Unread


# No ``sqlite3``: its shell is a programming environment. ``writefile()`` writes a file and
# ``edit()`` runs a program from SQL, ``ATTACH … mode=rwc`` opens another database for
# writing: no argument proves one of its calls a read (cold review, 2026-12-09).


# -- the instance's own tools ----------------------------------------------------------

_PROMTOOL = Grammar(
    "o:",
    "http.config.file= enable-feature= experimental format= time= start= end= step= match="
    " min-time= max-time= limit= extended human-readable syntax-only lint= lint-fatal agent"
    " ignore-unknown-fields? output= query.lookback-delta= sandbox-dir-root?",
)


def _promtool(args: list[str], _context: Context) -> None:
    found = _PROMTOOL.parse(args).operands
    if found[:1] in (["query"], ["check"], ["test"]):
        return
    if found[:1] != ["tsdb"] or found[1:2] not in (["list"], ["analyze"], ["dump"]):
        raise Unread


_AMTOOL = Grammar(
    "o:vqaise",
    "alertmanager.url= config.file= output= timeout= http.config.file= version-check"
    " verbose quiet active inhibited silenced unprocessed receiver= expired within= extended"
    " template.file= template.data= template.text= template.type=",
)


def _amtool(args: list[str], _context: Context) -> None:
    found = _AMTOOL.parse(args).operands
    head, second = found[:1], found[1:2]
    if head in (["config"], ["check-config"]) or (head == ["alert"] and second in ([], ["query"])):
        return
    if (head, second) in ((["silence"], ["query"]), (["cluster"], ["show"])):
        return
    if (head, second) != (["template"], ["render"]):
        raise Unread


_LOGCLI_READS = (
    "query instant-query labels series stats volume volume_range detected-fields".split()
)
# `--part-path-prefix` writes each part of a query to a file.
_LOGCLI = Grammar(
    "o:qtz:",
    "addr= org-id= output= since= from= to= limit= username= password= quiet stats tail"
    " delay-for= no-labels exclude-label= include-label= labels-length= batch= forward step="
    " interval= timezone= colored-output tls-skip-verify ca-cert= cert= key= bearer-token="
    " bearer-token-file= retries= min-backoff= max-backoff= auth-header= proxy-url= stdin"
    " parallel-duration= parallel-max-workers= analyze-labels all-labels",
)
#: pip reads with these; pip resolves an abbreviated option as GNU does (``--log-f``,
#: ``--pyth``: another interpreter run): only these words.
_PIP = Grammar(
    "vqlef",
    "format= outdated uptodate editable local user path= pre not-required exclude-editable"
    " include-editable exclude= verbose quiet isolated disable-pip-version-check no-color"
    " no-input files all",
)
_ALEMBIC = Grammar(
    "n:x:r:viq",
    "name= rev-range= verbose indicate-current quiet raiseerr resolve-dependencies",
)
_NPM = Grammar(
    "algpw:",
    "all long global parseable json depth= omit= include= link unicode workspace="
    " workspaces include-workspace-root production dev registry=",
)


def _alembic(args: list[str], _context: Context) -> None:
    """Alembic's reading subcommands, on the instance's own configuration.

    Another configuration (``-c``) is another ``env.py``: code, run by ``current`` as by
    ``upgrade``; argparse reads ``--conf`` as ``--config``: only these words.
    """
    found = _ALEMBIC.parse(args).operands
    if not found or found[0] not in ("current", "heads", "history", "show", "branches", "check"):
        raise Unread


PROGRAMS: dict[str, Validator] = {
    "docker": _docker,
    "docker-compose": _compose,
    "psql": _psql,
    "pg_dump": _PG_DUMP,
    "pg_dumpall": _PG_DUMPALL,
    "redis-cli": _redis,
    "valkey-cli": _redis,
    "alembic": _alembic,
    "promtool": _promtool,
    "amtool": _amtool,
    "logcli": subcommands(_LOGCLI_READS, _LOGCLI, bare=False),
    "pip": subcommands(("list", "show", "freeze", "check", "index", "inspect"), _PIP, bare=False),
    "pip3": subcommands(("list", "show", "freeze", "check", "index", "inspect"), _PIP, bare=False),
    "npm": subcommands(
        ("ls", "list", "ll", "la", "view", "v", "info", "show", "outdated", "explain", "why"),
        _NPM,
        bare=False,
    ),
    "pnpm": subcommands(
        ("list", "ls", "ll", "la", "why", "outdated"),
        Grammar("rgPD", "depth= json long parseable prod dev global recursive filter= no-optional"),
        bare=False,
    ),
    "ollama": subcommands(
        ("list", "ls", "ps", "show"),
        Grammar("v", "license modelfile parameters system template verbose"),
        bare=False,
    ),
}
