"""The stalled-sweep alert's window holds the slowest sweep the setting accepts (ADR-427).

``LiaMailboxSweepStalled`` fires when, over a window an environment's thresholds give, no
tick of the sweep of LIA's own mailbox ended and no mailbox was served. The sweep's cadence
is a setting (``LIA_MAILBOX_SWEEP_INTERVAL_SECONDS``) the rule cannot read: a window
shorter than the slowest cadence the setting accepts would call « stalled » a sweep that
only waits for its next tick. The two bounds live in two files; this module holds them
together, and holds the rule to the two counters the sweep exports at zero.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from dotenv import dotenv_values

from src.core.config.lia_mailbox import LiaMailboxSettings
from src.infrastructure.scheduler.lia_mailbox_sweep import PassOutcome
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_PROMETHEUS = repo_root_or_skip() / "infrastructure" / "observability" / "prometheus"
_THRESHOLDS = _PROMETHEUS / "thresholds"
_ENVIRONMENTS = ("production", "staging", "development")
_WINDOW_KEY = "ALERT_CORE_LIA_MAILBOX_SWEEP_STALL_WINDOW"
_ALERT = "LiaMailboxSweepStalled"
#: How many of the slowest sweeps the window holds: one tick may be late by its jitter and
#: by the pass it follows, a second one is the margin.
_SWEEPS_IN_WINDOW = 2

_DURATION = re.compile(r"(\d+)([smhd])")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3_600, "d": 86_400}


def duration_seconds(written: str) -> int:
    """Read a Prometheus duration (``30m``, ``2h``, ``1h30m``) as seconds.

    Args:
        written: The duration as a rule writes it.

    Returns:
        Its length in seconds.

    Raises:
        ValueError: The text is not a duration this reader knows whole.
    """
    parts = _DURATION.findall(written)
    if not parts or "".join(f"{count}{unit}" for count, unit in parts) != written:
        raise ValueError(f"not a duration: {written!r}")
    return sum(int(count) * _UNIT_SECONDS[unit] for count, unit in parts)


def _slowest_sweep_seconds() -> int:
    """The longest interval the sweep's setting accepts, read from the setting itself."""
    field = LiaMailboxSettings.model_fields["lia_mailbox_sweep_interval_seconds"]
    (bound,) = [constraint.le for constraint in field.metadata if hasattr(constraint, "le")]
    return int(bound)


def _rule(rules_file: Path) -> dict[str, object]:
    document = yaml.safe_load(rules_file.read_text(encoding="utf-8"))
    (rule,) = [
        rule
        for group in document["groups"]
        for rule in group["rules"]
        if rule.get("alert") == _ALERT
    ]
    return dict(rule)


@pytest.mark.parametrize("environment", _ENVIRONMENTS)
def test_the_stall_window_holds_two_of_the_slowest_sweeps(environment: str) -> None:
    written = dotenv_values(_THRESHOLDS / f"{environment}.env")[_WINDOW_KEY]
    assert written is not None

    assert duration_seconds(written) >= _SWEEPS_IN_WINDOW * _slowest_sweep_seconds(), (
        f"{environment}: a sweep every {_slowest_sweep_seconds()} s is accepted by the setting "
        f"and would be called stalled by a window of {written}"
    )


@pytest.mark.parametrize("rules_file", ["alerts-core.yml", "alerts-core.development.yml"])
def test_the_rule_reads_both_counters_over_one_window(rules_file: str) -> None:
    """A pass that ended AND a mailbox served are read over the same window."""
    expression = str(_rule(_PROMETHEUS / rules_file)["expr"])

    windows = re.findall(r"(lia_mailbox_\w+_total)(?:\{[^}]*\})?\[(\w+)\]", expression)

    assert {metric for metric, _ in windows} == {
        "lia_mailbox_sweep_passes_total",
        "lia_mailbox_sweeps_total",
    }
    assert len({window for _, window in windows}) == 1


def test_a_failed_pass_is_the_only_one_the_rule_leaves_out() -> None:
    """What ends by decision is no stall: the rule names the one outcome that is none."""
    expression = str(_rule(_PROMETHEUS / "alerts-core.yml")["expr"])

    (left_out,) = re.findall(r'lia_mailbox_sweep_passes_total\{outcome!="(\w+)"\}', expression)

    assert left_out == PassOutcome.FAILED.value
    # A mailbox the sweep served and failed on is still a sweep that runs: none left out.
    assert "lia_mailbox_sweeps_total{" not in expression


@pytest.mark.parametrize(
    ("written", "seconds"),
    [("30m", 1_800), ("2h", 7_200), ("1h30m", 5_400), ("45s", 45), ("1d", 86_400)],
)
def test_a_duration_is_read_as_seconds(written: str, seconds: int) -> None:
    assert duration_seconds(written) == seconds


@pytest.mark.parametrize("written", ["", "30", "m", "30 m", "30m ", "1.5h", "30x"])
def test_what_is_no_duration_is_refused(written: str) -> None:
    with pytest.raises(ValueError):
        duration_seconds(written)
