"""The judge's rules for the network: addresses, firewall, captures, HTTP clients, tunnels.

A request reads when it only fetches: no body sent, no file written, no method that acts
(ADR-408, R60). Every service of the instance answers its reads over HTTP — Prometheus,
Loki, Alertmanager, Grafana — so a ``curl`` that only fetches reads them all.
"""

from __future__ import annotations

import re

from lia_ops.read_base import (
    Context,
    Grammar,
    Validator,
    attached_or_next,
    computed,
    subcommands,
    value,
)
from lia_ops.shell import SINKS, Unread

_IP_READS = frozenset({"show", "list", "lst", "ls", "get", "help"})
#: ip's options as it spells them; it reads any prefix of a name as that name, in a fixed
#: order, so ``-b`` is ``-batch`` (commands read from a file): only these exact words.
_IP_FLAGS = frozenset(
    (
        "-V -Version -s -stats -statistics -d -details -r -resolve -h -human -human-readable"
        " -iec -j -json -p -pretty -4 -6 -M -B -0 -br -brief -o -oneline -t -timestamp -ts"
        " -tshort -N -Numeric -a -all -c -color"
    ).split()
)
_IP_VALUED = frozenset("-f -family -l -loops -rc -rcvbuf -n -netns".split())


def _ip_netns(rest: list[str], context: Context, every: bool) -> None:
    if not rest or rest[0] in ("list", "ls", "show", "list-id", "identify", "pids"):
        return
    # `ip netns exec NAME CMD`, or `ip -all netns exec CMD` in every namespace.
    start = 1 if every else 2
    if rest[0] == "exec" and len(rest) > start:
        context.words(rest[start:])
        return
    raise Unread


def _ip(args: list[str], context: Context) -> None:
    if any(computed(arg) for arg in args):
        raise Unread
    index = 0
    every = False
    while index < len(args) and args[index].startswith("-"):
        name = args[index].split("=", 1)[0]
        if name in _IP_VALUED:
            index += 2
        elif name in _IP_FLAGS:
            every = every or name in ("-a", "-all")
            index += 1
        else:
            raise Unread
    if index >= len(args) or args[index] == "monitor":
        return
    obj, rest = args[index], args[index + 1 :]
    if obj == "netns":
        _ip_netns(rest, context, every)
    elif rest and rest[0] not in _IP_READS:
        raise Unread


#: A listing of the rules, and its display: what changes, zeroes (``-Z``) or loads a
#: module (``--modprobe``) is left out.
_IPTABLES = Grammar(
    "LSnvxwh46t:W:V",
    "list list-rules numeric verbose exact line-numbers wait? wait-interval= table= ipv4 ipv6",
)


def _iptables(args: list[str], _context: Context) -> None:
    parsed = _IPTABLES.parse(args)
    if not parsed.has("-L", "-S", "--list", "--list-rules"):
        raise Unread


#: nft lists with these; `-f`, `-i`, `-D`, `-I`, `-o` and `-c` read or check a ruleset to load.
_NFT = Grammar(
    "hvVastSNunypTejd:",
    "handle stateless terse service reversedns guid numeric numeric-priority numeric-protocol"
    " numeric-time echo json debug=",
)


def _nft(args: list[str], _context: Context) -> None:
    """``nft list …``: nft joins its words into one line, so no ``;`` may start another."""
    found = _NFT.parse(args).operands
    if not found or found[0] != "list" or any(computed(word) for word in found):
        raise Unread
    if any(mark in word for word in found for mark in ";\n{}"):
        raise Unread


_IFCONFIG = Grammar("asv")


def _ifconfig(args: list[str], _context: Context) -> None:
    """One interface shown, at most: a second word sets something on it."""
    found = _IFCONFIG.parse(args).operands
    if len(found) > 1 or any(computed(word) for word in found):
        raise Unread


#: cloudflared reads a tunnel's state with these; any other word is no read.
_CLOUDFLARED_VALUED = frozenset(
    "config loglevel origincert transport-loglevel output o name name-prefix"
    " exclude-name-prefix when id sort-by".split()
)
_CLOUDFLARED_FLAGS = frozenset(
    "show-deleted show-recently-disconnected invert-sort version v".split()
)


def _cloudflared(args: list[str], _context: Context) -> None:
    found: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if computed(arg):
            raise Unread
        name, equal, _ = arg.lstrip("-").partition("=")
        if not arg.startswith("-"):
            found.append(arg)
            index += 1
        elif name in _CLOUDFLARED_VALUED:
            index += 1 if equal else 2
        elif name in _CLOUDFLARED_FLAGS and not equal:
            index += 1
        else:
            raise Unread
    if found[:1] == ["version"] or (not found and args in (["--version"], ["-v"])):
        return
    if found[:1] != ["tunnel"] or found[1:2] not in (["list"], ["info"]):
        raise Unread


# -- HTTP ------------------------------------------------------------------------------

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# curl knows more ways to send or write than any other reader (a body, a file read into a
# header or a query, a byte protocol to any port, a file written by `--write-out`): what
# it reads with is ALLOWED, option by option, and anything else is no read (third salvo,
# 2026-12-09, R69).

#: The options that only shape how a request is made or shown, and take a value.
_CURL_VALUED = frozenset(
    (
        "--header --user-agent --user --referer --max-time --connect-timeout --write-out"
        " --proxy --proxy-user --resolve --cacert --capath --cert --key --cookie --range"
        " --retry --retry-delay --retry-max-time --interface --connect-to --unix-socket"
        " --max-redirs --limit-rate --oauth2-bearer --aws-sigv4 --noproxy --request --output"
        " --dump-header --cookie-jar --keepalive-time --expect100-timeout --dns-servers"
    ).split()
)
#: ... and those that take none.
_CURL_FLAGS = frozenset(
    (
        "--silent --show-error --fail --fail-with-body --fail-early --location"
        " --location-trusted --head --include --show-headers --verbose --insecure"
        " --proxy-insecure --compressed --get --ipv4 --ipv6 --http1.0 --http1.1 --http2"
        " --http2-prior-knowledge --http3 --no-buffer --progress-bar --no-progress-meter"
        " --netrc --netrc-optional --globoff --path-as-is --no-keepalive --tcp-nodelay"
        " --disable --digest --basic --anyauth --negotiate --ntlm --retry-connrefused"
        " --retry-all-errors --tlsv1.2 --tlsv1.3 --ssl-reqd --trace-time"
    ).split()
)
#: Short spellings: a letter that takes a value, by the long option it stands for.
_CURL_SHORT_VALUED = {
    "H": "--header",
    "A": "--user-agent",
    "u": "--user",
    "U": "--proxy-user",
    "e": "--referer",
    "m": "--max-time",
    "w": "--write-out",
    "x": "--proxy",
    "E": "--cert",
    "b": "--cookie",
    "r": "--range",
    "X": "--request",
    "o": "--output",
    "D": "--dump-header",
    "c": "--cookie-jar",
}
_CURL_SHORT_FLAGS = frozenset("sSfLIivkG46Ng#nq")
#: A URL's scheme, when it names one: HTTP alone is read (gopher, dict and telnet speak
#: raw bytes to any port).
_URL_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://")
#: With no scheme, curl guesses one from these host prefixes.
_GUESSED_SCHEME = re.compile(r"(?i)(?:ftp|dict|ldap|imap|smtp|pop3)\.")


def _curl_value(name: str, found: str) -> None:
    """An option's value, where it could act, send a file or write one."""
    refused = (
        (name == "--request" and found.upper() not in _SAFE_METHODS)
        or (name in ("--output", "--dump-header", "--cookie-jar") and found not in SINKS)
        or (name == "--header" and found.startswith("@"))
        or (name == "--cookie" and "=" not in found)
        or (name == "--write-out" and "%output" in found)
    )
    if refused:
        raise Unread


def _curl_url(found: str) -> None:
    scheme = _URL_SCHEME.match(found)
    if scheme is not None:
        if scheme.group(1).lower() not in ("http", "https"):
            raise Unread
    elif _GUESSED_SCHEME.match(found):
        raise Unread


def _curl_short(args: list[str], index: int) -> int:
    arg = args[index]
    for position, letter in enumerate(arg[1:], start=2):
        if letter in _CURL_SHORT_VALUED:
            found, resume = attached_or_next(args, index, arg[position:])
            _curl_value(_CURL_SHORT_VALUED[letter], found)
            return resume
        if letter not in _CURL_SHORT_FLAGS:
            raise Unread
    return index + 1


def _curl(args: list[str], _context: Context) -> None:
    """A request that only fetches: HTTP, no body, no file read into it, none written."""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _CURL_VALUED:
            _curl_value(arg, value(args, index))
            index += 2
        elif arg in _CURL_FLAGS:
            index += 1
        elif arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            index = _curl_short(args, index)
        elif arg.startswith("-"):
            raise Unread
        else:
            _curl_url(arg)
            index += 1


# wget's options are ALLOWED one by one too: a deny-list let `--use-askpass=CMD` (a program
# run), `--rejected-log` and `--hsts-file` (files written) through (fourth salvo, R69).

#: The long options that only shape a fetch to the screen, and take no value.
_WGET_FLAGS = frozenset(
    (
        "--quiet --verbose --no-verbose --spider --server-response --no-check-certificate"
        " --no-proxy --inet4-only --inet6-only --no-dns-cache --no-cookies --no-cache --no-hsts"
        " --https-only --show-progress --content-on-error --ignore-length"
        " --no-http-keep-alive --auth-no-challenge --retry-connrefused --save-headers"
    ).split()
)
#: ... and take one (``--output-document`` to the screen alone).
_WGET_VALUED = frozenset(
    (
        "--output-document --tries --timeout --dns-timeout --connect-timeout --read-timeout"
        " --wait --waitretry --header --user-agent --referer --user --password --http-user"
        " --http-password --max-redirect --limit-rate --ca-certificate --ca-directory"
        " --certificate --private-key --bind-address --compression --progress --prefer-family"
    ).split()
)
_WGET_SHORT_FLAGS = frozenset("qvSd46")
_WGET_SHORT_VALUED = frozenset("OTtUw")


def _to_screen(found: str) -> bool:
    if found != "-" and found not in SINKS:
        raise Unread
    return True


def _wget_long(args: list[str], index: int) -> tuple[int, bool]:
    name, equal, inline = args[index].partition("=")
    if name in _WGET_FLAGS and not equal:
        return index + 1, name == "--spider"
    if name not in _WGET_VALUED:
        raise Unread
    found = inline if equal else value(args, index)
    if name == "--header" and found.startswith("@"):
        raise Unread
    return index + (1 if equal else 2), name == "--output-document" and _to_screen(found)


def _wget_short(args: list[str], index: int) -> tuple[int, bool]:
    arg = args[index]
    if arg == "-nv":
        return index + 1, False
    for position, letter in enumerate(arg[1:], start=2):
        if letter in _WGET_SHORT_VALUED:
            found, resume = attached_or_next(args, index, arg[position:])
            return resume, letter == "O" and _to_screen(found)
        if letter not in _WGET_SHORT_FLAGS:
            raise Unread
    return index + 1, False


def _wget(args: list[str], _context: Context) -> None:
    """Only what goes to the screen: ``-O -`` or ``--spider``, nothing saved."""
    shown = False
    index = 0
    while index < len(args):
        arg = args[index]
        if arg.startswith("--"):
            index, screen = _wget_long(args, index)
        elif arg.startswith("-") and len(arg) > 1:
            index, screen = _wget_short(args, index)
        else:
            index, screen = index + 1, False
        shown = shown or screen
    if not shown:
        raise Unread


#: openssl's subcommands that read, and what each reads with: a word with one dash or two,
#: its value after `=` or in the next word. Left out: what writes a file (``-out``,
#: ``-writerand``, ``-CAcreateserial``), loads code (``-engine``, ``-provider``, a
#: configuration) or reaches a server (``s_client`` hands it its input, ``-crl_download``).
_OPENSSL_FLAGS: dict[str, frozenset[str]] = {
    "version": frozenset("a v b o f p d e m r c w help".split()),
    "ciphers": frozenset("v V s tls1 tls1_1 tls1_2 tls1_3 stdname psk srp help".split()),
    "verify": frozenset(
        (
            "help no-CAfile no-CApath no-CAstore show_chain verbose check_ss_sig crl_check"
            " crl_check_all partial_chain x509_strict explicit_policy inhibit_any inhibit_map"
            " policy_check policy_print suiteB_128 suiteB_128_only suiteB_192 ignore_critical"
            " issuer_checks no_check_time allow_proxy_certs no_alt_chains use_deltas"
            " extended_crl trusted_first"
        ).split()
    ),
    "x509": frozenset(
        (
            "help noout text subject issuer dates startdate enddate serial fingerprint sha1"
            " sha256 sha384 sha512 md5 hash subject_hash issuer_hash subject_hash_old"
            " issuer_hash_old ocspid ocsp_uri email purpose pubkey modulus alias C nocert"
            " next_serial"
        ).split()
    ),
    "dgst": frozenset(
        (
            "help list r c hex binary sha1 sha224 sha256 sha384 sha512 sha3-256 sha3-512 md5"
            " blake2b512 blake2s256 sm3 shake128 shake256 fips-fingerprint"
        ).split()
    ),
}
_OPENSSL_VALUED: dict[str, frozenset[str]] = {
    "version": frozenset(),
    "ciphers": frozenset({"convert", "ciphersuites"}),
    "verify": frozenset(
        (
            "CAfile CApath CAstore untrusted trusted CRLfile purpose verify_hostname"
            " verify_email verify_ip attime policy auth_level verify_depth nameopt vfyopt"
            " verify_name"
        ).split()
    ),
    "x509": frozenset(
        "in inform nameopt certopt ext checkend checkhost checkemail checkip dateopt".split()
    ),
    "dgst": frozenset(
        "hmac mac macopt xoflen keyform verify prverify signature passin sign".split()
    ),
}


def _openssl(args: list[str], _context: Context) -> None:
    if not args or args[0] not in _OPENSSL_FLAGS or any(computed(arg) for arg in args):
        raise Unread
    flags, valued = _OPENSSL_FLAGS[args[0]], _OPENSSL_VALUED[args[0]]
    index = 1
    while index < len(args):
        arg = args[index]
        name, equal, _ = arg.lstrip("-").partition("=")
        if not arg.startswith("-") or arg == "-":
            index += 1
        elif name in valued:
            index += 1 if equal else 2
        elif name in flags and not equal:
            index += 1
        else:
            raise Unread


_NSLOOKUP_OPTION = re.compile(
    r"-(?:no)?(?:type|query|querytype|port|timeout|retry|debug|d2|vc|recurse|domain|search"
    r"|class|fail|ndots)(?:=\S*)?"
)


def _nslookup(args: list[str], _context: Context) -> None:
    """One name, given on the line: with none (or ``-``) it reads its queries from its input."""
    options = [arg for arg in args if arg.startswith("-") and arg != "-"]
    if any(not _NSLOOKUP_OPTION.fullmatch(option) for option in options):
        raise Unread
    names = [arg for arg in args if arg == "-" or not arg.startswith("-")]
    if not names or names[0] == "-":
        raise Unread


_TAILSCALE_VALUED = frozenset("format every proto c timeout size".split())
_TAILSCALE_FLAGS = frozenset(
    "json peers self active header 1 4 6 verbose daemon upstream until-direct tsmp icmp"
    " peerapi".split()
)


def _tailscale(args: list[str], _context: Context) -> None:
    """tailscale's reading commands; its flags spelled with one dash or two (Go's way)."""
    found: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        name, equal, _ = arg.lstrip("-").partition("=")
        if not arg.startswith("-"):
            found.append(arg)
            index += 1
        elif name in _TAILSCALE_VALUED:
            index += 1 if equal else 2
        elif name in _TAILSCALE_FLAGS:
            index += 1
        else:
            raise Unread
    if not found or found[0] not in ("status", "ip", "netcheck", "version", "whois", "ping", "dns"):
        raise Unread
    if found[0] == "dns" and found[1:2] not in ([], ["status"], ["query"]):
        raise Unread


PROGRAMS: dict[str, Validator] = {
    "ip": _ip,
    "iptables": _iptables,
    "ip6tables": _iptables,
    # `-f FILE` writes the rules there; `-M` names a program to load a module with.
    "iptables-save": Grammar("ct:V", "counters table="),
    "nft": _nft,
    "ifconfig": _ifconfig,
    "ufw": subcommands(("status", "show"), Grammar("", "dry-run"), bare=False),
    # `-w`, `-W`, `-C` and `-G` write captures; `-z` runs a program on each; `-I` changes the
    # interface's mode.
    "tcpdump": Grammar(
        "AbdDefhHJKlLnNOpqStuUvxX#B:c:E:F:i:j:M:Q:r:s:T:V:y:Z:",
        "count immediate-mode number print micro nano time-stamp-precision= time-stamp-type="
        " list-interfaces list-time-stamp-types list-data-link-types no-promiscuous-mode"
        " relinquish-privileges= interface= direction= dont-verify-checksums",
    ),
    "curl": _curl,
    "wget": _wget,
    "openssl": _openssl,
    # `dig -f FILE` sends each line of a file as a query.
    "dig": Grammar("46hmruvb:c:k:p:q:t:x:y:"),
    "nslookup": _nslookup,
    "cloudflared": _cloudflared,
    "tailscale": _tailscale,
    "certbot": subcommands(
        ("certificates",),
        Grammar("qvnd:", "cert-name= domains= quiet verbose non-interactive"),
        bare=False,
    ),
}
