"""The tunnel's failures reach Prometheus, not only the morning report (ADR-119).

Measured on production, 2026-11-19: the tunnel answered 849 server errors and
failed 156 requests on an unreachable origin, and the alerting chain — 44 rules
loaded, none in error — said nothing, because Prometheus never saw the tunnel:
cloudflared runs on the host, its counters listen on the host's loopback, and
only the daily report read them. The report itself read the day's failures one
day late.

The same script now writes them, every minute, for node-exporter's textfile
collector: the tunnel's own counters relayed, the sum of its 5xx responses, and
the outage periods its journal shows — the report's own rule (two minutes apart
or less is one period). The place in the journal and the count live in ONE
state file, written together: journalctl prints the cursor after what it read
(``--show-cursor``, again when nothing is new — measured on systemd 257, which
also refuses ``--since`` beside a cursor), so the first run starts at the
journal's end and counts nothing.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import ModuleType

import pytest
from prometheus_client.parser import text_string_to_metric_families

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
SCRIPT = REPO_ROOT / "infrastructure" / "logwatch" / "scripts" / "services" / "cloudflared"


def _load() -> ModuleType:
    """Load the extensionless service script as a module, writing no bytecode beside it."""
    loader = importlib.machinery.SourceFileLoader("logwatch_cloudflared_exporter", str(SCRIPT))
    spec = importlib.util.spec_from_loader("logwatch_cloudflared_exporter", loader)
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


CF = _load()

METRICS = """# HELP cloudflared_tunnel_total_requests Amount of requests proxied
# TYPE cloudflared_tunnel_total_requests counter
cloudflared_tunnel_total_requests 19795
cloudflared_tunnel_request_errors 368
cloudflared_tunnel_ha_connections 4
cloudflared_tunnel_response_by_code{status_code="200"} 12570
cloudflared_tunnel_response_by_code{status_code="500"} 132
cloudflared_tunnel_response_by_code{status_code="502"} 3
process_start_time_seconds 1.79223577926e+09
go_goroutines 42
"""
METRICS_WITHOUT_5XX = """cloudflared_tunnel_total_requests 10
cloudflared_tunnel_response_by_code{status_code="200"} 10
"""
CURSOR = "s=0123abcd;i=42;b=feed;m=1;t=2;x=3"
CURSOR_AFTER_READ = "s=0123abcd;i=4f;b=feed;m=9;t=a;x=b"
#: 2026-11-19 09:45 Paris: the run's instant in the tests that read the lines below.
NOW = datetime.fromisoformat("2026-11-19T09:45:00+01:00").timestamp()


def _line(local: str, message: str, *, day: str = "2026-11-19") -> str:
    """One ``journalctl --output=short-iso`` line of the tunnel unit (UTC+1, November)."""
    return f"{day}T{local}+01:00 host cloudflared[812]: {day}T00:00:00Z {message}"


def _origin_down(local: str, port: int = 8000, *, day: str = "2026-11-19") -> str:
    return _line(
        local,
        'ERR  error="Unable to reach the origin service. The service may be down or it may '
        f"not be responding to traffic from cloudflared: dial tcp [::1]:{port}: connect: "
        f'connection refused" connIndex=0 event=1 ingressRule=0 '
        f"originService=http://localhost:{port}",
        day=day,
    )


def _client_gone(local: str) -> str:
    return _line(
        local,
        'ERR  error="Incoming request ended abruptly: context canceled" connIndex=1 event=1 '
        "ingressRule=1 originService=http://localhost:3000",
    )


class _Journal:
    """A ``journalctl`` answering the exporter's two commands as systemd 257 does."""

    def __init__(
        self,
        *,
        tail: str | None = None,
        lines: list[str] | None = None,
        cursor_after: str = CURSOR_AFTER_READ,
    ) -> None:
        self.tail = tail
        self.lines = lines or []
        self.cursor_after = cursor_after
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str]) -> bytes:
        self.commands.append(command)
        if "--lines=1" in command:
            if self.tail is None:
                return b"-- No entries --\n"
            return f"{self.tail}\n-- cursor: {CURSOR}\n".encode()
        after = next(arg for arg in command if arg.startswith("--after-cursor="))
        if not self.lines:  # nothing new: journalctl still shows the cursor it stands on
            return f"-- No entries --\n-- cursor: {after.split('=', 1)[1]}\n".encode()
        return ("\n".join(self.lines) + f"\n-- cursor: {self.cursor_after}\n").encode()


def _counters(url: str) -> str:
    return METRICS


def _no_counters(url: str) -> str:
    raise OSError("refused")


def _export(
    tmp_path: Path,
    journal: Callable[[list[str]], bytes],
    fetch: Callable[[str], str] = _counters,
    now: float = NOW,
) -> dict[str, dict[tuple[tuple[str, str], ...], float]]:
    textfile = tmp_path / "textfile" / "lia_tunnel.prom"
    textfile.parent.mkdir(exist_ok=True)
    CF.export_textfile(textfile, tmp_path / "state", {}, run=journal, fetch=fetch, now=now)
    return _samples(textfile.read_text(encoding="utf-8"))


def _state(tmp_path: Path) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(
        (tmp_path / "state" / CF.EXPORTER_STATE_FILE).read_text(encoding="utf-8")
    )
    return loaded


def _samples(text: str) -> dict[str, dict[tuple[tuple[str, str], ...], float]]:
    """``{metric: {sorted labels: value}}``, through the reference exposition parser."""
    found: dict[str, dict[tuple[tuple[str, str], ...], float]] = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            found.setdefault(sample.name, {})[tuple(sorted(sample.labels.items()))] = sample.value
    return found


def _minute(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() // 60)


class TestTheJournalIsReadAfterOnePlace:
    def test_the_first_run_starts_at_the_end_of_the_journal_and_counts_nothing(
        self, tmp_path: Path
    ) -> None:
        journal = _Journal(tail=_origin_down("09:38:50"))

        samples = _export(tmp_path, journal)

        assert samples["lia_tunnel_origin_outages_total"] == {(): 0}
        assert _state(tmp_path)["cursor"] == CURSOR
        (command,) = journal.commands
        assert "--show-cursor" in command and "--lines=1" in command
        assert not any(arg.startswith(("--since", "--cursor-file")) for arg in command)

    def test_an_empty_journal_keeps_no_place_and_is_still_read(self, tmp_path: Path) -> None:
        samples = _export(tmp_path, _Journal(tail=None))

        assert samples["lia_tunnel_source_up"][(("source", "journal"),)] == 1
        assert _state(tmp_path)["cursor"] is None

    def test_later_runs_read_after_the_kept_cursor_and_keep_the_next_one(
        self, tmp_path: Path
    ) -> None:
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        journal = _Journal(lines=[_client_gone("09:30:00")])

        _export(tmp_path, journal)

        (command,) = journal.commands
        assert f"--after-cursor={CURSOR}" in command and "--show-cursor" in command
        # systemd 257 refuses --since beside a cursor (measured on the host).
        assert not any(arg.startswith(("--since", "--cursor-file")) for arg in command)
        assert _state(tmp_path)["cursor"] == CURSOR_AFTER_READ

    def test_nothing_new_keeps_the_same_place(self, tmp_path: Path) -> None:
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))

        _export(tmp_path, _Journal(lines=[]))

        assert _state(tmp_path)["cursor"] == CURSOR

    def test_the_place_and_the_count_are_saved_before_the_counters_are_asked(
        self, tmp_path: Path
    ) -> None:
        """Up to five endpoints are tried; a run cut there must not lose what it read."""
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        seen_at_fetch: list[dict[str, object]] = []

        def fetch(url: str) -> str:
            seen_at_fetch.append(_state(tmp_path))
            return METRICS

        _export(tmp_path, _Journal(lines=[_origin_down("09:38:00")]), fetch=fetch)

        assert seen_at_fetch[0]["cursor"] == CURSOR_AFTER_READ
        assert seen_at_fetch[0]["outages"] == 1


class TestOutagesAreCountedAsTheReportGroupsThem:
    def test_failures_two_minutes_apart_are_one_outage_three_are_two(self, tmp_path: Path) -> None:
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        journal = _Journal(
            lines=[
                _origin_down("09:38:10"),
                _client_gone("09:38:20"),  # a tab closed is no outage
                _origin_down("09:39:05", port=3000),
                _origin_down("09:41:59"),  # 09:39 -> 09:41: two minutes, same outage
                _origin_down("09:44:00"),  # 09:41 -> 09:44: a new one
            ]
        )

        samples = _export(tmp_path, journal)

        assert samples["lia_tunnel_origin_outages_total"] == {(): 2}

    def test_an_outage_that_spans_two_runs_is_counted_once(self, tmp_path: Path) -> None:
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        _export(tmp_path, _Journal(lines=[_origin_down("09:40:30")]))

        samples = _export(tmp_path, _Journal(lines=[_origin_down("09:42:10")]))

        assert samples["lia_tunnel_origin_outages_total"] == {(): 1}

    def test_periods_read_late_are_not_announced_as_this_hour(self, tmp_path: Path) -> None:
        """A timer stopped for two days, started again: six periods read in one run.

        Counted, the hourly rule read them as six outages « in the last hour » —
        a false critical page (cold review, 2026-11-20). Only the periods that
        opened within the horizon count; the older ones are the daily report's.
        """
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        backlog = [
            _origin_down("10:00:00", day="2026-11-17"),
            _origin_down("14:00:00", day="2026-11-17"),
            _origin_down("08:00:00", day="2026-11-18"),
            _origin_down("12:00:00", day="2026-11-18"),
            _origin_down("08:50:00"),  # 2026-11-19, 55 minutes before the run
            _origin_down("09:40:00"),
        ]

        samples = _export(tmp_path, _Journal(lines=backlog))

        assert samples["lia_tunnel_origin_outages_total"] == {(): 2}

    def test_the_hour_the_clock_goes_back_never_merges_two_outages(self) -> None:
        """2026-10-25, Paris: 02:55 summer time, then 02:05 winter time — ten minutes later.

        Read as local wall minutes, the second sits fifty minutes BEFORE the first and
        joined its period; read as instants (ADR-318), it opens its own.
        """
        refused = (
            'ERR  error="Unable to reach the origin service. The service may be down or it may '
            "not be responding to traffic from cloudflared: dial tcp [::1]:8000: connect: "
            'connection refused" connIndex=0 event=1 ingressRule=0 '
            "originService=http://localhost:8000"
        )
        state = CF.ExporterState()

        CF.count_outages(
            state,
            [
                f"2026-10-25T02:55:00+02:00 host cloudflared[812]: 2026-10-25T00:55:00Z {refused}",
                f"2026-10-25T02:05:00+01:00 host cloudflared[812]: 2026-10-25T01:05:00Z {refused}",
            ],
            _minute("2026-10-25T02:10:00+01:00"),
        )

        assert state.outages == 2

    def test_the_report_and_the_exporter_share_one_rule(self) -> None:
        minutes = ["2026-11-19 09:38", "2026-11-19 09:40", "2026-11-19 09:43"]
        periods = CF.outage_periods(Counter(minutes))
        state = CF.ExporterState()
        CF.count_outages(
            state,
            [_origin_down("09:38:00"), _origin_down("09:40:00"), _origin_down("09:43:00")],
            _minute("2026-11-19T09:45:00+01:00"),
        )

        assert len(periods) == state.outages == 2


class TestTheCountersAreRelayed:
    def test_the_tunnel_counters_are_relayed_with_their_labels(self, tmp_path: Path) -> None:
        samples = _export(tmp_path, _Journal(tail=None))

        assert samples["lia_tunnel_requests_total"] == {(): 19795}
        assert samples["lia_tunnel_responses_total"] == {
            (("status_code", "200"),): 12570,
            (("status_code", "500"),): 132,
            (("status_code", "502"),): 3,
        }
        assert samples["lia_tunnel_source_up"][(("source", "counters"),)] == 1

    def test_the_server_errors_are_summed_and_written_before_the_first_one(
        self, tmp_path: Path
    ) -> None:
        """A code's own series appears with its first occurrence, which increase() never
        counts: 200 × 502 on a code never seen were silent (cold review, 2026-11-20)."""
        assert _export(tmp_path, _Journal(tail=None))["lia_tunnel_server_errors_total"] == {(): 135}
        quiet = _export(tmp_path, _Journal(lines=[]), fetch=lambda url: METRICS_WITHOUT_5XX)
        assert quiet["lia_tunnel_server_errors_total"] == {(): 0}

    def test_only_what_a_reader_uses_is_relayed(self, tmp_path: Path) -> None:
        samples = _export(tmp_path, _Journal(tail=None))

        assert set(samples) == {
            "lia_tunnel_requests_total",
            "lia_tunnel_responses_total",
            "lia_tunnel_server_errors_total",
            "lia_tunnel_origin_outages_total",
            "lia_tunnel_source_up",
        }


class TestABlindSourceIsNamed:
    def test_unreachable_counters_are_said_and_never_written_as_zero(self, tmp_path: Path) -> None:
        samples = _export(tmp_path, _Journal(tail=None), fetch=_no_counters)

        assert samples["lia_tunnel_source_up"][(("source", "counters"),)] == 0
        assert not {
            "lia_tunnel_requests_total",
            "lia_tunnel_responses_total",
            "lia_tunnel_server_errors_total",
        } & set(samples)

    def test_an_unreadable_journal_keeps_the_place_and_the_count_and_says_so(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _export(tmp_path, _Journal(tail=_client_gone("09:00:00")))
        _export(tmp_path, _Journal(lines=[_origin_down("09:38:00")]))
        before = _state(tmp_path)

        def broken(command: list[str]) -> bytes:
            raise CF.JournalUnavailable("TimeoutExpired")

        samples = _export(tmp_path, broken)

        assert samples["lia_tunnel_source_up"][(("source", "journal"),)] == 0
        assert samples["lia_tunnel_origin_outages_total"] == {(): 1}
        assert _state(tmp_path) == before
        assert "journal unreadable (TimeoutExpired)" in capsys.readouterr().err

    def test_a_cursor_of_an_unknown_shape_is_said_never_silently_replaced(
        self, tmp_path: Path
    ) -> None:
        """Re-placed every run, a cursor this script could not recognise counted nothing
        while the journal read as healthy (cold review, 2026-11-20)."""

        def odd_cursor(command: list[str]) -> bytes:
            return b"some line\n-- cursor: S=NOT-HEX\n"

        samples = _export(tmp_path, odd_cursor)

        assert samples["lia_tunnel_source_up"][(("source", "journal"),)] == 0

    def test_a_stored_cursor_of_an_unknown_shape_is_never_handed_to_journalctl(
        self, tmp_path: Path
    ) -> None:
        state = tmp_path / "state"
        state.mkdir()
        (state / CF.EXPORTER_STATE_FILE).write_text(
            json.dumps({"cursor": "half-written", "outages": 3, "last_down_minute": None}),
            encoding="utf-8",
        )
        journal = _Journal(tail=_client_gone("09:00:00"))

        samples = _export(tmp_path, journal)

        (command,) = journal.commands
        assert "--lines=1" in command  # placed again at the end, the count kept
        assert samples["lia_tunnel_origin_outages_total"] == {(): 3}


class TestTheFilesAreWhatTheirReadersExpect:
    def test_the_write_is_atomic_and_leaves_nothing_beside_the_file(self, tmp_path: Path) -> None:
        _export(tmp_path, _Journal(tail=None))

        directory = tmp_path / "textfile"
        assert [path.name for path in directory.iterdir()] == ["lia_tunnel.prom"]
        assert (directory / "lia_tunnel.prom").read_text(encoding="utf-8").endswith("\n")
        assert [path.name for path in (tmp_path / "state").iterdir()] == [CF.EXPORTER_STATE_FILE]

    def test_a_damaged_state_starts_over_and_says_so(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        state = tmp_path / "state"
        state.mkdir()
        (state / CF.EXPORTER_STATE_FILE).write_text("{not json", encoding="utf-8")

        samples = _export(tmp_path, _Journal(tail=None))

        assert samples["lia_tunnel_origin_outages_total"] == {(): 0}
        assert "state damaged" in capsys.readouterr().err

    def test_the_state_round_trips(self, tmp_path: Path) -> None:
        path = tmp_path / "state.json"
        kept = CF.ExporterState(cursor=CURSOR, outages=7, last_down_minute=29_000_000)
        CF.save_exporter_state(path, kept)

        assert CF.load_exporter_state(path) == kept


class TestTheTimerRunsTheScript:
    def test_the_exporter_mode_runs_without_journalctl_and_says_the_journal_is_blind(
        self, tmp_path: Path
    ) -> None:
        empty_path = tmp_path / "no-commands"
        empty_path.mkdir()
        textfile = tmp_path / "lia_tunnel.prom"

        done = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--textfile",
                str(textfile),
                "--state-dir",
                str(tmp_path / "state"),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={
                "PATH": str(empty_path),
                "LIA_CLOUDFLARED_METRICS_URL": "http://127.0.0.1:9/metrics",
            },
            timeout=60,
            check=False,
        )

        assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
        assert done.stdout == b""  # the report is never printed in exporter mode
        assert b"journal unreadable" in done.stderr
        samples = _samples(textfile.read_text(encoding="utf-8"))
        assert samples["lia_tunnel_source_up"] == {
            (("source", "counters"),): 0,
            (("source", "journal"),): 0,
        }
