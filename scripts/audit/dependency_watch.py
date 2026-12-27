"""Dependency watch: what the pull-request gates cannot see, read on a schedule.

Dependency programme, lot 4 (ADR-331, doctrine 2: what a gate cannot see is not
safe, it is unseen). ``task deps:watch`` reads seven sources the gates never
consult, the first five against the exact versions the repository pins:

- the security advisories each dependency's OWN repository publishes. The review
  of 2026-09-30 found twenty whose range held a locked version and none of them
  in GitHub's global database — so pip-audit, pnpm audit, Trivy and Dependabot
  all answered « no known vulnerability »;
- the end-of-life dates of the product lines the repository pins
  (endoflife.date), each line derived from the file that pins it;
- registry facts: an image that no longer exists, or has no arm64 variant where
  production runs it (a Raspberry Pi), a deprecated npm release, a yanked PyPI
  release;
- the browser engine: the Chromium an image build installs from Debian
  (decision D8) against the majors Chrome still supports;
- what the repository itself mutes (amendment 2026-11-23): the advisories
  ``pnpm audit`` is told to skip, the peer ranges pnpm is told to allow, the
  updates Dependabot is told to hold back, the Dependabot alerts dismissed on
  GitHub, the advisories accepted from GitHub's global database alone, and the
  advisories ``pip-audit`` is told to skip, read at OSV (2026-12-13). A
  gate that is muted never reports again, so nothing said when its reason
  ended: on 2026-11-23 two ignored advisories had muted nothing for a month —
  one withdrawn, one whose corrected range the lockfile had left — under a
  green weekly run;
- the code-scanning alerts left open on the default branch (amendment
  2026-12-03). An alert is raised after a push, where no gate stands, and waits
  in a tab: twenty-two were open that day, thirteen of them for five days. It
  is fixed, or dismissed on GitHub with its written reason (ADR-326) — never
  accepted here;
- the age of the model registries vendored in the tree (amendment 2026-12-25).
  Nothing refreshes them (ADR-244), and the catalogue vouches for every model
  by what they said the day they were fetched.

Every finding is accepted in ``dependency_watch_accepted.json`` — reason, owner,
review date — or the run fails; so does an acceptance past its date, or one that
matches nothing in a run that read everything. An exception that mutes nothing
is removed, never accepted. A dismissed alert that no longer names a locked
version reports nothing: it stays closed on GitHub, and is read again the day a
version comes back into its range. A source that does not answer is named with
what it did not read: a partial scan is never reported as a clean one, and never
says of an acceptance that it is to delete.

It never runs in a pull-request gate (ADR-112: a network answer must never turn a
pull request red): weekly in ``.github/workflows/dependency-watch.yml``, which
keeps ONE issue up to date, and at every release.

Usage: ``task deps:watch`` (``-- --report <file>`` also writes the Markdown).
GitHub's API is read with ``GITHUB_TOKEN``/``GH_TOKEN`` or ``gh auth token``:
anonymously it answers sixty requests an hour, a twentieth of one scan (1,083
GitHub requests, measured 2026-11-24). Its quota, once spent, is waited out.
"""

from __future__ import annotations

import argparse
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, Any, TypeVar
from urllib.parse import quote, urlsplit

import yaml
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "audit")]

import doc_facts  # noqa: E402 - the sibling registry of quoted versions (doctrine 1)
from check_requirements_lock import parse_lock  # noqa: E402

ACCEPTED = Path(__file__).with_name("dependency_watch_accepted.json")
KINDS = frozenset(
    {
        "advisory",
        "end-of-life",
        "image-missing",
        "image-no-arm64",
        "npm-deprecated",
        "pypi-yanked",
        "browser-engine",
        "peer-rule",
        "update-hold",
        "registry-snapshot",
    }
)
#: An exception the repository declares that mutes nothing any more. Deliberately
#: outside KINDS: it leaves the manifest, it is never accepted.
UNUSED = "unused-exception"
#: A code-scanning alert nobody has decided. Outside KINDS as well: it is fixed, or
#: dismissed on GitHub with its written reason (ADR-326) — this register is no third door.
OPEN_ALERT = "code-scanning-alert"

#: Every Python lockfile of the repository: the API's three, the wake-word
#: toolbox's two, and the reference that toolbox installs without dependencies.
_PYTHON_LOCKS = (
    "apps/api/requirements.lock.txt",
    "apps/api/requirements-dev.lock.txt",
    "apps/api/requirements-sandbox.lock.txt",
    "scripts/wake-word/requirements.lock.txt",
    "scripts/wake-word/requirements-gpu.lock.txt",
    "scripts/wake-word/requirements.reference.txt",
)
_PNPM_LOCK = "pnpm-lock.yaml"
#: The npm lockfiles outside the pnpm workspace, by the directory Dependabot names.
_NPM_LOCKS = {
    "/apps/web/e2e": "apps/web/e2e/package-lock.json",
    "/tools/lia-motion": "tools/lia-motion/package-lock.json",
}
#: Every dependency file whose pins the inventory reads: each lockfile, and the
#: manifests it resolves. A tracked file missing here fails the pull request
#: (``test_every_tracked_dependency_file_is_read_by_the_watch``), and an alert
#: dismissed on any other file cannot be judged, so it is named unread.
READ_FILES = frozenset(
    {
        *_PYTHON_LOCKS,
        _PNPM_LOCK,
        *_NPM_LOCKS.values(),
        "apps/api/requirements.txt",
        "apps/api/requirements-dev.txt",
        "apps/api/requirements-sandbox.txt",
        "scripts/wake-word/requirements.in",
        "scripts/wake-word/requirements-gpu.in",
        "package.json",
        "apps/web/package.json",
        "apps/mobile/package.json",
        "apps/web/e2e/package.json",
        "tools/lia-motion/package.json",
    }
)
#: The ecosystems the inventory holds: where a held update can be read against a lockfile.
_JUDGED_ECOSYSTEMS = frozenset({"npm", "pip"})
#: Where the repository mutes its own dependency gates, and the one key read under each.
_MANIFEST = "package.json"
_WORKSPACE = "pnpm-workspace.yaml"
_IGNORED = "pnpm.auditConfig.ignoreGhsas"
_PEER_RULES = "pnpm.peerDependencyRules.allowedVersions"
#: The pnpm settings that mute a gate. pnpm reads them in the workspace file too,
#: which wins over the manifest: this watch reads ONE carrier, and refuses the other.
_MUTING_SETTINGS = ("auditConfig", "peerDependencyRules")
_DEPENDABOT = ".github/dependabot.yml"
_HOLDS = f"{_DEPENDABOT} ignore"
_GLOBAL_ADVISORY = "https://api.github.com/advisories/"
#: The task that runs pip-audit, which the Security workflow calls (ADR-151): an
#: ``--ignore-vuln`` written there is the one mute of that gate.
_AUDIT_TASK = "security:scan:backend"
_AUDIT_IGNORED = f"Taskfile.yml {_AUDIT_TASK} --ignore-vuln"
_IGNORE_VULN = re.compile(r"--ignore-vuln(?:=|\s+)(\S+)")
_AUDITED_LOCK = re.compile(r"(?:^|\s)-r\s+(\S+)")
#: OSV, the database pip-audit reads: PyPA's PYSEC ids among others.
_OSV_VULN = "https://api.osv.dev/v1/vulns/"
#: The model registries vendored in the tree (ADR-244), and the age past which they are
#: due. Their one other warning stands in the unit suite, at 120 days: it was read on the
#: 123rd, when four models on offer had already been withdrawn by their vendor.
_REGISTRY_SNAPSHOT = "apps/api/src/infrastructure/llm/catalogue/snapshot.json"
_SNAPSHOT_MAX_AGE_DAYS = 30
#: An acceptance whose review date is this close is announced before it fails.
_REVIEW_NOTICE_DAYS = 14
_NESTED_COMPOSE = (
    "infrastructure/docker/compose.services.yml",
    "scripts/install/tests/runtime/docker-compose.disposable.yml",
)
_DOCKERFILES = (
    "apps/api/Dockerfile.prod",
    "apps/api/Dockerfile.sandbox",
    "apps/api/Dockerfile.dev",
    "apps/web/Dockerfile.prod",
    "apps/web/Dockerfile.dev",
    "scripts/wake-word/Dockerfile",
    "scripts/wake-word/Dockerfile.gpu",
    # The companion firmware's host toolchain (PC tests, simulator, glyph baker): never shipped.
    "devices/companion/tests/host/Dockerfile",
)
#: What runs on the production host: the deploy chain is read where it is declared.
_CHAIN_DECLARATION = "scripts/deploy/lib/deploy_readiness_gate.sh"
_PRODUCTION = (
    "docker-compose.demo-instance.yml",
    "scripts/install/self_host_dependencies.json",
    "apps/api/Dockerfile.prod",
    "apps/api/Dockerfile.sandbox",
    "apps/web/Dockerfile.prod",
)
#: endoflife.date product, how many version components name its cycle, doc_facts key.
_FACT_LINES = (
    ("python", 2, "python"),
    ("nodejs", 1, "node"),
    ("nextjs", 1, "next"),
    ("react", 1, "react"),
    ("postgresql", 1, "postgres"),
    ("redis", 2, "redis"),
    ("prometheus", 2, "prometheus"),
    ("grafana", 2, "grafana"),
    ("grafana-loki", 2, "loki"),
)
#: The Debian release an official image tag is built on.
_DEBIAN_TAG = re.compile(r"(?:^|[-:])(buster|bullseye|bookworm|trixie|forky|duke)\b")
#: An image repository whose tag names a product line, and how; ``None`` is any
#: image. Until the second cold review of 2026-11-24 a Debian release was read
#: from ``python`` images alone: the database's and the sandbox's bookworm were
#: judged through a development toolbox, and the sandbox's Node 26 not at all.
_IMAGE_LINES: tuple[tuple[str | None, str, re.Pattern[str]], ...] = (
    (None, "debian", _DEBIAN_TAG),
    ("python", "python", re.compile(r"^(\d+\.\d+)")),
    ("node", "nodejs", re.compile(r"^(\d+)")),
    ("caddy", "caddy", re.compile(r"^(\d+)")),
    ("ubuntu/squid", "squid", re.compile(r"^(\d+)\.")),
    ("ubuntu/squid", "ubuntu", re.compile(r"-(\d+\.\d+)_")),
)
_DEBIAN_POOLS = (
    "https://deb.debian.org/debian-security/pool/updates/main/c/chromium/",
    "https://deb.debian.org/debian/pool/main/c/chromium/",
)
_ACCEPT_MANIFEST = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)
_USER_AGENT = "lia-dependency-watch"
_WORKERS = 12
_GITHUB_WORKERS = 6
_MAX_PAGES = 10

T = TypeVar("T")
R = TypeVar("R")


# --------------------------------------------------------------------------- the web


@dataclass(frozen=True)
class Answer:
    """One HTTP answer: status, body, headers."""

    status: int
    body: bytes
    headers: Mapping[str, str]

    def json(self) -> Any:
        """The body as JSON."""
        return json.loads(self.body)

    def header(self, name: str) -> str:
        """A header, whatever the case the server wrote it in."""
        return next((v for k, v in self.headers.items() if k.lower() == name.lower()), "")


Get = Callable[[str, Mapping[str, str]], Answer]


class RequestPacer:
    """Space request starts across workers without discarding unread sources."""

    def __init__(
        self,
        interval: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self.next_start = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        """Take the next start, then sleep until it: never holding the lock asleep."""
        with self.lock:
            start = max(self.next_start, self.clock())
            self.next_start = start + self.interval
        delay = start - self.clock()
        if delay > 0:
            self.sleep(delay)

    def hold(self, seconds: float) -> None:
        """No request starts before ``seconds`` from now, whichever worker asks.

        The deadline is read before the lock: two answers of one spent quota hold
        to one reset, never one after the other (the third cold review, 2026-11-25,
        measured a second worker's wait added to the first under the lock).
        """
        deadline = self.clock() + seconds
        with self.lock:
            self.next_start = max(self.next_start, deadline)


# Repository advisory pages share the account's secondary API limit. Pace actual
# requests, including retries, while registry calls retain their own parallelism.
_GITHUB_PACER = RequestPacer(0.5)
#: GitHub's own clock, in seconds since the epoch: ``X-RateLimit-Reset`` speaks it.
_EPOCH: Callable[[], float] = time.time
#: The longest wait for the quota to come back: the primary limit is an hour's.
#: Past it a request is answered as it came, and named unread.
_GITHUB_MAX_WAIT = 3_900.0
#: A 401 under a token that works was transient (3 of 1,083 requests, 2026-11-24).
_TRANSIENT_RETRY_WAIT = 2.0


def _reset_wait(answer: Answer) -> float | None:
    """Seconds until GitHub's primary quota comes back, when this answer spent it."""
    reset = answer.header("X-RateLimit-Reset")
    if answer.header("X-RateLimit-Remaining") != "0" or not reset.isdigit():
        return None
    return max(int(reset) - _EPOCH() + 1.0, 1.0)


def _github_wait(answer: Answer) -> float | None:
    """How long to wait before asking GitHub again, when it says so and it is bearable.

    The workflow's token is granted 1,000 requests an hour and one run made
    1,083 (2026-11-24): read as « rate limited », the rest of the run was
    unread. A primary limit says when it resets, a secondary one how long to
    wait; a refusal that is neither is answered as it came.
    """
    if answer.status == 401:
        return _TRANSIENT_RETRY_WAIT
    if answer.status not in (403, 429):
        return None
    retry_after = answer.header("Retry-After")
    wait = float(retry_after) if retry_after.isdigit() else _reset_wait(answer)
    return wait if wait is not None and wait <= _GITHUB_MAX_WAIT else None


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parsed = urlsplit(url)
    port = parsed.port if parsed.port is not None else {"https": 443, "http": 80}.get(parsed.scheme)
    return parsed.scheme, parsed.hostname, port


class OriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Keep authentication on a canonical path, never across origins."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        authorization = req.get_header("Authorization")
        if redirected is not None and authorization and _origin(req.full_url) == _origin(newurl):
            redirected.add_unredirected_header("Authorization", authorization)
        return redirected


def http_get(url: str, headers: Mapping[str, str]) -> Answer:
    """GET with one retry on a network failure or a server error.

    A credential stays on the requested origin when a repository moves, and
    never follows a registry blob to a CDN or another scheme/host/port. GitHub's
    quota, spent, is waited out (``_github_wait``), never read as a failure.
    """
    request = _request(url, headers)
    opener = urllib.request.build_opener(OriginRedirectHandler())
    github = urlsplit(url).hostname == "api.github.com"
    for attempt in (1, 2):
        if github:
            _GITHUB_PACER.wait()
        try:
            with opener.open(request, timeout=30) as response:  # noqa: S310 - https
                answer = Answer(response.status, response.read(), dict(response.headers))
        except urllib.error.HTTPError as error:
            answer = Answer(error.code, error.read(), dict(error.headers or {}))
            if attempt == 1 and _asks_again(answer, github=github):
                continue
            return answer
        except urllib.error.URLError, TimeoutError, ConnectionError:
            if attempt == 2:
                raise
            continue
        if github:
            _hold_past_the_last_request(answer)
        return answer
    raise AssertionError("unreachable")


def _request(url: str, headers: Mapping[str, str]) -> urllib.request.Request:
    """The request, its credential never forwarded to another origin by a redirect."""
    plain = {k: v for k, v in headers.items() if k.lower() != "authorization"}
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, **plain})
    for name, value in headers.items():
        if name.lower() == "authorization":
            request.add_unredirected_header(name, value)
    return request


def _asks_again(answer: Answer, *, github: bool) -> bool:
    """Whether a refused first attempt is worth a second: a server error, or GitHub's wait."""
    wait = _github_wait(answer) if github else None
    if wait is not None:  # every worker waits with this one, then it asks again
        _GITHUB_PACER.hold(wait)
        return True
    return answer.status >= 500


def _hold_past_the_last_request(answer: Answer) -> None:
    """The hour's last request: the next one waits for the quota rather than fail."""
    wait = _reset_wait(answer)
    if wait is not None and wait <= _GITHUB_MAX_WAIT:
        _GITHUB_PACER.hold(wait)


def _json(get: Get, url: str, headers: Mapping[str, str] | None = None) -> Any:
    answer = get(url, headers or {})
    if answer.status != 200:
        raise LookupError(f"HTTP {answer.status}")
    return answer.json()


def _parallel(
    work: Callable[[T], R], items: list[T], workers: int = _WORKERS
) -> list[tuple[R | None, str | None]]:
    def attempt(item: T) -> tuple[R | None, str | None]:
        try:
            return work(item), None
        except Exception as error:  # noqa: BLE001 - every failure is named in the report
            return None, f"{type(error).__name__}: {str(error)[:80]}"

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(attempt, items))


# --------------------------------------------------------------------------- findings


@dataclass(frozen=True, order=True)
class Finding:
    """Something a person must decide: fix it, or accept it in writing."""

    kind: str
    subject: str
    detail: str
    ref: str = ""
    #: The files that hold the version a package finding names: its key moves with them.
    where: str = ""


@dataclass
class Coverage:
    """How much of one source was read, and what was not."""

    label: str
    total: int = 0
    read: int = 0
    unread: list[str] = field(default_factory=list)

    def count(self, item: str, error: str | None) -> None:
        """Record one item read, or not read and why."""
        self.total += 1
        if error is None:
            self.read += 1
        else:
            self.unread.append(f"{item}: {error}")


def _quoted(text: str, limit: int = 140) -> str:
    # Third-party words (an advisory's summary, a deprecation notice) reach an
    # issue body: a code span renders no link, no image and no markup.
    flat = " ".join(text.split()).replace("`", "'")
    return f"`{flat[:limit]}{'…' if len(flat) > limit else ''}`"


# --------------------------------------------------------------------------- range reader

_TOKEN = re.compile(r"(<=|>=|==|<|>|=)?\s*v?(\d[\w.+*?-]*)")
_WILDCARD = re.compile(r"^(\d+(?:\.\d+)*)\.[xX*]$")
#: A fix not released yet, written by its line: ``16.3.?``.
_PLACEHOLDER = re.compile(r"(\d+(?:\.\d+)*)\.\?")
_UPPER_BOUNDS = frozenset({"<", "<=", "=", "=="})
#: The comparators npm and PEP 440 spell with a sign the tokenizer does not read:
#: ``^4.0.0``, ``~1.2.3``, ``~=1.4.2``, ``1.0.0 - 1.2.3``. Each is written out as
#: the bounds it means before the comparators are read.
_SHORT_VERSION = r"v?(\d+(?:\.\d+){0,2}(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?)(?![\w.*?+-])"
_HYPHEN_RANGE = re.compile(rf"{_SHORT_VERSION}\s+-\s+{_SHORT_VERSION}")
_COMPATIBLE = re.compile(rf"~=\s*{_SHORT_VERSION}")
_TILDE = re.compile(rf"~\s*{_SHORT_VERSION}")
_CARET = re.compile(rf"\^\s*{_SHORT_VERSION}")
#: A sign still standing once those are written out: read by nobody here.
_UNREAD_SIGN = re.compile(r"[\^~!]|\s-\s")


def _next_line(parts: list[int]) -> Version:
    """The first release after a line: 11.0 -> 11.1, 16 -> 17."""
    return Version(".".join(map(str, [*parts[:-1], parts[-1] + 1])))


#: An npm prerelease: ``2.0.0-next.7``, ``15.0.0-canary.77``, ``1.2.3-0``.
_NPM_PRERELEASE = re.compile(r"^(\d+(?:\.\d+)*)-([0-9A-Za-z][0-9A-Za-z.-]*)(?:\+.*)?$")


def _npm_prerelease(text: str) -> Version | None:
    """An npm prerelease, as a version that sorts BEFORE its release.

    PEP 440 has no word for ``next`` or ``canary``, and reads ``1.2.3-0`` as a
    post-release; semver puts every one of them before ``1.2.3``. Each becomes
    a development release of it, ordered by its label, then by its last number.
    """
    match = _NPM_PRERELEASE.match(text)
    if match is None:
        return None
    release, label = match.groups()
    word = re.match(r"[A-Za-z]+", label)
    rank = int.from_bytes(word.group(0)[:3].lower().encode(), "big") if word else 0
    numbers = re.findall(r"\d+", label)
    number = min(int(numbers[-1]), 999_999) if numbers else 0
    return Version(f"{release}.dev{rank * 1_000_000 + number}")


def _loose_version(text: str) -> Version | None:
    """A PEP 440 version, or an npm one read the way semver orders it.

    Until 2026-11-24 an npm prerelease was read as its release:
    ``2.0.0-next.7`` stood outside ``< 2.0.0``, a hit lost in silence. PEP 440
    keeps what it knows (``-alpha``, ``-beta``, ``-rc``: semver's own order);
    the dash followed by digits it would read as a post-release is npm's.
    """
    text = text.strip().lstrip("vV").rstrip(",")
    try:
        version: Version | None = Version(text)
    except InvalidVersion:
        version = None
    if version is not None and not (version.is_postrelease and "-" in text):
        return version
    if (prerelease := _npm_prerelease(text)) is not None:
        return prerelease
    try:
        return Version(re.split(r"[-+]", text, maxsplit=1)[0])
    except InvalidVersion:
        return None


def _holds(version: Version, operator: str, bound: Version) -> bool:
    return {
        "<": version < bound,
        "<=": version <= bound,
        ">": version > bound,
        ">=": version >= bound,
    }.get(operator, version == bound)


def _release(text: str) -> list[int]:
    """The release numbers of ``5.0.0-rc.0``: its prerelease is the lower bound's alone."""
    return [int(part) for part in text.split("-", 1)[0].split(".")]


def _dotted(parts: list[int]) -> str:
    return ".".join(map(str, [*parts, 0, 0][: max(3, len(parts))]))


def _lower(text: str) -> str:
    """The lower bound as written when it names a prerelease, padded otherwise."""
    return text if "-" in text else _dotted(_release(text))


def _below(parts: list[int]) -> str:
    """An upper bound below every prerelease of its line too: semver's ``<6.0.0-0``."""
    return f"<{_dotted(parts)}-0"


def _caret(match: re.Match[str]) -> str:
    """``^1.2.3`` keeps its leftmost non-zero part: ``>=1.2.3 <2.0.0``, ``^0.2.3`` ``<0.3.0``."""
    parts = _release(match.group(1))
    lead = next((i for i, part in enumerate(parts) if part), len(parts) - 1)
    return f">={_lower(match.group(1))} {_below([*parts[:lead], parts[lead] + 1])}"


def _tilde(match: re.Match[str]) -> str:
    """``~1.2.3`` keeps its minor (``<1.3.0``); ``~1`` its major (``<2.0.0``)."""
    parts = _release(match.group(1))
    keep = min(len(parts), 2) - 1
    return f">={_lower(match.group(1))} {_below([*parts[:keep], parts[keep] + 1])}"


def _compatible(match: re.Match[str]) -> str:
    """PEP 440 ``~=1.4.2`` is ``>=1.4.2, ==1.4.*``; ``~=1.4`` is ``>=1.4, ==1.*``."""
    parts = _release(match.group(1))
    if len(parts) < 2:
        return match.group(0)  # PEP 440 refuses it: left for the sign check to name
    return f">={_lower(match.group(1))} {_below([*parts[:-2], parts[-2] + 1])}"


def _hyphen(match: re.Match[str]) -> str:
    """``1.0.0 - 1.2.3`` is inclusive; a partial upper bound covers its whole line."""
    high = _release(match.group(2))
    upper = f"<={match.group(2)}" if len(high) >= 3 else _below(_next_line_parts(high))
    return f">={_lower(match.group(1))} {upper}"


def _next_line_parts(parts: list[int]) -> list[int]:
    return [*parts[:-1], parts[-1] + 1]


def _explicit(alternative: str) -> str | None:
    """One alternative with its short comparators written out; ``None`` past a sign unread.

    Until the second cold review of 2026-11-24 the tokenizer skipped what it did
    not know: ``^4.0.0`` read « exactly 4.0.0 », ``!= 1.2.3`` « = 1.2.3 », and
    the hit was lost in silence.
    """
    text = _HYPHEN_RANGE.sub(_hyphen, alternative)
    text = _COMPATIBLE.sub(_compatible, text)
    text = _TILDE.sub(_tilde, text)
    text = _CARET.sub(_caret, text)
    return None if _UNREAD_SIGN.search(text) else text


def _wildcard_bounds(operator: str, base: list[int]) -> list[tuple[str, Version]]:
    """``11.0.x`` is the 11.0 line; a comparator before it compares with that line.

    node-semver's reading: ``<3.x`` is below the 3 line, ``>=2.x`` from it on,
    ``<=1.2.x`` up to its end, ``>1.2.x`` past it. Until the third cold review
    (2026-11-25) the comparator was dropped and ``< 3.x`` read « the 3 line ».
    """
    line = Version(_dotted(base))
    after = Version(f"{_dotted(_next_line_parts(base))}.dev0")  # below its prereleases too
    if operator in ("<", ">="):
        return [(operator, line if operator == ">=" else Version(f"{_dotted(base)}.dev0"))]
    if operator == "<=":
        return [("<", after)]
    if operator == ">":
        return [(">=", Version(_dotted(_next_line_parts(base))))]
    return [(">=", line), ("<", after)]


def _bounds(alternative: str) -> list[tuple[str, Version]] | None:
    """The comparators of one alternative; ``None`` when one cannot be read."""
    explicit = _explicit(alternative)
    if explicit is None:
        return None
    bounds: list[tuple[str, Version]] = []
    for operator, raw in _TOKEN.findall(explicit):
        if wildcard := _WILDCARD.match(raw):  # 11.0.x: the 11.0 line
            base = [int(part) for part in wildcard.group(1).split(".")]
            bounds += _wildcard_bounds(operator, base)
            continue
        if placeholder := _PLACEHOLDER.fullmatch(raw):  # < 16.3.?: below some 16.3 release
            base = [int(part) for part in placeholder.group(1).split(".")]
            if operator in ("<", "<="):
                bounds.append(("<", _next_line(base)))
            else:
                bounds.append((operator or ">=", Version(".".join(map(str, base)))))
            continue
        if raw.endswith("+") and not operator:  # 8+: from 8 on
            operator, raw = ">=", raw[:-1]
        version = _loose_version(raw)
        if version is None:
            return None
        bounds.append((operator or "=", version))
    return bounds


def _patched_on_its_line(version: Version, patched: str | None) -> bool:
    """Whether ``version`` is at or past the fix of its own release line.

    ``patched`` often lists one fix per line (``v16.0.7, v15.5.7, v15.4.8``): the
    fix of a version is the one on its major and minor, else on its major; a
    version on a line with no listed fix is patched only past every listed one.
    A fix announced but not released (``16.3.?``) patches nothing on its line.
    """
    text = patched or ""
    pending = [[int(p) for p in m.split(".")] for m in _PLACEHOLDER.findall(text)]
    raws = re.findall(r"\d[\w.+-]*", _PLACEHOLDER.sub(" ", text))
    fixes = [v for raw in raws if (v := _loose_version(raw))]
    if not fixes and not pending:
        return False
    release = [*version.release, 0]
    for width in (2, 1):
        same_line = [fix for fix in fixes if [*fix.release, 0][:width] == release[:width]]
        if same_line:
            return version >= min(same_line)
        if any(line[:width] == release[:width] for line in pending):
            return False
    return all(version > fix for fix in fixes) and all(
        version >= _next_line(line) for line in pending
    )


def satisfies(spec: str, version: str) -> bool | None:
    """Whether ``version`` is inside a semver range; ``None`` when either cannot be read."""
    parsed = _loose_version(version)
    if parsed is None:
        return None
    unknown = False
    for alternative in spec.split("||"):
        bounds = _bounds(alternative)
        if bounds is None:
            unknown = True
        elif all(_holds(parsed, operator, bound) for operator, bound in bounds):
            return True
    return None if unknown else False


def range_contains(vulnerable: str, locked: str, patched: str | None) -> bool:
    """Whether an advisory's vulnerable range holds ``locked``.

    Ranges are written by hand: ``>= 6.7.0, <= 6.9.0``, ``*``, ``8+``,
    ``>=10.2.0 <10.5.0 || 11.0.x``, ``^4.0.0``, ``~1.2``, ``~=1.4.2``,
    ``1.0.0 - 1.2.3``, three open lower bounds for three release lines. A
    bounded alternative is read as written. An open one (« every version
    from X on », or no bound at all) is how a maintainer writes « until the fix »
    when the fix is in ``patched``: a version at or past the fix of its own line
    is no hit — the review's 28 false positives and the first run's were all of
    that shape. What cannot be read is kept for a person, unless the version is
    past its line's fix anyway.
    """
    parsed = _loose_version(locked)
    if parsed is None:
        return True
    version = Version(parsed.public)  # an advisory speaks of releases, not of local builds
    open_hit = unreadable = False
    for alternative in vulnerable.split("||"):
        bounds = _bounds(alternative)
        if bounds is None:
            unreadable = True
        elif any(op in _UPPER_BOUNDS for op, _ in bounds):
            if all(_holds(version, op, bound) for op, bound in bounds):
                return True
        else:  # open: from the lowest bound written (three lines, three bounds), or all
            lowest = min(bounds, key=lambda bound: bound[1], default=None)
            open_hit = open_hit or lowest is None or _holds(version, *lowest)
    return (open_hit or unreadable) and not _patched_on_its_line(version, patched)


# --------------------------------------------------------------------------- registries

_GITHUB_URL = re.compile(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?]|$)")
_SHORTHAND = re.compile(r"^(?:github:)?([\w.-]+)/([\w.-]+?)(?:\.git)?$")
_NOT_A_PROJECT = frozenset({"sponsors", "orgs", "apps", "marketplace", "features"})
_SOURCE_KEYS = ("source", "repository", "github", "homepage")


def github_repo(*texts: str | None) -> str | None:
    """The first ``owner/name`` of a GitHub project among these links."""
    for text in texts:
        if not text:
            continue
        match = _GITHUB_URL.search(text)
        if match is None and "://" not in text:
            match = _SHORTHAND.match(text.strip())
        if match and match.group(1).lower() not in _NOT_A_PROJECT and match.group(2) != ".github":
            return f"{match.group(1)}/{match.group(2)}"
    return None


def pypi_facts(payload: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """(repository, yank reason) from PyPI's JSON for one release."""
    info = payload.get("info") or {}
    urls: dict[str, str] = info.get("project_urls") or {}

    def rank(label: str) -> int:
        return next((i for i, key in enumerate(_SOURCE_KEYS) if key in label.lower()), 9)

    ranked = [url for _, url in sorted(urls.items(), key=lambda item: rank(item[0]))]
    repo = github_repo(*ranked, info.get("home_page"), info.get("download_url"))
    yanked = (info.get("yanked_reason") or "yanked") if info.get("yanked") else None
    return repo, yanked


def npm_facts(payload: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """(repository, deprecation notice) from the npm registry's document for one release."""
    repository = payload.get("repository")
    url = repository.get("url") if isinstance(repository, dict) else repository
    bugs = payload.get("bugs")
    repo = github_repo(
        url if isinstance(url, str) else None,
        payload.get("homepage"),
        bugs.get("url") if isinstance(bugs, dict) else None,
    )
    deprecated = payload.get("deprecated")
    return repo, deprecated if isinstance(deprecated, str) and deprecated else None


UrlOf = Callable[[str, str], str]
FactsOf = Callable[[Mapping[str, Any]], tuple[str | None, str | None]]


def _pypi_url(name: str, version: str) -> str:
    # A local build (torch 2.14.1+cpu, from PyTorch's index) is its public release on PyPI.
    public = _loose_version(version)
    return f"https://pypi.org/pypi/{quote(name)}/{quote(public.public if public else version)}/json"


def _npm_url(name: str, version: str) -> str:
    return f"https://registry.npmjs.org/{quote(name, safe='@')}/{quote(version)}"


# --------------------------------------------------------------------------- lockfiles

_PNPM_PACKAGE = re.compile(r"^  '?((?:@[^@/'\s]+/)?[^@/'\s]+)@([^'(:\s]+)'?:\s*$")


def pnpm_locked(text: str) -> dict[str, set[str]]:
    """``name -> versions`` from the ``packages:`` section of a pnpm lockfile."""
    found: dict[str, set[str]] = {}
    section = ""
    for line in text.splitlines():
        if line and not line[0].isspace():
            section = line.split(":", 1)[0]
        elif section == "packages" and (match := _PNPM_PACKAGE.match(line)):
            found.setdefault(match.group(1), set()).add(match.group(2))
    return found


def npm_lock_locked(data: Mapping[str, Any]) -> dict[str, set[str]]:
    """``name -> versions`` from an npm ``package-lock.json`` (v2/v3)."""
    found: dict[str, set[str]] = {}
    for key, meta in (data.get("packages") or {}).items():
        if key and not meta.get("link") and "version" in meta:
            found.setdefault(key.rsplit("node_modules/", 1)[-1], set()).add(meta["version"])
    return found


_PNPM_PEER = re.compile(r"^      '?((?:@[^@/'\s]+/)?[^@/'\s:]+)'?:\s*(.+?)\s*$")


def pnpm_peer_ranges(text: str) -> dict[str, dict[str, str]]:
    """``package@version -> peer -> range`` the packages of a pnpm lockfile declare."""
    found: dict[str, dict[str, str]] = {}
    section = package = ""
    in_peers = False
    for line in text.splitlines():
        if line and not line[0].isspace():
            section, package, in_peers = line.split(":", 1)[0], "", False
        elif section != "packages":
            continue
        elif match := _PNPM_PACKAGE.match(line):
            package, in_peers = f"{match.group(1)}@{match.group(2)}", False
        elif line.startswith("    ") and not line.startswith("     "):
            in_peers = line.strip() == "peerDependencies:"
        elif in_peers and package and (peer := _PNPM_PEER.match(line)):
            found.setdefault(package, {})[peer.group(1)] = peer.group(2).strip("'\"")
    return found


_PNPM_DIRECT = re.compile(r"^      '?((?:@[^@/'\s]+/)?[^@/'\s:]+)'?:\s*$")
_PNPM_RESOLVED = re.compile(r"^        version: '?(\d[^'(\s]*)")


def pnpm_direct(text: str) -> dict[str, set[str]]:
    """``name -> versions`` the DIRECT dependencies of a pnpm lockfile's importers resolved to.

    What a workspace is ON is what its lockfile resolved, never what a manifest
    asks for: ``>=9 <11`` names no major, and its first digits read 9.
    """
    found: dict[str, set[str]] = {}
    section = name = ""
    for line in text.splitlines():
        if line and not line[0].isspace():
            section, name = line.split(":", 1)[0], ""
        elif section != "importers":
            continue
        elif dependency := _PNPM_DIRECT.match(line):
            name = dependency.group(1)
        elif name and (resolved := _PNPM_RESOLVED.match(line)):
            found.setdefault(name, set()).add(resolved.group(1))
    return found


def npm_lock_direct(data: Mapping[str, Any]) -> dict[str, set[str]]:
    """``name -> version`` the DIRECT dependencies of an npm ``package-lock.json`` resolved to."""
    packages = data.get("packages") or {}
    root = packages.get("") or {}
    found: dict[str, set[str]] = {}
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        for name in root.get(section) or {}:
            version = (packages.get(f"node_modules/{name}") or {}).get("version")
            if version:
                found.setdefault(name, set()).add(version)
    return found


_NPM_INSTALL = re.compile(r"\bnpm\s+(?:install|i)\b([^&;|\n]*)")
_DOCKER_ARG = re.compile(r"^ARG\s+(\w+)=(\S*)\s*$", re.MULTILINE)
_DOCKER_ARG_USE = re.compile(r"\$\{(\w+)\}")
_EXACT_VERSION = re.compile(r"\d+\.\d+\.\d+\S*")


def dockerfile_npm_globals(text: str) -> dict[str, set[str]]:
    """``name -> versions`` a Dockerfile installs with ``npm install -g``.

    Such an install reaches no lockfile, so neither Dependabot nor ``pnpm audit``
    reads it: the Claude Code CLI of the API image is one. The Dockerfile's ARG
    defaults are resolved; an unversioned package is the build-input guard's to
    refuse, and is skipped here.
    """
    text = text.replace("\r\n", "\n")
    args = dict(_DOCKER_ARG.findall(text))
    found: dict[str, set[str]] = {}
    for segment in _NPM_INSTALL.findall(text.replace("\\\n", " ")):
        tokens = segment.split()
        if not {"-g", "--global"} & set(tokens):
            continue
        for token in tokens:
            if token.startswith("-"):
                continue
            resolved = _DOCKER_ARG_USE.sub(lambda m: args.get(m.group(1), m.group(0)), token)
            name, separator, version = resolved.rpartition("@")
            if separator and name and _EXACT_VERSION.fullmatch(version):
                found.setdefault(name, set()).add(version)
    return found


_PIP_PIN = re.compile(r"\bpip==(\d+(?:\.\d+)+)\b")


def dockerfile_pip(text: str) -> dict[str, set[str]]:
    """The pip a Dockerfile bootstraps: ``pip==X`` written out, or ``ARG PIP_VERSION``.

    Like a global npm install it reaches no lockfile, so nothing read the advisories
    of the pip every production image installs (the second cold review of
    2026-11-24). ``ARG PIP_VERSION=26.3`` counts when the file installs a pinned pip.
    """
    text = text.replace("\r\n", "\n")
    versions = set(_PIP_PIN.findall(text))
    declared = dict(_DOCKER_ARG.findall(text)).get("PIP_VERSION", "")
    if "pip==" in text and re.fullmatch(r"\d+(?:\.\d+)+", declared):
        versions.add(declared)
    return {"pip": versions} if versions else {}


# --------------------------------------------------------------------------- inventory


_FROM = re.compile(r"^FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?\s*$", re.IGNORECASE)
#: ``apt-get install``, ``apt install``, options before or after the verb.
_CHROMIUM_INSTALL = re.compile(r"\bapt(?:-get)?\s+(?:-\S+\s+)*install\b[^;&|]*\bchromium\b")


def chromium_bases(dockerfile: str) -> set[str]:
    """The Debian releases of the stages of one Dockerfile that install Debian's chromium.

    The browser engine is judged on the release of the image that installs it.
    Until 2026-11-23 it was judged on the first Debian line of the inventory:
    the wake-word toolbox's bookworm base, which installs no browser.

    Args:
        dockerfile: The text of one Dockerfile.

    Returns:
        The codenames (``trixie``…), empty when no stage installs the engine.

    Raises:
        LookupError: chromium is installed on a base whose Debian release the
            tag does not name.
    """
    stages: dict[str, str] = {}  # a stage's name -> the image it starts from
    current = ""
    found: set[str] = set()
    # A RUN continued over several lines is one command.
    for line in re.sub(r"\\\r?\n", " ", dockerfile).splitlines():
        line = line.strip()
        if line.startswith("#"):
            continue
        if stage := _FROM.match(line):
            current = stages.get(stage.group(1).lower(), stage.group(1))
            if stage.group(2):
                stages[stage.group(2).lower()] = current
        elif _CHROMIUM_INSTALL.search(line):
            codename = _DEBIAN_TAG.search(current)
            if codename is None:
                raise LookupError(
                    f"chromium is installed on {current or 'no base'}: "
                    "its Debian release cannot be read"
                )
            found.add(codename.group(1))
    return found


@dataclass(frozen=True)
class Line:
    """A product line the repository pins: endoflife.date's product and cycle."""

    product: str
    cycle: str
    source: str


@dataclass(frozen=True)
class Hold:
    """One update Dependabot is told to hold back (an ``ignore`` entry)."""

    ecosystem: str
    name: str
    #: Everything held: ``version-update:semver-major``, ``versions 2.x``, both, or all.
    constraint: str
    #: The major its lockfile resolved for a DIRECT npm dependency, else ``None``.
    major: str | None
    #: Whether a lockfile of its ecosystem names the package at all.
    known: bool


@dataclass(frozen=True, order=True)
class Dismissal:
    """One Dependabot alert dismissed on GitHub: its advisory, and where it was raised."""

    ghsa: str
    #: The dependency file the alert names (``scripts/wake-word/requirements-gpu.lock.txt``).
    manifest: str


@dataclass(frozen=True)
class Declared:
    """What the repository itself mutes in its dependency gates, read offline."""

    #: The advisories ``pnpm audit`` is told to skip.
    ignored: tuple[str, ...]
    #: ``package@version>peer`` -> the peer range pnpm is told to allow.
    peer_rules: Mapping[str, str]
    #: The lockfile both settings are read against, alone.
    pnpm: Mapping[str, set[str]]
    #: The updates Dependabot is told to hold back.
    holds: tuple[Hold, ...] = ()
    #: ``package@version -> peer -> range`` the locked packages declare.
    peer_ranges: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: The advisories ``pip-audit`` is told to skip (``--ignore-vuln``).
    audit_ignored: tuple[str, ...] = ()
    #: ``name -> versions`` of the lockfiles ``pip-audit`` reads: what an ignore can mute.
    audit_locked: Mapping[str, set[str]] = field(default_factory=dict)


@dataclass
class Inventory:
    """What the repository pins and what it mutes, read offline."""

    python: dict[str, set[str]]
    npm: dict[str, set[str]]
    images: dict[str, list[str]]
    production_images: set[str]
    lines: list[Line]
    declared: Declared
    #: The Debian releases of the images that install the browser engine.
    browser_bases: list[str]
    #: ``owner/name`` on GitHub: whose dismissed alerts are read.
    repository: str | None
    #: The day the vendored model registries were fetched (UTC).
    registries_fetched_on: date
    #: ``ecosystem:name@version`` -> the files that hold it (lockfiles, Dockerfiles,
    #: the Taskfile): where an acceptance was written for.
    origins: Mapping[str, frozenset[str]] = field(default_factory=dict)


def _merge(into: dict[str, set[str]], more: Mapping[str, set[str]]) -> None:
    for name, versions in more.items():
        into.setdefault(name, set()).update(versions)


def _production_files(root: Path) -> set[str]:
    script = (root / _CHAIN_DECLARATION).read_text(encoding="utf-8")
    match = re.search(r'COMPOSE_FILE:=([^}"]+)\}', script)
    if match is None:
        raise LookupError(f"{_CHAIN_DECLARATION} no longer declares the COMPOSE_FILE chain")
    return {*match.group(1).split(":"), *_PRODUCTION}


def _image_references(root: Path) -> dict[str, list[str]]:
    refs: dict[str, list[str]] = {}

    def add(ref: str | None, where: str) -> None:
        if ref and "${" not in ref and not ref.startswith("lia-"):
            refs.setdefault(ref, []).append(where)

    composes = [p.name for p in sorted(root.glob("docker-compose*.yml"))] + list(_NESTED_COMPOSE)
    for name in composes:
        services = (yaml.safe_load((root / name).read_text(encoding="utf-8")) or {}).get("services")
        for spec in (services or {}).values():
            add((spec or {}).get("image"), name)
    for name in _DOCKERFILES:
        stages: set[str] = set()
        for line in (root / name).read_text(encoding="utf-8").splitlines():
            words = [w for w in line.split() if not w.startswith("--")]
            if len(words) >= 2 and words[0].upper() == "FROM":
                if words[1].lower() not in stages and words[1] != "scratch":
                    add(words[1], name)
                if len(words) >= 4 and words[2].upper() == "AS":
                    stages.add(words[3].lower())
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        for job in (
            (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("jobs", {}).values()
        ):
            container = job.get("container")
            if isinstance(container, (str, dict)):  # `container: image` or a mapping
                image = container if isinstance(container, str) else container.get("image")
                add(image, f".github/workflows/{path.name}")
            for service in (job.get("services") or {}).values():
                add(service.get("image"), f".github/workflows/{path.name}")
    catalogue = root / "scripts/install/self_host_dependencies.json"
    for entry in json.loads(catalogue.read_text(encoding="utf-8")):
        add(entry["reference"], "scripts/install/self_host_dependencies.json")
    return refs


def _repo_and_tag(ref: str) -> tuple[str, str]:
    name = ref.split("@", 1)[0]
    if ":" in name.rsplit("/", 1)[-1]:
        name, _, tag = name.rpartition(":")
        return name, tag
    return name, "latest"


def _product_lines(root: Path, images: Mapping[str, list[str]]) -> list[Line]:
    lines: list[Line] = []
    facts = {fact.key: fact for fact in doc_facts.FACTS}
    for product, parts, key in _FACT_LINES:
        value = facts[key].resolve(root)
        lines.append(
            Line(
                product,
                ".".join(value.split(".")[:parts]),
                facts[key].source.split()[0],
            )
        )
    ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    for job in ci["jobs"].values():
        for step in job.get("steps") or []:
            if "setup-python" in str(step.get("uses", "")) and (step.get("with") or {}).get(
                "python-version"
            ):
                lines.append(
                    Line(
                        "python",
                        str(step["with"]["python-version"]),
                        ".github/workflows/ci.yml",
                    )
                )
    manager = json.loads((root / "package.json").read_text(encoding="utf-8"))["packageManager"]
    lines.append(Line("pnpm", manager.removeprefix("pnpm@").split(".")[0], "package.json"))
    web = json.loads((root / "apps/web/package.json").read_text(encoding="utf-8"))
    eslint = {**web.get("dependencies", {}), **web.get("devDependencies", {})}["eslint"]
    lines.append(Line("eslint", eslint.lstrip("^~>=<").split(".")[0], "apps/web/package.json"))
    for ref, places in sorted(images.items()):
        repo, tag = _repo_and_tag(ref)
        repo = repo.removeprefix("docker.io/").removeprefix("library/")
        for image, product, pattern in _IMAGE_LINES:
            if image in (None, repo) and (match := pattern.search(tag)):
                lines.append(Line(product, match.group(1), places[0]))
    unique: dict[tuple[str, str], Line] = {}
    for line in lines:
        unique.setdefault((line.product, line.cycle), line)
    return list(unique.values())


def _note_origins(
    origins: dict[str, set[str]],
    ecosystem: str,
    found: Mapping[str, set[str]],
    where: str,
) -> None:
    for name, versions in found.items():
        for version in versions:
            origins.setdefault(f"{ecosystem}:{_canonical(ecosystem, name)}@{version}", set()).add(
                where
            )


def inventory(root: Path) -> Inventory:
    """Every pinned package, image and product line of the repository."""
    python: dict[str, set[str]] = {}
    # What each Dependabot directory locks, by (ecosystem, directory): a hold is
    # read in its own directory, never against every lockfile of its ecosystem.
    scopes: dict[tuple[str, str], dict[str, set[str]]] = {}
    # Which files hold each locked version: an acceptance is written for them.
    origins: dict[str, set[str]] = {}
    for lock in _PYTHON_LOCKS:
        parsed = parse_lock(root / lock)
        _merge(python, parsed)
        _note_origins(origins, "pip", parsed, lock)
        _merge(scopes.setdefault(("pip", "/" + lock.rsplit("/", 1)[0]), {}), parsed)
    task = yaml.safe_load((root / "Taskfile.yml").read_text(encoding="utf-8"))
    uv_version = task.get("vars", {}).get("UV_VERSION")
    if not isinstance(uv_version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", uv_version):
        raise LookupError("Taskfile.yml no longer pins an exact UV_VERSION")
    _merge(python, {"uv": {uv_version}})
    _note_origins(origins, "pip", {"uv": {uv_version}}, "Taskfile.yml")
    pnpm_lock = (root / _PNPM_LOCK).read_text(encoding="utf-8")
    pnpm = pnpm_locked(pnpm_lock)
    npm: dict[str, set[str]] = {}
    _merge(npm, pnpm)
    scopes[("npm", "/")] = pnpm
    _note_origins(origins, "npm", pnpm, _PNPM_LOCK)
    # What the direct dependencies of each npm directory Dependabot names resolved to.
    direct = {("npm", "/"): pnpm_direct(pnpm_lock)}
    for directory, lock in _NPM_LOCKS.items():
        locked = json.loads((root / lock).read_text(encoding="utf-8"))
        held = npm_lock_locked(locked)
        _merge(npm, held)
        _note_origins(origins, "npm", held, lock)
        scopes[("npm", directory)] = held
        direct[("npm", directory)] = npm_lock_direct(locked)
    browser: set[str] = set()
    for name in _DOCKERFILES:
        dockerfile = (root / name).read_text(encoding="utf-8")
        globals_, pip = dockerfile_npm_globals(dockerfile), dockerfile_pip(dockerfile)
        _merge(npm, globals_)
        _merge(python, pip)
        _note_origins(origins, "npm", globals_, name)
        _note_origins(origins, "pip", pip, name)
        browser |= chromium_bases(dockerfile)
    images = _image_references(root)
    production = _production_files(root)
    in_production = {ref for ref, places in images.items() if production & set(places)}
    manifest = json.loads((root / _MANIFEST).read_text(encoding="utf-8"))
    workspace_file = root / _WORKSPACE
    workspace = (
        yaml.safe_load(workspace_file.read_text(encoding="utf-8")) or {}
        if workspace_file.is_file()
        else {}
    )
    dependabot = yaml.safe_load((root / _DEPENDABOT).read_text(encoding="utf-8")) or {}
    holds = update_holds(dependabot, direct, scopes)
    audit_ignored, audit_locked = pip_audit_scope(task, root)
    origin = manifest.get("repository")
    return Inventory(
        python,
        npm,
        images,
        in_production,
        _product_lines(root, images),
        replace(
            declared(manifest, pnpm, holds, workspace, pnpm_peer_ranges(pnpm_lock)),
            audit_ignored=audit_ignored,
            audit_locked=audit_locked,
        ),
        sorted(browser),
        # A fork's workflow reads the fork's own alerts.
        os.environ.get("GITHUB_REPOSITORY")
        or github_repo(origin.get("url") if isinstance(origin, dict) else origin),
        registries_fetched_on(root),
        {key: frozenset(places) for key, places in origins.items()},
    )


def pip_audit_scope(
    task: Mapping[str, Any], root: Path
) -> tuple[tuple[str, ...], dict[str, set[str]]]:
    """What ``pip-audit`` is told to skip, and what it reads, from the task that runs it.

    Args:
        task: ``Taskfile.yml``.
        root: The repository root.

    Returns:
        The ignored advisory ids, and ``name -> versions`` of the lockfiles the
        command audits: an ignore keeps a reason only while one of them is affected.

    Raises:
        LookupError: The task is gone, or its command audits no lockfile.
    """
    entry = (task.get("tasks") or {}).get(_AUDIT_TASK)
    if not isinstance(entry, Mapping):
        raise LookupError(f"Taskfile.yml no longer declares {_AUDIT_TASK}")
    command = " ".join(
        cmd if isinstance(cmd, str) else str((cmd or {}).get("cmd") or "")
        for cmd in entry.get("cmds") or []
    )
    api_dir = str((task.get("vars") or {}).get("API_DIR") or ".")
    directory = root / str(entry.get("dir") or ".").replace("{{.API_DIR}}", api_dir)
    locks = _AUDITED_LOCK.findall(command)
    if not locks:
        raise LookupError(f"{_AUDIT_TASK} audits no lockfile")
    audited: dict[str, set[str]] = {}
    for lock in locks:
        _merge(audited, parse_lock(directory / lock))
    return tuple(sorted(set(_IGNORE_VULN.findall(command)))), audited


# --------------------------------------------------------------------------- advisories


def _canonical(ecosystem: str, name: str) -> str:
    return canonicalize_name(name) if ecosystem == "pip" else name.lower()


def advisory_findings(
    ecosystem: str,
    locked: Mapping[str, set[str]],
    advisories: Iterable[Mapping[str, Any]],
) -> list[Finding]:
    """The advisories of one repository whose range holds a locked version."""
    findings: list[Finding] = []
    named: set[str] = set()  # one advisory names a locked version once, whatever its entries
    wanted = {_canonical(ecosystem, name): versions for name, versions in locked.items()}
    for advisory in advisories:
        if advisory.get("state") != "published" or advisory.get("withdrawn_at"):
            continue
        named.clear()
        for vulnerability in advisory.get("vulnerabilities") or []:
            package = vulnerability.get("package") or {}
            if str(package.get("ecosystem", "")).lower() != ecosystem:
                continue
            name = _canonical(ecosystem, str(package.get("name", "")))
            patched = vulnerability.get("patched_versions")
            for version in sorted(wanted.get(name, ())):
                subject = f"{ecosystem}:{name}@{version}"
                if subject in named:
                    continue
                if range_contains(
                    vulnerability.get("vulnerable_version_range") or "",
                    version,
                    patched,
                ):
                    named.add(subject)
                    detail = (
                        f"{advisory.get('severity', '?')}, patched in {patched or 'no release'}: "
                        + _quoted(advisory.get("summary") or "")
                    )
                    findings.append(
                        Finding("advisory", subject, detail, advisory.get("ghsa_id") or "")
                    )
    return findings


def _github_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    return headers | ({"Authorization": f"Bearer {token}"} if token else {})


def _repository_advisories(repo: str, get: Get, headers: Mapping[str, str]) -> list[Any] | None:
    """A repository's published advisories; ``None`` when the repository is gone."""
    return _github_listing(
        f"https://api.github.com/repos/{repo}/security-advisories?per_page=100",
        get,
        headers,
    )


def _github_listing(first: str, get: Get, headers: Mapping[str, str]) -> list[Any] | None:
    """Every page of one GitHub listing; ``None`` when GitHub answers 404 for it.

    Only the FIRST page says a listing does not exist: a 404 further on is a
    read that broke, and is raised like any other failure.
    """
    url: str | None = first
    collected: list[Any] = []
    for page in range(_MAX_PAGES):
        assert url is not None
        answer = get(url, headers)
        if answer.status == 404 and page == 0:
            return None
        if answer.status != 200:
            limited = answer.header("X-RateLimit-Remaining") == "0"
            raise LookupError("rate limited" if limited else f"HTTP {answer.status}")
        collected += answer.json()
        next_page = re.search(r'<([^>]+)>;\s*rel="next"', answer.header("Link"))
        url = next_page.group(1) if next_page else None
        if url is None:
            return collected
    raise LookupError(f"more than {_MAX_PAGES} pages")


# --------------------------------------------------------------------------- declared exceptions

#: ``package@version>peer``: a rule written for the exact version it was qualified on.
_PEER_RULE = re.compile(r"^((?:@[^@/\s]+/)?[^@/\s]+)@(\d[^>\s]*)>(\S+)$")
_GHSA = re.compile(r"^GHSA(?:-[0-9a-z]{4}){3}$")


def _refuse_peer_extensions(carrier: str, settings: Mapping[str, Any]) -> None:
    """Refuse a ``packageExtensions`` entry that rewrites what a package's peers may be."""
    for package, extension in (settings.get("packageExtensions") or {}).items():
        if rewritten := sorted({"peerDependencies", "peerDependenciesMeta"} & set(extension or {})):
            raise LookupError(
                f"{carrier} packageExtensions rewrites {rewritten} of {package}: a peer is "
                f"allowed through {_PEER_RULES} alone, for an exact version"
            )


def declared(
    manifest: Mapping[str, Any],
    pnpm: Mapping[str, set[str]],
    holds: tuple[Hold, ...] = (),
    workspace: Mapping[str, Any] | None = None,
    peer_ranges: Mapping[str, Mapping[str, str]] | None = None,
) -> Declared:
    """What the repository mutes: ignored advisories, allowed peer ranges, held updates.

    Args:
        manifest: The root ``package.json``.
        pnpm: ``name -> versions`` of ``pnpm-lock.yaml``.
        holds: The updates Dependabot is told to hold back (``update_holds``).
        workspace: ``pnpm-workspace.yaml``, which pnpm reads the same settings
            from and lets win over the manifest.
        peer_ranges: ``package@version -> peer -> range`` the locked packages
            declare (``pnpm_peer_ranges``).

    Returns:
        The lists, with the lockfile the first two are read against.

    Raises:
        LookupError: A gate is muted where this watch does not read — a setting
            (``ignoreCves``, ``allowAny``, ``ignoreMissing``), the workspace
            file, a package extension that rewrites a peer range: nothing would
            ever ask whether it still mutes anything.
    """
    settings = manifest.get("pnpm") or {}
    elsewhere = workspace or {}
    for setting in _MUTING_SETTINGS:
        if setting in elsewhere:
            raise LookupError(
                f"{_WORKSPACE} sets {setting}: it wins over {_MANIFEST}, the one place read"
            )
    _refuse_peer_extensions(_MANIFEST, settings)
    _refuse_peer_extensions(_WORKSPACE, elsewhere)
    audit = settings.get("auditConfig") or {}
    peers = settings.get("peerDependencyRules") or {}
    for label, section, read in (
        ("auditConfig", audit, "ignoreGhsas"),
        ("peerDependencyRules", peers, "allowedVersions"),
    ):
        if unread := sorted(set(section) - {read}):
            raise LookupError(f"pnpm.{label} mutes through {unread}: only {read} is read")
    return Declared(
        tuple(audit.get("ignoreGhsas") or ()),
        dict(peers.get("allowedVersions") or {}),
        pnpm,
        holds,
        dict(peer_ranges or {}),
    )


def _held(
    dependabot: Mapping[str, Any],
) -> Iterable[tuple[str, list[str], Mapping[str, Any]]]:
    """``(ecosystem, directories, entry)`` for every ``ignore`` entry of the file."""
    for update in dependabot.get("updates") or []:
        named = (update.get("directory"), *(update.get("directories") or []))
        directories = [str(directory) for directory in named if directory]
        for entry in update.get("ignore") or []:
            yield str(update.get("package-ecosystem")), directories, entry


def _hold_constraint(entry: Mapping[str, Any]) -> str:
    """Everything one ``ignore`` entry holds back: its update types AND its versions."""
    held = sorted(str(kind) for kind in entry.get("update-types") or [])
    versions = [str(version) for version in entry.get("versions") or []]
    if versions:
        held.append("versions " + ", ".join(versions))
    return "; ".join(held) or "every update"


def update_holds(
    dependabot: Mapping[str, Any],
    direct: Mapping[tuple[str, str], Mapping[str, set[str]]],
    scopes: Mapping[tuple[str, str], Mapping[str, set[str]]],
) -> tuple[Hold, ...]:
    """The updates Dependabot is told to hold back, each on the major the workspace is at.

    A hold is written for a reason about ONE major (« ESLint 10 crashes the plugin
    chain »). Read with that major, the day the workspace crosses it the written
    reason no longer names what is held, and has to be read again — measured
    2026-11-23: that very comment stood above the hold while the workspace ran
    ESLint 10.13.0. The major is the one the lockfile resolved in the directory
    the hold is written for; a package on two majors there is two holds. A hold
    is read in its own directory and ecosystem (the second cold review of
    2026-11-24 found a wildcard always « known », a hold known by another
    directory's lockfile, and a dependency of a dependency held at no major).

    Args:
        dependabot: ``.github/dependabot.yml``.
        direct: (ecosystem, Dependabot directory) -> ``name -> versions`` its
            direct dependencies resolved to.
        scopes: (ecosystem, Dependabot directory) -> ``name -> versions`` its
            lockfiles hold, the dependencies of dependencies included.

    Returns:
        The holds, in the order the file writes them.

    Raises:
        LookupError: A hold is written in an ecosystem this watch holds no
            inventory of: nothing would ever ask whether it still holds anything.
    """
    holds: list[Hold] = []
    for ecosystem, directories, entry in _held(dependabot):
        if ecosystem not in _JUDGED_ECOSYSTEMS:
            raise LookupError(
                f"{_DEPENDABOT} holds an update back in {ecosystem}: this watch reads "
                f"{sorted(_JUDGED_ECOSYSTEMS)} alone"
            )
        name = str(entry.get("dependency-name"))
        places = [(ecosystem, directory) for directory in directories]
        known, majors = _held_where(ecosystem, name, places, direct, scopes)
        held_at: list[str | None] = [*majors] if majors else [None]
        constraint = _hold_constraint(entry)
        holds += [Hold(ecosystem, name, constraint, major, known) for major in held_at]
    return tuple(holds)


def _held_where(
    ecosystem: str,
    name: str,
    places: list[tuple[str, str]],
    direct: Mapping[tuple[str, str], Mapping[str, set[str]]],
    scopes: Mapping[tuple[str, str], Mapping[str, set[str]]],
) -> tuple[bool, list[str]]:
    """Whether a hold names what its own directories lock, and at which majors.

    A name with a wildcard is known when it matches a locked name, and holds no
    major of its own. An exact name is held at the majors its direct dependency
    resolved to, else, a dependency of a dependency, at those its lockfile holds.
    """
    wanted = _canonical(ecosystem, name)
    locked: dict[str, set[str]] = {}
    for place in places:
        for locked_name, versions in (scopes.get(place) or {}).items():
            locked.setdefault(_canonical(ecosystem, locked_name), set()).update(versions)
    if "*" in name:
        return (
            any(fnmatch.fnmatchcase(locked_name, wanted) for locked_name in locked),
            [],
        )
    resolved = {
        version
        for place in places
        for direct_name, versions in (direct.get(place) or {}).items()
        if _canonical(ecosystem, direct_name) == wanted
        for version in versions
    }
    versions = resolved or locked.get(wanted, set())
    majors = {major for version in versions if (major := _major(version)) is not None}
    return bool(versions), sorted(majors, key=int)


def _major(version: str) -> str | None:
    parsed = _loose_version(version)
    return str(parsed.major) if parsed is not None else None


def hold_findings(holds: Iterable[Hold]) -> list[Finding]:
    """Each held update is a decision to date; one naming no dependency goes.

    Args:
        holds: The updates Dependabot is told to hold back.

    Returns:
        An ``update-hold`` finding per hold, an unused exception per hold whose
        package no lockfile of its ecosystem names any more.
    """
    findings: list[Finding] = []
    for hold in holds:
        package = f"{hold.ecosystem}:{hold.name}"
        if not hold.known:
            detail = f"names no dependency of the workspace: remove it from {_DEPENDABOT}"
            findings.append(Finding(UNUSED, _HOLDS, detail, f"{package} {hold.constraint}"))
        else:
            subject = f"{package}@{hold.major}" if hold.major else package
            findings.append(
                Finding(
                    "update-hold",
                    subject,
                    "Dependabot is told to hold it back",
                    hold.constraint,
                )
            )
    return findings


def global_advisory_findings(
    record: Mapping[str, Any], locked: Mapping[str, Mapping[str, set[str]]]
) -> list[Finding]:
    """The locked versions one advisory of GitHub's global database still names.

    The global database writes ``first_patched_version`` where a repository
    writes ``patched_versions``; both go through the one range reader.

    Args:
        record: ``GET /advisories/<ghsa>``.
        locked: ``ecosystem -> name -> versions``.

    Returns:
        One ``advisory`` finding per locked version inside a range; none once
        the advisory is withdrawn.
    """
    advisory = {
        **record,
        "state": "published",
        "vulnerabilities": [
            {**entry, "patched_versions": entry.get("first_patched_version")}
            for entry in record.get("vulnerabilities") or []
        ],
    }
    return [
        finding
        for ecosystem, versions in locked.items()
        for finding in advisory_findings(ecosystem, versions, [advisory])
    ]


def unused_ignore(
    ghsa: str, record: Mapping[str, Any] | None, pnpm: Mapping[str, set[str]]
) -> Finding | None:
    """Why an advisory ``pnpm audit`` is told to skip mutes nothing any more.

    An id left in the list past that point keeps the audit silent the day a
    package is pinned back into the affected range.

    Args:
        ghsa: The ignored advisory.
        record: Its record in the global database, ``None`` when unknown there.
        pnpm: ``name -> versions`` of the lockfile ``pnpm audit`` reads.

    Returns:
        The finding that asks for its removal, or ``None`` while it still mutes
        a locked version.
    """
    if record is None:
        why = "unknown to the advisory database"
    elif record.get("withdrawn_at"):
        why = f"withdrawn on {str(record['withdrawn_at'])[:10]}"
    elif not global_advisory_findings(record, {"npm": pnpm}):
        ranges = " or ".join(
            _quoted(str(entry.get("vulnerable_version_range") or "?"))
            for entry in record.get("vulnerabilities") or []
        )
        why = f"no version of {_PNPM_LOCK} is inside {ranges}"
    else:
        return None
    return Finding(UNUSED, _IGNORED, f"{why}: remove it from {_MANIFEST}", ghsa)


def peer_rule_findings(
    rules: Mapping[str, str],
    pnpm: Mapping[str, set[str]],
    peer_ranges: Mapping[str, Mapping[str, str]] | None = None,
) -> list[Finding]:
    """Each allowed peer range is a decision to date; one that mutes nothing goes.

    A rule mutes nothing when it names no locked version, or when every locked
    version of its peer already satisfies the range the package declares (the
    second cold review of 2026-11-24: the declared range sat in the lockfile,
    read by nothing). A range that cannot be read keeps the rule.

    Args:
        rules: ``pnpm.peerDependencyRules.allowedVersions``.
        pnpm: ``name -> versions`` of ``pnpm-lock.yaml``.
        peer_ranges: ``package@version -> peer -> range`` the lockfile records.

    Returns:
        A ``peer-rule`` finding per rule still naming a locked version — its
        reference is the range allowed, so a rule widened is another decision —
        and an unused exception per rule that no longer does or was written for
        no exact version.
    """
    findings: list[Finding] = []
    for rule, allowed in sorted(rules.items()):
        match = _PEER_RULE.match(rule)
        if match is None or match.group(2) not in pnpm.get(match.group(1), ()):
            detail = f"names no exact version of {_PNPM_LOCK}: remove it from {_MANIFEST}"
            findings.append(Finding(UNUSED, _PEER_RULES, detail, rule))
            continue
        package, version, peer = match.groups()
        declared_range = ((peer_ranges or {}).get(f"{package}@{version}") or {}).get(peer)
        locked_peer = sorted(pnpm.get(peer, ()))
        if (
            declared_range
            and locked_peer
            and all(satisfies(declared_range, v) is True for v in locked_peer)
        ):
            detail = (
                f"{package} {version} already accepts {peer} {', '.join(locked_peer)} "
                f"({declared_range}): remove it from {_MANIFEST}"
            )
            findings.append(Finding(UNUSED, _PEER_RULES, detail, rule))
            continue
        detail = f"{peer} {allowed} allowed where {package} declares less"
        findings.append(Finding("peer-rule", rule, detail, str(allowed)))
    return findings


#: Where each kind of mute read offline is written.
_WRITTEN_IN = {"peer-rule": _PEER_RULES, "update-hold": _HOLDS}


def _ignore_is_dated(
    ref: str,
    acceptances: Iterable[Mapping[str, Any]],
    locked: Mapping[str, set[str]],
    ecosystem: str = "npm",
) -> bool:
    """Whether an acceptance of this advisory names a version the lockfiles it mutes hold."""
    wanted = {_canonical(ecosystem, name): versions for name, versions in locked.items()}
    for entry in acceptances:
        written_in, _, package = str(entry["subject"]).partition(":")
        name, _, version = package.rpartition("@")
        written = entry["kind"] == "advisory" and entry.get("ref", "") == ref
        if (
            written
            and written_in == ecosystem
            and version in wanted.get(_canonical(ecosystem, name), ())
        ):
            return True
    return False


def undated(mutes: Declared, acceptances: Iterable[Mapping[str, Any]]) -> list[str]:
    """Every mute of the repository with no written, dated acceptance.

    The offline half, a pull-request gate: a mute is added together with its
    reason and its review date, or not at all. Whether it still mutes anything
    is the network's answer (``declared_findings``). A peer rule and a held
    update are matched on the key the judgement uses (``judge``); an advisory
    ``pnpm audit`` or ``pip-audit`` is told to skip, whose package only the
    network names, on an acceptance of it for a version the lockfiles it mutes
    hold.

    Args:
        mutes: What the repository mutes, read offline.
        acceptances: The entries of ``dependency_watch_accepted.json``.

    Returns:
        One line per mute left unwritten, or written for nothing a lockfile holds.
    """
    entries = list(acceptances)
    written = {(entry["kind"], entry["subject"], entry.get("ref", "")) for entry in entries}
    missing = [
        f"{_IGNORED} {ghsa}: no dated acceptance names a version of {_PNPM_LOCK}"
        for ghsa in mutes.ignored
        if not _ignore_is_dated(ghsa, entries, mutes.pnpm)
    ]
    missing += [
        f"{_AUDIT_IGNORED} {ident}: no dated acceptance names a version the audited lockfiles hold"
        for ident in mutes.audit_ignored
        if not _ignore_is_dated(ident, entries, mutes.audit_locked, "pip")
    ]
    offline = [
        *peer_rule_findings(mutes.peer_rules, mutes.pnpm, mutes.peer_ranges),
        *hold_findings(mutes.holds),
    ]
    for finding in offline:
        if finding.kind == UNUSED:
            missing.append(f"{finding.subject} {finding.ref}: {finding.detail}")
        elif (finding.kind, finding.subject, finding.ref) not in written:
            where = _WRITTEN_IN[finding.kind]
            missing.append(f"{where} {finding.subject} ({finding.ref}): no dated acceptance")
    return missing


def _osv_ranges(entry: Mapping[str, Any]) -> str:
    """The ECOSYSTEM ranges of one OSV ``affected`` entry, in the form ``satisfies`` reads."""
    spans: list[str] = []
    for span in entry.get("ranges") or []:
        if span.get("type") != "ECOSYSTEM":
            continue
        lower: str | None = None
        for event in span.get("events") or []:
            if "introduced" in event:
                lower = str(event["introduced"])
            elif lower is not None and ("fixed" in event or "last_affected" in event):
                upper = f"<{event['fixed']}" if "fixed" in event else f"<={event['last_affected']}"
                spans.append(upper if lower == "0" else f">={lower} {upper}")
                lower = None
        if lower is not None:  # introduced, never fixed: every version from there on
            spans.append(f">={lower}")
    return " || ".join(spans)


def osv_advisory_findings(
    record: Mapping[str, Any], python: Mapping[str, set[str]]
) -> list[Finding]:
    """The locked Python versions one OSV record still names, listed or inside a range.

    Args:
        record: ``GET https://api.osv.dev/v1/vulns/<id>``.
        python: ``name -> versions`` locked.

    Returns:
        One ``advisory`` finding per locked version the record names; none once
        it is withdrawn.
    """
    if record.get("withdrawn"):
        return []
    ident = str(record.get("id") or "")
    detail = _quoted(str(record.get("summary") or record.get("details") or ident))
    wanted = {_canonical("pip", name): (name, versions) for name, versions in python.items()}
    found: set[Finding] = set()
    for entry in record.get("affected") or []:
        package = entry.get("package") or {}
        hit = wanted.get(_canonical("pip", str(package.get("name") or "")))
        if package.get("ecosystem") != "PyPI" or hit is None:
            continue
        name, versions = hit
        listed = {str(version) for version in entry.get("versions") or []}
        spans = _osv_ranges(entry)
        for version in versions:
            if version in listed or (spans and satisfies(spans, version) is True):
                found.add(Finding("advisory", f"pip:{name}@{version}", detail, ident))
    return sorted(found)


def unused_audit_ignore(
    ident: str, record: Mapping[str, Any] | None, audited: Mapping[str, set[str]]
) -> Finding | None:
    """Why an advisory ``pip-audit`` is told to skip mutes nothing any more.

    Args:
        ident: The ignored advisory.
        record: Its OSV record, ``None`` when OSV does not know the id.
        audited: ``name -> versions`` of the lockfiles ``pip-audit`` reads.

    Returns:
        The finding that asks for its removal, or ``None`` while it still mutes
        a version those lockfiles hold.
    """
    if record is None:
        why = "unknown to OSV"
    elif record.get("withdrawn"):
        why = f"withdrawn on {str(record['withdrawn'])[:10]}"
    elif not osv_advisory_findings(record, audited):
        why = "no version of the lockfiles pip-audit reads is affected"
    else:
        return None
    return Finding(UNUSED, _AUDIT_IGNORED, f"{why}: remove it from Taskfile.yml", ident)


def _osv_record(ident: str, get: Get) -> Mapping[str, Any] | None:
    """One OSV record; ``None`` when OSV does not know the id."""
    answer = get(_OSV_VULN + quote(ident, safe=""), {})
    if answer.status == 404:
        return None
    if answer.status != 200:
        raise LookupError(f"HTTP {answer.status}")
    record: Mapping[str, Any] = answer.json()
    return record


def _global_advisory(ghsa: str, get: Get, headers: Mapping[str, str]) -> Mapping[str, Any] | None:
    """One advisory of GitHub's global database; ``None`` when it does not know the id."""
    answer = get(_GLOBAL_ADVISORY + quote(ghsa, safe=""), headers)
    if answer.status == 404:
        return None
    if answer.status != 200:
        limited = answer.header("X-RateLimit-Remaining") == "0"
        raise LookupError("rate limited" if limited else f"HTTP {answer.status}")
    record: Mapping[str, Any] = answer.json()
    return record


def _dismissal(alert: Mapping[str, Any]) -> Dismissal:
    return Dismissal(
        str(alert["security_advisory"]["ghsa_id"]),
        str(alert["dependency"]["manifest_path"]),
    )


def dismissed_advisories(
    repository: str | None, get: Get, token: str | None
) -> tuple[list[Dismissal], Coverage]:
    """The Dependabot alerts dismissed on GitHub, by a person or by a triage rule.

    A dismissed alert never comes back by itself, and its dismissal lives outside
    the repository: read here, each one is verified like any muted advisory and
    owes its dated acceptance while a locked version stays in its range. An
    alert a triage rule dismissed has a state of its own (``auto_dismissed``)
    and is a mute as well. A workflow reads them with ``vulnerability-alerts:
    read``.

    Args:
        repository: ``owner/name`` on GitHub.
        get: The HTTP reader.
        token: GitHub's API token, when there is one.

    Returns:
        The alerts, and whether the listing was read. A listing the token
        cannot read, or whose rows are not what an alert is, is named unread,
        never taken for « nothing dismissed ».
    """
    cover = Coverage("dismissed Dependabot alerts")
    if not repository:
        cover.count("dismissed alerts", "no repository is named")
        return [], cover
    url = (
        f"https://api.github.com/repos/{repository}/dependabot/alerts"
        "?state=dismissed,auto_dismissed&per_page=100"
    )
    try:
        alerts = _github_listing(url, get, _github_headers(token))
        if alerts is None:
            raise LookupError("HTTP 404")
        dismissed = sorted({_dismissal(alert) for alert in alerts})
    except Exception as failure:  # noqa: BLE001 - named in the report
        cover.count(repository, f"{type(failure).__name__}: {failure}")
        return [], cover
    cover.count(repository, None)
    return dismissed, cover


def _open_alert(alert: Mapping[str, Any]) -> Finding:
    """One open alert as facts alone: its rule, its place, its number, its severity."""
    rule = alert["rule"]
    location = alert["most_recent_instance"]["location"]
    severity = rule.get("security_severity_level") or rule.get("severity") or "unrated"
    return Finding(
        OPEN_ALERT,
        f"{rule['id']} at {location['path']}:{location['start_line']}",
        f"{severity}: fix it, or dismiss it on GitHub with its written reason",
        f"#{alert['number']}",
    )


def open_code_scanning_alerts(
    repository: str | None, get: Get, token: str | None
) -> tuple[list[Finding], Coverage]:
    """The code-scanning alerts left open on the default branch.

    An alert is raised after a push, where no pull-request gate stands, and waits
    in a tab until somebody opens it: on 2026-12-03 twenty-two were open, thirteen
    since the push of 28 November. Each is a finding no acceptance can carry — it
    is fixed, or dismissed on GitHub with its written reason, and a dismissed
    alert is no longer open. A workflow reads them with ``security-events: read``.

    Args:
        repository: ``owner/name`` on GitHub.
        get: The HTTP reader.
        token: GitHub's API token, when there is one.

    Returns:
        One finding per open alert, and whether the listing was read. A listing
        the token cannot read, or whose rows are not what an alert is, is named
        unread, never taken for « nothing open ».
    """
    cover = Coverage("open code-scanning alerts")
    if not repository:
        cover.count("code-scanning alerts", "no repository is named")
        return [], cover
    url = f"https://api.github.com/repos/{repository}/code-scanning/alerts?state=open&per_page=100"
    try:
        alerts = _github_listing(url, get, _github_headers(token))
        if alerts is None:
            raise LookupError("HTTP 404")
        findings = sorted({_open_alert(alert) for alert in alerts})
    except Exception as failure:  # noqa: BLE001 - named in the report
        cover.count(repository, f"{type(failure).__name__}: {failure}")
        return [], cover
    cover.count(repository, None)
    return findings, cover


def _judged_here(alert: Dismissal) -> bool:
    """Whether the inventory holds the file an alert was raised on.

    Every file it reads is an npm or a pip one, so the file settles the ecosystem
    too: an action's alert names a workflow, which is none of them.
    """
    return alert.manifest in READ_FILES


def _accepted_alone(
    acceptances: Iterable[Mapping[str, Any]], known: set[tuple[str, str, str]]
) -> set[str]:
    """The advisories accepted in writing that no repository source reported this run."""
    return {
        ref
        for entry in acceptances
        if entry["kind"] == "advisory"
        and _GHSA.match(ref := entry.get("ref", ""))
        and (entry["kind"], entry["subject"], ref) not in known
    }


def declared_findings(
    inv: Inventory,
    acceptances: Iterable[Mapping[str, Any]],
    found: Iterable[Finding],
    get: Get,
    token: str | None,
    dismissed: Iterable[Dismissal] = (),
) -> tuple[list[Finding], Coverage]:
    """What the repository mutes, verified where each mute is answered.

    Three lists name advisories of GitHub's GLOBAL database, which no other
    source of this watch reads: the ones ``pnpm audit`` is told to skip, the
    ones whose Dependabot alert was dismissed, and the ones accepted in writing
    that no repository source reported. Each is read there. A fourth list, the
    advisories ``pip-audit`` is told to skip, is read at OSV, the database
    ``pip-audit`` itself reads (an unreviewed record carries no range on
    GitHub, so the global database would leave it unread). An ignored advisory
    that mutes nothing is to remove; every locked version one still names is a
    finding like any other, accepted and dated or to decide. An advisory the
    database does not answer for is named unread, and so is an alert dismissed
    on a file the inventory does not hold: judged against it, such an alert
    names nothing locked and would pass for a mute of nothing. The peer rules
    and the updates Dependabot holds back are decisions to date as well.

    Args:
        inv: What the repository pins and mutes.
        acceptances: The entries of ``dependency_watch_accepted.json``.
        found: What the repository sources already reported, never asked twice.
        get: The HTTP reader.
        token: GitHub's API token, when there is one.
        dismissed: The alerts dismissed on GitHub.

    Returns:
        The findings, and how many of the advisories asked were read.
    """
    known = {(finding.kind, finding.subject, finding.ref) for finding in found}
    alerts = sorted(set(dismissed))
    asked = sorted(
        {
            *inv.declared.ignored,
            *_accepted_alone(acceptances, known),
            *(alert.ghsa for alert in alerts if _judged_here(alert)),
        }
    )
    headers = _github_headers(token)
    answers = _parallel(lambda ghsa: _global_advisory(ghsa, get, headers), asked, _GITHUB_WORKERS)
    cover = Coverage("muted and accepted advisories")
    for alert in alerts:
        if not _judged_here(alert):
            cover.count(
                f"{alert.ghsa} on {alert.manifest}",
                "dismissed on a file this watch does not read",
            )
    findings = peer_rule_findings(
        inv.declared.peer_rules, inv.declared.pnpm, inv.declared.peer_ranges
    )
    findings += hold_findings(inv.declared.holds)
    locked = {"npm": inv.npm, "pip": inv.python}
    for ghsa, (record, failure) in zip(asked, answers, strict=True):
        cover.count(ghsa, failure)
        if failure is not None:
            continue
        if ghsa in inv.declared.ignored:
            unused = unused_ignore(ghsa, record, inv.declared.pnpm)
            findings += [unused] if unused else []
        findings += [
            finding
            for finding in global_advisory_findings(record or {}, locked)
            if (finding.kind, finding.subject, finding.ref) not in known
        ]
    audit_ignored = list(inv.declared.audit_ignored)
    records = _parallel(lambda ident: _osv_record(ident, get), audit_ignored)
    for ident, (osv, failure) in zip(audit_ignored, records, strict=True):
        cover.count(ident, failure)
        if failure is not None:
            continue
        unused = unused_audit_ignore(ident, osv, inv.declared.audit_locked)
        findings += [unused] if unused else []
        findings += [
            finding
            for finding in osv_advisory_findings(osv or {}, inv.python)
            if (finding.kind, finding.subject, finding.ref) not in known
        ]
    return findings, cover


# --------------------------------------------------------------------------- end of life


def eol_finding(line: Line, payload: Mapping[str, Any], today: date) -> Finding | None:
    """A finding when the line is past its end of life; ``LookupError`` for an unknown cycle."""
    wanted = line.cycle.lower()
    release = next(
        (
            r
            for r in payload["result"]["releases"]
            if r["name"].lower() == wanted or str(r.get("codename") or "").lower() == wanted
        ),
        None,
    )
    if release is None:
        raise LookupError(f"endoflife.date knows no {line.product} cycle {line.cycle}")
    eol = release.get("eolFrom")
    if release.get("isEol") or (eol and date.fromisoformat(eol) <= today):
        since = f" since {eol}" if eol else ""
        return Finding(
            "end-of-life",
            f"{line.product} {line.cycle}",
            f"end of life{since} ({line.source})",
        )
    return None


# --------------------------------------------------------------------------- the model registries


def registries_fetched_on(root: Path) -> date:
    """The day (UTC) the vendored model registries were fetched, as the snapshot says."""
    held = json.loads((root / _REGISTRY_SNAPSHOT).read_text(encoding="utf-8")).get("generated_at")
    if not isinstance(held, str):
        raise LookupError(f"{_REGISTRY_SNAPSHOT} no longer says when it was fetched")
    return datetime.fromisoformat(held).astimezone(UTC).date()


def registry_snapshot_finding(fetched_on: date, today: date) -> Finding | None:
    """A finding when the vendored registries are due.

    Its reference names the snapshot: an acceptance postpones the refresh of this
    one, never of the next that ages.
    """
    age = (today - fetched_on).days
    if age <= _SNAPSHOT_MAX_AGE_DAYS:
        return None
    return Finding(
        "registry-snapshot",
        _REGISTRY_SNAPSHOT,
        f"{age} days old, and nothing refreshes it: `task llm:catalogue:fetch`, then "
        "`task llm:catalogue:sync` and `task llm:catalogue:correct`",
        f"fetched {fetched_on.isoformat()}",
    )


# --------------------------------------------------------------------------- images


def split_image(ref: str) -> tuple[str, str, str]:
    """(registry host, repository, tag or digest) of an image reference."""
    name, _, digest = ref.partition("@")
    host = "registry-1.docker.io"
    parts = name.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host, name = parts[0], "/".join(parts[1:])
    if host == "docker.io":
        host = "registry-1.docker.io"
    repository, tag = _repo_and_tag(name)
    if host == "registry-1.docker.io" and "/" not in repository:
        repository = f"library/{repository}"
    return host, repository, digest or tag


def _registry_token(challenge: str, get: Get) -> str:
    params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    if "realm" not in params:
        raise LookupError("the registry asks for credentials it does not describe")
    url = f"{params['realm']}?service={params.get('service', '')}&scope={params.get('scope', '')}"
    data = _json(get, url)
    token = data.get("token") or data.get("access_token")
    if not token:  # never read as a missing image: the registry did not answer the question
        raise LookupError("the registry gave no token")
    return str(token)


def image_findings(ref: str, get: Get, *, require_arm64: bool = True) -> list[Finding]:
    """An image the registry no longer serves, or serves without arm64 where it must."""
    host, repository, reference = split_image(ref)
    url = f"https://{host}/v2/{repository}/manifests/{reference}"
    headers = {"Accept": _ACCEPT_MANIFEST}
    answer = get(url, headers)
    if answer.status == 401:
        headers["Authorization"] = (
            f"Bearer {_registry_token(answer.header('WWW-Authenticate'), get)}"
        )
        answer = get(url, headers)
    if answer.status in (401, 403, 404):  # past a token: gone, or no longer public
        return [Finding("image-missing", ref, f"the registry answers {answer.status}")]
    if answer.status != 200:
        raise LookupError(f"HTTP {answer.status}")
    if not require_arm64:
        return []
    document = answer.json()
    if "manifests" in document:
        platforms = {
            f"{m['platform']['os']}/{m['platform']['architecture']}"
            for m in document["manifests"]
            if m.get("platform")
        } - {"unknown/unknown"}
    else:  # one image, one platform: its config says which
        config = _json(
            get,
            f"https://{host}/v2/{repository}/blobs/{document['config']['digest']}",
            headers,
        )
        platforms = {f"{config.get('os')}/{config.get('architecture')}"}
    if "linux/arm64" in platforms:
        return []
    return [Finding("image-no-arm64", ref, "platforms: " + ", ".join(sorted(platforms)))]


# --------------------------------------------------------------------------- browser engine

_POOL_PACKAGE = re.compile(r"chromium_(\d+)\.[\d.]+-[\w.+]*~deb(\d+)u\d+_(amd64|arm64)\.deb")
#: Chrome ships a major every two weeks and Debian's security archive follows within
#: days: a major out of support for less than this is Debian catching up, not a finding.
_ENGINE_GRACE_DAYS = 14
#: Chrome's Extended Stable channel, which endoflife.date does not date: one
#: milestone in four (152, 156 — read 2026-11-24) keeps receiving security builds
#: there after stable moved on. Twenty builds reach back past the milestone the
#: channel left, with the day of its last one.
_CHROME_EXTENDED = (
    "https://chromiumdash.appspot.com/fetch_releases?channel=Extended&platform=Windows&num=20"
)
#: A channel that published nothing for this long supports nothing any more.
_EXTENDED_FRESH_DAYS = 28


def extended_majors(releases: Iterable[Mapping[str, Any]], today: date) -> set[str]:
    """The Chrome major the Extended Stable channel still ships security builds for.

    Measured 2026-11-23: milestone 156 had left the stable channel twenty days
    earlier, Debian 13 shipped 156.0.8078.108 that very day, and the watch,
    reading the stable channel alone, called the engine unsupported.

    Args:
        releases: The channel's latest releases (chromiumdash ``fetch_releases``).
        today: The day of the run.

    Returns:
        The milestone of the channel's newest release, or nothing once that
        release is older than the channel's own cadence allows.
    """
    newest = max(releases, key=lambda release: release["time"], default=None)
    if newest is None:
        return set()
    published = datetime.fromtimestamp(newest["time"] / 1000, UTC).date()
    fresh = (today - published).days <= _EXTENDED_FRESH_DAYS
    return {str(newest["milestone"])} if fresh else set()


def extended_left(releases: Iterable[Mapping[str, Any]]) -> dict[str, date]:
    """The day the Extended Stable channel built each major it has since left.

    A major the channel leaves was supported until its last build there, weeks
    after it left the stable channel: that day, not the stable one, starts the
    days Debian has to follow.

    Args:
        releases: The channel's latest releases (chromiumdash ``fetch_releases``).

    Returns:
        Milestone -> the day of its last build, for every milestone of the
        listing but the newest.
    """
    last: dict[int, int] = {}
    for release in releases:
        milestone = int(release["milestone"])
        last[milestone] = max(last.get(milestone, 0), int(release["time"]))
    current = max(last, default=None)
    return {
        str(milestone): datetime.fromtimestamp(built / 1000, UTC).date()
        for milestone, built in last.items()
        if milestone != current
    }


def _shipped(pool_listing: str, debian: str) -> dict[str, str]:
    """The newest chromium major Debian's pools hold for one release, per architecture."""
    newest: dict[str, int] = {}
    for major, release, arch in _POOL_PACKAGE.findall(pool_listing):
        if release == debian:
            newest[arch] = max(newest.get(arch, 0), int(major))
    return {arch: str(major) for arch, major in newest.items()}


def _support_end(
    major: str | None, stable: Mapping[str, Mapping[str, Any]], left: Mapping[str, date]
) -> date | None:
    """The last day Chrome supported a major: on the stable channel, or later on Extended."""
    if major is None:
        return None
    ended = (stable.get(major) or {}).get("eolFrom")
    days = [date.fromisoformat(ended)] if ended else []
    return max([*days, *([left[major]] if major in left else [])], default=None)


def browser_findings(
    chrome: Mapping[str, Any],
    pool_listing: str,
    debian: str,
    today: date,
    extended: Iterable[str] = (),
    left: Mapping[str, date] | None = None,
) -> list[Finding]:
    """Whether the Chromium Debian ships for the base image is a major Chrome supports.

    Args:
        chrome: endoflife.date's Chrome product (the stable channel).
        pool_listing: Debian's chromium pool listings.
        debian: The Debian release the engine is installed on (``13``).
        today: The day of the run.
        extended: The majors the Extended Stable channel still ships.
        left: The majors that channel left, with the day of their last build
            (``extended_left``).

    Returns:
        One finding per architecture whose newest chromium is on no supported
        major, referenced by the Debian release it is installed on.
    """
    stable = {str(r["name"]): r for r in chrome["result"]["releases"]}
    maintained = {name for name, r in stable.items() if r.get("isMaintained")}
    on_extended = set(extended) - maintained
    supported = maintained | on_extended
    named = ", ".join(
        f"{name} (extended stable)" if name in on_extended else name for name in sorted(supported)
    )
    shipped = _shipped(pool_listing, debian)
    findings = []
    for arch in ("amd64", "arm64"):
        major = shipped.get(arch)
        ended = _support_end(major, stable, left or {})
        if major in supported or (ended and (today - ended).days < _ENGINE_GRACE_DAYS):
            continue
        ships = f"ships {major}" if major else "ships no chromium"
        since = f", out of Chrome's support since {ended.isoformat()}" if ended else ""
        detail = f"Debian {debian} security {ships}{since}; Chrome supports {named}"
        findings.append(Finding("browser-engine", f"chromium {arch}", detail, f"debian {debian}"))
    return findings


# --------------------------------------------------------------------------- the scan


@dataclass
class Report:
    """Everything one run found, and how much it read."""

    findings: list[Finding]
    coverage: list[Coverage]
    without_repository: list[str]
    #: Packages whose metadata names a repository GitHub does not serve (404).
    gone_repository: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """Whether every source answered for everything it was asked."""
        return all(not cover.unread for cover in self.coverage)

    @property
    def unreadable(self) -> set[str]:
        """The packages whose own advisories cannot be read: no repository, or one gone."""
        return {*self.without_repository, *self.gone_repository}


def _registries(
    inv: Inventory, get: Get, findings: list[Finding], coverage: list[Coverage]
) -> tuple[dict[str, dict[str, dict[str, set[str]]]], list[str]]:
    repos: dict[str, dict[str, dict[str, set[str]]]] = {}
    without: set[str] = set()
    sources: tuple[tuple[str, dict[str, set[str]], str, UrlOf, FactsOf, str], ...] = (
        ("pip", inv.python, "PyPI releases", _pypi_url, pypi_facts, "pypi-yanked"),
        ("npm", inv.npm, "npm releases", _npm_url, npm_facts, "npm-deprecated"),
    )
    for ecosystem, locked, label, url_of, facts_of, kind in sources:
        cover = Coverage(label)
        pairs = sorted((name, version) for name, versions in locked.items() for version in versions)
        answers = _parallel(lambda pair: facts_of(_json(get, url_of(*pair))), pairs)
        for (name, version), (facts, error) in zip(pairs, answers, strict=True):
            cover.count(f"{name}@{version}", error)
            if facts is None:
                continue
            repo, flag = facts
            if flag:
                findings.append(Finding(kind, f"{ecosystem}:{name}@{version}", _quoted(flag)))
            if repo:
                repos.setdefault(repo.lower(), {}).setdefault(ecosystem, {}).setdefault(
                    name, set()
                ).add(version)
            else:
                without.add(f"{ecosystem}:{name}")
        coverage.append(cover)
    return repos, sorted(without)


def _advisories(
    repos: Mapping[str, dict[str, dict[str, set[str]]]], get: Get, token: str | None
) -> tuple[list[Finding], Coverage, list[str]]:
    findings: list[Finding] = []
    cover = Coverage("repository advisories")
    gone: list[str] = []
    headers = _github_headers(token)
    names = sorted(repos)
    answers = _parallel(lambda r: _repository_advisories(r, get, headers), names, _GITHUB_WORKERS)
    for repo, (listing, failure) in zip(names, answers, strict=True):
        cover.count(repo, failure)
        if failure is not None:
            continue
        if listing is None:  # the repository is gone: nothing of its own can be read
            gone += [f"{e}:{n}" for e, locked in repos[repo].items() for n in locked]
            continue
        for ecosystem, locked in repos[repo].items():
            findings += advisory_findings(ecosystem, locked, listing)
    return findings, cover, gone


def _end_of_life(
    lines: Iterable[Line], get: Get, today: date, products: dict[str, Any]
) -> tuple[list[Finding], Coverage]:
    findings: list[Finding] = []
    cover = Coverage("end-of-life lines")
    for line in lines:
        try:
            if line.product not in products:
                url = f"https://endoflife.date/api/v1/products/{line.product}/"
                products[line.product] = _json(get, url)
            finding = eol_finding(line, products[line.product], today)
        except Exception as failure:  # noqa: BLE001 - named in the report
            cover.count(f"{line.product} {line.cycle}", f"{type(failure).__name__}: {failure}")
            continue
        cover.count(f"{line.product} {line.cycle}", None)
        findings += [finding] if finding else []
    return findings, cover


def _model_registries(inv: Inventory, today: date) -> tuple[list[Finding], Coverage]:
    cover = Coverage("vendored model registries")
    cover.count(_REGISTRY_SNAPSHOT, None)
    finding = registry_snapshot_finding(inv.registries_fetched_on, today)
    return [finding] if finding else [], cover


def _images(inv: Inventory, get: Get) -> tuple[list[Finding], Coverage]:
    findings: list[Finding] = []
    cover = Coverage("images")
    refs = sorted(inv.images)
    answers = _parallel(
        lambda ref: image_findings(ref, get, require_arm64=ref in inv.production_images),
        refs,
    )
    for ref, (found, failure) in zip(refs, answers, strict=True):
        cover.count(ref, failure)
        findings += found or []
    return findings, cover


def _browser_engine(
    inv: Inventory, get: Get, products: Mapping[str, Any], today: date
) -> tuple[list[Finding], Coverage]:
    cover = Coverage("browser engine")
    findings: list[Finding] = []
    if not inv.browser_bases:
        # « 0 of 0 read » is a complete run: an install the reader does not
        # recognise would pass for no engine at all.
        cover.count("chromium", "no image this watch reads installs it")
        return findings, cover
    # Each engine is judged on the release of the image that installs it
    # (`chromium_bases`), never on another image's.
    for codename in inv.browser_bases:
        label = f"chromium on {codename}"
        try:
            debian = products.get("debian") or _json(
                get, "https://endoflife.date/api/v1/products/debian/"
            )
            release = next(
                (
                    r["name"]
                    for r in debian["result"]["releases"]
                    if str(r.get("codename", "")).lower() == codename
                ),
                None,
            )
            if release is None:
                raise LookupError(f"endoflife.date lists no Debian release {codename}")
            chrome = _json(get, "https://endoflife.date/api/v1/products/chrome/")
            pools = "".join(_text(get, pool) for pool in _DEBIAN_POOLS)
            channel = _json(get, _CHROME_EXTENDED)
            found = browser_findings(
                chrome,
                pools,
                release,
                today,
                extended_majors(channel, today),
                extended_left(channel),
            )
        except Exception as failure:  # noqa: BLE001 - named in the report
            cover.count(label, f"{type(failure).__name__}: {failure}")
            continue
        cover.count(label, None)
        findings += found
    return findings, cover


def _text(get: Get, url: str) -> str:
    answer = get(url, {})
    if answer.status != 200:
        raise LookupError(f"HTTP {answer.status}")
    return answer.body.decode("utf-8", "replace")


def scan(
    inv: Inventory,
    get: Get,
    today: date,
    token: str | None,
    acceptances: Iterable[Mapping[str, Any]],
) -> Report:
    """Read every source for what the inventory pins and mutes.

    The acceptances are read too: an advisory accepted from the global database
    alone is found nowhere else, so it is verified where it was published.
    """
    findings: list[Finding] = []
    coverage: list[Coverage] = []
    repos, without = _registries(inv, get, findings, coverage)
    found, cover, gone = _advisories(repos, get, token)
    findings += found
    coverage.append(cover)
    dismissed, alerts = dismissed_advisories(inv.repository, get, token)
    coverage.append(alerts)
    found, cover = declared_findings(inv, acceptances, findings, get, token, dismissed)
    findings += found
    coverage.append(cover)
    found, cover = open_code_scanning_alerts(inv.repository, get, token)
    findings += found
    coverage.append(cover)
    products: dict[str, Any] = {}
    for found, cover in (
        _end_of_life(inv.lines, get, today, products),
        _images(inv, get),
        _browser_engine(inv, get, products, today),
        _model_registries(inv, today),
    ):
        findings += found
        coverage.append(cover)
    located = {_located(finding, inv.origins) for finding in findings}
    return Report(sorted(located), coverage, sorted(set(without)), sorted(set(gone)))


#: The findings that name a package version: each says which files hold it.
_LOCATED_KINDS = frozenset({"advisory", "pypi-yanked", "npm-deprecated"})


def _subject_key(subject: str) -> str:
    """``pip:Pillow@13.0.0`` -> ``pip:pillow@13.0.0``: the name as the inventory keys it."""
    ecosystem, _, package = subject.partition(":")
    name, at, version = package.rpartition("@")
    if not (at and name and ecosystem in _JUDGED_ECOSYSTEMS):
        return subject
    return f"{ecosystem}:{_canonical(ecosystem, name)}@{version}"


def _located(finding: Finding, origins: Mapping[str, frozenset[str]]) -> Finding:
    """A package finding with the files that hold its version: its key moves with them."""
    places = origins.get(_subject_key(finding.subject))
    if finding.kind not in _LOCATED_KINDS or not places:
        return finding
    return replace(finding, where=", ".join(sorted(places)))


# --------------------------------------------------------------------------- judgement


@dataclass
class Verdict:
    """The findings against the written acceptances."""

    accepted: list[tuple[Finding, dict[str, Any]]] = field(default_factory=list)
    unaccepted: list[Finding] = field(default_factory=list)
    expired: list[dict[str, Any]] = field(default_factory=list)
    stale: list[dict[str, Any]] = field(default_factory=list)
    #: Still valid, but their review date is close: announced, never a failure.
    due_soon: list[dict[str, Any]] = field(default_factory=list)
    #: Matched nothing in a run that did not read everything: kept, never « to delete ».
    unjudged: list[dict[str, Any]] = field(default_factory=list)
    #: Matched nothing, and the repository that would say why cannot be read: kept.
    unverifiable: list[dict[str, Any]] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        """Nothing left to decide."""
        return not (self.unaccepted or self.expired or self.stale)


def judge(
    findings: Iterable[Finding],
    acceptances: Iterable[dict[str, Any]],
    today: date,
    *,
    complete: bool = True,
    unreadable: Iterable[str] = (),
) -> Verdict:
    """Each finding is accepted, or to decide; each acceptance is current and used.

    An exception that mutes nothing (``UNUSED``) is outside ``KINDS``: nothing
    written accepts it, and an entry that tries is itself reported unused.

    An acceptance no finding matched is to delete only when the run read
    everything: its finding may sit behind the source that did not answer, and
    doubt never removes. The cold review of 2026-11-24 measured the contrary —
    one advisory unread, its acceptance filed under « delete them ». The same
    holds, in a complete run, for an advisory accepted from a repository GitHub
    no longer serves: nothing can say it went. Whatever the read, an acceptance
    past its review date asks for a decision (the second cold review found one
    hidden among the « not judged »).

    Args:
        findings: What the run found.
        acceptances: The entries of ``dependency_watch_accepted.json``.
        today: The day of the run; a review date is the last day it holds.
        complete: Whether every source answered (``Report.complete``).
        unreadable: The packages whose own advisories cannot be read
            (``Report.unreadable``).

    Returns:
        The verdict.
    """
    by_key = {
        (a["kind"], a["subject"], a.get("ref", ""), a.get("where", "")): a for a in acceptances
    }
    verdict = Verdict()
    used: set[tuple[str, str, str, str]] = set()
    for finding in findings:
        key = (finding.kind, finding.subject, finding.ref, finding.where)
        acceptance = by_key.get(key) if finding.kind in KINDS else None
        if acceptance is None:
            verdict.unaccepted.append(finding)
            continue
        used.add(key)
        review = date.fromisoformat(acceptance["review_by"])
        if review < today:
            verdict.expired.append(acceptance)
        else:
            verdict.accepted.append((finding, acceptance))
            if (review - today).days <= _REVIEW_NOTICE_DAYS and acceptance not in verdict.due_soon:
                verdict.due_soon.append(acceptance)
    blind = {_canonical_package(package) for package in unreadable}
    for key, acceptance in by_key.items():
        if key not in used:
            _file_unmatched(verdict, acceptance, today, complete=complete, blind=blind)
    verdict.due_soon.sort(key=lambda a: (a["review_by"], a["kind"], a["subject"], a.get("ref", "")))
    return verdict


def _package_of(subject: str) -> str:
    """``pip:foo@1.0.0`` -> ``pip:foo``; an npm scope keeps its own ``@``."""
    head, at, _ = subject.rpartition("@")
    return _canonical_package(head if at and head and not head.endswith(":") else subject)


def _canonical_package(package: str) -> str:
    """``pip:Pillow`` -> ``pip:pillow``: one spelling, whoever wrote it."""
    ecosystem, colon, name = package.partition(":")
    if not colon or ecosystem not in _JUDGED_ECOSYSTEMS:
        return package
    return f"{ecosystem}:{_canonical(ecosystem, name)}"


def _file_unmatched(
    verdict: Verdict,
    acceptance: dict[str, Any],
    today: date,
    *,
    complete: bool,
    blind: set[str],
) -> None:
    """File an acceptance no finding matched: deleted only when its absence is proven."""
    unverifiable = acceptance["kind"] == "advisory" and _package_of(acceptance["subject"]) in blind
    if complete and not unverifiable:
        verdict.stale.append(acceptance)
    elif date.fromisoformat(acceptance["review_by"]) < today:
        verdict.expired.append(acceptance)
    elif not complete:  # the nearer cause: another run may read it
        verdict.unjudged.append(acceptance)
    else:
        verdict.unverifiable.append(acceptance)


# --------------------------------------------------------------------------- report


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_coverage(coverage: Iterable[Coverage]) -> str:
    """One line per source: how much of it was read."""
    return "\n".join(f"- {c.label}: {c.read} of {c.total} read" for c in coverage)


def _section(title: str, lines: list[str], head: tuple[str, ...] = ()) -> list[str]:
    """One titled block of the report, absent when it has nothing to say."""
    return ["", title, *head, *lines] if lines else []


def _named(acceptances: Iterable[Mapping[str, Any]], *, dated: bool = False) -> list[str]:
    """One line per acceptance, with its review date when the block is about dates."""
    return [
        f"- {a['kind']} {_located_in(a['subject'], a.get('where', ''))} {a.get('ref', '')}"
        + (f": {a['review_by']}" if dated else "")
        for a in acceptances
    ]


def _located_in(subject: str, where: str) -> str:
    """A subject, with the files that hold it when it is a package version."""
    return f"{subject} (in {where})" if where else subject


def _unreadable_packages(report: Report) -> list[str]:
    """The folded list of the packages no repository answers for, by reason."""
    lines = [
        f"{label}: {', '.join(packages)}"
        for label, packages in (
            ("No GitHub repository", report.without_repository),
            ("A repository GitHub does not serve", report.gone_repository),
        )
        if packages
    ]
    return [*lines, "", "</details>"] if lines else []


def render(report: Report, verdict: Verdict, today: date) -> str:
    """The Markdown report (the weekly issue's body)."""
    unread = [f"{cover.label} — {item}" for cover in report.coverage for item in cover.unread]
    to_decide = len(verdict.unaccepted) + len(verdict.expired) + len(verdict.stale)
    state = "nothing to decide" if verdict.clean else f"{to_decide} to decide"
    decide = [
        f"| {f.kind} | {_cell(_located_in(f.subject, f.where))} | {_cell(f.ref)} | {_cell(f.detail)} |"
        for f in verdict.unaccepted
    ]
    accepted = [
        f"| {f.kind} | {_cell(_located_in(f.subject, f.where))} {_cell(f.ref)} | {a['review_by']} "
        f"| {_cell(a['reason'])} |"
        for f, a in verdict.accepted
    ]
    parts = [
        f"# Dependency watch — {today.isoformat()}",
        "",
        f"**{state}**, {len(unread)} item(s) not read. Run `task deps:watch` to reproduce; "
        "accept a finding in `scripts/audit/dependency_watch_accepted.json` (reason, owner, "
        "review date) or fix it.",
        "",
        "## Read",
        render_coverage(report.coverage),
        f"- {len(report.without_repository)} package(s) publish no GitHub repository, "
        f"{len(report.gone_repository)} name one GitHub does not serve: their own advisories "
        "cannot be read.",
        *_section(
            "## To decide",
            decide,
            ("| Kind | Subject | Reference | Detail |", "|---|---|---|---|"),
        ),
        *_section("## Acceptances past their review date", _named(verdict.expired, dated=True)),
        *_section("## Acceptances that match nothing (delete them)", _named(verdict.stale)),
        *_section(
            "## Acceptances not judged: the read was partial (keep them)",
            _named(verdict.unjudged),
        ),
        *_section(
            "## Acceptances not judged: their repository cannot be read (keep them)",
            _named(verdict.unverifiable),
        ),
        *_section(
            f"## Reviews due within {_REVIEW_NOTICE_DAYS} days",
            _named(verdict.due_soon, dated=True),
        ),
        *_section("## Not read", [f"- {_cell(item)}" for item in unread]),
        *_section(
            "## Accepted",
            accepted,
            ("| Kind | Subject | Review by | Reason |", "|---|---|---|---|"),
        ),
        *_section(
            "<details><summary>Packages whose own advisories cannot be read</summary>",
            _unreadable_packages(report),
            ("",),
        ),
    ]
    return "\n".join(parts) + "\n"


def _github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:
        found = subprocess.run(  # noqa: S603, S607 - the GitHub CLI, when installed
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    return found.stdout.strip() or None


def main(argv: list[str] | None = None) -> int:
    """Run the watch; 1 when anything is left to decide or was not read."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--report", type=Path, help="also write the Markdown report here")
    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):  # a Windows console is not UTF-8
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    today = datetime.now(UTC).date()
    acceptances = json.loads(ACCEPTED.read_text(encoding="utf-8"))
    report = scan(inventory(ROOT), http_get, today, _github_token(), acceptances)
    verdict = judge(
        report.findings,
        acceptances,
        today,
        complete=report.complete,
        unreadable=report.unreadable,
    )
    text = render(report, verdict, today)
    print(text)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    return 0 if verdict.clean and report.complete else 1


if __name__ == "__main__":
    sys.exit(main())
