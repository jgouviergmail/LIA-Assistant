"""The dependency watch reads what the gates cannot see, and says what it did not read.

Dependency programme, lot 4 (ADR-331). ``scripts/audit/dependency_watch.py``
reads what the pull-request gates never consult — the repository-level
advisories of every locked package (the review found twenty that GitHub's
global database, hence pip-audit, pnpm audit and Dependabot, did not carry),
end-of-life dates, registry facts, the browser engine's support, the age of
the vendored model registries and what the repository itself mutes (ignored
advisories, peer rules, held updates, dismissed alerts) — and holds every
finding to a written, dated acceptance.

Every test here runs on answers recorded from the real services (trimmed to
the fields read), never on the network: a network answer must never turn a
pull request red (ADR-112).
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
SCRIPT = REPO_ROOT / "scripts" / "audit" / "dependency_watch.py"
_MODULE_NAME = "_lia_dependency_watch"

TODAY = date(2026, 10, 2)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


watch = _load()


class FakeWeb:
    """Recorded answers by URL; an unrecorded URL is a test error, not a silent miss."""

    def __init__(self, answers: Mapping[str, Any]) -> None:
        self.answers = dict(answers)
        self.asked: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str]) -> Any:
        self.asked.append((url, dict(headers)))
        # A registry answers the same URL differently once a token is presented.
        authorized = url + "#authorized"
        answer = self.answers[
            (authorized if "Authorization" in headers and authorized in self.answers else url)
        ]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, watch.Answer):
            return answer
        return watch.Answer(200, json.dumps(answer).encode(), {})


# --------------------------------------------------------------------------- range reader

# The repository advisories of the review that matched a locked version only
# because their range is open-ended (« every version from X on ») while the
# patched field says where the fix landed — recorded from GitHub on 2026-10-02.
OPEN_ENDED_BUT_PATCHED = [
    ("aiohttp", "3.14.3", ">=3.10.6", "3.10.11"),
    ("aiohttp", "3.14.3", ">1.0.5", "3.9.2"),
    ("cbor2", "5.9.0", ">5.5.1", "5.6.2"),
    ("cryptography", "50.0.0", ">= 44.0.0", "50.0.0"),
    ("cryptography", "50.0.0", ">=0.5", "48.0.1"),
    ("cryptography", "50.0.0", ">=45.0.0", ">=46.0.7"),
    ("cryptography", "50.0.0", ">3.1", "3.3.2+"),
    ("pyjwt", "2.15.1", ">= 1.5.0", "2.4.0"),
    ("pyopenssl", "26.4.0", ">=22.0.0", ">=26.0.0"),
    ("starlette", "1.3.1", ">=0.13.5", "0.27.0"),
    ("tqdm", "4.67.3", ">= 4.4.0", "4.66.3"),
]

# Real hits of the same scan, and their release.
BOUNDED = [
    ("multidict", "6.7.1", ">= 6.7.0, <= 6.9.0", "6.9.1", True),
    ("multidict", "6.9.1", ">= 6.7.0, <= 6.9.0", "6.9.1", False),
    ("maxminddb", "3.1.1", "< 3.2.0", "3.2.0", True),
    ("mcp", "2.0.0", ">= 2.0.0a1, < 2.2.0", "2.2.0", True),
    ("@capacitor/android", "8.5.0", ">= 8.5.0, < 8.5.1", "8.5.1", True),
    ("@capacitor/android", "8.5.2", ">= 8.5.0, < 8.5.1", "8.5.1", False),
    ("@bufbuild/protobuf", "1.10.1", "<= 2.16.0", "2.16.0", True),
]


@pytest.mark.parametrize(("package", "locked", "vulnerable", "patched"), OPEN_ENDED_BUT_PATCHED)
def test_an_open_range_the_lock_is_past_is_no_hit(
    package: str, locked: str, vulnerable: str, patched: str
) -> None:
    assert not watch.range_contains(vulnerable, locked, patched), package


@pytest.mark.parametrize(("package", "locked", "vulnerable", "patched", "hit"), BOUNDED)
def test_a_bounded_range_is_read_as_written(
    package: str, locked: str, vulnerable: str, patched: str, hit: bool
) -> None:
    assert watch.range_contains(vulnerable, locked, patched) is hit, package


def test_an_open_range_with_no_fix_and_an_unreadable_range_are_kept() -> None:
    assert watch.range_contains(">= 1.0", "2.0.0", None)
    # Kept for a person to read rather than dropped by a parser that did not understand.
    assert watch.range_contains("all versions before the rewrite", "2.0.0", None)
    # vercel/next.js GHSA-cjq9-62q9-8jv4, verbatim: the fix is « 16.3.? ».
    assert watch.range_contains(">= 16.0.0 < 16.3.?", "16.3.8", "16.3.?")


# The shapes maintainers write by hand, recorded from the first real run of the
# watch (2026-10-02): a wildcard, a « + », an alternative, an npm prerelease, and
# one fix per release line.
HAND_WRITTEN = [
    ("@eslint/plugin-kit", "0.4.1", "*", "0.2.3", False),
    ("@eslint/plugin-kit", "0.2.2", "*", "0.2.3", True),
    ("mermaid", "11.16.1", "8+", "9.1.2", False),
    ("mermaid", "9.0.0", "8+", "9.1.2", True),
    ("glob", "13.0.6", ">=10.2.0 <10.5.0 || 11.0.x", "10.5.0, 11.1.0, 12.0.0", False),
    ("glob", "11.0.3", ">=10.2.0 <10.5.0 || 11.0.x", "10.5.0, 11.1.0, 12.0.0", True),
    ("glob", "10.3.0", ">=10.2.0 <10.5.0 || 11.0.x", "10.5.0, 11.1.0, 12.0.0", True),
    (
        "next",
        "16.3.8",
        ">=14.3.0-canary.77, >=15, >=16",
        "v16.0.7, v15.5.7, v15.4.8, 15.6.0-canary.58, 16.1.0-canary.12",
        False,
    ),
    (
        "next",
        "15.5.6",
        ">=14.3.0-canary.77, >=15, >=16",
        "v16.0.7, v15.5.7, v15.4.8, 15.6.0-canary.58, 16.1.0-canary.12",
        True,
    ),
]


def test_a_fix_not_yet_released_is_read_on_its_own_line() -> None:
    # vercel/next.js GHSA-4jqv-mc3x-m676, verbatim: one entry per release line,
    # each fix a placeholder. The 15.x entry is past for 16.3.8; the 16.x one is not.
    assert watch.range_contains(">= 15.0.0", "16.3.8", "15.5.?") is False
    assert watch.range_contains(">= 16.0.0", "16.3.8", "16.3.?") is True
    assert watch.range_contains(">= 15.0.0", "15.5.2", "15.5.?") is True
    assert watch.range_contains(">= 16.0.0 < 16.3.?", "16.4.0", "16.3.?") is False


def test_one_advisory_names_a_locked_version_once() -> None:
    advisory = {
        "ghsa_id": "GHSA-4jqv-mc3x-m676",
        "state": "published",
        "severity": "medium",
        "summary": "Cache poisoning",
        "vulnerabilities": [
            {
                "package": {"ecosystem": "npm", "name": "next"},
                "vulnerable_version_range": ">= 16.0.0",
                "patched_versions": "16.3.?",
            },
            {
                "package": {"ecosystem": "npm", "name": "next"},
                "vulnerable_version_range": ">= 16.1.0",
                "patched_versions": None,
            },
        ],
    }

    findings = watch.advisory_findings("npm", {"next": {"16.3.8"}}, [advisory])

    assert [(f.subject, f.ref) for f in findings] == [("npm:next@16.3.8", "GHSA-4jqv-mc3x-m676")]


def test_a_local_build_is_read_as_its_public_release() -> None:
    # The wake-word toolbox locks torch from the PyTorch CPU index: PyPI knows
    # 2.14.1, not 2.14.1+cpu, and an advisory's range speaks of the public release.
    assert watch._pypi_url("torch", "2.14.1+cpu") == "https://pypi.org/pypi/torch/2.14.1/json"
    assert watch.range_contains("< 2.14.1", "2.14.1+cpu", "2.14.1") is False
    assert watch.range_contains("<= 2.14.1", "2.14.1+cpu", None) is True


@pytest.mark.parametrize(("package", "locked", "vulnerable", "patched", "hit"), HAND_WRITTEN)
def test_a_hand_written_range_is_read_the_way_its_author_meant_it(
    package: str, locked: str, vulnerable: str, patched: str, hit: bool
) -> None:
    assert watch.range_contains(vulnerable, locked, patched) is hit, package


# --------------------------------------------------------------------------- registries


@pytest.mark.parametrize(
    ("locked", "vulnerable", "hit"),
    [
        # The lockfile of 2026-11-24 holds resolve@2.0.0-next.7: before its release.
        ("2.0.0-next.7", "< 2.0.0", True),
        ("2.0.0-next.7", ">= 2.0.0, < 3.0.0", False),
        # npm's « -0 » is a prerelease; PEP 440 reads the same text as a POST-release.
        ("1.2.3-0", "< 1.2.3", True),
        ("15.0.0-canary.77", ">= 15.0.0-canary.0, < 15.0.0-canary.80", True),
        ("15.0.0-canary.81", ">= 15.0.0-canary.0, < 15.0.0-canary.80", False),
        ("15.0.0-rc.1", "< 15.0.0", True),
        ("15.0.0", "< 15.0.0-rc.1", False),
        ("15.0.0-beta.2", ">= 15.0.0-alpha.1, < 15.0.0-rc.0", True),
    ],
)
def test_an_npm_prerelease_comes_before_its_release(
    locked: str, vulnerable: str, hit: bool
) -> None:
    """Read as its release, ``2.0.0-next.7`` was outside ``< 2.0.0``: a hit lost in silence.

    The reader now also decides « this ignore mutes nothing, remove it »: a
    version it misreads removes an exception that still applies.
    """
    assert watch.range_contains(vulnerable, locked, None) is hit


PYPI_MULTIDICT = {  # https://pypi.org/pypi/multidict/6.9.1/json, trimmed
    "info": {
        "name": "multidict",
        "version": "6.9.1",
        "project_urls": {
            "CI: GitHub": "https://github.com/aio-libs/multidict/actions",
            "Code of Conduct": "https://github.com/aio-libs/.github/blob/master/CODE_OF_CONDUCT.md",
            "Homepage": "https://github.com/aio-libs/multidict",
        },
        "home_page": "https://github.com/aio-libs/multidict",
        "yanked": False,
        "yanked_reason": None,
    }
}
NPM_PROTOBUF = {  # https://registry.npmjs.org/@bufbuild%2fprotobuf/1.10.1, trimmed
    "name": "@bufbuild/protobuf",
    "version": "1.10.1",
    "repository": {
        "url": "git+https://github.com/bufbuild/protobuf-es.git",
        "type": "git",
        "directory": "packages/protobuf",
    },
    "deprecated": None,
}
NPM_KATEX_DEPRECATED = {  # https://registry.npmjs.org/katex/0.18.11, trimmed
    "name": "katex",
    "version": "0.18.11",
    "repository": {"url": "git+https://github.com/KaTeX/KaTeX.git", "type": "git"},
    "deprecated": "Accidentally published with breaking changes. Use 0.19.0 instead.",
}


def test_a_repository_is_read_from_the_registry_metadata() -> None:
    assert watch.pypi_facts(PYPI_MULTIDICT) == ("aio-libs/multidict", None)
    assert watch.npm_facts(NPM_PROTOBUF) == ("bufbuild/protobuf-es", None)
    # npm's shorthand forms, and links that are not a project's repository.
    assert watch.github_repo("github:owner/name") == "owner/name"
    assert watch.github_repo("owner/name") == "owner/name"
    assert watch.github_repo("https://github.com/sponsors/someone") is None
    assert watch.github_repo("https://github.com/aio-libs/.github") is None
    assert watch.github_repo("https://gitlab.com/owner/name") is None


def test_a_yanked_or_deprecated_release_is_a_finding() -> None:
    yanked = {
        "info": {
            **PYPI_MULTIDICT["info"],
            "yanked": True,
            "yanked_reason": "broken wheel",
        }
    }

    assert watch.pypi_facts(yanked) == ("aio-libs/multidict", "broken wheel")
    assert watch.npm_facts(NPM_KATEX_DEPRECATED) == (
        "KaTeX/KaTeX",
        "Accidentally published with breaking changes. Use 0.19.0 instead.",
    )


# --------------------------------------------------------------------------- lockfiles

PNPM_LOCK = """lockfileVersion: '9.0'

importers:

  .:
    devDependencies:
      next:
        specifier: 16.3.8
        version: 16.3.8

packages:

  '@bufbuild/protobuf@1.10.1':
    resolution: {integrity: sha512-x}

  katex@0.18.9:
    resolution: {integrity: sha512-y}

  vite@8.1.5:
    resolution: {integrity: sha512-z}

snapshots:

  vite@8.1.5(@types/node@24.0.0):
    dependencies: {}
"""

E2E_LOCK = {
    "packages": {
        "": {"name": "lia-e2e"},
        "node_modules/@playwright/test": {"version": "1.60.0"},
        "node_modules/a/node_modules/playwright-core": {"version": "1.60.0"},
        "node_modules/linked": {"link": True},
    }
}


def test_the_locks_are_read_the_way_the_package_managers_write_them() -> None:
    assert watch.pnpm_locked(PNPM_LOCK) == {
        "@bufbuild/protobuf": {"1.10.1"},
        "katex": {"0.18.9"},
        "vite": {"8.1.5"},
    }
    assert watch.npm_lock_locked(E2E_LOCK) == {
        "@playwright/test": {"1.60.0"},
        "playwright-core": {"1.60.0"},
    }


# --------------------------------------------------------------------------- advisories

ADVISORIES_MULTIDICT = [  # GET /repos/aio-libs/multidict/security-advisories, trimmed
    {
        "ghsa_id": "GHSA-54p9-h82j-f925",
        "cve_id": None,
        "state": "published",
        "withdrawn_at": None,
        "severity": "medium",
        "summary": "Hash collision in the C implementation",
        "vulnerabilities": [
            {
                "package": {"ecosystem": "pip", "name": "multidict"},
                "vulnerable_version_range": ">= 6.7.0, <= 6.9.0",
                "patched_versions": "6.9.1",
            }
        ],
    },
    {  # withdrawn advisories never count
        "ghsa_id": "GHSA-0000-0000-0000",
        "state": "published",
        "withdrawn_at": "2026-01-01T00:00:00Z",
        "severity": "high",
        "summary": "withdrawn",
        "vulnerabilities": [
            {
                "package": {"ecosystem": "pip", "name": "multidict"},
                "vulnerable_version_range": "< 99",
                "patched_versions": None,
            }
        ],
    },
]


def test_an_advisory_names_the_locked_versions_it_contains() -> None:
    locked = {"multidict": {"6.7.1", "6.9.1"}}

    findings = watch.advisory_findings("pip", locked, ADVISORIES_MULTIDICT)

    assert [(f.kind, f.subject, f.ref) for f in findings] == [
        ("advisory", "pip:multidict@6.7.1", "GHSA-54p9-h82j-f925")
    ]


# --------------------------------------------------------------------------- end of life


def test_a_listing_that_breaks_after_its_first_page_is_unread_never_gone() -> None:
    """A 404 on page two discarded page one and filed the repository as gone."""
    first = "https://api.github.com/repos/aio-libs/multidict/security-advisories?per_page=100"
    second = first + "&page=2"
    link = {"Link": f'<{second}>; rel="next"'}
    broken = FakeWeb(
        {
            first: watch.Answer(200, json.dumps(ADVISORIES_MULTIDICT).encode(), link),
            second: watch.Answer(404, b"{}", {}),
        }
    )

    with pytest.raises(LookupError, match="HTTP 404"):
        watch._github_listing(first, broken, {})
    # On the first page, 404 is the repository's own answer: it is gone.
    assert watch._github_listing(first, FakeWeb({first: watch.Answer(404, b"{}", {})}), {}) is None


GRAFANA_EOL = {  # https://endoflife.date/api/v1/products/grafana/, trimmed
    "result": {
        "releases": [
            {"name": "13.2", "eolFrom": "2027-05-18", "isEol": False},
            {"name": "11.3", "eolFrom": "2025-07-22", "isEol": True},
        ]
    }
}
DEBIAN_EOL = {
    "result": {
        "releases": [
            {
                "name": "13",
                "codename": "Trixie",
                "eolFrom": "2030-06-30",
                "isEol": False,
            },
            {
                "name": "11",
                "codename": "Bullseye",
                "eolFrom": "2026-08-31",
                "isEol": True,
            },
        ]
    }
}


def test_an_end_of_life_line_is_a_finding_and_an_unknown_cycle_is_unread() -> None:
    old = watch.Line("grafana", "11.3", "docker-compose.prod.yml")
    current = watch.Line("grafana", "13.2", "docker-compose.prod.yml")
    debian = watch.Line("debian", "trixie", "apps/api/Dockerfile.prod")

    assert watch.eol_finding(old, GRAFANA_EOL, TODAY) == watch.Finding(
        "end-of-life",
        "grafana 11.3",
        "end of life since 2025-07-22 (docker-compose.prod.yml)",
    )
    assert watch.eol_finding(current, GRAFANA_EOL, TODAY) is None
    assert watch.eol_finding(debian, DEBIAN_EOL, TODAY) is None  # a codename reads as its cycle
    with pytest.raises(LookupError):
        watch.eol_finding(watch.Line("grafana", "99.9", "x"), GRAFANA_EOL, TODAY)


# --------------------------------------------------------------------------- the model registries

_MONTH_OLD = TODAY - timedelta(days=30)
_TOO_OLD = TODAY - timedelta(days=31)
_SNAPSHOT = "apps/api/src/infrastructure/llm/catalogue/snapshot.json"


def test_the_vendored_model_registries_are_refreshed_within_a_month() -> None:
    """Nothing refreshes them: the catalogue read a snapshot 123 days old before a person saw it."""
    assert watch.registry_snapshot_finding(_MONTH_OLD, TODAY) is None

    finding = watch.registry_snapshot_finding(_TOO_OLD, TODAY)

    assert finding is not None
    assert (finding.kind, finding.subject, finding.ref) == (
        "registry-snapshot",
        _SNAPSHOT,
        "fetched 2026-09-01",
    )
    assert "31 days" in finding.detail


def test_a_late_refresh_names_the_commands_that_make_it() -> None:
    """Every task it names exists: the person who reads the issue has nothing to look up."""
    finding = watch.registry_snapshot_finding(_TOO_OLD, TODAY)
    named = re.findall(r"`task ([\w:]+)`", finding.detail)

    tasks = yaml.safe_load((REPO_ROOT / "Taskfile.yml").read_text(encoding="utf-8"))["tasks"]
    assert named == ["llm:catalogue:fetch", "llm:catalogue:sync", "llm:catalogue:correct"]
    assert set(named) <= set(tasks)


def test_a_postponed_refresh_is_postponed_for_the_snapshot_it_names() -> None:
    """Accepted in writing like every finding, never for the next snapshot that ages."""
    late = watch.registry_snapshot_finding(_TOO_OLD, TODAY)
    postponed = {**_acceptance("registry-snapshot", _SNAPSHOT, late.ref), "review_by": "2026-10-20"}

    assert watch.judge([late], [postponed], TODAY).clean

    next_day = date(2026, 12, 1)
    next_one = watch.registry_snapshot_finding(date(2026, 10, 15), next_day)
    verdict = watch.judge([next_one], [postponed], next_day)
    assert (verdict.unaccepted, verdict.stale) == ([next_one], [postponed])


def test_the_scan_judges_the_age_of_the_vendored_registries() -> None:
    """The wiring: a reader nothing calls reads nothing."""
    web = _engine_web({_ALERTS_URL: []})

    fresh = watch.scan(_served(), web, TODAY, None, [])
    late = watch.scan(_served(registries_fetched_on=_TOO_OLD), web, TODAY, None, [])

    assert fresh.findings == []
    assert [finding.kind for finding in late.findings] == ["registry-snapshot"]
    assert "vendored model registries: 1 of 1 read" in watch.render_coverage(late.coverage)


def test_the_inventory_reads_the_day_the_registries_were_fetched(tmp_path: Path) -> None:
    snapshot = tmp_path / _SNAPSHOT
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text('{"generated_at": "2026-12-24T23:30:00-02:00"}', encoding="utf-8")
    assert watch.registries_fetched_on(tmp_path) == date(2026, 12, 25)  # the day in UTC

    snapshot.write_text('{"litellm": {}}', encoding="utf-8")
    with pytest.raises(LookupError, match="no longer says when it was fetched"):
        watch.registries_fetched_on(tmp_path)


# --------------------------------------------------------------------------- images

_HUB_TOKEN = (
    "https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/redis:pull"
)
_CHALLENGE = {
    "WWW-Authenticate": 'Bearer realm="https://auth.docker.io/token",'
    'service="registry.docker.io",scope="repository:library/redis:pull"'
}


def _index(*platforms: str) -> dict[str, Any]:
    return {
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [
            {"platform": {"os": p.split("/")[0], "architecture": p.split("/")[1]}}
            for p in platforms
        ],
    }


def test_an_image_gone_or_without_arm64_is_a_finding() -> None:
    manifest = "https://registry-1.docker.io/v2/library/redis/manifests/7.4-alpine"
    web = FakeWeb(
        {
            manifest: watch.Answer(401, b"", _CHALLENGE),
            _HUB_TOKEN: {"token": "anonymous"},
        }
    )

    web.answers[manifest + "#authorized"] = _index("linux/amd64", "linux/arm64")
    assert watch.image_findings("redis:7.4-alpine", web) == []
    assert web.asked[-1][1]["Authorization"] == "Bearer anonymous"

    web.answers[manifest + "#authorized"] = _index("linux/amd64")
    assert watch.image_findings("redis:7.4-alpine", web) == [
        watch.Finding("image-no-arm64", "redis:7.4-alpine", "platforms: linux/amd64")
    ]

    web.answers[manifest + "#authorized"] = watch.Answer(404, b"", {})
    assert watch.image_findings("redis:7.4-alpine", web) == [
        watch.Finding("image-missing", "redis:7.4-alpine", "the registry answers 404")
    ]


def test_a_registry_that_gives_no_token_is_unread_never_a_missing_image() -> None:
    manifest = "https://registry-1.docker.io/v2/library/redis/manifests/7.4-alpine"
    web = FakeWeb({manifest: watch.Answer(401, b"", _CHALLENGE), _HUB_TOKEN: {}})

    with pytest.raises(LookupError):
        watch.image_findings("redis:7.4-alpine", web)


def test_github_request_starts_are_spaced_and_idle_time_is_not_recharged() -> None:
    now = [10.0]
    waits: list[float] = []

    def sleep(delay: float) -> None:
        waits.append(delay)
        now[0] += delay

    pacer = watch.RequestPacer(1.0, lambda: now[0], sleep)
    pacer.wait()
    pacer.wait()
    now[0] += 5.0
    pacer.wait()
    pacer.wait()

    assert waits == [1.0, 1.0]
    assert now[0] == 17.0


def test_http_retry_is_paced_only_on_github(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    from unittest.mock import MagicMock

    pacer = MagicMock()
    response = MagicMock()
    response.__enter__.return_value = response
    response.status = 200
    response.read.return_value = b"{}"
    response.headers = {}
    monkeypatch.setattr(watch, "_GITHUB_PACER", pacer)
    opener = MagicMock()
    monkeypatch.setattr(watch.urllib.request, "build_opener", MagicMock(return_value=opener))

    for error in (
        urllib.error.URLError("network"),
        ConnectionResetError("connection closed"),
    ):
        pacer.reset_mock()
        opener.open = MagicMock(side_effect=[error, response, error, response])
        assert (
            watch.http_get("https://api.github.com/repos/a/b/security-advisories", {}).status == 200
        )
        assert pacer.wait.call_count == 2
        assert watch.http_get("https://pypi.org/pypi/example/json", {}).status == 200
        assert pacer.wait.call_count == 2
        opener.open = MagicMock(side_effect=[error, error])
        with pytest.raises(type(error)):
            watch.http_get("https://pypi.org/pypi/example/json", {})
        assert opener.open.call_count == 2


@pytest.mark.parametrize("same_origin", [True, False])
def test_a_credential_follows_only_a_redirect_on_the_same_origin(
    same_origin: bool,
) -> None:
    """GitHub's token and a registry's token are sent to the host asked, never to a
    origin a redirect names (a registry sends its blobs to a CDN). A moved
    GitHub repository keeps its authenticated quota on its canonical path."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen: dict[str, str | None] = {}
    target_url = ""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
            seen[self.path] = self.headers.get("Authorization")
            if self.path == "/first":
                self.send_response(302)
                self.send_header("Location", target_url)
                self.end_headers()
                return
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    target = server if same_origin else HTTPServer(("127.0.0.1", 0), Handler)
    target_url = f"http://127.0.0.1:{target.server_port}/second"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    target_thread = None
    if target is not server:
        target_thread = threading.Thread(target=target.serve_forever, daemon=True)
        target_thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/first"
        answer = watch.http_get(url, {"Authorization": "Bearer secret", "Accept": "x"})
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        if target_thread is not None:
            target.shutdown()
            target.server_close()
            target_thread.join()

    assert answer.status == 200
    assert seen == {
        "/first": "Bearer secret",
        "/second": "Bearer secret" if same_origin else None,
    }


@pytest.mark.parametrize(
    ("destination", "keeps_authorization"),
    [
        ("https://api.github.com/repos/canonical/repo", True),
        ("https://api.github.com:443/repos/canonical/repo", True),
        ("https://api.github.com:444/repos/canonical/repo", False),
        ("http://api.github.com/repos/canonical/repo", False),
        ("https://cdn.example/repos/canonical/repo", False),
    ],
)
def test_redirect_credential_boundary_includes_scheme_host_and_port(
    destination: str, keeps_authorization: bool
) -> None:
    from io import BytesIO

    request = watch.urllib.request.Request("https://api.github.com/repos/old/repo")
    request.add_unredirected_header("Authorization", "Bearer test-only")
    redirected = watch.OriginRedirectHandler().redirect_request(
        request, BytesIO(), 301, "Moved", watch.HTTPMessage(), destination
    )
    assert redirected is not None
    assert redirected.get_header("Authorization") == (
        "Bearer test-only" if keeps_authorization else None
    )


def test_an_image_reference_names_its_registry() -> None:
    assert watch.split_image("redis:7.4-alpine") == (
        "registry-1.docker.io",
        "library/redis",
        "7.4-alpine",
    )
    assert watch.split_image("grafana/grafana:11.3.0") == (
        "registry-1.docker.io",
        "grafana/grafana",
        "11.3.0",
    )
    assert watch.split_image("gcr.io/cadvisor/cadvisor:v0.49.1") == (
        "gcr.io",
        "cadvisor/cadvisor",
        "v0.49.1",
    )
    assert watch.split_image("ironsh/iron-proxy:0.49.0@sha256:" + "a" * 64) == (
        "registry-1.docker.io",
        "ironsh/iron-proxy",
        "sha256:" + "a" * 64,
    )


# --------------------------------------------------------------------------- browser

CHROME_EOL = {  # https://endoflife.date/api/v1/products/chrome/, trimmed
    "result": {
        "releases": [
            {"name": "154", "eolFrom": "2026-10-06", "isMaintained": True},
            {"name": "153", "eolFrom": "2026-09-22", "isMaintained": False},
            {"name": "152", "eolFrom": "2026-09-08", "isMaintained": False},
        ]
    }
}
POOL = """<a href="chromium_154.0.8037.92-1~deb13u1_amd64.deb">x</a>
<a href="chromium_152.0.7977.83-1~deb13u1_arm64.deb">x</a>
<a href="chromium_154.0.8037.92-1~deb12u1_arm64.deb">x</a>"""


def test_the_browser_engine_is_judged_against_chrome_support() -> None:
    findings = watch.browser_findings(CHROME_EOL, POOL, "13", TODAY)

    assert findings == [
        watch.Finding(
            "browser-engine",
            "chromium arm64",
            "Debian 13 security ships 152, out of Chrome's support since 2026-09-08; "
            "Chrome supports 154",
            "debian 13",
        )
    ]
    current = POOL.replace("152.0.7977.83", "154.0.8037.92")
    assert watch.browser_findings(CHROME_EOL, current, "13", TODAY) == []


def test_one_engine_per_debian_release_is_one_decision_each() -> None:
    """Two images on two releases are two engines: one acceptance never covers both."""
    on_13 = watch.browser_findings(CHROME_EOL, POOL, "13", TODAY)
    on_12 = watch.browser_findings(CHROME_EOL, POOL.replace("154.0", "151.0"), "12", TODAY)

    assert ("browser-engine", "chromium arm64", "debian 13") in _keys(on_13)
    assert ("browser-engine", "chromium arm64", "debian 12") in _keys(on_12)
    assert not set(_keys(on_13)) & set(_keys(on_12))


def test_the_browser_engine_has_the_days_debian_takes_to_follow_chrome() -> None:
    # Chrome ships a major every two weeks and Debian's security archive follows
    # within days: a major out of support for less than the grace is no finding.
    lagging = POOL.replace("152.0.7977.83", "153.0.8010.12")

    assert watch.browser_findings(CHROME_EOL, lagging, "13", date(2026, 9, 30)) == []
    assert watch.browser_findings(CHROME_EOL, lagging, "13", date(2026, 10, 10)) != []


# The two shapes of the repository on 2026-11-23: the API image installs Debian's
# chromium on trixie, the wake-word toolbox installs none on bookworm. The watch
# judged the engine on the FIRST Debian line of the inventory — the toolbox's.
_API_DOCKERFILE = (
    "FROM python:3.14.7-slim-trixie@sha256:aa AS builder\n"
    "RUN pip install uv\n"
    "FROM python:3.14.7-slim-trixie@sha256:aa\n"
    "RUN apt-get update \\\n"
    "    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends chromium \\\n"
    "    && rm -rf /var/lib/apt/lists/*\n"
)
_TOOLBOX_DOCKERFILE = (
    "FROM python:3.12-slim-bookworm@sha256:bb\n"
    "RUN apt-get update \\\n"
    "    && apt-get install -y --no-install-recommends build-essential ffmpeg libsndfile1\n"
)


def test_the_engine_belongs_to_the_image_that_installs_it() -> None:
    assert watch.chromium_bases(_API_DOCKERFILE) == {"trixie"}
    assert watch.chromium_bases(_TOOLBOX_DOCKERFILE) == set()
    # A stage built on another stage is read through to the image it starts from.
    staged = (
        "FROM python:3.14.7-slim-trixie@sha256:aa AS base\n"
        "FROM base AS runtime\n"
        "RUN apt-get install -y chromium\n"
    )
    assert watch.chromium_bases(staged) == {"trixie"}


def test_an_engine_installed_on_a_base_nobody_can_name_is_refused() -> None:
    with pytest.raises(LookupError, match="chromium"):
        watch.chromium_bases("FROM ubuntu:24.04\nRUN apt-get install -y chromium\n")


@pytest.mark.parametrize(
    "install",
    [
        "apt-get install -y chromium",
        "apt-get -y install chromium",
        "apt-get -y --no-install-recommends install chromium",
        "apt install -y --no-install-recommends chromium",
        "apt-get install -y ca-certificates \\\n    chromium",
    ],
)
def test_the_engine_is_found_however_its_install_is_spelled(install: str) -> None:
    dockerfile = f"FROM python:3.14.7-slim-trixie@sha256:aa\nRUN {install}\n"

    assert watch.chromium_bases(dockerfile) == {"trixie"}


def test_an_engine_no_image_installs_is_unread_never_absent() -> None:
    """« 0 of 0 read » is a complete run: an install the reader misses would pass for none."""
    findings, cover = watch._browser_engine(_inventory(), FakeWeb({}), {}, TODAY)

    assert findings == []
    assert (cover.read, cover.total) == (0, 1)
    assert cover.unread == ["chromium: no image this watch reads installs it"]


def test_the_engine_is_judged_on_the_release_its_image_is_built_on() -> None:
    debian = {
        "result": {
            "releases": [
                {"name": "13", "codename": "Trixie"},
                {"name": "12", "codename": "Bookworm"},
            ]
        }
    }
    pools = "\n".join(
        f'<a href="chromium_{version}-1~deb{release}u1_{arch}.deb">x</a>'
        for release, version in (("13", "154.0.8037.92"), ("12", "152.0.7977.83"))
        for arch in ("amd64", "arm64")
    )
    web = FakeWeb(
        {
            "https://endoflife.date/api/v1/products/debian/": debian,
            "https://endoflife.date/api/v1/products/chrome/": CHROME_EOL,
            _EXTENDED_URL: [],
            "https://deb.debian.org/debian-security/pool/updates/main/c/chromium/": watch.Answer(
                200, pools.encode(), {}
            ),
            "https://deb.debian.org/debian/pool/main/c/chromium/": watch.Answer(200, b"", {}),
        }
    )
    inventory = _inventory(
        lines=[
            watch.Line("debian", "bookworm", "scripts/wake-word/Dockerfile"),
            watch.Line("debian", "trixie", "apps/api/Dockerfile.prod"),
        ],
        browser_bases=["trixie"],
    )

    findings, cover = watch._browser_engine(inventory, web, {}, TODAY)

    # Debian 12 ships an unsupported 152 here, and it is nobody's engine.
    assert findings == []
    assert (cover.read, cover.total, cover.unread) == (1, 1, [])


_EXTENDED_URL = (
    "https://chromiumdash.appspot.com/fetch_releases?channel=Extended&platform=Windows&num=20"
)
# The three answers of 2026-11-23, trimmed. Milestone 156 left the stable channel
# on 2026-11-03 and kept receiving security builds on the Extended Stable one;
# Debian 13 shipped 156.0.8078.108 that very day, and the watch, reading
# endoflife.date alone, called the engine twenty days out of support.
CHROME_EXTENDED = [
    {
        "channel": "Extended",
        "milestone": 156,
        "platform": "Windows",
        "time": 1794933796270,
        "version": "156.0.8078.108",
    },
    {
        "channel": "Extended",
        "milestone": 156,
        "platform": "Windows",
        "time": 1794426760634,
        "version": "156.0.8078.100",
    },
]
CHROME_EOL_NOVEMBER = {
    "result": {
        "releases": [
            {"name": "158", "eolFrom": "2026-12-01", "isMaintained": True},
            {"name": "157", "eolFrom": "2026-11-17", "isMaintained": False},
            {"name": "156", "eolFrom": "2026-11-03", "isMaintained": False},
        ]
    }
}
POOL_NOVEMBER = """<a href="chromium_156.0.8078.108-1~deb13u1_amd64.deb">x</a>
<a href="chromium_156.0.8078.108-1~deb13u1_arm64.deb">x</a>"""
_NOVEMBER = date(2026, 11, 23)


def test_a_major_on_the_extended_stable_channel_is_still_supported() -> None:
    extended = watch.extended_majors(CHROME_EXTENDED, _NOVEMBER)

    assert extended == {"156"}
    assert (
        watch.browser_findings(CHROME_EOL_NOVEMBER, POOL_NOVEMBER, "13", _NOVEMBER, extended) == []
    )
    # Read on the stable channel alone, the same engine is twenty days out of support.
    stable_only = watch.browser_findings(CHROME_EOL_NOVEMBER, POOL_NOVEMBER, "13", _NOVEMBER)
    assert [finding.subject for finding in stable_only] == [
        "chromium amd64",
        "chromium arm64",
    ]


def test_the_supported_majors_say_which_channel_holds_them() -> None:
    older = POOL_NOVEMBER.replace("156.0.8078.108", "155.0.8040.10")

    findings = watch.browser_findings(CHROME_EOL_NOVEMBER, older, "13", _NOVEMBER, {"156"})

    assert findings[0].detail == (
        "Debian 13 security ships 155; Chrome supports 156 (extended stable), 158"
    )


def test_an_extended_channel_that_stopped_publishing_supports_nothing() -> None:
    assert watch.extended_majors(CHROME_EXTENDED, date(2027, 1, 15)) == set()
    assert watch.extended_majors([], _NOVEMBER) == set()


def _at_noon(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, 12, tzinfo=UTC).timestamp() * 1000)


# The shape chromiumdash answered on 2026-11-24 for the last twenty Extended
# builds, one milestone later: the channel ships every fourth milestone, and
# keeps building the one it leaves for a few days (152 until 2026-10-15, eight
# days after 156's first build).
CHROME_EXTENDED_MOVED = [
    {"channel": "Extended", "milestone": 160, "time": _at_noon(date(2026, 12, 16))},
    {"channel": "Extended", "milestone": 156, "time": _at_noon(date(2026, 12, 10))},
    {"channel": "Extended", "milestone": 160, "time": _at_noon(date(2026, 12, 9))},
    {"channel": "Extended", "milestone": 156, "time": _at_noon(date(2026, 12, 3))},
]
CHROME_EOL_DECEMBER = {
    "result": {
        "releases": [
            {"name": "160", "eolFrom": "2026-12-29", "isMaintained": True},
            {"name": "159", "eolFrom": "2026-12-15", "isMaintained": False},
            {"name": "156", "eolFrom": "2026-11-03", "isMaintained": False},
        ]
    }
}


def test_a_major_the_extended_channel_left_keeps_debian_s_days_from_that_day() -> None:
    """Its last day of support is the channel's last build of it, not the stable one's.

    Dated from the stable channel, a major left by Extended Stable was « out of
    support » for weeks the very next day: no day for Debian to follow, and a
    date six weeks wrong in the report.
    """
    left = watch.extended_left(CHROME_EXTENDED_MOVED)

    def findings_on(day: date) -> list[Any]:
        extended = watch.extended_majors(CHROME_EXTENDED_MOVED, day)
        found: list[Any] = watch.browser_findings(
            CHROME_EOL_DECEMBER, POOL_NOVEMBER, "13", day, extended, left
        )
        return found

    assert left == {"156": date(2026, 12, 10)}
    assert findings_on(date(2026, 12, 20)) == []
    late = findings_on(date(2026, 12, 30))
    assert [finding.subject for finding in late] == ["chromium amd64", "chromium arm64"]
    assert "ships 156, out of Chrome's support since 2026-12-10" in late[0].detail


def test_the_channel_s_newest_major_is_never_one_it_left() -> None:
    assert watch.extended_left(CHROME_EXTENDED) == {}
    assert watch.extended_left([]) == {}


# --------------------------------------------------------------------------- acceptances


def test_every_finding_is_accepted_in_writing_and_every_acceptance_is_dated() -> None:
    findings = [
        watch.Finding(
            "end-of-life",
            "eslint 9",
            "end of life since 2026-08-06 (apps/web/package.json)",
        ),
        watch.Finding("advisory", "npm:x@1.0.0", "high: …", "GHSA-aaaa-bbbb-cccc"),
        watch.Finding("image-missing", "minio/minio:latest", "the registry answers 401"),
    ]
    acceptances = [
        {
            "kind": "end-of-life",
            "subject": "eslint 9",
            "reason": "r",
            "owner": "o",
            "review_by": "2026-12-31",
        },
        {
            "kind": "advisory",
            "subject": "npm:x@1.0.0",
            "ref": "GHSA-aaaa-bbbb-cccc",
            "reason": "r",
            "owner": "o",
            "review_by": "2026-09-30",
        },
        {
            "kind": "advisory",
            "subject": "npm:gone@0.1.0",
            "ref": "GHSA-x",
            "reason": "r",
            "owner": "o",
            "review_by": "2027-01-01",
        },
    ]

    verdict = watch.judge(findings, acceptances, TODAY)

    assert [f.subject for f in verdict.unaccepted] == ["minio/minio:latest"]
    assert [a["subject"] for a in verdict.expired] == ["npm:x@1.0.0"]
    assert [a["subject"] for a in verdict.stale] == ["npm:gone@0.1.0"]
    assert [f.subject for f, _ in verdict.accepted] == ["eslint 9"]
    assert not verdict.clean


def test_a_source_that_does_not_answer_is_named_never_silent() -> None:
    coverage = watch.Coverage("npm releases")
    coverage.count("katex@0.18.9", None)
    coverage.count("vite@8.1.5", "TimeoutError")

    assert (coverage.read, coverage.total) == (1, 2)
    assert coverage.unread == ["vite@8.1.5: TimeoutError"]
    assert "npm releases: 1 of 2 read" in watch.render_coverage([coverage])


def test_an_acceptance_nothing_matched_in_a_partial_read_is_kept_not_deleted() -> None:
    """Doubt never removes: its finding may sit behind the source that did not answer.

    The advisory database answered 503 for an accepted advisory, and the report
    filed its acceptance under « match nothing (delete them) » — measured by the
    cold review of 2026-11-24. A rate-limited run said it of every one.
    """
    acceptance = _acceptance("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59")
    coverage = watch.Coverage("muted and accepted advisories")
    coverage.count("GHSA-379c-qx7v-6h59", "LookupError: HTTP 503")
    report = watch.Report([], [coverage], [])

    verdict = watch.judge(report.findings, [acceptance], TODAY, complete=report.complete)
    text = watch.render(report, verdict, TODAY)

    assert not report.complete
    assert (verdict.stale, verdict.unjudged) == ([], [acceptance])
    assert "delete them" not in text
    assert "## Acceptances not judged: the read was partial (keep them)" in text
    assert "- advisory pip:datasets@3.6.0 GHSA-379c-qx7v-6h59" in text
    assert "**nothing to decide**, 1 item(s) not read" in text


def test_an_acceptance_nothing_matched_in_a_complete_read_is_to_delete() -> None:
    acceptance = _acceptance("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59")
    coverage = watch.Coverage("muted and accepted advisories")
    coverage.count("GHSA-379c-qx7v-6h59", None)
    report = watch.Report([], [coverage], [])

    verdict = watch.judge(report.findings, [acceptance], TODAY, complete=report.complete)

    assert report.complete
    assert (verdict.stale, verdict.unjudged) == ([acceptance], [])
    assert "(delete them)" in watch.render(report, verdict, TODAY)
    assert not verdict.clean


def test_a_review_date_is_the_last_day_its_acceptance_holds() -> None:
    finding = watch.Finding("end-of-life", "eslint 9", "end of life since 2026-08-06")

    def reviewed_by(day: str) -> Any:
        acceptance = {**_acceptance("end-of-life", "eslint 9"), "review_by": day}
        return watch.judge([finding], [acceptance], TODAY)

    assert reviewed_by("2026-10-02").expired == []  # TODAY itself: still holds
    assert reviewed_by("2026-10-02").clean
    assert reviewed_by("2026-10-01").expired != []
    assert not reviewed_by("2026-10-01").clean
    # Fourteen days ahead it is announced; a day further, not yet.
    assert reviewed_by("2026-10-16").due_soon != []
    assert reviewed_by("2026-10-17").due_soon == []


# --------------------------------------------------------------------------- what the repository mutes

_GLOBAL = "https://api.github.com/advisories/"
_IGNORED = "pnpm.auditConfig.ignoreGhsas"
_PEER_RULES = "pnpm.peerDependencyRules.allowedVersions"

# GET https://api.github.com/advisories/<id>, trimmed — recorded 2026-11-23. The
# first two sat in `pnpm.auditConfig.ignoreGhsas` that day and muted nothing: one
# withdrawn a month earlier, the other corrected to a range the lockfile had left.
# The weekly watch had been green a week before, because it did not read the list.
GLOBAL_BRACES = {
    "ghsa_id": "GHSA-vfj7-8cjw-p6xm",
    "severity": "high",
    "summary": (
        "Withdrawn Advisory: braces vulnerable to stack-exhaustion denial of service "
        "through deeply nested patterns"
    ),
    "withdrawn_at": "2026-10-23T12:53:02Z",
    "vulnerabilities": [
        {
            "package": {"ecosystem": "npm", "name": "braces"},
            "vulnerable_version_range": "<= 3.0.3",
            "first_patched_version": None,
        }
    ],
}
GLOBAL_MINIMATCH = {
    "ghsa_id": "GHSA-g3hv-75wg-m249",
    "severity": "medium",
    "summary": "minimatch has potential denial of service via globparts amplification",
    "withdrawn_at": None,
    "vulnerabilities": [
        {
            "package": {"ecosystem": "npm", "name": "minimatch"},
            "vulnerable_version_range": ">= 7.0.0, < 11.0.1",
            "first_patched_version": "11.0.1",
        }
    ],
}
# Carried by the global catalogue alone: no repository source reports it.
GLOBAL_PILLOW = {
    "ghsa_id": "GHSA-22hg-r758-rrw9",
    "severity": "high",
    "summary": "Pillow: Infinite loop in MIC n_frames when the embedded TIFF",
    "withdrawn_at": None,
    "vulnerabilities": [
        {
            "package": {"ecosystem": "pip", "name": "Pillow"},
            "vulnerable_version_range": ">= 7.2.0, < 13.0.0",
            "first_patched_version": "13.0.0",
        }
    ],
}
#: What `pnpm-lock.yaml` held on 2026-11-23 for the two ignored advisories.
_PNPM = {"braces": {"3.0.3"}, "minimatch": {"3.1.5", "11.0.8"}}


def _keys(findings: Any) -> list[tuple[str, str, str]]:
    return sorted((f.kind, f.subject, f.ref) for f in findings)


def _acceptance(kind: str, subject: str, ref: str = "") -> dict[str, str]:
    return {
        "kind": kind,
        "subject": subject,
        "ref": ref,
        "reason": "r",
        "owner": "o",
        "review_by": "2027-01-01",
    }


def _inventory(**fields: Any) -> Any:
    base: dict[str, Any] = {
        "python": {},
        "npm": {},
        "images": {},
        "production_images": set(),
        "lines": [],
        "declared": watch.Declared((), {}, {}),
        "browser_bases": [],
        "repository": None,
        "registries_fetched_on": TODAY,
    }
    return watch.Inventory(**{**base, **fields})


@pytest.mark.parametrize(
    ("record", "why"),
    [
        (GLOBAL_BRACES, "withdrawn on 2026-10-23"),
        (
            GLOBAL_MINIMATCH,
            "no version of pnpm-lock.yaml is inside `>= 7.0.0, < 11.0.1`",
        ),
        (None, "unknown to the advisory database"),
    ],
)
def test_an_ignored_advisory_that_mutes_nothing_is_to_remove(
    record: dict[str, Any] | None, why: str
) -> None:
    finding = watch.unused_ignore("GHSA-vfj7-8cjw-p6xm", record, _PNPM)

    assert finding is not None
    assert (finding.kind, finding.subject, finding.ref) == (
        watch.UNUSED,
        _IGNORED,
        "GHSA-vfj7-8cjw-p6xm",
    )
    assert why in finding.detail


def test_an_ignored_advisory_that_still_names_a_locked_version_stays() -> None:
    pinned_back = {"minimatch": {"3.1.5", "10.2.4"}}

    assert watch.unused_ignore("GHSA-g3hv-75wg-m249", GLOBAL_MINIMATCH, pinned_back) is None


def test_a_global_advisory_names_the_locked_versions_it_holds() -> None:
    locked = {
        "npm": {"minimatch": {"3.1.5", "10.2.4", "11.0.8"}, "braces": {"3.0.3"}},
        "pip": {"pillow": {"12.3.0", "13.0.0"}},
    }

    assert _keys(watch.global_advisory_findings(GLOBAL_MINIMATCH, locked)) == [
        ("advisory", "npm:minimatch@10.2.4", "GHSA-g3hv-75wg-m249")
    ]
    # The catalogue writes « Pillow », the lockfile « pillow »: one package.
    assert _keys(watch.global_advisory_findings(GLOBAL_PILLOW, locked)) == [
        ("advisory", "pip:pillow@12.3.0", "GHSA-22hg-r758-rrw9")
    ]
    assert watch.global_advisory_findings(GLOBAL_BRACES, locked) == []


def test_a_peer_rule_is_a_decision_and_one_naming_no_locked_version_is_to_remove() -> None:
    rules = {
        "eslint-plugin-react@7.37.5>eslint": "^10.0.0",
        "@scope/plugin@1.2.3>eslint": "^10.0.0",
        "eslint-plugin-import@2.32.0>eslint": "^10.0.0",  # the lockfile moved to 2.33.0
        "eslint": "^10.0.0",  # written for no exact version: nothing says when it ends
    }
    pnpm = {
        "eslint-plugin-react": {"7.37.5"},
        "@scope/plugin": {"1.2.3"},
        "eslint-plugin-import": {"2.33.0"},
    }

    assert _keys(watch.peer_rule_findings(rules, pnpm)) == [
        ("peer-rule", "@scope/plugin@1.2.3>eslint", "^10.0.0"),
        ("peer-rule", "eslint-plugin-react@7.37.5>eslint", "^10.0.0"),
        (watch.UNUSED, _PEER_RULES, "eslint"),
        (watch.UNUSED, _PEER_RULES, "eslint-plugin-import@2.32.0>eslint"),
    ]


def test_a_peer_rule_is_accepted_for_the_range_it_allows() -> None:
    """Widened from ``^10.0.0`` to ``*``, it is another decision: the old one no longer covers it."""
    rule = "eslint-plugin-react@7.37.5>eslint"
    pnpm = {"eslint-plugin-react": {"7.37.5"}}
    written = [_acceptance("peer-rule", rule, "^10.0.0")]

    assert watch.undated(watch.Declared((), {rule: "^10.0.0"}, pnpm), written) == []
    assert watch.undated(watch.Declared((), {rule: "*"}, pnpm), written) == [
        f"{_PEER_RULES} {rule} (*): no dated acceptance"
    ]


def test_an_ignore_is_judged_on_the_lockfile_pnpm_audit_reads_alone() -> None:
    """A copy another lockfile holds is a finding of its own: it keeps no ignore alive."""
    web = FakeWeb({_GLOBAL + "GHSA-g3hv-75wg-m249": GLOBAL_MINIMATCH})
    inventory = _inventory(
        npm={"minimatch": {"11.0.8", "10.2.4"}},  # 10.2.4: the e2e suite's own lockfile
        declared=watch.Declared(("GHSA-g3hv-75wg-m249",), {}, {"minimatch": {"11.0.8"}}),
    )

    findings, _ = watch.declared_findings(inventory, [], [], web, None)

    assert _keys(findings) == [
        ("advisory", "npm:minimatch@10.2.4", "GHSA-g3hv-75wg-m249"),
        (watch.UNUSED, _IGNORED, "GHSA-g3hv-75wg-m249"),
    ]


_OSV = "https://api.osv.dev/v1/vulns/"
# Two records of OSV as read on 2026-12-13, trimmed: the first lists the versions it
# names, the second gives a range alone.
OSV_LISTED = {
    "id": "PYSEC-2026-4404",
    "details": "orjson.dumps() can write past its buffer.",
    "affected": [
        {"package": {"ecosystem": "PyPI", "name": "orjson"}, "versions": ["3.12.0", "3.13.0"]}
    ],
}
OSV_RANGED = {
    "id": "PYSEC-2026-4403",
    "details": "orjson.loads() reuses a cached key without comparing it.",
    "affected": [
        {
            "package": {"ecosystem": "PyPI", "name": "orjson"},
            "ranges": [
                {
                    "type": "ECOSYSTEM",
                    "events": [{"introduced": "2.0.10"}, {"last_affected": "3.13.0"}],
                }
            ],
        }
    ],
}


def _audit_ignores(*ids: str, audited: Mapping[str, set[str]]) -> Any:
    return watch.Declared((), {}, {}, audit_ignored=ids, audit_locked=audited)


def test_the_pip_audit_task_says_what_it_skips_and_what_it_reads(tmp_path: Any) -> None:
    api = tmp_path / "apps" / "api"
    api.mkdir(parents=True)
    (api / "requirements.lock.txt").write_text(
        "orjson==3.12.0 \\\n    --hash=sha256:00\n", encoding="utf-8"
    )
    (api / "requirements-dev.lock.txt").write_text("pytest==9.0.3\n", encoding="utf-8")
    command = (
        "pip-audit --desc -r requirements.lock.txt -r requirements-dev.lock.txt "
        "--ignore-vuln PYSEC-2026-4404 --ignore-vuln=PYSEC-2026-4403"
    )
    task = {
        "vars": {"API_DIR": "./apps/api"},
        "tasks": {"security:scan:backend": {"dir": "{{.API_DIR}}", "cmds": [command]}},
    }

    ignored, audited = watch.pip_audit_scope(task, tmp_path)

    assert ignored == ("PYSEC-2026-4403", "PYSEC-2026-4404")
    assert audited == {"orjson": {"3.12.0"}, "pytest": {"9.0.3"}}


@pytest.mark.parametrize(
    "task",
    [
        {"tasks": {}},
        {"tasks": {"security:scan:backend": {"cmds": ["pip-audit --desc"]}}},
    ],
)
def test_a_pip_audit_task_that_is_gone_or_reads_nothing_is_refused(task: Any) -> None:
    with pytest.raises(LookupError):
        watch.pip_audit_scope(task, watch.ROOT)


def test_an_osv_record_names_the_locked_versions_it_lists_or_ranges() -> None:
    python = {"orjson": {"3.12.0", "3.13.1"}}

    assert _keys(watch.osv_advisory_findings(OSV_LISTED, python)) == [
        ("advisory", "pip:orjson@3.12.0", "PYSEC-2026-4404")
    ]
    assert _keys(watch.osv_advisory_findings(OSV_RANGED, python)) == [
        ("advisory", "pip:orjson@3.12.0", "PYSEC-2026-4403")
    ]
    assert watch.osv_advisory_findings({**OSV_RANGED, "withdrawn": "2026-12-20"}, python) == []


def test_what_pip_audit_is_told_to_skip_is_read_at_osv() -> None:
    unknown = "PYSEC-2099-1"
    web = FakeWeb(
        {
            _OSV + "PYSEC-2026-4403": OSV_RANGED,
            _OSV + "PYSEC-2026-4404": OSV_LISTED,
            _OSV + unknown: watch.Answer(404, b"{}", {}),
        }
    )
    inventory = _inventory(
        python={"orjson": {"3.12.0"}},
        declared=_audit_ignores(
            "PYSEC-2026-4403", "PYSEC-2026-4404", unknown, audited={"orjson": {"3.12.0"}}
        ),
    )

    findings, cover = watch.declared_findings(inventory, [], [], web, None)

    assert _keys(findings) == [
        ("advisory", "pip:orjson@3.12.0", "PYSEC-2026-4403"),
        ("advisory", "pip:orjson@3.12.0", "PYSEC-2026-4404"),
        (watch.UNUSED, watch._AUDIT_IGNORED, unknown),
    ]
    assert (cover.total, cover.read) == (3, 3)


def test_a_pip_audit_ignore_is_judged_on_the_lockfiles_pip_audit_reads() -> None:
    """A copy only another lockfile holds is a finding of its own: it keeps no ignore alive."""
    web = FakeWeb({_OSV + "PYSEC-2026-4404": OSV_LISTED})
    inventory = _inventory(
        python={"orjson": {"3.12.0", "3.14.0"}},
        declared=_audit_ignores("PYSEC-2026-4404", audited={"orjson": {"3.14.0"}}),
    )

    findings, _ = watch.declared_findings(inventory, [], [], web, None)

    assert _keys(findings) == [
        ("advisory", "pip:orjson@3.12.0", "PYSEC-2026-4404"),
        (watch.UNUSED, watch._AUDIT_IGNORED, "PYSEC-2026-4404"),
    ]


def test_a_pip_audit_ignore_is_dated_only_by_an_acceptance_the_audited_lockfiles_hold() -> None:
    """The offline half: an ``--ignore-vuln`` is added with its dated acceptance, or refused."""
    declared = _audit_ignores("PYSEC-2026-4404", audited={"orjson": {"3.12.0"}})
    undated = [
        f"{watch._AUDIT_IGNORED} PYSEC-2026-4404: "
        "no dated acceptance names a version the audited lockfiles hold"
    ]
    written_for_nothing = [
        _acceptance("advisory", "pip:orjson@3.11.0", "PYSEC-2026-4404"),  # a version it left
        _acceptance("advisory", "npm:orjson@3.12.0", "PYSEC-2026-4404"),  # not pip's
        _acceptance("peer-rule", "pip:orjson@3.12.0", "PYSEC-2026-4404"),  # not an advisory
    ]

    assert watch.undated(declared, []) == undated
    assert watch.undated(declared, written_for_nothing) == undated
    assert (
        watch.undated(declared, [_acceptance("advisory", "pip:ORJSON@3.12.0", "PYSEC-2026-4404")])
        == []
    )


def test_an_unread_osv_record_is_named_never_taken_for_a_mute_of_nothing() -> None:
    web = FakeWeb({_OSV + "PYSEC-2026-4404": watch.Answer(503, b"", {})})
    inventory = _inventory(
        declared=_audit_ignores("PYSEC-2026-4404", audited={"orjson": {"3.12.0"}})
    )

    findings, cover = watch.declared_findings(inventory, [], [], web, None)

    assert findings == []
    assert (cover.total, cover.read) == (1, 0)
    assert cover.unread == ["PYSEC-2026-4404: LookupError: HTTP 503"]


def test_what_the_repository_mutes_is_read_at_the_global_database() -> None:
    unknown = "GHSA-0000-0000-0000"
    web = FakeWeb(
        {
            _GLOBAL + "GHSA-vfj7-8cjw-p6xm": GLOBAL_BRACES,
            _GLOBAL + "GHSA-g3hv-75wg-m249": GLOBAL_MINIMATCH,
            _GLOBAL + unknown: watch.Answer(404, b"{}", {}),
            _GLOBAL + "GHSA-22hg-r758-rrw9": GLOBAL_PILLOW,
        }
    )
    inventory = _inventory(
        python={"pillow": {"12.3.0", "13.0.0"}, "multidict": {"6.7.1"}},
        npm=_PNPM,
        declared=watch.Declared(("GHSA-vfj7-8cjw-p6xm", "GHSA-g3hv-75wg-m249", unknown), {}, _PNPM),
    )
    repository = [
        watch.Finding("advisory", "pip:multidict@6.7.1", "medium: …", "GHSA-54p9-h82j-f925")
    ]
    acceptances = [
        _acceptance("advisory", "pip:multidict@6.7.1", "GHSA-54p9-h82j-f925"),
        _acceptance("advisory", "pip:pillow@12.3.0", "GHSA-22hg-r758-rrw9"),
        _acceptance("end-of-life", "python 3.10"),
    ]

    findings, cover = watch.declared_findings(inventory, acceptances, repository, web, "t0ken")

    assert _keys(findings) == [
        ("advisory", "pip:pillow@12.3.0", "GHSA-22hg-r758-rrw9"),
        (watch.UNUSED, _IGNORED, unknown),
        (watch.UNUSED, _IGNORED, "GHSA-g3hv-75wg-m249"),
        (watch.UNUSED, _IGNORED, "GHSA-vfj7-8cjw-p6xm"),
    ]
    assert (cover.read, cover.total, cover.unread) == (4, 4, [])
    # What a repository source already answered is not asked a second time.
    assert sorted(url for url, _ in web.asked) == sorted(
        _GLOBAL + ghsa
        for ghsa in (
            "GHSA-vfj7-8cjw-p6xm",
            "GHSA-g3hv-75wg-m249",
            unknown,
            "GHSA-22hg-r758-rrw9",
        )
    )
    assert all(headers.get("Authorization") == "Bearer t0ken" for _, headers in web.asked)


def test_an_ignored_advisory_that_still_applies_needs_its_own_dated_acceptance() -> None:
    pinned_back = {"minimatch": {"3.1.5", "10.2.4"}}
    web = FakeWeb({_GLOBAL + "GHSA-g3hv-75wg-m249": GLOBAL_MINIMATCH})
    inventory = _inventory(
        npm=pinned_back,
        declared=watch.Declared(("GHSA-g3hv-75wg-m249",), {}, pinned_back),
    )

    findings, _ = watch.declared_findings(inventory, [], [], web, None)

    assert _keys(findings) == [("advisory", "npm:minimatch@10.2.4", "GHSA-g3hv-75wg-m249")]


def test_an_advisory_a_repository_already_reported_is_named_once() -> None:
    pinned_back = {"minimatch": {"10.2.4"}}
    web = FakeWeb({_GLOBAL + "GHSA-g3hv-75wg-m249": GLOBAL_MINIMATCH})
    inventory = _inventory(
        npm=pinned_back,
        declared=watch.Declared(("GHSA-g3hv-75wg-m249",), {}, pinned_back),
    )
    repository = [
        watch.Finding("advisory", "npm:minimatch@10.2.4", "moderate: …", "GHSA-g3hv-75wg-m249")
    ]

    findings, _ = watch.declared_findings(inventory, [], repository, web, None)

    assert findings == []


def test_a_database_that_does_not_answer_removes_nothing() -> None:
    """Doubt never deletes: an unread advisory is named unread, never « to remove »."""
    web = FakeWeb({_GLOBAL + "GHSA-vfj7-8cjw-p6xm": watch.Answer(503, b"", {})})
    inventory = _inventory(declared=watch.Declared(("GHSA-vfj7-8cjw-p6xm",), {}, _PNPM))

    findings, cover = watch.declared_findings(inventory, [], [], web, None)

    assert findings == []
    assert cover.unread == ["GHSA-vfj7-8cjw-p6xm: LookupError: HTTP 503"]


def test_the_scan_includes_what_the_repository_mutes() -> None:
    web = FakeWeb({_GLOBAL + "GHSA-vfj7-8cjw-p6xm": GLOBAL_BRACES})
    inventory = _inventory(declared=watch.Declared(("GHSA-vfj7-8cjw-p6xm",), {}, _PNPM))

    report = watch.scan(inventory, web, TODAY, None, [])

    assert _keys(report.findings) == [(watch.UNUSED, _IGNORED, "GHSA-vfj7-8cjw-p6xm")]
    assert "muted and accepted advisories: 1 of 1 read" in watch.render_coverage(report.coverage)


def test_an_exception_that_mutes_nothing_cannot_be_accepted() -> None:
    finding = watch.Finding(
        watch.UNUSED, _IGNORED, "withdrawn on 2026-10-23", "GHSA-vfj7-8cjw-p6xm"
    )
    acceptance = _acceptance(watch.UNUSED, _IGNORED, "GHSA-vfj7-8cjw-p6xm")

    verdict = watch.judge([finding], [acceptance], TODAY)

    assert verdict.unaccepted == [finding]
    assert verdict.stale == [acceptance]
    assert watch.UNUSED not in watch.KINDS


def test_a_mute_with_no_dated_acceptance_is_named_without_the_network() -> None:
    declared = watch.Declared(
        ("GHSA-g3hv-75wg-m249",),
        {
            "eslint-plugin-react@7.37.5>eslint": "^10.0.0",
            "gone@1.0.0>eslint": "^10.0.0",
        },
        {"eslint-plugin-react": {"7.37.5"}, "minimatch": {"3.1.5", "10.2.4"}},
    )

    assert watch.undated(declared, []) == [
        f"{_IGNORED} GHSA-g3hv-75wg-m249: no dated acceptance names a version of pnpm-lock.yaml",
        f"{_PEER_RULES} eslint-plugin-react@7.37.5>eslint (^10.0.0): no dated acceptance",
        f"{_PEER_RULES} gone@1.0.0>eslint: names no exact version of pnpm-lock.yaml: "
        "remove it from package.json",
    ]
    written = [
        _acceptance("advisory", "npm:minimatch@10.2.4", "GHSA-g3hv-75wg-m249"),
        _acceptance("peer-rule", "eslint-plugin-react@7.37.5>eslint", "^10.0.0"),
    ]
    assert watch.undated(declared, written) == [
        f"{_PEER_RULES} gone@1.0.0>eslint: names no exact version of pnpm-lock.yaml: "
        "remove it from package.json"
    ]


def test_an_ignored_advisory_is_dated_only_by_an_acceptance_the_lockfile_holds() -> None:
    """Any entry carrying its id passed for its date, even one written for nothing locked."""
    declared = watch.Declared(("GHSA-g3hv-75wg-m249",), {}, {"minimatch": {"10.2.4"}})
    written_for_nothing = [
        _acceptance("advisory", "npm:whatever@0.0.1", "GHSA-g3hv-75wg-m249"),
        _acceptance("advisory", "npm:minimatch@9.0.0", "GHSA-g3hv-75wg-m249"),  # a version it left
        _acceptance("advisory", "pip:minimatch@10.2.4", "GHSA-g3hv-75wg-m249"),  # not pnpm's
        _acceptance("peer-rule", "npm:minimatch@10.2.4", "GHSA-g3hv-75wg-m249"),  # not an advisory
    ]

    assert watch.undated(declared, written_for_nothing) == [
        f"{_IGNORED} GHSA-g3hv-75wg-m249: no dated acceptance names a version of pnpm-lock.yaml"
    ]


@pytest.mark.parametrize(
    ("settings", "unread"),
    [
        ({"auditConfig": {"ignoreCves": ["CVE-2026-93687"]}}, "ignoreCves"),
        ({"peerDependencyRules": {"allowAny": ["eslint"]}}, "allowAny"),
    ],
)
def test_a_gate_muted_through_a_setting_nobody_reads_is_refused(
    settings: dict[str, Any], unread: str
) -> None:
    with pytest.raises(LookupError, match=unread):
        watch.declared({"pnpm": settings}, {})


@pytest.mark.parametrize("setting", ["auditConfig", "peerDependencyRules"])
def test_a_mute_written_in_the_workspace_file_is_refused(setting: str) -> None:
    """pnpm reads the same settings in ``pnpm-workspace.yaml``, and that file wins.

    Written there, a mute was neither read nor refused, and pnpm stopped applying
    the ``package.json`` list this watch kept judging.
    """
    workspace = {
        "packages": ["apps/*"],
        setting: {"ignoreGhsas": ["GHSA-vfj7-8cjw-p6xm"]},
    }

    with pytest.raises(LookupError, match=f"pnpm-workspace.yaml sets {setting}"):
        watch.declared({"pnpm": {}}, {}, workspace=workspace)


def test_a_workspace_file_that_mutes_nothing_is_read_past() -> None:
    # The repository's own file on 2026-11-24: its packages and the builds it blocks.
    workspace = {"packages": ["apps/*"], "ignoredBuiltDependencies": ["protobufjs"]}
    manifest = {"pnpm": {"auditConfig": {"ignoreGhsas": ["GHSA-g3hv-75wg-m249"]}}}

    assert watch.declared(manifest, {}, workspace=workspace).ignored == ("GHSA-g3hv-75wg-m249",)


@pytest.mark.parametrize("carrier", ["package.json", "pnpm-workspace.yaml"])
def test_a_package_extension_that_rewrites_a_peer_range_is_refused(
    carrier: str,
) -> None:
    """It allows a peer the publisher does not, with no version and no rule to date."""
    extension = {"packageExtensions": {"eslint-plugin-react@7": {"peerDependencies": {"x": "*"}}}}
    manifest = {"pnpm": extension} if carrier == "package.json" else {}
    workspace = extension if carrier == "pnpm-workspace.yaml" else {}

    with pytest.raises(LookupError, match=f"{re.escape(carrier)}.*packageExtensions"):
        watch.declared(manifest, {}, workspace=workspace)


def test_a_package_extension_that_only_adds_a_dependency_mutes_nothing() -> None:
    manifest = {"pnpm": {"packageExtensions": {"x@1": {"dependencies": {"y": "^1.0.0"}}}}}

    assert watch.declared(manifest, {}).peer_rules == {}


# .github/dependabot.yml on 2026-11-23, trimmed, plus a hold on a package the
# workspace has since dropped. The comment above the ESLint hold still said
# « ESLint 10 crashes the plugin chain » while the workspace ran 10.13.0.
DEPENDABOT = {
    "version": 2,
    "updates": [
        {
            "package-ecosystem": "pip",
            "directory": "/apps/api",
            "open-pull-requests-limit": 0,
        },
        {
            "package-ecosystem": "npm",
            "directory": "/",
            "ignore": [
                {
                    "dependency-name": "typescript",
                    "update-types": ["version-update:semver-major"],
                },
                {
                    "dependency-name": "eslint",
                    "update-types": ["version-update:semver-major"],
                },
                {"dependency-name": "left-pad", "versions": ["2.x"]},
            ],
        },
        {
            "package-ecosystem": "docker-compose",
            "directories": ["/", "/infrastructure/docker"],
        },
    ],
}
#: What the lockfile RESOLVED for the direct dependencies, by Dependabot directory.
_DIRECT = {("npm", "/"): {"typescript": {"6.0.3"}, "eslint": {"10.13.0"}}}
_HOLDS = ".github/dependabot.yml ignore"
_MAJOR = "version-update:semver-major"


def _npm_holds(*entries: dict[str, Any], directory: str = "/") -> dict[str, Any]:
    return {"updates": [{"package-ecosystem": "npm", "directory": directory, "ignore": [*entries]}]}


def test_an_update_dependabot_holds_back_is_a_dated_decision() -> None:
    holds = watch.update_holds(DEPENDABOT, _DIRECT, {("npm", "/"): {"typescript": {"6.0.3"}}})

    assert _keys(watch.hold_findings(holds)) == [
        (watch.UNUSED, _HOLDS, "npm:left-pad versions 2.x"),
        ("update-hold", "npm:eslint@10", _MAJOR),
        ("update-hold", "npm:typescript@6", _MAJOR),
    ]


def test_a_hold_is_written_for_the_major_it_holds_at() -> None:
    """The day the workspace crosses the major, the written reason is about another one."""
    moved = {("npm", "/"): {"typescript": {"6.0.3"}, "eslint": {"11.0.2"}}}

    holds = watch.update_holds(DEPENDABOT, moved, {})

    assert ("update-hold", "npm:eslint@11", _MAJOR) in _keys(watch.hold_findings(holds))


# pnpm-lock.yaml, trimmed: what each importer's direct dependency RESOLVED to. The
# specifier says less — « >=9 <11 » names no major, and its first digits read 9.
PNPM_IMPORTERS = """lockfileVersion: '9.0'

importers:

  .: {}

  apps/web:
    dependencies:
      next:
        specifier: 16.4.5
        version: 16.4.5(@babel/core@7.29.6)(react@19.3.1)
    devDependencies:
      '@types/node':
        specifier: ^24.19.2
        version: 24.19.2
      eslint:
        specifier: '>=9 <11'
        version: 10.13.0(jiti@2.6.1)

packages:

  eslint@9.39.1:
    resolution: {integrity: sha512-x}

  eslint@10.13.0:
    resolution: {integrity: sha512-y}
"""


def test_a_hold_reads_the_major_the_lockfile_resolved_never_the_specifier() -> None:
    direct = {("npm", "/"): watch.pnpm_direct(PNPM_IMPORTERS)}

    assert direct[("npm", "/")] == {
        "next": {"16.4.5"},
        "@types/node": {"24.19.2"},
        "eslint": {"10.13.0"},
    }
    holds = watch.update_holds(_npm_holds({"dependency-name": "eslint"}), direct, {})
    assert [(hold.name, hold.major) for hold in holds] == [("eslint", "10")]


def test_the_direct_dependencies_of_an_npm_lock_are_read_with_what_they_resolved_to() -> None:
    lock = {
        "packages": {
            "": {"devDependencies": {"@playwright/test": "^1.64.0", "absent": "^1.0.0"}},
            "node_modules/@playwright/test": {"version": "1.64.0"},
            "node_modules/playwright-core": {"version": "1.64.0"},
        }
    }

    assert watch.npm_lock_direct(lock) == {"@playwright/test": {"1.64.0"}}


def test_one_package_held_on_two_majors_is_two_decisions() -> None:
    """Two npm directories on two majors: one written reason cannot be about both."""
    entry = {"dependency-name": "typescript", "update-types": [_MAJOR]}
    dependabot = {
        "updates": [
            *_npm_holds(entry)["updates"],
            *_npm_holds(entry, directory="/apps/web/e2e")["updates"],
        ]
    }
    direct = {
        ("npm", "/"): {"typescript": {"6.0.3"}},
        ("npm", "/apps/web/e2e"): {"typescript": {"5.9.3"}},
    }

    holds = watch.update_holds(dependabot, direct, {})

    assert _keys(watch.hold_findings(holds)) == [
        ("update-hold", "npm:typescript@5", _MAJOR),
        ("update-hold", "npm:typescript@6", _MAJOR),
    ]


def test_a_hold_names_everything_it_holds_back() -> None:
    """With update types AND versions, the versions were dropped from what was accepted."""
    dependabot = _npm_holds(
        {
            "dependency-name": "eslint",
            "update-types": [_MAJOR],
            "versions": [">=11", "12.x"],
        },
        {"dependency-name": "typescript"},
    )

    holds = watch.update_holds(dependabot, _DIRECT, {})

    assert _keys(watch.hold_findings(holds)) == [
        ("update-hold", "npm:eslint@10", f"{_MAJOR}; versions >=11, 12.x"),
        ("update-hold", "npm:typescript@6", "every update"),
    ]


def test_a_hold_on_a_dependency_of_a_dependency_is_held_at_what_its_lockfile_holds() -> None:
    """Held at no major, its key never changed when the package crossed one."""
    dependabot = _npm_holds({"dependency-name": "minimatch", "versions": ["12.x"]})
    scopes = {("npm", "/"): {"minimatch": {"3.1.5", "11.0.8"}}}

    holds = watch.update_holds(dependabot, _DIRECT, scopes)

    assert _keys(watch.hold_findings(holds)) == [
        ("update-hold", "npm:minimatch@11", "versions 12.x"),
        ("update-hold", "npm:minimatch@3", "versions 12.x"),
    ]


def test_a_pip_hold_is_read_against_the_python_locks() -> None:
    """Until 2026-11-24 a hold outside npm was « known » whatever it named, and never to remove."""
    dependabot = {
        "updates": [
            {
                "package-ecosystem": "pip",
                "directory": "/apps/api",
                "ignore": [
                    {"dependency-name": "Pillow", "versions": ["14.x"]},
                    {"dependency-name": "left-the-locks"},
                ],
            }
        ]
    }

    holds = watch.update_holds(dependabot, {}, {("pip", "/apps/api"): {"pillow": {"13.0.0"}}})

    assert _keys(watch.hold_findings(holds)) == [
        (watch.UNUSED, _HOLDS, "pip:left-the-locks every update"),
        ("update-hold", "pip:Pillow@13", "versions 14.x"),
    ]


def test_a_hold_in_an_ecosystem_the_watch_cannot_read_is_refused() -> None:
    """Nothing would ever ask whether it still holds anything."""
    dependabot = {
        "updates": [
            {
                "package-ecosystem": "github-actions",
                "directory": "/",
                "ignore": [{"dependency-name": "actions/checkout"}],
            }
        ]
    }

    with pytest.raises(LookupError, match="github-actions"):
        watch.update_holds(dependabot, {}, {})
    # An ecosystem with no hold is read past.
    assert watch.update_holds({"updates": [{"package-ecosystem": "docker"}]}, {}, {}) == ()


def test_a_hold_with_no_dated_acceptance_is_named_without_the_network() -> None:
    holds = watch.update_holds(DEPENDABOT, _DIRECT, {})
    declared = watch.Declared((), {}, {}, holds)

    assert watch.undated(declared, [_acceptance("update-hold", "npm:eslint@10", _MAJOR)]) == [
        f"{_HOLDS} npm:typescript@6 ({_MAJOR}): no dated acceptance",
        f"{_HOLDS} npm:left-pad versions 2.x: names no dependency of the workspace: "
        "remove it from .github/dependabot.yml",
    ]


# GET /repos/<owner>/<repo>/dependabot/alerts?state=dismissed, two of the 46 rows
# of 2026-11-23, trimmed. A dismissed alert never comes back by itself: both sat
# in a prose register whose review date, 2026-10-31, nobody read.
# An alert a triage rule dismissed is a mute as well, and it has a state of its own.
_ALERTS_URL = (
    "https://api.github.com/repos/acme/assistant/dependabot/alerts"
    "?state=dismissed,auto_dismissed&per_page=100"
)
_GPU_LOCK = "scripts/wake-word/requirements-gpu.lock.txt"
ALERTS_DISMISSED = [
    {
        "number": 300,
        "state": "dismissed",
        "dismissed_at": "2026-10-26T22:26:36Z",
        "dismissed_reason": "tolerable_risk",
        "dependency": {
            "package": {"ecosystem": "pip", "name": "Pillow"},
            "manifest_path": "scripts/wake-word/requirements-gpu.lock.txt",
        },
        "security_advisory": {"ghsa_id": "GHSA-22hg-r758-rrw9", "severity": "high"},
    },
    {
        "number": 280,
        "state": "dismissed",
        "dismissed_at": "2026-10-26T22:27:07Z",
        "dismissed_reason": "tolerable_risk",
        "dependency": {
            "package": {"ecosystem": "pip", "name": "datasets"},
            "manifest_path": "scripts/wake-word/requirements-gpu.lock.txt",
        },
        "security_advisory": {"ghsa_id": "GHSA-379c-qx7v-6h59", "severity": "medium"},
    },
]
GLOBAL_DATASETS = {
    "ghsa_id": "GHSA-379c-qx7v-6h59",
    "severity": "medium",
    "summary": "Hugging Face Datasets folder-based builders allow path traversal",
    "withdrawn_at": None,
    "vulnerabilities": [
        {
            "package": {"ecosystem": "pip", "name": "datasets"},
            "vulnerable_version_range": "< 5.0.1",
            "first_patched_version": "5.0.1",
        }
    ],
}


def test_the_alerts_dismissed_on_github_are_read() -> None:
    web = FakeWeb({_ALERTS_URL: ALERTS_DISMISSED})

    dismissed, cover = watch.dismissed_advisories("acme/assistant", web, "t0ken")

    assert dismissed == [
        watch.Dismissal("GHSA-22hg-r758-rrw9", _GPU_LOCK),
        watch.Dismissal("GHSA-379c-qx7v-6h59", _GPU_LOCK),
    ]
    assert (cover.read, cover.total, cover.unread) == (1, 1, [])
    assert web.asked[0][1].get("Authorization") == "Bearer t0ken"


@pytest.mark.parametrize("status", [403, 404])
def test_alerts_the_token_cannot_read_are_named_unread(status: int) -> None:
    """Doubt never passes for « nothing dismissed »."""
    web = FakeWeb({_ALERTS_URL: watch.Answer(status, b"{}", {})})

    dismissed, cover = watch.dismissed_advisories("acme/assistant", web, None)

    assert dismissed == []
    assert cover.unread == [f"acme/assistant: LookupError: HTTP {status}"]


def test_an_alert_of_a_shape_nobody_expected_is_unread_never_a_crash() -> None:
    """The reading sat outside the net: one unexpected row ended the whole scan."""
    web = FakeWeb({_ALERTS_URL: [ALERTS_DISMISSED[0], {"number": 301, "state": "dismissed"}]})

    dismissed, cover = watch.dismissed_advisories("acme/assistant", web, None)

    assert dismissed == []
    assert (cover.read, cover.total) == (0, 1)
    assert cover.unread[0].startswith("acme/assistant: KeyError")


def test_a_repository_nobody_names_has_unread_alerts() -> None:
    dismissed, cover = watch.dismissed_advisories(None, FakeWeb({}), None)

    assert dismissed == []
    assert cover.unread == ["dismissed alerts: no repository is named"]


def test_a_dismissed_alert_is_a_finding_while_the_lock_holds_its_version() -> None:
    web = FakeWeb(
        {
            _GLOBAL + "GHSA-22hg-r758-rrw9": GLOBAL_PILLOW,
            _GLOBAL + "GHSA-379c-qx7v-6h59": GLOBAL_DATASETS,
        }
    )
    # The toolbox took Pillow 13; datasets is still held below its fix.
    inventory = _inventory(python={"pillow": {"13.0.0"}, "datasets": {"3.6.0"}})
    dismissed = [
        watch.Dismissal("GHSA-22hg-r758-rrw9", _GPU_LOCK),
        watch.Dismissal("GHSA-379c-qx7v-6h59", _GPU_LOCK),
    ]

    findings, cover = watch.declared_findings(inventory, [], [], web, None, dismissed)

    assert _keys(findings) == [("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59")]
    assert (cover.read, cover.total) == (2, 2)


def test_an_alert_dismissed_on_a_file_the_watch_does_not_read_is_named_unread() -> None:
    """Judged on the inventory it names nothing locked, and passed for a mute of nothing.

    Measured by the cold review of 2026-11-24: an alert dismissed on a lockfile
    outside the inventory, or on a workflow's action, gave « 2 of 2 read » and a
    clean run.
    """
    elsewhere = watch.Dismissal("GHSA-379c-qx7v-6h59", "tools/other/package-lock.json")
    an_action = watch.Dismissal("GHSA-aaaa-bbbb-cccc", ".github/workflows/ci.yml")

    findings, cover = watch.declared_findings(
        _inventory(), [], [], FakeWeb({}), None, [an_action, elsewhere]
    )

    assert findings == []
    assert (cover.read, cover.total) == (0, 2)
    assert cover.unread == [
        "GHSA-379c-qx7v-6h59 on tools/other/package-lock.json: "
        "dismissed on a file this watch does not read",
        "GHSA-aaaa-bbbb-cccc on .github/workflows/ci.yml: "
        "dismissed on a file this watch does not read",
    ]


# GET /repos/<owner>/<repo>/code-scanning/alerts?state=open, two of the 22 rows of
# 2026-12-03, trimmed: 13 had arrived with the push of 28 November and 9 with that
# day's, and waited for somebody to open the Security tab.
_OPEN_ALERTS_URL = (
    "https://api.github.com/repos/acme/assistant/code-scanning/alerts?state=open&per_page=100"
)
OPEN_ALERTS = [
    {
        "number": 1028,
        "state": "open",
        "rule": {
            "id": "py/polynomial-redos",
            "severity": "warning",
            "security_severity_level": "high",
        },
        "most_recent_instance": {
            "ref": "refs/heads/main",
            "location": {"path": "apps/api/src/core/validators.py", "start_line": 44},
        },
    },
    {
        "number": 1026,
        "state": "open",
        "rule": {
            "id": "js/trivial-conditional",
            "severity": "warning",
            "security_severity_level": None,
        },
        "most_recent_instance": {
            "ref": "refs/heads/main",
            "location": {
                "path": "apps/web/src/components/settings/AdminMCPServersSettings.tsx",
                "start_line": 78,
            },
        },
    },
]
_REDOS = "py/polynomial-redos at apps/api/src/core/validators.py:44"
_DEAD_CONDITION = (
    "js/trivial-conditional at apps/web/src/components/settings/AdminMCPServersSettings.tsx:78"
)


def test_the_code_scanning_alerts_left_open_are_read() -> None:
    web = FakeWeb({_OPEN_ALERTS_URL: OPEN_ALERTS})

    findings, cover = watch.open_code_scanning_alerts("acme/assistant", web, "t0ken")

    assert _keys(findings) == [
        (watch.OPEN_ALERT, _DEAD_CONDITION, "#1026"),
        (watch.OPEN_ALERT, _REDOS, "#1028"),
    ]
    # A security rule says its own severity, any other the rule's level.
    assert {finding.ref: finding.detail.split(":")[0] for finding in findings} == {
        "#1026": "warning",
        "#1028": "high",
    }
    assert (cover.read, cover.total, cover.unread) == (1, 1, [])
    assert web.asked[0][1].get("Authorization") == "Bearer t0ken"


@pytest.mark.parametrize("status", [403, 404])
def test_open_alerts_the_token_cannot_read_are_named_unread(status: int) -> None:
    """Doubt never passes for « nothing open »."""
    web = FakeWeb({_OPEN_ALERTS_URL: watch.Answer(status, b"{}", {})})

    findings, cover = watch.open_code_scanning_alerts("acme/assistant", web, None)

    assert findings == []
    assert cover.unread == [f"acme/assistant: LookupError: HTTP {status}"]


def test_an_open_alert_of_a_shape_nobody_expected_is_unread_never_a_crash() -> None:
    web = FakeWeb({_OPEN_ALERTS_URL: [OPEN_ALERTS[0], {"number": 7, "state": "open"}]})

    findings, cover = watch.open_code_scanning_alerts("acme/assistant", web, None)

    assert findings == []
    assert (cover.read, cover.total) == (0, 1)
    assert cover.unread[0].startswith("acme/assistant: KeyError")


def test_a_repository_nobody_names_has_unread_open_alerts() -> None:
    findings, cover = watch.open_code_scanning_alerts(None, FakeWeb({}), None)

    assert findings == []
    assert cover.unread == ["code-scanning alerts: no repository is named"]


def test_no_written_acceptance_carries_an_open_alert() -> None:
    """It is fixed, or dismissed on GitHub with its reason: the register is no third door."""
    finding = watch.Finding(watch.OPEN_ALERT, _REDOS, "high: fix it", "#1028")
    written = _acceptance(watch.OPEN_ALERT, _REDOS, "#1028")

    verdict = watch.judge([finding], [written], TODAY)

    assert verdict.unaccepted == [finding]
    assert verdict.accepted == []
    assert verdict.stale == [written]
    assert not verdict.clean


def test_an_open_alert_is_told_with_what_to_do_about_it() -> None:
    web = FakeWeb({_OPEN_ALERTS_URL: OPEN_ALERTS[:1]})
    findings, cover = watch.open_code_scanning_alerts("acme/assistant", web, None)
    report = watch.Report(findings, [cover], [])

    text = watch.render(report, watch.judge(findings, [], TODAY), TODAY)

    assert "**1 to decide**, 0 item(s) not read" in text
    assert f"| {watch.OPEN_ALERT} | {_REDOS} | #1028 | high: " in text
    assert "dismiss it on GitHub with its written reason" in text
    assert "- open code-scanning alerts: 1 of 1 read" in text


DEBIAN_TRIXIE = {"result": {"releases": [{"name": "13", "codename": "Trixie"}]}}


def _engine_web(answers: Mapping[str, Any]) -> FakeWeb:
    """The answers a scan needs to judge the engine of a trixie image as supported."""
    pool = '<a href="chromium_154.0.8037.92-1~deb13u1_amd64.deb">x</a>'
    pool += '<a href="chromium_154.0.8037.92-1~deb13u1_arm64.deb">x</a>'
    return FakeWeb(
        {
            "https://endoflife.date/api/v1/products/debian/": DEBIAN_TRIXIE,
            "https://endoflife.date/api/v1/products/chrome/": CHROME_EOL,
            # No code-scanning alert is open, unless a test says otherwise.
            _OPEN_ALERTS_URL: [],
            _EXTENDED_URL: [],
            "https://deb.debian.org/debian-security/pool/updates/main/c/chromium/": watch.Answer(
                200, pool.encode(), {}
            ),
            "https://deb.debian.org/debian/pool/main/c/chromium/": watch.Answer(200, b"", {}),
            **answers,
        }
    )


def _served(**fields: Any) -> Any:
    """An inventory whose every source can be read: a repository, and an engine."""
    return _inventory(repository="acme/assistant", browser_bases=["trixie"], **fields)


def test_the_scan_judges_the_alerts_dismissed_on_github() -> None:
    """The wiring: without it every test of the reading passed, and the scan read nothing."""
    web = _engine_web(
        {
            "https://pypi.org/pypi/datasets/3.6.0/json": {"info": {}},
            _ALERTS_URL: ALERTS_DISMISSED[1:],
            _GLOBAL + "GHSA-379c-qx7v-6h59": GLOBAL_DATASETS,
        }
    )

    report = watch.scan(_served(python={"datasets": {"3.6.0"}}), web, TODAY, None, [])

    assert _keys(report.findings) == [("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59")]
    assert report.complete
    assert "dismissed Dependabot alerts: 1 of 1 read" in watch.render_coverage(report.coverage)


def test_a_scan_whose_alerts_cannot_be_read_is_not_complete() -> None:
    web = _engine_web({_ALERTS_URL: watch.Answer(403, b"{}", {})})

    report = watch.scan(_served(), web, TODAY, None, [])

    assert not report.complete
    assert "dismissed Dependabot alerts: 0 of 1 read" in watch.render_coverage(report.coverage)


def test_the_scan_reads_the_code_scanning_alerts_left_open() -> None:
    """The wiring: a reader nothing calls reads nothing."""
    web = _engine_web({_ALERTS_URL: [], _OPEN_ALERTS_URL: OPEN_ALERTS[:1]})

    report = watch.scan(_served(), web, TODAY, None, [])

    assert _keys(report.findings) == [(watch.OPEN_ALERT, _REDOS, "#1028")]
    assert report.complete
    assert "open code-scanning alerts: 1 of 1 read" in watch.render_coverage(report.coverage)


def test_a_scan_whose_open_alerts_cannot_be_read_is_not_complete() -> None:
    web = _engine_web({_ALERTS_URL: [], _OPEN_ALERTS_URL: watch.Answer(403, b"{}", {})})

    report = watch.scan(_served(), web, TODAY, None, [])

    assert not report.complete
    assert "open code-scanning alerts: 0 of 1 read" in watch.render_coverage(report.coverage)


def test_an_open_alert_fails_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Everything read and nothing else to decide: one alert nobody triaged is enough."""
    open_one = _engine_web({_ALERTS_URL: [], _OPEN_ALERTS_URL: OPEN_ALERTS[:1]})

    assert _run(monkeypatch, tmp_path, open_one, _served(), []) == 1
    assert "**1 to decide**, 0 item(s) not read" in capsys.readouterr().out


def _run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
    web: FakeWeb,
    inventory: Any,
    accepted: Any,
) -> int:
    register = tmp_path / "accepted.json"
    register.write_text(json.dumps(accepted), encoding="utf-8")
    monkeypatch.setattr(watch, "ACCEPTED", register)
    # ``main`` reads the real clock: the model registries were fetched the day it runs.
    current = replace(inventory, registries_fetched_on=datetime.now(UTC).date())
    monkeypatch.setattr(watch, "inventory", lambda root: current)
    monkeypatch.setattr(watch, "http_get", web)
    monkeypatch.setattr(watch, "_github_token", lambda: None)
    exit_code: int = watch.main([])
    return exit_code


def test_the_run_passes_only_clean_and_complete(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    clean = _engine_web({_ALERTS_URL: []})
    assert _run(monkeypatch, tmp_path, clean, _served(), []) == 0
    assert "**nothing to decide**, 0 item(s) not read" in capsys.readouterr().out

    # Nothing to decide, and a source that did not answer: the run fails all the same.
    unread = _engine_web({_ALERTS_URL: watch.Answer(403, b"{}", {})})
    assert _run(monkeypatch, tmp_path, unread, _served(), []) == 1
    assert "**nothing to decide**, 1 item(s) not read" in capsys.readouterr().out

    # Everything read, and one thing to decide.
    muted = _served(declared=watch.Declared(("GHSA-vfj7-8cjw-p6xm",), {}, _PNPM))
    to_decide = _engine_web({_ALERTS_URL: [], _GLOBAL + "GHSA-vfj7-8cjw-p6xm": GLOBAL_BRACES})
    assert _run(monkeypatch, tmp_path, to_decide, muted, []) == 1
    assert "**1 to decide**, 0 item(s) not read" in capsys.readouterr().out


def test_an_acceptance_behind_a_source_that_did_not_answer_survives_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    accepted = [_acceptance("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59")]
    web = _engine_web(
        {
            "https://pypi.org/pypi/datasets/3.6.0/json": {"info": {}},
            _ALERTS_URL: [],
            _GLOBAL + "GHSA-379c-qx7v-6h59": watch.Answer(503, b"", {}),
        }
    )

    code = _run(monkeypatch, tmp_path, web, _served(python={"datasets": {"3.6.0"}}), accepted)
    printed = capsys.readouterr().out

    assert code == 1
    assert "delete them" not in printed
    assert "## Acceptances not judged: the read was partial (keep them)" in printed


def test_a_review_coming_due_is_announced_before_it_fails() -> None:
    findings = [
        watch.Finding("advisory", "npm:x@1.0.0", "high: …", "GHSA-aaaa-bbbb-cccc"),
        watch.Finding("end-of-life", "eslint 9", "end of life since 2026-08-06"),
    ]
    soon = {
        **_acceptance("advisory", "npm:x@1.0.0", "GHSA-aaaa-bbbb-cccc"),
        "review_by": "2026-10-10",
    }
    later = _acceptance("end-of-life", "eslint 9")

    verdict = watch.judge(findings, [soon, later], TODAY)
    report = watch.render(watch.Report(findings, [], []), verdict, TODAY)

    assert verdict.due_soon == [soon]
    assert verdict.clean, "announced, not failed"
    assert "## Reviews due within 14 days" in report
    assert "- advisory npm:x@1.0.0 GHSA-aaaa-bbbb-cccc: 2026-10-10" in report


def test_a_review_far_ahead_announces_nothing() -> None:
    finding = watch.Finding("end-of-life", "eslint 9", "end of life since 2026-08-06")
    verdict = watch.judge([finding], [_acceptance("end-of-life", "eslint 9")], TODAY)

    assert verdict.due_soon == []
    assert "Reviews due" not in watch.render(watch.Report([finding], [], []), verdict, TODAY)


# --------------------------------------------------------------------------- the real inputs


def test_a_global_npm_install_is_read_with_its_arguments_resolved() -> None:
    """A Dockerfile's ``npm install -g`` reaches no lockfile, so nothing else reads it."""
    dockerfile = (
        "ARG CLI_VERSION=2.1.285\r\n"
        "RUN npm install -g npm@12.1.0 \\\r\n"
        "    && npm install -g --allow-scripts=@x/cli @x/cli@${CLI_VERSION} \\\r\n"
        "    && npm install -g unpinned-tool\r\n"
        "RUN npm install --save-dev local-only@1.0.0\r\n"
        "RUN npm i -g @y/z@${UNDECLARED}\r\n"
    )

    assert watch.dockerfile_npm_globals(dockerfile) == {
        "npm": {"12.1.0"},
        "@x/cli": {"2.1.285"},
    }


def test_the_inventory_reads_every_source_of_the_repository() -> None:
    """A watch that reads nothing passes forever (the doc_facts lesson)."""
    inventory = watch.inventory(REPO_ROOT)

    assert len(inventory.python) > 150
    task = watch.yaml.safe_load((REPO_ROOT / "Taskfile.yml").read_text(encoding="utf-8"))
    assert inventory.python.get("uv") == {task["vars"]["UV_VERSION"]}
    assert len(inventory.npm) > 500
    assert inventory.npm.get("@anthropic-ai/claude-code"), "the API image's CLI is unread"
    assert len(inventory.images) > 15
    products = {line.product for line in inventory.lines}
    assert {
        "python",
        "nodejs",
        "postgresql",
        "redis",
        "grafana",
        "debian",
        "pnpm",
        "eslint",
    } <= products
    assert watch.Line("python", "3.10", ".github/workflows/ci.yml") in inventory.lines
    settings = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["pnpm"]
    declared = inventory.declared
    assert list(declared.ignored) == (settings.get("auditConfig") or {}).get("ignoreGhsas", [])
    assert dict(declared.peer_rules) == settings["peerDependencyRules"]["allowedVersions"]
    assert len(declared.pnpm) > 500
    # The browser engine is the production API image's, read from its own base.
    production = (REPO_ROOT / "apps/api/Dockerfile.prod").read_text(encoding="utf-8")
    final_base = [line for line in production.splitlines() if line.startswith("FROM ")][-1]
    assert inventory.browser_bases, "no image installs the browser engine any more"
    assert all(f"-{codename}" in final_base for codename in inventory.browser_bases)
    # Every hold of .github/dependabot.yml is read, on the major the workspace is at.
    dependabot = watch.yaml.safe_load(
        (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    )
    written = sum(len(update.get("ignore") or []) for update in dependabot["updates"])
    assert len(declared.holds) == written
    assert all(hold.major for hold in declared.holds), "a hold names no workspace dependency"
    assert inventory.repository, "the watch cannot name the repository whose alerts it reads"
    assert inventory.registries_fetched_on == watch.registries_fetched_on(REPO_ROOT)
    # The lockfiles no workspace audit reads: the motion tool's, the toolbox's reference.
    motion = json.loads((REPO_ROOT / "tools/lia-motion/package-lock.json").read_text("utf-8"))
    for name, versions in watch.npm_lock_locked(motion).items():
        assert versions <= inventory.npm.get(name, set()), f"{name} of tools/lia-motion is unread"
    assert inventory.python.get("openwakeword"), "the toolbox's pinned reference is unread"


_DEPENDENCY_FILE = re.compile(
    r"(?:^|/)(?:package\.json|package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock"
    r"|requirements[^/]*\.(?:txt|in)|uv\.lock|poetry\.lock|Pipfile\.lock)$"
)


def test_every_tracked_dependency_file_is_read_by_the_watch() -> None:
    """A lockfile outside the inventory is a place no gate looks at, this watch included.

    Found by the cold review of 2026-11-24: ``tools/lia-motion/package-lock.json``
    (302 packages at the time) and the wake-word toolbox's pinned reference were tracked and
    read by nothing. A new dependency file is added to ``READ_FILES`` and to the
    inventory together, or the pull request fails.
    """
    listing = subprocess.run(
        ["git", "ls-files", "-z"], capture_output=True, check=True, cwd=REPO_ROOT
    ).stdout.split(b"\0")
    tracked = {name for raw in listing if _DEPENDENCY_FILE.search(name := raw.decode("utf-8"))}

    assert tracked - watch.READ_FILES == set(), "tracked, and read by nothing"
    assert watch.READ_FILES - tracked == set(), "declared read, and no longer in the repository"


def test_the_inventory_hands_the_workspace_file_to_the_reader_of_mutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The wiring: the refusal of a mute written there is worth what the file read is."""
    handed: list[Any] = []
    read_mutes = watch.declared

    def recording(
        manifest: Any,
        pnpm: Any,
        holds: Any = (),
        workspace: Any = None,
        peer_ranges: Any = None,
    ) -> Any:
        handed.append(workspace)
        return read_mutes(manifest, pnpm, holds, workspace, peer_ranges)

    monkeypatch.setattr(watch, "declared", recording)
    watch.inventory(REPO_ROOT)

    on_disk = watch.yaml.safe_load((REPO_ROOT / "pnpm-workspace.yaml").read_text("utf-8"))
    assert handed == [on_disk]
    assert "packages" in on_disk, "pnpm-workspace.yaml is no longer what pnpm reads"


def test_every_gate_the_repository_mutes_has_its_dated_acceptance() -> None:
    """The offline half: a mute added with no written, dated reason fails the pull request.

    Whether it still mutes anything is the network's answer, read weekly and at
    every release (``declared_findings``).
    """
    entries = json.loads(watch.ACCEPTED.read_text(encoding="utf-8"))

    assert watch.undated(watch.inventory(REPO_ROOT).declared, entries) == []


def test_the_acceptance_file_is_well_formed() -> None:
    entries = json.loads(watch.ACCEPTED.read_text(encoding="utf-8"))
    keys = [(e["kind"], e["subject"], e.get("ref", "")) for e in entries]

    assert len(keys) == len(set(keys)), "one finding, one acceptance"
    for entry in entries:
        assert entry["kind"] in watch.KINDS, entry
        assert entry["reason"].strip() and entry["owner"].strip(), entry
        date.fromisoformat(entry["review_by"])


@pytest.mark.parametrize(("version", "affected"), [("0.12.18", True), ("0.13.4", False)])
def test_the_uv_ca_advisory_distinguishes_the_patched_compiler(
    version: str, affected: bool
) -> None:
    # Official astral-sh/uv GHSA-hq85-5cpj-mr62, published 2026-10-20.
    advisory = {
        "ghsa_id": "GHSA-hq85-5cpj-mr62",
        "state": "published",
        "severity": "high",
        "summary": "Removal of emSign root certificate",
        "vulnerabilities": [
            {
                "package": {"ecosystem": "pip", "name": "uv"},
                "vulnerable_version_range": "<0.13.4",
                "patched_versions": ">=0.13.4",
            }
        ],
    }
    findings = watch.advisory_findings("pip", {"uv": {version}}, [advisory])
    assert bool(findings) is affected
    if affected:
        assert [(f.subject, f.ref) for f in findings] == [("pip:uv@0.12.18", "GHSA-hq85-5cpj-mr62")]


# --------------------------------------------------------------------------- second cold review (2026-11-24)
#
# An independent reading of the whole script, each defect proven by an
# experiment before it was reported. What follows fails on each defect first,
# and kills the mutants the suite let live: repository advisories never wired
# into a scan, yanked releases dropped, arm64 never required, a listing cut at
# its page cap, a second advisory on one version lost, a refusal of the global
# database read as « unknown », ``eolFrom`` ignored, the lower bound of an open
# range ignored.


def test_an_expired_acceptance_is_to_decide_even_when_the_read_was_partial() -> None:
    """A review date is a decision whatever the read: kept « not judged », it hid for good."""
    acceptance = {
        **_acceptance("advisory", "pip:datasets@3.6.0", "GHSA-379c-qx7v-6h59"),
        "review_by": "2026-10-01",
    }

    verdict = watch.judge([], [acceptance], TODAY, complete=False)

    assert (verdict.expired, verdict.unjudged) == ([acceptance], [])
    assert not verdict.clean


def test_an_acceptance_whose_repository_cannot_be_read_is_kept_in_a_complete_run() -> None:
    """A repository GitHub no longer serves is no proof its advisory went.

    Accepted from its repository alone, the advisory is unknown to the global
    database; with the repository answering 404 the run read everything it
    could, and filed the acceptance under « delete them ». Once deleted, nothing
    would ever report the advisory again.
    """
    acceptance = _acceptance("advisory", "pip:foo@1.0.0", "GHSA-aaaa-bbbb-cccc")
    report = watch.Report([], [], [], gone_repository=["pip:foo"])

    verdict = watch.judge(
        [], [acceptance], TODAY, complete=report.complete, unreadable=report.unreadable
    )
    text = watch.render(report, verdict, TODAY)

    assert report.complete
    assert (verdict.stale, verdict.unjudged, verdict.unverifiable) == (
        [],
        [],
        [acceptance],
    )
    assert verdict.clean
    assert "delete them" not in text
    assert "## Acceptances not judged: their repository cannot be read (keep them)" in text
    assert "1 name one GitHub does not serve" in text


def test_a_repository_github_does_not_serve_is_told_apart_from_none_published() -> None:
    web = FakeWeb(
        {
            "https://pypi.org/pypi/foo/1.0.0/json": {
                "info": {"project_urls": {"Source": "https://github.com/owner/gone"}}
            },
            "https://pypi.org/pypi/bar/2.0.0/json": {"info": {}},
            "https://api.github.com/repos/owner/gone/security-advisories?per_page=100": (
                watch.Answer(404, b"", {})
            ),
        }
    )

    report = watch.scan(
        _inventory(python={"foo": {"1.0.0"}, "bar": {"2.0.0"}}), web, TODAY, None, []
    )

    assert (report.gone_repository, report.without_repository) == (
        ["pip:foo"],
        ["pip:bar"],
    )
    assert report.unreadable == {"pip:foo", "pip:bar"}


def test_a_rendered_reference_cannot_break_its_table_row() -> None:
    """A peer rule allowing « ^9 || ^10 » rendered six cells under a four-cell header."""
    loose = watch.Finding("peer-rule", "eslint-plugin-x@1.0.0>eslint", "allowed", "^9 || ^10")
    kept = watch.Finding("peer-rule", "eslint-plugin-y@1.0.0>eslint", "allowed", "^8 || ^9")
    acceptance = _acceptance("peer-rule", "eslint-plugin-y@1.0.0>eslint", "^8 || ^9")
    report = watch.Report([loose, kept], [], [])

    text = watch.render(report, watch.judge([loose, kept], [acceptance], TODAY), TODAY)

    for name in ("eslint-plugin-x", "eslint-plugin-y"):
        row = next(line for line in text.splitlines() if name in line and line.startswith("|"))
        assert len(re.findall(r"(?<!\\)\|", row)) == 5, row


def test_a_scan_files_the_advisories_of_each_package_s_repository() -> None:
    """Wired end to end: the registry names the repository, its listing the advisory."""
    web = FakeWeb(
        {
            "https://registry.npmjs.org/x/1.0.0": {
                "repository": {"url": "git+https://github.com/owner/x.git"}
            },
            "https://api.github.com/repos/owner/x/security-advisories?per_page=100": [
                {
                    "ghsa_id": "GHSA-aaaa-bbbb-cccc",
                    "state": "published",
                    "severity": "high",
                    "summary": "s",
                    "vulnerabilities": [
                        {
                            "package": {"ecosystem": "npm", "name": "x"},
                            "vulnerable_version_range": "< 1.0.1",
                            "patched_versions": "1.0.1",
                        }
                    ],
                }
            ],
        }
    )

    report = watch.scan(_inventory(npm={"x": {"1.0.0"}}), web, TODAY, None, [])

    assert ("advisory", "npm:x@1.0.0", "GHSA-aaaa-bbbb-cccc") in _keys(report.findings)


def test_a_scan_files_a_yanked_or_a_deprecated_release() -> None:
    web = FakeWeb(
        {
            "https://pypi.org/pypi/foo/1.0.0/json": {
                "info": {"yanked": True, "yanked_reason": "broken wheel"}
            },
            "https://registry.npmjs.org/x/1.0.0": {"deprecated": "use y"},
        }
    )

    report = watch.scan(
        _inventory(python={"foo": {"1.0.0"}}, npm={"x": {"1.0.0"}}),
        web,
        TODAY,
        None,
        [],
    )

    assert ("pypi-yanked", "pip:foo@1.0.0", "") in _keys(report.findings)
    assert ("npm-deprecated", "npm:x@1.0.0", "") in _keys(report.findings)


def test_only_an_image_production_runs_is_held_to_arm64() -> None:
    web = FakeWeb(
        {
            "https://registry-1.docker.io/v2/library/node/manifests/24-alpine": _index(
                "linux/amd64"
            ),
            "https://registry-1.docker.io/v2/library/redis/manifests/7.4-alpine": _index(
                "linux/amd64"
            ),
        }
    )
    inventory = _inventory(
        images={
            "node:24-alpine": ["apps/web/Dockerfile.prod"],
            "redis:7.4-alpine": ["docker-compose.dev.yml"],
        },
        production_images={"node:24-alpine"},
    )

    findings, cover = watch._images(inventory, web)

    assert _keys(findings) == [("image-no-arm64", "node:24-alpine", "")]
    assert cover.unread == []


def test_the_images_production_runs_are_named_from_where_they_are_declared() -> None:
    inventory = watch.inventory(REPO_ROOT)
    web_image = {
        ref for ref, places in inventory.images.items() if "apps/web/Dockerfile.prod" in places
    }

    assert web_image and web_image <= inventory.production_images
    assert inventory.production_images <= set(inventory.images)


def test_a_listing_longer_than_its_page_cap_is_unread_never_cut() -> None:
    first = "https://api.github.com/repos/owner/x/security-advisories?per_page=100"
    answers: dict[str, Any] = {}
    url = first
    for page in range(watch._MAX_PAGES + 1):
        following = f"{first}&page={page + 2}"
        answers[url] = watch.Answer(200, b"[]", {"Link": f'<{following}>; rel="next"'})
        url = following
    web = FakeWeb(answers)

    with pytest.raises(LookupError, match="pages"):
        watch._github_listing(first, web, {})
    findings, cover, gone = watch._advisories({"owner/x": {"npm": {"x": {"1.0.0"}}}}, web, None)

    assert (findings, gone) == ([], [])
    assert len(cover.unread) == 1 and "pages" in cover.unread[0]


def test_two_advisories_on_one_locked_version_are_two_findings() -> None:
    def advisory(ghsa: str) -> dict[str, Any]:
        return {
            "ghsa_id": ghsa,
            "state": "published",
            "severity": "high",
            "summary": ghsa,
            "vulnerabilities": [
                {
                    "package": {"ecosystem": "npm", "name": "x"},
                    "vulnerable_version_range": "< 2.0.0",
                    "patched_versions": "2.0.0",
                }
            ],
        }

    findings = watch.advisory_findings(
        "npm",
        {"x": {"1.0.0"}},
        [advisory("GHSA-aaaa-aaaa-aaaa"), advisory("GHSA-bbbb-bbbb-bbbb")],
    )

    assert [f.ref for f in findings] == ["GHSA-aaaa-aaaa-aaaa", "GHSA-bbbb-bbbb-bbbb"]


@pytest.mark.parametrize(
    ("status", "headers", "why"),
    [
        (403, {"X-RateLimit-Remaining": "0"}, "rate limited"),
        (429, {}, "HTTP 429"),
        (403, {}, "HTTP 403"),
    ],
)
def test_a_global_database_that_refuses_removes_nothing(
    status: int, headers: dict[str, str], why: str
) -> None:
    """Doubt never removes, under a refusal as under a 503: never « unknown », never « remove »."""
    web = FakeWeb({_GLOBAL + "GHSA-vfj7-8cjw-p6xm": watch.Answer(status, b"", headers)})
    inventory = _inventory(declared=watch.Declared(("GHSA-vfj7-8cjw-p6xm",), {}, _PNPM))

    findings, cover = watch.declared_findings(inventory, [], [], web, None)

    assert findings == []
    assert cover.unread == [f"GHSA-vfj7-8cjw-p6xm: LookupError: {why}"]


def test_a_line_past_its_end_date_is_end_of_life_before_its_flag_says_so() -> None:
    payload = {
        "result": {
            "releases": [
                {"name": "3.12", "isEol": False, "eolFrom": "2026-10-01"},
                {"name": "3.13", "isEol": False, "eolFrom": "2029-10-31"},
            ]
        }
    }

    assert watch.eol_finding(watch.Line("python", "3.12", "x"), payload, TODAY) is not None
    assert watch.eol_finding(watch.Line("python", "3.13", "x"), payload, TODAY) is None


def test_a_version_below_an_open_range_is_no_hit() -> None:
    assert watch.range_contains(">= 2.0.0", "1.5.0", None) is False
    assert watch.range_contains(">2.0.0", "2.0.0", None) is False
    assert watch.range_contains(">= 2.0.0", "2.1.0", None) is True


# Comparators npm and PEP 440 write that the tokenizer used to skip without a
# word: « ^4.0.0 » was read as « exactly 4.0.0 », and the hit was lost.
CARET_TILDE_HYPHEN = [
    ("^4.0.0", "4.2.0", True),
    ("^4.0.0", "5.0.0", False),
    ("^4.0.0", "3.9.9", False),
    ("^0.2.3", "0.2.9", True),
    ("^0.2.3", "0.3.0", False),
    ("^0.0.3", "0.0.3", True),
    ("^0.0.3", "0.0.4", False),
    ("^1.2", "1.9.0", True),
    ("^1", "1.0.0", True),
    ("^1", "2.0.0", False),
    ("~1.2.3", "1.2.9", True),
    ("~1.2.3", "1.3.0", False),
    ("~1.2", "1.2.0", True),
    ("~1", "1.9.0", True),
    ("~1", "2.0.0", False),
    ("~=1.4.2", "1.4.9", True),
    ("~=1.4.2", "1.5.0", False),
    ("~=1.4", "1.9", True),
    ("~=1.4", "2.0", False),
    ("1.0.0 - 1.2.3", "1.1.0", True),
    ("1.0.0 - 1.2.3", "1.2.3", True),
    ("1.0.0 - 1.2.3", "1.2.4", False),
    ("1.0.0 - 1.2.3", "0.9.0", False),
    ("1.0 - 1.2", "1.2.9", True),
    ("1.0 - 1.2", "1.3.0", False),
    ("^4.0.0 || ^5.0.0", "5.1.0", True),
]


@pytest.mark.parametrize(("vulnerable", "locked", "hit"), CARET_TILDE_HYPHEN)
def test_a_caret_a_tilde_or_a_hyphen_range_is_read_as_its_ecosystem_means_it(
    vulnerable: str, locked: str, hit: bool
) -> None:
    assert watch.range_contains(vulnerable, locked, None) is hit


def test_a_comparator_the_reader_does_not_know_is_kept_for_a_person() -> None:
    # « != 1.2.3 » was read « = 1.2.3 »: every other version, vulnerable, passed.
    assert watch.range_contains("!= 1.2.3", "1.0.0", None) is True
    # A hyphen range whose bound the reader cannot spell is kept, never half-read.
    assert watch.range_contains("1.0.0 - 11.0.x", "5.0.0", None) is True


def test_an_acceptance_whose_repository_is_gone_survives_a_complete_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    accepted = [_acceptance("advisory", "pip:foo@1.0.0", "GHSA-aaaa-bbbb-cccc")]
    web = _engine_web(
        {
            "https://pypi.org/pypi/foo/1.0.0/json": {
                "info": {"project_urls": {"Source": "https://github.com/owner/gone"}}
            },
            "https://api.github.com/repos/owner/gone/security-advisories?per_page=100": (
                watch.Answer(404, b"", {})
            ),
            _ALERTS_URL: [],
            _GLOBAL + "GHSA-aaaa-bbbb-cccc": watch.Answer(404, b"", {}),
        }
    )

    code = _run(monkeypatch, tmp_path, web, _served(python={"foo": {"1.0.0"}}), accepted)
    printed = capsys.readouterr().out

    assert code == 0
    assert "delete them" not in printed
    assert "## Acceptances not judged: their repository cannot be read (keep them)" in printed


def test_a_debian_release_endoflife_date_does_not_list_is_named_unread() -> None:
    """« StopIteration: », and nothing else, was the whole reason the report gave."""
    web = FakeWeb({"https://endoflife.date/api/v1/products/debian/": DEBIAN_TRIXIE})

    findings, cover = watch._browser_engine(_inventory(browser_bases=["sid"]), web, {}, TODAY)

    assert findings == []
    assert cover.unread == [
        "chromium on sid: LookupError: endoflife.date lists no Debian release sid"
    ]


def test_a_wildcard_hold_is_known_only_by_what_it_matches() -> None:
    dependabot = _npm_holds(
        {"dependency-name": "@types/*", "update-types": [_MAJOR]},
        {"dependency-name": "nothing-like-this-*"},
    )
    scopes = {("npm", "/"): {"@types/node": {"24.19.2"}}}

    holds = watch.update_holds(dependabot, {}, scopes)

    assert _keys(watch.hold_findings(holds)) == [
        (watch.UNUSED, _HOLDS, "npm:nothing-like-this-* every update"),
        ("update-hold", "npm:@types/*", _MAJOR),
    ]


def test_a_hold_is_read_in_its_own_directory_and_ecosystem() -> None:
    """Another directory's lockfile, or the other ecosystem's, says nothing of this hold."""
    dependabot = {
        "updates": [
            *_npm_holds({"dependency-name": "typescript"}, directory="/apps/web/e2e")["updates"],
            {
                "package-ecosystem": "pip",
                "directory": "/",
                "ignore": [{"dependency-name": "eslint"}],
            },
        ]
    }
    scopes = {("npm", "/"): {"typescript": {"6.0.3"}, "eslint": {"10.13.0"}}}

    holds = watch.update_holds(dependabot, _DIRECT, scopes)

    assert _keys(watch.hold_findings(holds)) == [
        (watch.UNUSED, _HOLDS, "npm:typescript every update"),
        (watch.UNUSED, _HOLDS, "pip:eslint every update"),
    ]


def test_the_pip_an_image_bootstraps_is_read_like_a_locked_package() -> None:
    dockerfile = (
        "ARG PIP_VERSION=26.3\nARG PIP_WHEEL_SHA256=abc\nFROM python:3.14-slim\nARG PIP_VERSION\n"
        'RUN printf \'pip==%s --hash=sha256:%s\\n\' "$PIP_VERSION" "$PIP_WHEEL_SHA256" > /tmp/b \\\n'
        "    && python -m pip install --require-hashes -r /tmp/b\n"
        "RUN pip install pip==24.0\n"
    )

    assert watch.dockerfile_pip(dockerfile) == {"pip": {"26.3", "24.0"}}
    # An argument nothing installs pins nothing.
    assert watch.dockerfile_pip("FROM python:3.14-slim\nARG PIP_VERSION=26.3\n") == {}
    assert watch.inventory(REPO_ROOT).python.get("pip"), "the API image bootstraps a pinned pip"


def test_every_image_s_debian_release_and_runtime_is_a_product_line() -> None:
    images = {
        "pgvector/pgvector:0.8.6-pg16-bookworm": ["docker-compose.prod.yml"],
        "node:26.10.0-bookworm-slim": ["apps/api/Dockerfile.sandbox"],
        "python:3.12.13-slim-bullseye": ["scripts/wake-word/Dockerfile"],
    }

    lines = {(line.product, line.cycle) for line in watch._product_lines(REPO_ROOT, images)}

    assert {
        ("debian", "bookworm"),
        ("debian", "bullseye"),
        ("nodejs", "26"),
        ("python", "3.12"),
    } <= lines


def test_every_tracked_image_file_is_read_by_the_watch() -> None:
    """The Dockerfiles and the nested compose files are lists: nothing held them complete."""
    listing = subprocess.run(
        ["git", "ls-files", "-z"], capture_output=True, check=True, cwd=REPO_ROOT
    ).stdout.split(b"\0")
    tracked = {raw.decode("utf-8") for raw in listing if raw}
    dockerfiles = {
        name
        for name in tracked
        if re.search(r"(^|/)Dockerfile[^/]*$", name) and not name.endswith("dockerignore")
    }
    nested = {
        name
        for name in tracked
        if "/" in name and re.search(r"(^|/)(docker-)?compose[^/]*\.ya?ml$", name)
    }

    assert dockerfiles == set(watch._DOCKERFILES)
    assert nested == set(watch._NESTED_COMPOSE)


_REACT_PEERS = {
    "eslint-plugin-react@7.37.5": {"eslint": "^3 || ^4 || ^5 || ^6 || ^7 || ^8 || ^9.7"}
}


def test_a_peer_rule_every_locked_peer_already_satisfies_is_to_remove() -> None:
    rules = {"eslint-plugin-react@7.37.5>eslint": "^10.0.0"}
    plugin = {"eslint-plugin-react": {"7.37.5"}}

    within = watch.peer_rule_findings(rules, {**plugin, "eslint": {"9.39.1"}}, _REACT_PEERS)
    beyond = watch.peer_rule_findings(
        rules, {**plugin, "eslint": {"9.39.1", "10.13.0"}}, _REACT_PEERS
    )
    unreadable = watch.peer_rule_findings(
        rules,
        {**plugin, "eslint": {"9.39.1"}},
        {"eslint-plugin-react@7.37.5": {"eslint": "!9"}},
    )

    assert _keys(within) == [(watch.UNUSED, _PEER_RULES, "eslint-plugin-react@7.37.5>eslint")]
    assert "already accepts eslint 9.39.1" in within[0].detail
    assert _keys(beyond) == [("peer-rule", "eslint-plugin-react@7.37.5>eslint", "^10.0.0")]
    # A range nobody here can read keeps the rule: doubt never removes.
    assert _keys(unreadable) == [("peer-rule", "eslint-plugin-react@7.37.5>eslint", "^10.0.0")]


def test_the_peer_ranges_a_pnpm_lockfile_declares_are_read() -> None:
    text = (
        "lockfileVersion: '9.0'\n\npackages:\n\n"
        "  eslint-plugin-react@7.37.5:\n"
        "    resolution: {integrity: sha512-x}\n"
        "    engines: {node: '>=4'}\n"
        "    peerDependencies:\n"
        "      eslint: ^3 || ^4 || ^9.7\n"
        "      '@types/react': '>=18'\n\n"
        "  plain@1.0.0:\n"
        "    resolution: {integrity: sha512-y}\n\n"
        "snapshots:\n\n"
        "  eslint-plugin-react@7.37.5(eslint@10.13.0):\n"
        "    dependencies:\n"
        "      array-includes: 3.2.0\n"
    )

    assert watch.pnpm_peer_ranges(text) == {
        "eslint-plugin-react@7.37.5": {
            "eslint": "^3 || ^4 || ^9.7",
            "@types/react": ">=18",
        }
    }


def test_every_peer_rule_of_the_repository_is_read_against_what_its_package_declares() -> None:
    declared = watch.inventory(REPO_ROOT).declared

    assert declared.peer_rules, "the repository allows no peer range any more: re-read this test"
    for rule in declared.peer_rules:
        match = watch._PEER_RULE.match(rule)
        assert match is not None, rule
        package, version, peer = match.groups()
        assert peer in declared.peer_ranges.get(f"{package}@{version}", {}), rule


def test_a_semver_range_is_satisfied_or_said_unreadable() -> None:
    assert watch.satisfies("^9.7", "9.39.1") is True
    assert watch.satisfies("^9.7", "10.13.0") is False
    assert watch.satisfies("^8 || ^9.7", "8.57.0") is True
    assert watch.satisfies(">=18", "19.2.0") is True
    assert watch.satisfies("!9", "9.1.0") is None


# --------------------------------------------------------------------------- GitHub's quota
#
# One run made 1,083 GitHub requests (measured 2026-11-24) and the workflow's
# token is granted 1,000 an hour: the weekly run would have read everything past
# the thousandth as « rate limited ». GitHub says when its quota comes back, or
# how long to wait: the watch waits, every worker with it, then asks once more.


class _Clock:
    """A monotonic clock the fake sleep advances, for a pacer under test."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, delay: float) -> None:
        self.slept.append(delay)
        self.now += delay


def _github_opener(monkeypatch: pytest.MonkeyPatch, answers: list[Any]) -> Any:
    import io
    import urllib.error
    from unittest.mock import MagicMock

    def opened(answer: Any) -> Any:
        if isinstance(answer, tuple):
            status, headers = answer
            return urllib.error.HTTPError("u", status, "m", headers, io.BytesIO(b"{}"))
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b"{}"
        response.headers = answer
        return response

    opener = MagicMock()
    opener.open = MagicMock(side_effect=[opened(a) for a in answers])
    monkeypatch.setattr(watch.urllib.request, "build_opener", MagicMock(return_value=opener))
    clock = _Clock()
    monkeypatch.setattr(watch, "_GITHUB_PACER", watch.RequestPacer(0.0, clock, clock.sleep))
    monkeypatch.setattr(watch, "_EPOCH", lambda: 1_000.0)
    return opener, clock


_ADVISORIES = "https://api.github.com/repos/a/b/security-advisories"


def test_a_spent_quota_is_waited_out_then_the_request_is_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spent = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1030"}
    opener, clock = _github_opener(monkeypatch, [(403, spent), {}])

    assert watch.http_get(_ADVISORIES, {}).status == 200
    assert clock.slept == [31.0]
    assert opener.open.call_count == 2


def test_a_secondary_limit_is_waited_for_as_long_as_it_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opener, clock = _github_opener(monkeypatch, [(429, {"Retry-After": "7"}), {}])

    assert watch.http_get(_ADVISORIES, {}).status == 200
    assert clock.slept == [7.0]


def test_a_transient_401_is_asked_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    opener, clock = _github_opener(monkeypatch, [(401, {}), {}])

    assert watch.http_get(_ADVISORIES, {}).status == 200
    assert opener.open.call_count == 2


def test_a_wait_past_the_cap_and_a_plain_refusal_are_answered_as_they_came(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    far = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(1_000 + 7_200)}
    opener, clock = _github_opener(monkeypatch, [(403, far), (403, {})])

    assert watch.http_get(_ADVISORIES, {}).status == 403  # two hours: named unread instead
    assert watch.http_get(_ADVISORIES, {}).status == 403  # a refusal, not a limit
    assert clock.slept == []
    assert opener.open.call_count == 2


def test_the_last_request_of_the_hour_holds_the_next_one_until_the_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    last = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1040"}
    opener, clock = _github_opener(monkeypatch, [last, {}])

    assert watch.http_get(_ADVISORIES, {}).status == 200
    assert clock.slept == []
    assert watch.http_get(_ADVISORIES, {}).status == 200
    assert clock.slept == [41.0]


def test_the_workflow_leaves_time_for_the_quota_to_come_back() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github/workflows/dependency-watch.yml").read_text(encoding="utf-8")
    )
    minutes = max(job.get("timeout-minutes", 360) for job in workflow["jobs"].values())

    assert minutes * 60 >= watch._GITHUB_MAX_WAIT + 20 * 60, "a run that waits is killed"


# --------------------------------------------------------------------------- where a version is held
#
# A key that holds what can change (amendment of 23 November): an acceptance
# written « development tooling only (requirements-dev.lock.txt) » kept matching
# the day the same version entered the application's lock. Each package finding
# now names the files that hold its version, and its key moves with them.


def test_a_package_finding_names_the_files_that_hold_its_version() -> None:
    web = FakeWeb({"https://registry.npmjs.org/x/1.0.0": {"deprecated": "use y"}})
    inventory = _inventory(
        npm={"x": {"1.0.0"}},
        origins={"npm:x@1.0.0": frozenset({"pnpm-lock.yaml", "apps/web/e2e/package-lock.json"})},
    )

    report = watch.scan(inventory, web, TODAY, None, [])

    deprecated = next(f for f in report.findings if f.kind == "npm-deprecated")
    assert deprecated.where == "apps/web/e2e/package-lock.json, pnpm-lock.yaml"


def test_an_acceptance_holds_only_for_the_files_it_was_written_for() -> None:
    finding = watch.Finding(
        "advisory",
        "pip:platformdirs@4.11.10",
        "low",
        "GHSA-2gh9-8m4r-2xwh",
        "apps/api/requirements-dev.lock.txt, apps/api/requirements.lock.txt",
    )
    written = {
        **_acceptance("advisory", "pip:platformdirs@4.11.10", "GHSA-2gh9-8m4r-2xwh"),
        "where": "apps/api/requirements-dev.lock.txt",
    }

    verdict = watch.judge([finding], [written], TODAY)
    text = watch.render(watch.Report([finding], [], []), verdict, TODAY)

    assert (verdict.unaccepted, verdict.stale) == ([finding], [written])
    assert "apps/api/requirements.lock.txt" in text


def test_the_inventory_knows_which_files_hold_each_locked_version() -> None:
    inventory = watch.inventory(REPO_ROOT)
    fastapi = next(v for v in inventory.python["fastapi"])

    assert "apps/api/requirements.lock.txt" in inventory.origins[f"pip:fastapi@{fastapi}"]
    assert any(
        "Dockerfile" in path
        for path in inventory.origins[f"pip:pip@{min(inventory.python['pip'])}"]
    )
    uv = next(iter(inventory.python["uv"]))
    assert "Taskfile.yml" in inventory.origins[f"pip:uv@{uv}"]


def test_every_advisory_acceptance_names_the_files_that_hold_its_version() -> None:
    """Offline: the day a version moves between lockfiles, its reason is read again."""
    origins = watch.inventory(REPO_ROOT).origins
    entries = json.loads(watch.ACCEPTED.read_text(encoding="utf-8"))
    drift = [
        f"{entry['subject']} {entry['ref']}: written for {entry.get('where')!r}, held in {sorted(origins[key])}"
        for entry in entries
        if entry["kind"] == "advisory"
        and (key := watch._subject_key(entry["subject"])) in origins
        and entry.get("where") != ", ".join(sorted(origins[key]))
    ]

    assert drift == []


# --------------------------------------------------------------------------- third cold review (2026-11-25)
#
# Each test below failed on what the review proved: two waits for one quota
# added together (a pacer that slept holding its lock), a comparator lost in
# front of a wildcard, a prerelease carried to the wrong bound, two spellings of
# one package, and two image tags that named no line.


def test_a_pacer_never_sleeps_holding_its_lock() -> None:
    """A worker asleep under the lock made every hold wait for it, then add its own."""
    pacer = watch.RequestPacer(1.0)
    held_while_asleep: list[bool] = []

    def sleep(delay: float) -> None:
        held_while_asleep.append(pacer.lock.locked())

    pacer.sleep = sleep
    pacer.hold(30.0)
    pacer.wait()
    pacer.wait()

    assert held_while_asleep and not any(held_while_asleep)


def test_a_hold_reads_its_deadline_before_it_waits_for_the_lock() -> None:
    """Read after the lock, the deadline moved by the time another worker slept holding it."""
    pacer = watch.RequestPacer(0.0)
    read_under_lock: list[bool] = []

    def clock() -> float:
        read_under_lock.append(pacer.lock.locked())
        return 100.0

    pacer.clock = clock
    pacer.hold(30.0)

    assert read_under_lock == [False]
    assert pacer.next_start == 130.0


WILDCARD_WITH_A_COMPARATOR = [
    ("< 3.x", "2.5.0", True),
    ("< 3.x", "3.0.0", False),
    (">= 2.x", "3.1.0", True),
    (">= 2.x", "1.9.0", False),
    ("> 1.2.x", "1.5.0", True),
    ("> 1.2.x", "1.2.9", False),
    ("<= 1.2.x", "1.2.9", True),
    ("<= 1.2.x", "1.3.0", False),
]


@pytest.mark.parametrize(("vulnerable", "locked", "hit"), WILDCARD_WITH_A_COMPARATOR)
def test_a_wildcard_keeps_the_comparator_written_before_it(
    vulnerable: str, locked: str, hit: bool
) -> None:
    assert watch.range_contains(vulnerable, locked, None) is hit


def test_a_prerelease_after_a_caret_or_a_tilde_stays_on_its_lower_bound() -> None:
    # semver's upper bound: below every 6.0.0 prerelease too.
    assert watch._explicit("^5.0.0-rc.0") == ">=5.0.0-rc.0 <6.0.0-0"
    assert watch.range_contains("^2.0.0-beta.1", "2.0.0-beta.3", None) is True
    assert watch.satisfies("^5.0.0-rc.0", "6.0.0-beta.1") is False
    # Shapes the real lockfile declares for peers.
    assert watch.satisfies("^19.0.0-rc", "19.2.0") is True
    assert watch.satisfies("^18.0.0-0", "18.3.1") is True
    assert watch.satisfies("~8.0.0-0", "8.0.5") is True


def test_a_package_is_known_unreadable_whatever_its_spelling() -> None:
    acceptance = _acceptance("advisory", "pip:pillow@1.0.0", "GHSA-aaaa-bbbb-cccc")

    verdict = watch.judge([], [acceptance], TODAY, unreadable={"pip:Pillow"})

    assert (verdict.stale, verdict.unverifiable) == ([], [acceptance])


def test_a_debian_image_and_a_fully_qualified_reference_name_their_lines() -> None:
    images = {
        "debian:bookworm-slim": ["docker-compose.prod.yml"],
        "docker.io/library/python:3.13-slim": ["docker-compose.prod.yml"],
    }

    lines = {(line.product, line.cycle) for line in watch._product_lines(REPO_ROOT, images)}

    assert {("debian", "bookworm"), ("python", "3.13")} <= lines


def test_an_acceptance_written_for_the_files_that_hold_the_version_accepts_it() -> None:
    """The other half of the key: the same files, the same decision."""
    finding = watch.Finding(
        "advisory",
        "pip:platformdirs@4.11.10",
        "low",
        "GHSA-2gh9-8m4r-2xwh",
        "apps/api/requirements-dev.lock.txt",
    )
    written = {
        **_acceptance("advisory", "pip:platformdirs@4.11.10", "GHSA-2gh9-8m4r-2xwh"),
        "where": "apps/api/requirements-dev.lock.txt",
    }

    verdict = watch.judge([finding], [written], TODAY)

    assert [f for f, _ in verdict.accepted] == [finding]
    assert verdict.clean
