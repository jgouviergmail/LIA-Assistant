"""The boot's completeness guards hold for every tool a deployment can mount (ADR-263).

Measured 2026-11-27: the development instance refused every boot —
``update_watchlist_tool``, a ``reversible`` tool of the Media section, had no effect
label — while every completeness test was green. Those tests build the catalogue under
the DEFAULT settings, and a family whose flag is off by default (Media, Peers,
Telephony, Diagnostics) is in none of them: 19 manifests of the 361 a deployment can
mount, read by no guard outside a boot. A guard that runs for no case guards nothing.

So a fresh interpreter is asked, as in ``test_catalogue_cold_import_guard``, with every
gate of the catalogue open, and it runs the boot step ITSELF (``init_agent_registry``),
never a copy of its sequence. Two nets keep this test from going blind in its turn:

- the gates are READ from the code that mounts the catalogue — every ``*_enabled``
  setting named by a module that registers a manifest, by the tool registry or by the
  boot step — never listed here: a list was wrong the day it was written
  (``diagnostics_enabled``, read through another accessor than the one searched);
- every ``ToolManifest`` alive once the catalogue's modules are imported must be in the
  catalogue the guards read, or be declared in ``NOT_MOUNTED`` with its reason: a gate
  of another shape cannot hide a manifest in silence.
"""

from __future__ import annotations

import ast
import functools
import inspect
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from src.core.config import Settings
from src.domains.agents.tools import tool_registry
from src.infrastructure.startup import agents as boot_step

pytestmark = [pytest.mark.unit]

API_ROOT = Path(__file__).resolve().parents[4]
SRC = API_ROOT / "src"

#: Registering a manifest is what mounts a tool or an agent in the catalogue.
_MOUNTING_CALLS = frozenset({"register_tool_manifest", "register_agent_manifest"})

#: Two modules decide what is mounted without registering a manifest themselves: the
#: tool registry imports each family's tools under its flag, the boot step runs the
#: guards. Named by the module object, so a move breaks the import, never the scan.
_ALSO_DECIDE = (tool_registry, boot_step)

#: Manifests the code declares and no deployment mounts, each with its reason. Empty
#: since the browser sub-tools lost their dead manifests (ADR-059, 2026-12-06).
NOT_MOUNTED: dict[str, str] = {}

_REPORT_MARK = "BOOT_STEP_REPORT|"

#: Run by the fresh interpreter: the boot step, then a census of what it mounted and of
#: every manifest alive once the modules that build one are imported.
_BOOT_STEP = """
import asyncio, gc, importlib, json, os
from unittest.mock import AsyncMock, MagicMock, patch

from src.core.config import settings
from src.infrastructure.startup import agents as boot_step

gates = json.loads(os.environ["BOOT_STEP_GATES"])
report = {"closed": [gate for gate in gates if getattr(settings, gate, None) is not True]}
registry = None
try:
    with patch("src.domains.agents.context.get_tool_context_store", AsyncMock(return_value=None)):
        registry = asyncio.run(boot_step.init_agent_registry(None, MagicMock()))
    report["refused"] = None
except Exception as exc:
    report["refused"] = f"{type(exc).__name__}: {exc}"

from src.domains.agents.registry import get_global_registry
from src.domains.agents.registry.catalogue import ToolManifest

# The step installs its registry LAST: a failure it survives leaves a partial one.
if report["refused"] is None and (registry is None or get_global_registry() is not registry):
    report["refused"] = "the boot step ended before installing its registry"
mounted = registry.list_tool_manifests() if registry is not None else []
report["mounted"] = sorted(str(manifest.name) for manifest in mounted)

# What the boot derived for a voice, read where the settings and the calls read it.
from src.domains.agents.telephony import live_tools
from src.domains.shared.phone_domains import PHONE_DOMAINS, served_phone_domains

report["voice_tools"] = sorted(spec.name for spec in (live_tools._SPECS or ()))
report["voice_unserved"] = sorted(set(PHONE_DOMAINS) - set(served_phone_domains()))
report["voice_lines"] = sorted(live_tools.tool_descriptions())

for module in json.loads(os.environ["BOOT_STEP_MANIFEST_MODULES"]):
    importlib.import_module(module)
# Every live instance, wherever a module keeps it: no shape of container to assume.
# Collected first, so that what nothing reaches any more is not counted as declared.
gc.collect()
report["declared"] = sorted(
    {str(found.name) for found in gc.get_objects() if issubclass(type(found), ToolManifest)}
)
print("BOOT_STEP_REPORT|" + json.dumps(report))
"""


def _called(node: ast.AST) -> str | None:
    """The name a call calls (``f(...)`` or ``x.f(...)``); None for anything else."""
    if not isinstance(node, ast.Call):
        return None
    if isinstance(node.func, ast.Name):
        return node.func.id
    return node.func.attr if isinstance(node.func, ast.Attribute) else None


def flag_words(tree: ast.AST) -> set[str]:
    """Every ``*_enabled`` name a module reads, whatever reads it.

    An attribute (``settings.x_enabled``) or a string (``getattr(s, "x_enabled")``, a
    declared tuple): the accessor is not part of the question.
    """
    words: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            words.add(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            words.add(node.value)
    return {word for word in words if word.endswith("_enabled") and word.isidentifier()}


def mounts_manifests(tree: ast.AST) -> bool:
    """Whether a module registers a tool or an agent manifest."""
    return any(_called(node) in _MOUNTING_CALLS for node in ast.walk(tree))


def builds_manifests(tree: ast.AST) -> bool:
    """Whether a module builds a ``ToolManifest``."""
    return any(_called(node) == "ToolManifest" for node in ast.walk(tree))


@functools.cache
def _source_trees() -> dict[Path, ast.AST]:
    return {
        path: ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for path in sorted(SRC.rglob("*.py"))
    }


def _is_boolean_setting(word: str) -> bool:
    field = Settings.model_fields.get(word)
    return field is not None and field.annotation is bool


def catalogue_gates() -> set[str]:
    """Every boolean setting the code that mounts the catalogue names."""
    deciding = {Path(str(inspect.getsourcefile(module))).resolve() for module in _ALSO_DECIDE}
    words: set[str] = set()
    for path, tree in _source_trees().items():
        if path.resolve() in deciding or mounts_manifests(tree):
            words |= flag_words(tree)
    return {word for word in words if _is_boolean_setting(word)}


def manifest_modules() -> list[str]:
    """Dotted name of every module under ``src`` that builds a ``ToolManifest``."""
    names = []
    for path, tree in _source_trees().items():
        if builds_manifests(tree):
            parts = path.relative_to(API_ROOT).with_suffix("").parts
            names.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return names


@dataclass(frozen=True)
class BootReport:
    """What the fresh interpreter saw."""

    closed: tuple[str, ...]
    refused: str | None
    mounted: frozenset[str] = field(repr=False)
    declared: frozenset[str] = field(repr=False)
    voice_tools: frozenset[str] = field(repr=False)
    voice_lines: frozenset[str] = field(repr=False)
    voice_unserved: tuple[str, ...] = ()

    def mounted_catalogue(self) -> frozenset[str]:
        """The catalogue the guards read; the test fails with the boot's own words if none."""
        if self.refused is not None:
            pytest.fail(self.refused, pytrace=False)
        return self.mounted


@pytest.fixture(scope="module")
def boot() -> BootReport:
    """The boot step, run once in a fresh interpreter with every gate open."""
    gates = sorted(catalogue_gates())
    completed = subprocess.run(
        [sys.executable, "-c", _BOOT_STEP],
        cwd=API_ROOT,
        env={
            **os.environ,
            **{gate.upper(): "true" for gate in gates},
            "BOOT_STEP_GATES": json.dumps(gates),
            "BOOT_STEP_MANIFEST_MODULES": json.dumps(manifest_modules()),
        },
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    line = next(
        (line for line in completed.stdout.splitlines() if line.startswith(_REPORT_MARK)), None
    )
    assert line is not None, (
        f"the boot step printed no report (exit {completed.returncode}):\n"
        f"{(completed.stdout + completed.stderr)[-3000:]}"
    )
    report = json.loads(line.removeprefix(_REPORT_MARK))
    return BootReport(
        closed=tuple(report["closed"]),
        refused=report["refused"],
        mounted=frozenset(report["mounted"]),
        declared=frozenset(report["declared"]),
        voice_tools=frozenset(report["voice_tools"]),
        voice_lines=frozenset(report["voice_lines"]),
        voice_unserved=tuple(report["voice_unserved"]),
    )


class TestTheGatesAreReadFromTheCode:
    def test_a_gate_is_read_whatever_reads_it(self) -> None:
        """Both accessors and a declared tuple; a comment or a parameter is no gate."""
        source = (
            'if getattr(_get_settings(), "media_enabled", False): ...\n'
            "if _app_settings.sms_enabled: ...\n"
            'FLAGS = (("peers_enabled", "module", "name"),)\n'
            "# gated per account (memory_enabled)\n"
            "def register(iterative_enabled: bool) -> None: ...\n"
            'TEXT = "the section is not enabled"\n'
        )
        assert flag_words(ast.parse(source)) == {"media_enabled", "sms_enabled", "peers_enabled"}

    def test_only_a_registration_mounts(self) -> None:
        assert mounts_manifests(ast.parse("registry.register_tool_manifest(manifest)"))
        assert mounts_manifests(ast.parse("register_agent_manifest(manifest)"))
        assert not mounts_manifests(ast.parse("def register_tool_manifest(self, m): ..."))

    def test_the_scan_finds_what_the_tool_registry_declares(self) -> None:
        """A scan that collapsed would open nothing and pass on everything."""
        declared = {flag for flag, _module, _name in tool_registry._FLAG_GATED_TOOL_MODULES}
        assert declared and declared <= catalogue_gates()

    def test_a_gate_the_default_catalogue_leaves_shut_is_opened(self) -> None:
        """Otherwise this file would read what every other completeness test reads."""
        shut_by_default = {
            gate for gate in catalogue_gates() if Settings.model_fields[gate].default is False
        }
        assert shut_by_default, "no gate of the catalogue is off by default any more"


class TestTheBootStepWithEveryGateOpen:
    def test_every_gate_is_open_in_the_fresh_interpreter(self, boot: BootReport) -> None:
        """A flag the settings ignored would leave its family unread, in silence."""
        assert boot.closed == (), f"asked open, read shut: {boot.closed}"

    def test_the_boot_step_is_not_refused(self, boot: BootReport) -> None:
        """What a deployment mounting every family would meet at startup."""
        assert boot.mounted_catalogue(), "the boot step mounted an empty catalogue"

    def test_every_declared_manifest_is_in_the_catalogue_the_guards_read(
        self, boot: BootReport
    ) -> None:
        """A manifest mounted under a gate this file does not open is read by no guard."""
        unread = sorted(boot.declared - boot.mounted_catalogue() - set(NOT_MOUNTED))
        assert not unread, (
            f"declared, and mounted under no gate this test opens: {unread}. Either a "
            "condition of another shape mounts them (name its setting where the manifest "
            "is registered), or nothing mounts them: declare them in NOT_MOUNTED with "
            "the reason."
        )

    def test_every_domain_the_voice_offers_is_served_by_a_lookup(self, boot: BootReport) -> None:
        """A domain the table offers and no tool a voice can call reads is a switch that
        controls nothing — visible only here, where every family is mounted."""
        boot.mounted_catalogue()
        assert boot.voice_unserved == (), f"offered to the voice, served by no lookup: {boot}"

    def test_the_voice_reads_the_domains_no_default_deployment_mounts(
        self, boot: BootReport
    ) -> None:
        """Media and News sit behind flags off by default: no other test derives their
        lookups. What a voice cannot name (a handle) or a spoken adapter answers is not offered."""
        boot.mounted_catalogue()
        offered = {
            "get_tv_guide_tool",
            "list_cinema_films_tool",
            "list_stream_films_tool",
            "search_films_tool",
            "get_watchlist_tool",
            "list_stream_series_tool",
            "search_series_tool",
            "get_series_watchlist_tool",
            "search_news_tool",
            "search_conversations_tool",
        }
        assert offered <= boot.voice_tools, sorted(offered - boot.voice_tools)
        withheld = {
            "get_tv_broadcast_tool",
            "get_film_details_tool",
            "get_series_details_tool",
            # A film's or a series' TMDB id is a handle a voice cannot name (ADR-401).
            "get_film_directors_works_tool",
            "get_series_creators_works_tool",
            "get_news_article_tool",
            "search_memories_tool",
            "search_sms_tool",
            "get_sms_tool",
        }
        assert not withheld & boot.voice_tools, sorted(withheld & boot.voice_tools)

    def test_every_voice_line_describes_a_lookup_the_voice_holds(self, boot: BootReport) -> None:
        """A line whose tool was renamed describes nothing: the voice then reads the
        catalogue's words, written for a planner, and nothing fails."""
        boot.mounted_catalogue()
        stale = sorted(boot.voice_lines - boot.voice_tools)
        assert not stale, f"telephony_live_tools.txt describes no lookup of the voice: {stale}"

    def test_an_exemption_names_a_manifest_that_exists_and_is_not_mounted(
        self, boot: BootReport
    ) -> None:
        """Shrink-only: an entry that no longer holds is removed, never kept."""
        mounted = boot.mounted_catalogue()
        stale = sorted((set(NOT_MOUNTED) & mounted) | (set(NOT_MOUNTED) - boot.declared))
        assert not stale, f"NOT_MOUNTED entries that no longer hold: {stale}"
