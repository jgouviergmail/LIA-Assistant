"""Guard: the tunnel's metrics travel one path, held equal in every file that names it.

ADR-119 amendment 2026-11-20. On 2026-11-19 the tunnel answered 849 server
errors and saw three outages while the 44 loaded rules stayed silent:
cloudflared runs on the host, outside Prometheus' network, and only the daily
report read it. The path that now carries it crosses five files in five
languages — a systemd unit, the deployment script, the compose file, the
exporter script, the alert rules — and each names the same directory, file or
metric. A path that drifts in one of them leaves the alerts silent with every
test green, so this guard reads all five and holds them equal.
"""

from __future__ import annotations

import ast
import configparser
import importlib.machinery
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
SYSTEMD_DIR = REPO_ROOT / "infrastructure" / "logwatch" / "systemd"
SERVICE = SYSTEMD_DIR / "lia-tunnel-metrics.service"
TIMER = SYSTEMD_DIR / "lia-tunnel-metrics.timer"
SCRIPT = REPO_ROOT / "infrastructure" / "logwatch" / "scripts" / "services" / "cloudflared"
COMPOSE = REPO_ROOT / "docker-compose.prod.yml"
PREPARE = REPO_ROOT / "scripts" / "deploy" / "prepare-prod.ps1"
RULES = REPO_ROOT / "infrastructure" / "observability" / "prometheus" / "alerts-core.yml"
#: Where deploy.sh installs the logwatch service scripts (step 4/7).
INSTALLED_SCRIPTS_DIR = "/etc/logwatch/scripts/services/"
#: node-exporter sees the host's / here (docker-compose.prod.yml, ``/:/host:ro``).
HOST_MOUNT = "/host"
#: The production host's interpreter (Raspberry Pi OS, measured 2026-11-20: 3.13.5).
HOST_PYTHON = (3, 13)
_METRIC = re.compile(r"\blia_tunnel_[a-z_]+")


def _unit(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(path.read_text(encoding="utf-8"))
    return parser


def _exec_start() -> list[str]:
    return _unit(SERVICE)["Service"]["ExecStart"].split()


def _argument(name: str) -> str:
    arguments = _exec_start()
    return arguments[arguments.index(name) + 1]


def _textfile() -> str:
    return _argument("--textfile")


def _load_script() -> ModuleType:
    loader = importlib.machinery.SourceFileLoader("tunnel_wiring_cloudflared", str(SCRIPT))
    spec = importlib.util.spec_from_loader("tunnel_wiring_cloudflared", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def _rule_expressions() -> dict[str, str]:
    parsed = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    return {
        rule["alert"]: rule["expr"]
        for group in parsed["groups"]
        for rule in group["rules"]
        if "alert" in rule
    }


def _deploy_block() -> str:
    text = PREPARE.read_text(encoding="utf-8")
    begin = text.index("# --- tunnel-metrics-begin ---")
    return text[begin : text.index("# --- tunnel-metrics-end ---", begin)]


class TestTheUnitsReachTheHostIntact:
    def test_the_units_are_checked_out_with_lf_whatever_the_platform(self) -> None:
        """No shebang, so the bundle's LF pass never sees them: the attribute decides."""
        paths = [str(path.relative_to(REPO_ROOT).as_posix()) for path in (SERVICE, TIMER)]
        answer = subprocess.run(
            ["git", "check-attr", "-z", "--stdin", "eol"],
            input=b"\0".join(path.encode("utf-8") for path in paths),
            capture_output=True,
            check=True,
            cwd=REPO_ROOT,
        ).stdout.split(b"\0")
        values = {answer[i].decode(): answer[i + 2].decode() for i in range(0, len(answer) - 2, 3)}
        assert values == dict.fromkeys(paths, "lf")

    def test_the_deployment_installs_the_units_of_this_directory_and_enables_the_timer(
        self,
    ) -> None:
        block = _deploy_block()
        assert "for unit in lia-tunnel-metrics.service lia-tunnel-metrics.timer; do" in block
        assert "tr -d '\\r'" in block
        assert "systemctl enable --now lia-tunnel-metrics.timer" in block
        # Only where the tunnel runs: elsewhere the timer would report a blind source.
        assert "systemctl cat cloudflared.service" in block
        assert sorted(path.name for path in SYSTEMD_DIR.iterdir()) == [SERVICE.name, TIMER.name]

    def test_the_timer_starts_the_service(self) -> None:
        assert _unit(TIMER)["Timer"]["Unit"] == SERVICE.name


class TestOneDirectoryOneFile:
    def test_the_service_runs_the_script_where_the_deployment_installs_it(self) -> None:
        arguments = _exec_start()
        assert arguments[:2] == ["/usr/bin/python3", "-I"]
        assert arguments[2] == INSTALLED_SCRIPTS_DIR + SCRIPT.name
        assert f'sudo cp "$script" {INSTALLED_SCRIPTS_DIR}' in PREPARE.read_text(encoding="utf-8")

    def test_systemd_creates_the_directories_the_script_writes(self) -> None:
        state_directories = _unit(SERVICE)["Service"]["StateDirectory"].split()
        written = {
            str(Path(_textfile()).parent.as_posix()),
            _argument("--state-dir"),
        }
        assert {f"/var/lib/{name}" for name in state_directories} == written

    def test_node_exporter_reads_the_directory_the_service_writes(self) -> None:
        compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
        command = compose["services"]["node-exporter"]["command"]
        directory = Path(_textfile()).parent.as_posix()
        assert f"--collector.textfile.directory={HOST_MOUNT}{directory}" in command
        assert any(
            volume.startswith("/:/host")
            for volume in compose["services"]["node-exporter"]["volumes"]
        )

    def test_the_staleness_rule_matches_the_file_the_collector_reports(self) -> None:
        """node-exporter names a textfile by its FULL path as it sees it (measured, 1.12.1)."""
        expression = _rule_expressions()["TunnelMetricsStale"]
        patterns = set(re.findall(r'node_textfile_mtime_seconds\{file=~"([^"]+)"\}', expression))
        assert len(patterns) == 1
        (pattern,) = patterns
        assert re.fullmatch(pattern.replace("\\\\", "\\"), f"{HOST_MOUNT}{_textfile()}")


class TestEveryMetricWrittenIsRead:
    def test_what_the_script_writes_is_what_the_rules_and_the_diagnosis_read(self) -> None:
        from src.domains.diagnostics.query_catalogue import QUERY_CATALOGUE

        script = _load_script()
        written = {
            *script.RELAYED_COUNTERS.values(),
            script.SERVER_ERRORS_TOTAL,
            script.OUTAGES_TOTAL,
            script.SOURCE_UP,
        }
        read = {name for expr in _rule_expressions().values() for name in _METRIC.findall(expr)}
        read |= {
            name
            for query in QUERY_CATALOGUE.values()
            for name in query.external_metrics
            if _METRIC.fullmatch(name)
        }
        assert read == written

    def test_the_exporter_counts_within_the_window_the_outage_rule_reads(self) -> None:
        """Periods read late are not counted; the horizon IS the rule's hour."""
        expression = _rule_expressions()["TunnelOriginOutagesRepeated"]
        (offset,) = set(re.findall(r"offset (\d+)([hm])", expression))
        minutes = int(offset[0]) * (60 if offset[1] == "h" else 1)
        assert _load_script().OUTAGE_COUNT_HORIZON_MINUTES == minutes


class TestTheHostRunsIt:
    def test_the_script_parses_on_the_host_python(self) -> None:
        """The production host runs Python 3.13 (measured): no syntax newer than it."""
        ast.parse(SCRIPT.read_text(encoding="utf-8"), feature_version=HOST_PYTHON)

    def test_a_hung_listener_never_holds_the_timer(self) -> None:
        timeout = _unit(SERVICE)["Service"]["TimeoutStartSec"]
        assert timeout.endswith("s") and int(timeout[:-1]) > 0
