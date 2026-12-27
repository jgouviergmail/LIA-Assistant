#!/usr/bin/env python3
"""The conventions of the Grafana dashboards, as a check and as a repair.

The dashboards are the operator's control panel: thirty-odd files written one
panel at a time, by hand, over a year. On 2026-12-03 every query of every panel
answered without an error and yet twenty-four panels read a metric nothing
writes, nineteen queries could not return what their title said, seventy-five
graphs sampled five minutes out of every ten to thirty, and six dashboards
carried duplicate or missing panel ids. Nothing was broken enough to be seen.

This module holds what « right » means, in two halves:

* **what a machine can repair** — the top-level skeleton, the datasource
  references, the panel ids, the option defaults, the query mode of a
  single-value panel, the zero fallback of a labelled expression, the file's
  canonical text. ``--fix`` rewrites the files; the check then compares each
  file to its own repaired form, so a hand edit is re-normalised, never argued
  with;
* **what only a person can decide** — a matcher on a label the series does not
  carry, two sides of a division that cannot pair, a window shorter than the
  step that samples it, a panel with no description. Those are findings.

Usage (from any directory):
    python scripts/observability/dashboard_lint.py           # check, exit 1 on a finding
    python scripts/observability/dashboard_lint.py --fix     # repair what a machine can
    python scripts/observability/dashboard_lint.py --json    # the findings as JSON

Standard library plus PyYAML. Reference: ``docs/technical/GRAFANA_DASHBOARDS.md``
(« Conventions »), ADR-333.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_DIR = REPO_ROOT / "infrastructure" / "observability" / "grafana" / "dashboards"
#: The reference document whose catalogue lists every dashboard.
CATALOGUE = REPO_ROOT / "docs" / "technical" / "GRAFANA_DASHBOARDS.md"


def _load(name: str, path: Path) -> ModuleType:
    """Load a sibling script by path, registered so that its dataclasses resolve."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


series = _load("dashboard_series", Path(__file__).with_name("dashboard_series.py"))
promql = series.promql
measurer = series.measurer

# --------------------------------------------------------------- the owner's choices
#: Held by ``test_grafana_dashboard_conventions_guard.py`` (2026-10-03).
DEFAULT_RANGE = "now-7d"
#: The dashboards read over hours rather than days (uid -> default range, refresh).
SHORT_RANGE = {"06-logs-traces": ("now-4h", "30s")}
WEEK_REFRESH = "5m"
LINK = {
    "title": "LIA dashboards",
    "type": "dashboards",
    "tags": ["lia"],
    "asDropdown": True,
    "includeVars": False,
    "keepTime": False,
    "targetBlank": False,
    "icon": "external link",
    "tooltip": "",
    "url": "",
}

# ------------------------------------------------------------------- the conventions
SCHEMA_VERSION = 38
UID = re.compile(r"(\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*")
TAG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
#: What English text does not carry — accented letters, and the small words of French:
#: every text of a dashboard is English. A heuristic, tuned on the sixty-three French
#: titles and descriptions it had to find on 2026-12-03.
NOT_ENGLISH = re.compile(
    r"[àâçéèêëîïôùûüœ]|\b(?:par|des|les|une|dans|avec|qui|aux)\b", re.IGNORECASE
)

PROMETHEUS = {"type": "prometheus", "uid": "${datasource}"}
LOKI = {"type": "loki", "uid": "${datasource_loki}"}
TEMPO = {"type": "tempo", "uid": "${datasource_tempo}"}
POSTGRES = {"type": "grafana-postgresql-datasource", "uid": "postgres-product-readonly"}
MIXED = {"type": "datasource", "uid": "-- Mixed --"}
DATASOURCES = {"prometheus": PROMETHEUS, "loki": LOKI, "tempo": TEMPO, "postgres": POSTGRES}
#: The variable each templated datasource is selected through, in declaration order.
DATASOURCE_VARIABLES = {
    "prometheus": ("datasource", "Data source"),
    "loki": ("datasource_loki", "Loki"),
    "tempo": ("datasource_tempo", "Tempo"),
}

#: Marks drawn on every time axis. A restart resets every counter of the API and
#: explains a gap; a firing alert is the reason an operator opened the dashboard.
#: The second is off until switched on: a long-firing alert would shade a week.
#: The first is drawn faint: it is context, and a week of restarts must not cover
#: the series it explains.
ANNOTATIONS = {
    "list": [
        {
            "builtIn": 1,
            "datasource": {"type": "grafana", "uid": "-- Grafana --"},
            "enable": True,
            "hide": True,
            "iconColor": "rgba(0, 211, 255, 1)",
            "name": "Annotations & Alerts",
            "type": "dashboard",
        },
        {
            "datasource": PROMETHEUS,
            "enable": True,
            "expr": 'container_start_time_seconds{name=~"lia-api-(dev|prod)"} * 1000',
            "hide": False,
            "iconColor": "rgba(110, 159, 255, 0.35)",
            "name": "API restarts",
            "step": "5m",
            "titleFormat": "API restarted",
            "useValueForTime": True,
        },
        {
            "datasource": PROMETHEUS,
            "enable": False,
            # AlertingHeartbeat (`severity: none`) fires while all is well: not a mark.
            "expr": 'ALERTS{alertstate="firing", severity!="none"}',
            "hide": False,
            "iconColor": "red",
            "name": "Firing alerts",
            "step": "5m",
            "tagKeys": "severity",
            "titleFormat": "{{alertname}}",
        },
    ]
}

ROW = "row"
#: Panels that draw one figure per series: their queries are instant.
INSTANT_TYPES = frozenset({"gauge", "bargauge", "piechart", "barchart", "table", "geomap"})
#: Panels that draw a line over the dashboard's range.
RANGE_TYPES = frozenset({"timeseries", "heatmap"})
ALLOWED_TYPES = INSTANT_TYPES | RANGE_TYPES | {"stat", "logs", "text", ROW}
#: Panels whose figures need a unit to be read.
UNIT_TYPES = frozenset({"timeseries", "stat", "gauge", "bargauge", "piechart", "barchart"})
#: A window in a range panel is the step's own, or deliberately long (an hour and more).
LONG_WINDOW_SECONDS = 3600.0
STEP_WINDOW = "$__rate_interval"
#: Grafana's date units read their value as milliseconds since the epoch.
DATE_UNIT_PREFIX = "dateTime"
#: Units that say « per second »: false on a count read through ``increase()``.
PER_SECOND_UNITS = frozenset(
    {
        "cps", "ops", "reqps", "rps", "wps", "iops", "eps", "mps", "recps", "rowsps", "pps",
        "binBps", "Bps", "binbps", "bps",
    }
)  # fmt: skip
#: Panels that show one figure per series, in letters as large as the panel.
SINGLE_FIGURE_TYPES = frozenset({"stat", "gauge", "bargauge"})
#: What such a panel says when it has nothing to show, by what it reads
#: (``dashboard_series.reading``).
NO_VALUE = {"events": "0", "ratio": "n/a", "quantile": "n/a"}
#: The ways a panel writes « zero » as its text for no value.
ZERO_TEXTS = frozenset({"0", "0.0", "0 s", "0s"})
#: How many times, and how far apart, a held file is tried again before the repair gives up.
WRITE_ATTEMPTS = 5
WRITE_RETRY_SECONDS = 0.3
#: The override that keeps a zero fallback drawn and out of the legend and the tooltip.
HIDDEN_FALLBACK = {
    "id": "custom.hideFrom",
    "value": {"legend": True, "tooltip": True, "viz": False},
}
#: Option defaults per panel type: set where the panel does not say otherwise.
OPTION_DEFAULTS: dict[str, dict[str, Any]] = {
    "timeseries": {
        "legend": {"calcs": [], "displayMode": "list", "placement": "bottom", "showLegend": True},
        "tooltip": {"mode": "multi", "sort": "desc"},
    },
    "stat": {
        "colorMode": "value",
        "graphMode": "none",
        "justifyMode": "auto",
        "orientation": "auto",
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "textMode": "auto",
    },
    "gauge": {
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "showThresholdLabels": False,
        "showThresholdMarkers": True,
    },
    "bargauge": {
        "displayMode": "gradient",
        "orientation": "horizontal",
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "showUnfilled": True,
    },
    "piechart": {
        "legend": {"displayMode": "list", "placement": "right", "showLegend": True},
        "pieType": "donut",
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "tooltip": {"mode": "single", "sort": "none"},
    },
}
#: Options every panel of a type shares, whatever it said before.
OPTION_FORCED: dict[str, dict[str, Any]] = {
    "timeseries": {"tooltip": {"mode": "multi", "sort": "desc"}},
}
_VARIABLE = re.compile(r"\$\{(\w+)(?::\w+)?\}|\[\[(\w+)\]\]|\$(\w+)")
_LEGEND = re.compile(r"\{\{\s*([a-zA-Z_]\w*)\s*\}\}")
_LOKI_FIXED_WINDOW = re.compile(r"\[\d+(?:ms|[smhdw])\]")
_LABEL_VALUES = re.compile(r"\s*label_values\(\s*(.+)\s*,\s*(\w+)\s*\)\s*", re.DOTALL)


class Finding(NamedTuple):
    """One thing a dashboard gets wrong."""

    dashboard: str
    panel: str
    code: str
    message: str

    def __str__(self) -> str:
        where = f"{self.dashboard} · {self.panel}" if self.panel else self.dashboard
        return f"[{self.code}] {where}: {self.message}"


# ------------------------------------------------------------------------- reading


def all_panels(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Every panel of a dashboard, rows included, a collapsed row's children after it."""
    found: list[dict[str, Any]] = []
    for panel in dashboard.get("panels") or []:
        found.append(panel)
        if panel.get("type") == ROW:
            found.extend(panel.get("panels") or [])
    return found


def datasource_kind(reference: Any) -> str | None:
    """Which datasource a reference names, in whatever form it was written."""
    if reference is None:
        return None
    text = (
        f"{reference.get('type', '')} {reference.get('uid', '')}"
        if isinstance(reference, dict)
        else str(reference)
    ).lower()
    for kind in ("loki", "tempo", "postgres"):
        if kind in text:
            return kind
    if "mixed" in text:
        return "mixed"
    return "prometheus"


def target_kind(panel: dict[str, Any], target: dict[str, Any]) -> str:
    """The datasource a target reads: its own, else its panel's, else Prometheus."""
    kind = datasource_kind(target.get("datasource"))
    if kind is None or kind == "mixed":
        kind = datasource_kind(panel.get("datasource"))
    return kind if kind in DATASOURCES else "prometheus"


def panel_mode(panel: dict[str, Any]) -> str | None:
    """``instant`` for a panel of single figures, ``range`` for a line over time."""
    kind = panel.get("type")
    if kind in INSTANT_TYPES:
        return "instant"
    if kind in RANGE_TYPES:
        return "range"
    if kind == "stat":
        graph = (panel.get("options") or {}).get("graphMode", "none")
        return "range" if graph != "none" else "instant"
    return None


def variables_in(text: str) -> set[str]:
    """Dashboard variables a text names (Grafana's own ``$__…`` macros excluded)."""
    names = {a or b or c for a, b, c in _VARIABLE.findall(text or "")}
    return {name for name in names if not name.startswith("__")}


# ----------------------------------------------------------------------- repairing


def _merge_defaults(target: dict[str, Any], defaults: dict[str, Any]) -> None:
    for key, value in defaults.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_defaults(target[key], value)
        elif key not in target:
            target[key] = copy.deepcopy(value)


def _force(target: dict[str, Any], forced: dict[str, Any]) -> None:
    for key, value in forced.items():
        if isinstance(value, dict):
            _force(target.setdefault(key, {}), value)
        else:
            target[key] = value


def _datasource_variable(kind: str) -> dict[str, Any]:
    name, label = DATASOURCE_VARIABLES[kind]
    return {
        "current": {},
        "hide": 2,
        "includeAll": False,
        "label": label,
        "multi": False,
        "name": name,
        "options": [],
        "query": kind,
        "refresh": 1,
        "regex": "",
        "skipUrlSync": False,
        "type": "datasource",
    }


def _normalize_variable(variable: dict[str, Any]) -> dict[str, Any]:
    """A filter variable in its canonical shape; what it selects is untouched."""
    variable = dict(variable)
    name = str(variable.get("name", ""))
    variable.setdefault("hide", 0)
    variable.setdefault("skipUrlSync", False)
    if not variable.get("label"):
        variable["label"] = name.replace("_", " ").capitalize()
    kind = variable.get("type")
    if kind in ("query", "custom"):
        variable["includeAll"] = bool(variable.get("includeAll"))
        variable["multi"] = bool(variable.get("multi"))
        variable.setdefault("options", [])
        if variable["includeAll"]:
            # « All » as one pattern: it matches a series that lacks the label too,
            # and a variable with no value yet does not empty every panel.
            variable["allValue"] = ".*"
            variable["current"] = (
                {"selected": True, "text": ["All"], "value": ["$__all"]}
                if variable["multi"]
                else {"selected": True, "text": "All", "value": "$__all"}
            )
        else:
            variable.setdefault("current", {})
    if kind == "query":
        variable["datasource"] = dict(PROMETHEUS)
        query = variable.get("query")
        text = query.get("query", "") if isinstance(query, dict) else str(query or "")
        variable["query"] = text
        variable["definition"] = text
        variable["refresh"] = 1
        variable["sort"] = 1
        variable.setdefault("regex", "")
    return variable


def _normalize_target(panel: dict[str, Any], target: dict[str, Any], mode: str | None) -> None:
    kind = target_kind(panel, target)
    target["datasource"] = dict(DATASOURCES[kind])
    if kind == "prometheus" and "expr" in target:
        if mode is not None:
            target["instant"] = mode == "instant"
            target["range"] = mode == "range"
        target["expr"] = with_zero_fallback_on_nothing(
            without_zero_fallback_on_a_quantile(str(target["expr"]))
        )
    elif kind == "loki" and "expr" in target:
        # A stream selector returns lines, and Loki serves lines over a range only;
        # an aggregation over them returns numbers, read as the panel reads them.
        lines = str(target["expr"]).lstrip().startswith("{")
        if lines or mode is not None:
            target["queryType"] = "range" if lines else mode


def _reads_a_stated_horizon(panel: dict[str, Any]) -> bool:
    """True when a Prometheus query of the panel spans a fixed window or the whole range."""
    for target in panel.get("targets") or []:
        if target_kind(panel, target) != "prometheus":
            continue
        try:
            tree = promql.parse(str(target.get("expr") or ""))
        except promql.PromQLError:
            continue
        for selector in promql.selectors(tree):
            if selector.range is not None and not _is_step_window(selector.range):
                return True
    return False


def _is_step_window(window: str) -> bool:
    """True for a window that follows the drawing step, not a horizon somebody chose."""
    return "$__rate_interval" in window or "$__interval" in window


def window_variables(dashboard: dict[str, Any]) -> dict[str, float]:
    """Seconds of the shortest option of each variable that selects a window (``7d,24h``)."""
    found: dict[str, float] = {}
    for variable in (dashboard.get("templating") or {}).get("list") or []:
        if variable.get("type") not in ("custom", "interval"):
            continue
        options = [option.strip() for option in str(variable.get("query") or "").split(",")]
        seconds = [series.duration_seconds(option) for option in options if option]
        if seconds and all(value is not None for value in seconds):
            found[str(variable.get("name"))] = min(value for value in seconds if value is not None)
    return found


def _normalize_panel(panel: dict[str, Any]) -> None:
    if panel.get("type") == ROW:
        panel["collapsed"] = bool(panel.get("collapsed"))
        panel["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": (panel.get("gridPos") or {}).get("y", 0)}
        panel.setdefault("panels", [])
        for key in ("datasource", "targets", "fieldConfig", "options", "description"):
            panel.pop(key, None)
        return
    kind = panel.get("type")
    options = panel.setdefault("options", {})
    _merge_defaults(options, OPTION_DEFAULTS.get(str(kind), {}))
    _force(options, OPTION_FORCED.get(str(kind), {}))
    if kind == "stat" and options.get("graphMode") != "none" and _reads_a_stated_horizon(panel):
        # A sparkline under « 24 h total » would be some three hundred overlapping
        # 24-hour sums, each read in full: the figure is the panel, the graph beside it the trend.
        options["graphMode"] = "none"
    if kind == "text":
        for key in ("datasource", "targets", "fieldConfig"):
            panel.pop(key, None)
        return
    field_config = panel.setdefault("fieldConfig", {})
    field_config.setdefault("defaults", {})
    field_config.setdefault("overrides", [])
    targets = panel.get("targets") or []
    mode = panel_mode(panel)
    for index, target in enumerate(targets):
        target.setdefault("refId", chr(ord("A") + index))
        _normalize_target(panel, target, mode)
    if kind in SINGLE_FIGURE_TYPES and mode == "instant":
        _say_what_no_value_means(panel)
    if kind == "timeseries":
        _hide_zero_fallbacks(panel)
    kinds = {target_kind(panel, target) for target in targets} or {
        datasource_kind(panel.get("datasource")) or "prometheus"
    }
    panel["datasource"] = dict(DATASOURCES[kinds.pop()] if len(kinds) == 1 else MIXED)


def _normalize_ids(dashboard: dict[str, Any]) -> None:
    """Unique positive ids: a panel keeps its own unless another already holds it."""
    taken: set[int] = set()
    pending: list[dict[str, Any]] = []
    for panel in all_panels(dashboard):
        identifier = panel.get("id")
        if isinstance(identifier, int) and identifier > 0 and identifier not in taken:
            taken.add(identifier)
        else:
            pending.append(panel)
    following = max(taken, default=0)
    for panel in pending:
        following += 1
        panel["id"] = following


def _pack(panels: list[dict[str, Any]], top: int) -> int:
    """Lay panels out in order, each at the highest then leftmost place it fits.

    This is what Grafana's own grid does with a gap (it floats a panel up) —
    written into the file, so that what is stored is what is drawn, and two
    panels can no longer be given the same cells. Only ``w`` and ``h`` are
    read: a panel added by hand needs no coordinates.

    Args:
        panels: The panels of one row, in drawing order.
        top: The first free line.

    Returns:
        The first free line under them.
    """
    skyline = [top] * 24
    for panel in panels:
        grid = panel.get("gridPos") or {}
        width = min(max(int(grid.get("w", 12)), 1), 24)
        height = max(int(grid.get("h", 8)), 1)
        x, y = min(
            ((column, max(skyline[column : column + width])) for column in range(24 - width + 1)),
            key=lambda place: (place[1], place[0]),
        )
        skyline[x : x + width] = [y + height] * width
        panel["gridPos"] = {"h": height, "w": width, "x": x, "y": y}
    return max(skyline)


def _lay_out(dashboard: dict[str, Any]) -> None:
    """Order every panel as it is drawn and place it: rows stacked, panels packed."""

    def drawn(panel: dict[str, Any]) -> tuple[float, float]:
        grid = panel.get("gridPos") or {}
        return (grid.get("y", float("inf")), grid.get("x", 0))

    groups: list[tuple[dict[str, Any] | None, list[dict[str, Any]]]] = []
    for panel in dashboard.get("panels") or []:
        if panel.get("type") == ROW:
            groups.append((panel, list(panel.get("panels") or [])))
        else:
            if not groups:
                groups.append((None, []))
            groups[-1][1].append(panel)
    laid: list[dict[str, Any]] = []
    cursor = 0
    for row, children in groups:
        children.sort(key=drawn)
        if row is not None:
            row["gridPos"] = {"h": 1, "w": 24, "x": 0, "y": cursor}
            cursor += 1
            laid.append(row)
        cursor = _pack(children, cursor)
        if row is not None and row.get("collapsed"):
            row["panels"] = children
        else:
            if row is not None:
                row["panels"] = []
            laid.extend(children)
    dashboard["panels"] = laid


def normalize(dashboard: dict[str, Any]) -> dict[str, Any]:
    """The dashboard in its canonical form: everything a machine can decide, decided.

    Args:
        dashboard: A dashboard as read from its file.

    Returns:
        A new dashboard; the argument is left as it was.
    """
    dashboard = copy.deepcopy(dashboard)
    uid = str(dashboard.get("uid", ""))
    time_range, refresh = SHORT_RANGE.get(uid, (DEFAULT_RANGE, WEEK_REFRESH))
    dashboard.update(
        annotations=copy.deepcopy(ANNOTATIONS),
        editable=True,
        fiscalYearStartMonth=0,
        graphTooltip=1,
        id=None,
        links=[dict(LINK)],
        liveNow=False,
        refresh=refresh,
        schemaVersion=SCHEMA_VERSION,
        time={"from": time_range, "to": "now"},
        timepicker={},
        timezone="browser",
        version=1,
        weekStart="",
    )
    tags = [str(tag) for tag in dashboard.get("tags") or []]
    dashboard["tags"] = ["lia"] + [tag for tag in dict.fromkeys(tags) if tag != "lia"]
    dashboard.setdefault("description", "")
    # An open row holds no panel of its own: its panels follow it. One that does
    # hold some is opened out, never emptied.
    flat: list[dict[str, Any]] = []
    for panel in dashboard.get("panels") or []:
        flat.append(panel)
        if panel.get("type") == ROW and not panel.get("collapsed"):
            flat.extend(panel.get("panels") or [])
            panel["panels"] = []
    dashboard["panels"] = flat
    for panel in all_panels(dashboard):
        _normalize_panel(panel)
    _lay_out(dashboard)
    _normalize_ids(dashboard)
    used = {
        target_kind(panel, target)
        for panel in all_panels(dashboard)
        for target in panel.get("targets") or []
    } | {"prometheus"}
    declared = (dashboard.get("templating") or {}).get("list") or []
    filters = [
        _normalize_variable(variable)
        for variable in declared
        if variable.get("type") != "datasource"
    ]
    dashboard["templating"] = {
        "list": [_datasource_variable(kind) for kind in DATASOURCE_VARIABLES if kind in used]
        + filters
    }
    return dashboard


def canonical_text(dashboard: dict[str, Any]) -> str:
    """A dashboard's file content: sorted keys, two spaces, one trailing newline."""
    return json.dumps(dashboard, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def with_zero_fallback_on_nothing(expression: str) -> str:
    """Rewrite ``A or vector(0)`` as ``A or on() vector(0)``.

    ``A or vector(0)`` adds the unlabelled zero whenever no series of ``A`` has
    an empty label set — which a labelled ``A`` never has, so the zero is always
    there, as one more series under an empty name. ``or on()`` pairs it with
    anything at all: it appears only when ``A`` returned nothing, whatever
    labels ``A`` carries. One idiom for every case, then; an expression this
    reader cannot parse is left as it is.
    """
    try:
        tree = promql.parse(expression)
    except promql.PromQLError:
        return expression
    inserts = [node.op_span[1] for node in promql.walk(tree) if series.is_bare_zero_fallback(node)]
    for offset in sorted(inserts, reverse=True):
        expression = expression[:offset] + " on()" + expression[offset:]
    return expression


def without_zero_fallback_on_a_quantile(expression: str) -> str:
    """Drop the zero fallback a quantile ends on.

    ``histogram_quantile(...) or vector(0)`` draws « 0 s » where nothing was observed: a
    duration nobody measured. No observation is no value, and the panel says so
    (``noValue``); an expression this reader cannot parse is left as it is.
    """
    try:
        tree = promql.parse(expression)
    except promql.PromQLError:
        return expression
    fallback = series.zero_fallback(tree)
    if fallback is None or series.reading(tree) != "quantile":
        return expression
    return expression[fallback.lhs.start : fallback.lhs.end]


def _panel_reading(panel: dict[str, Any]) -> str | None:
    """The reading every query of the panel shares; None when they differ or cannot be read."""
    found: set[str | None] = set()
    for target in panel.get("targets") or []:
        if target_kind(panel, target) != "prometheus":
            return None
        try:
            found.add(series.reading(promql.parse(str(target.get("expr") or ""))))
        except promql.PromQLError:
            return None
    return found.pop() if len(found) == 1 else None


def _counts_whole_events(panel: dict[str, Any]) -> bool:
    """True when every query of the panel is a plain ``increase()``: a number of events."""
    for target in panel.get("targets") or []:
        try:
            tree = promql.parse(str(target.get("expr") or ""))
        except promql.PromQLError:
            return False
        nodes = list(promql.walk(tree))
        called = {node.func for node in nodes if isinstance(node, promql.Call)}
        scaled = any(isinstance(node, promql.Binary) and node.op in ("*", "/") for node in nodes)
        if "increase" not in called or called & {"rate", "irate"} or scaled:
            return False
    return True


def _say_what_no_value_means(panel: dict[str, Any]) -> None:
    """A single figure with nothing to show: « 0 » for a count of events, « n/a » otherwise.

    A count over a window with no series is zero events, and « No data » in letters as
    large as the figure reads as a failure. A ratio or a quantile with nothing observed
    has no value: it says so in the text colour, since the colour of its first threshold
    — red, where higher is better — would read as an alarm.
    """
    reading = _panel_reading(panel)
    if reading is None:
        return
    defaults = panel["fieldConfig"]["defaults"]
    if reading == "quantile" and str(defaults.get("noValue", "")).strip() in ZERO_TEXTS:
        # « 0 » under a p95 is the zero fallback again, written in the panel this time.
        del defaults["noValue"]
    defaults.setdefault("noValue", NO_VALUE[reading])
    if reading == "events":
        if _counts_whole_events(panel):
            # increase() extrapolates to the edges of its window: two events read 2.03.
            defaults.setdefault("decimals", 0)
        return
    mappings = defaults.setdefault("mappings", [])
    on_nothing = [
        mapping
        for mapping in mappings
        if mapping.get("type") == "special"
        and str((mapping.get("options") or {}).get("match", "")).startswith(("null", "empty"))
    ]
    written_here = [
        mapping
        for mapping in on_nothing
        if ((mapping.get("options") or {}).get("result") or {}).get("color") == "text"
    ]
    if written_here:
        # The repair's own mapping follows the panel's text; one a person wrote is theirs.
        written_here[0]["options"]["result"]["text"] = str(defaults["noValue"])
    elif not on_nothing:
        mappings.append(
            {
                "options": {
                    "match": "null",
                    "result": {
                        "color": "text",
                        "index": len(mappings),
                        "text": str(defaults["noValue"]),
                    },
                },
                "type": "special",
            }
        )


def _hide_zero_fallbacks(panel: dict[str, Any]) -> None:
    """Keep the zero fallback of a labelled graph out of its legend and its tooltip.

    The fallback carries no label, so a legend that names one draws it as « Value » (or as
    the legend's punctuation alone) beside the real series, whenever a step had nothing.
    It stays drawn — a flat zero — and is no longer listed.
    """
    overrides = [
        override
        for override in panel["fieldConfig"]["overrides"]
        if not (
            (override.get("matcher") or {}).get("id") == "byRegexp"
            and override.get("properties") == [HIDDEN_FALLBACK]
        )
    ]
    patterns: set[str] = set()
    for target in panel.get("targets") or []:
        legend = str(target.get("legendFormat") or "")
        if target_kind(panel, target) != "prometheus" or "{{" not in legend:
            continue
        try:
            tree = promql.parse(str(target.get("expr") or ""))
        except promql.PromQLError:
            continue
        if series.zero_fallback(tree) is None:
            continue
        name = _LEGEND.sub("", legend).strip()
        patterns.add(r"/^(Value|\s*)$/" if not name else rf"/^\s*{re.escape(name)}\s*$/")
    overrides += [
        {"matcher": {"id": "byRegexp", "options": pattern}, "properties": [dict(HIDDEN_FALLBACK)]}
        for pattern in sorted(patterns)
    ]
    panel["fieldConfig"]["overrides"] = overrides


# ------------------------------------------------------------------------ checking


def _check_identity(name: str, dashboard: dict[str, Any]) -> list[Finding]:
    found: list[Finding] = []

    def add(code: str, message: str) -> None:
        found.append(Finding(name, "", code, message))

    uid = str(dashboard.get("uid", ""))
    match = UID.fullmatch(uid)
    if match is None:
        add("identity", f"uid {uid!r} is not `<two digits>-<slug>`")
    elif name != f"{uid}.json":
        add("identity", f"the file of uid {uid!r} is named {name!r}, not `{uid}.json`")
    title = str(dashboard.get("title", ""))
    if match is not None and not title.startswith(f"{match.group(1)} - "):
        add("identity", f"title {title!r} does not open with `{match.group(1)} - `")
    tags = dashboard.get("tags") or []
    if any(not TAG.fullmatch(str(tag)) for tag in tags):
        add("identity", f"tags {tags} are not all lowercase kebab-case")
    if len(str(dashboard.get("description") or "").strip()) < 20:
        add("description", "the dashboard says nothing of what it answers (`description`)")
    for text in (title, str(dashboard.get("description") or "")):
        if NOT_ENGLISH.search(text):
            add("language", f"not English: {text[:80]!r}")
    return found


def _check_variables(name: str, dashboard: dict[str, Any]) -> list[Finding]:
    found: list[Finding] = []
    declared = {
        str(variable.get("name")): variable
        for variable in (dashboard.get("templating") or {}).get("list") or []
    }
    texts: list[str] = []
    for panel in all_panels(dashboard):
        texts.append(str(panel.get("title") or ""))
        for target in panel.get("targets") or []:
            texts += [
                str(target.get(key) or "") for key in ("expr", "rawSql", "query", "legendFormat")
            ]
        texts += [json.dumps(panel.get("datasource")), json.dumps(panel.get("targets") or [])]
    texts += [str(variable.get("query") or "") for variable in declared.values()]
    texts.append(json.dumps(dashboard.get("annotations") or {}))
    used = set().union(*(variables_in(text) for text in texts)) if texts else set()
    for unknown in sorted(used - set(declared)):
        found.append(Finding(name, "", "variable", f"${unknown} is used and never declared"))
    for unused in sorted(set(declared) - used):
        found.append(Finding(name, "", "variable", f"${unused} is declared and filters nothing"))
    return found


def _overlaps(panels: list[dict[str, Any]]) -> list[tuple[str, str]]:
    cells: dict[tuple[int, int], str] = {}
    clashes: list[tuple[str, str]] = []
    for panel in panels:
        grid = panel.get("gridPos") or {}
        title = str(panel.get("title"))
        seen: set[str] = set()
        for x in range(grid.get("x", 0), grid.get("x", 0) + grid.get("w", 0)):
            for y in range(grid.get("y", 0), grid.get("y", 0) + grid.get("h", 0)):
                other = cells.setdefault((x, y), title)
                if other != title and other not in seen:
                    seen.add(other)
                    clashes.append((other, title))
    return clashes


def _check_layout(name: str, dashboard: dict[str, Any]) -> list[Finding]:
    found: list[Finding] = []
    top = dashboard.get("panels") or []
    if not top or top[0].get("type") != ROW:
        found.append(
            Finding(name, "", "layout", "the first panel is not a row: every panel sits in a row")
        )
    for panel in all_panels(dashboard):
        grid = panel.get("gridPos") or {}
        if not all(isinstance(grid.get(key), int) for key in "hwxy"):
            found.append(Finding(name, str(panel.get("title")), "layout", "no complete gridPos"))
        elif grid["w"] < 1 or grid["h"] < 1 or grid["x"] < 0 or grid["x"] + grid["w"] > 24:
            found.append(
                Finding(
                    name, str(panel.get("title")), "layout", f"gridPos {grid} leaves the 24 columns"
                )
            )
    groups = [top] + [panel.get("panels") or [] for panel in top if panel.get("type") == ROW]
    for group in groups:
        for first, second in _overlaps(group):
            found.append(Finding(name, second, "layout", f"overlaps {first!r}"))
    row: dict[str, Any] | None = None
    held = 0
    for panel in [*top, {"type": ROW}]:
        if panel.get("type") != ROW:
            held += 1
            continue
        if row is not None and held == 0 and not row.get("panels"):
            found.append(
                Finding(name, str(row.get("title")), "layout", "a row that holds no panel")
            )
        row, held = panel, 0
    titles: dict[str, int] = {}
    for panel in all_panels(dashboard):
        titles[str(panel.get("title"))] = titles.get(str(panel.get("title")), 0) + 1
    for title, count in sorted(titles.items()):
        if count > 1:
            found.append(Finding(name, title, "layout", f"{count} panels share this title"))
    return found


def _check_panel(name: str, panel: dict[str, Any]) -> list[Finding]:
    found: list[Finding] = []
    title = str(panel.get("title") or "")

    def add(code: str, message: str) -> None:
        found.append(Finding(name, title, code, message))

    kind = panel.get("type")
    if kind not in ALLOWED_TYPES:
        add("panel", f"type {kind!r} is not one of {sorted(ALLOWED_TYPES)}")
    if not title.strip():
        add("panel", f"panel {panel.get('id')} has no title")
    texts = [title, str(panel.get("description") or "")]
    texts += [str(target.get("legendFormat") or "") for target in panel.get("targets") or []]
    for text in texts:
        if NOT_ENGLISH.search(text):
            add("language", f"not English: {text[:80]!r}")
    if kind in (ROW, "text"):
        return found
    if len(str(panel.get("description") or "").strip()) < 20:
        add(
            "description",
            "no description: what it reads, how to read it, what an empty panel means",
        )
    unit = ((panel.get("fieldConfig") or {}).get("defaults") or {}).get("unit")
    if kind in UNIT_TYPES and not unit:
        add("unit", "no unit: a figure with no unit is read as whatever the reader hopes")
    if not panel.get("targets"):
        add("panel", "no query")
    return found


def _check_window(
    mode: str, node: Any, function: str, catalogue: Any, add: Any, chosen: dict[str, float]
) -> None:
    """One range selector under ``function``, against the panel's mode.

    ``chosen`` holds the dashboard's window variables: ``[$slo_window]`` is read
    as the shortest window the variable offers.
    """
    window = node.range
    seconds = series.duration_seconds(window)
    named = variables_in(window)
    if seconds is None and len(named) == 1 and next(iter(named)) in chosen:
        seconds = chosen[next(iter(named))]
    name = node.name or "{…}"
    if seconds is not None:
        scrape = catalogue.info(node.name).scrape_seconds if node.name else 30.0
        if function in series.COUNTER_FUNCTIONS and seconds < 4 * scrape:
            add(
                "window",
                f"{function}({name}[{window}]): the series is scraped every {scrape:g}s, the "
                "window holds fewer than four samples",
            )
    if mode == "range":
        if window == STEP_WINDOW or (seconds is not None and seconds >= LONG_WINDOW_SECONDS):
            return
        add(
            "window",
            f"{function}({name}[{window}]) on a graph: at seven days a point is drawn every ten to "
            f"thirty minutes, so use [{STEP_WINDOW}] (every sample is read once) or a window of "
            "an hour and more, said in the title",
        )
    elif _is_step_window(window):
        add(
            "window",
            f"{function}({name}[{window}]) in a single-figure panel: say the horizon — a fixed "
            "window named in the title, or [$__range]",
        )


def _check_prometheus(
    name: str,
    panel: dict[str, Any],
    target: dict[str, Any],
    catalogue: Any,
    unwritten: frozenset[str],
    multi_variables: frozenset[str],
    chosen: dict[str, float],
) -> list[Finding]:
    found: list[Finding] = []
    title = str(panel.get("title") or "")
    reference = target.get("refId", "?")

    def add(code: str, message: str) -> None:
        finding = Finding(name, f"{title} ({reference})", code, message)
        if finding not in found:
            found.append(finding)

    expression = str(target.get("expr") or "")
    if not expression.strip():
        add("promql", "empty expression")
        return found
    try:
        tree = promql.parse(expression)
    except promql.PromQLError as error:
        add("promql", str(error))
        return found
    result = series.infer(tree, catalogue, add)
    if result.kind == "vector" and result.bare is not None and result.bare.name is not None:
        if catalogue.info(result.bare.name).kind in series.CUMULATIVE and result.bare.range is None:
            add(
                "raw-counter",
                f"{result.bare.name} is cumulative and drawn as it is: the figure is the life of a "
                "process and falls to zero at each restart",
            )
    if result.labels is not None:
        for label in _LEGEND.findall(str(target.get("legendFormat") or "")):
            if label not in result.labels:
                add(
                    "unknown-label-legend",
                    f"legend {target.get('legendFormat')!r}: `{label}` is not on the result "
                    f"(labels: {sorted(result.labels) or 'none'})",
                )
    for stamp in series.ages_of_an_unwritten_stamp(tree, catalogue):
        add(
            "age",
            f"time() - {stamp}: until its first write a gauge reads zero (it exists from its "
            "declaration, or is exported at zero from boot), and the age shown is then the "
            f"epoch's. Filter it (`{stamp} > 0`) so the panel says it has no value",
        )
    unit = str(((panel.get("fieldConfig") or {}).get("defaults") or {}).get("unit") or "")
    if unit.startswith(DATE_UNIT_PREFIX) and not series.reads_milliseconds(tree):
        add(
            "unit",
            f"unit {unit} reads milliseconds since the epoch and a Prometheus stamp is in "
            "seconds: multiply the expression by 1000",
        )
    if unit in PER_SECOND_UNITS:
        called = {node.func for node in promql.walk(tree) if isinstance(node, promql.Call)}
        if "increase" in called and not called & {"rate", "irate"}:
            add(
                "unit",
                f"unit {unit} says « per second » and increase() counts over its window: use "
                "rate(), or a unit that counts",
            )
        if series.scales_a_rate_to_a_longer_period(tree):
            add(
                "unit",
                f"unit {unit} says « per second » and the expression multiplies a rate into a "
                "minute, an hour or a day: use the unit of that period (`opm`…) or `short`",
            )
    mode = panel_mode(panel)
    parents: dict[int, Any] = {}
    for node in promql.walk(tree):
        if isinstance(node, promql.Call):
            for argument in node.args:
                parents[id(argument)] = node
    for node in promql.walk(tree):
        if isinstance(node, promql.Selector):
            info = catalogue.info(node.name) if node.name else None
            if info is not None and info.metric in unwritten:
                add("no-writer", f"{node.name}: nothing in the code writes this metric")
            for matcher in node.matchers:
                if matcher.op in ("=", "!=") and variables_in(matcher.value) & multi_variables:
                    add(
                        "variable",
                        f'{node.name}{{{matcher.name}{matcher.op}"{matcher.value}"}}: a variable '
                        "that takes several values is matched with =~",
                    )
            parent = parents.get(id(node))
            wrapped = parent is not None and parent.func in series.RANGE_FUNCTIONS
            if node.range is not None and mode is not None and wrapped:
                _check_window(mode, node, parent.func, catalogue, add, chosen)
            if (
                node.range is None
                and mode is not None
                and info is not None
                and info.kind == "rule"
                and info.window_seconds is not None
                and info.window_seconds < LONG_WINDOW_SECONDS
            ):
                add(
                    "window",
                    f"{node.name} is computed over {info.window_seconds / 60:g} minutes and read "
                    "bare: a point shows those minutes and nothing between two points. Read it "
                    "through max_over_time() or avg_over_time() over the step "
                    f"([{STEP_WINDOW}]) on a graph, over a stated horizon in a single-figure panel",
                )
        if isinstance(node, promql.Call) and node.func == "irate":
            add("window", "irate() reads the last two samples of each step: use rate()")
        if isinstance(node, promql.Subquery) and mode == "range":
            seconds = series.duration_seconds(node.range)
            if node.range != STEP_WINDOW and (seconds is None or seconds < LONG_WINDOW_SECONDS):
                add("window", f"subquery over [{node.range}] on a graph: use [{STEP_WINDOW}]")
    if mode is not None and bool(target.get("instant")) != (mode == "instant"):
        add("mode", f"a {panel.get('type')} panel reads an {mode} query (run --fix)")
    return found


def _check_queries(
    name: str, dashboard: dict[str, Any], catalogue: Any, unwritten: frozenset[str]
) -> list[Finding]:
    found: list[Finding] = []
    multi = frozenset(
        str(variable.get("name"))
        for variable in (dashboard.get("templating") or {}).get("list") or []
        if variable.get("multi") or variable.get("includeAll")
    )
    chosen = window_variables(dashboard)
    for panel in all_panels(dashboard):
        mode = panel_mode(panel)
        for target in panel.get("targets") or []:
            kind = target_kind(panel, target)
            if kind == "prometheus":
                found += _check_prometheus(name, panel, target, catalogue, unwritten, multi, chosen)
            elif kind == "loki" and mode == "range":
                if _LOKI_FIXED_WINDOW.search(str(target.get("expr") or "")):
                    found.append(
                        Finding(
                            name,
                            str(panel.get("title")),
                            "window",
                            "a LogQL range aggregation on a graph uses [$__auto], never a fixed window",
                        )
                    )
    for variable in (dashboard.get("templating") or {}).get("list") or []:
        if variable.get("type") != "query":
            continue
        match = _LABEL_VALUES.fullmatch(str(variable.get("query") or ""))
        selector = None
        if match is not None:
            try:
                selector = promql.parse(match.group(1))
            except promql.PromQLError:
                selector = None
        if not isinstance(selector, promql.Selector) or selector.name is None:
            found.append(
                Finding(
                    name,
                    "",
                    "variable",
                    f"${variable.get('name')}: not `label_values(<series>, <label>)`",
                )
            )
            continue
        assert match is not None
        info = catalogue.info(selector.name)
        if info.labels is not None and match.group(2) not in info.labels:
            found.append(
                Finding(
                    name,
                    "",
                    "variable",
                    f"${variable.get('name')} lists `{match.group(2)}` of {selector.name}, "
                    f"which carries {sorted(info.labels)}",
                )
            )
        if info.metric in unwritten:
            found.append(
                Finding(
                    name,
                    "",
                    "no-writer",
                    f"${variable.get('name')} lists the values of {selector.name}, "
                    "which nothing writes",
                )
            )
    return found


def check_dashboard(
    name: str, text: str, catalogue: Any, unwritten: frozenset[str]
) -> list[Finding]:
    """Every finding of one dashboard file.

    Args:
        name: The file's name.
        text: The file's content.
        catalogue: The series the tree can name.
        unwritten: Metrics no code writes.

    Returns:
        The findings, none when the dashboard follows the conventions.
    """
    try:
        dashboard = json.loads(text)
    except json.JSONDecodeError as error:
        return [Finding(name, "", "json", f"not JSON: {error}")]
    found: list[Finding] = []
    if canonical_text(normalize(dashboard)) != text:
        found.append(
            Finding(name, "", "normal-form", "the file is not in its canonical form (run --fix)")
        )
    found += _check_identity(name, dashboard)
    found += _check_variables(name, dashboard)
    found += _check_layout(name, dashboard)
    for panel in all_panels(dashboard):
        found += _check_panel(name, panel)
    found += _check_queries(name, dashboard, catalogue, unwritten)
    return found


def check_set(dashboards: dict[str, dict[str, Any]]) -> list[Finding]:
    """What only the whole set can get wrong: numbering."""
    found: list[Finding] = []
    numbers: dict[int, str] = {}
    for name, dashboard in sorted(dashboards.items()):
        match = UID.fullmatch(str(dashboard.get("uid", "")))
        if match is None:
            continue
        number = int(match.group(1))
        if number in numbers:
            found.append(
                Finding(name, "", "identity", f"number {number:02d} is also {numbers[number]}")
            )
        numbers[number] = name
    missing = sorted(set(range(1, max(numbers, default=0) + 1)) - set(numbers))
    if missing:
        found.append(Finding("(set)", "", "identity", f"the numbering has holes: {missing}"))
    return found


def check_rules(
    rules: list[tuple[str, str, str]], catalogue: Any, unwritten: frozenset[str]
) -> list[Finding]:
    """What a recording or alerting rule gets wrong, by the same reading as a panel's query.

    A panel that reads a rule inherits the rule's defects and shows none of
    them: on 2026-12-03 two recording rules grouped by a label their metric
    never carried, one divided two vectors that could not pair, and three read
    a metric nothing wrote.

    Args:
        rules: ``(file, rule name, expression)`` of every loaded rule.
        catalogue: The series the tree can name.
        unwritten: Metrics no code writes.

    Returns:
        The findings, the rule's file standing where a dashboard's name does.
    """
    found: list[Finding] = []
    for source, name, expression in rules:

        def add(code: str, message: str, source: str = source, name: str = name) -> None:
            # The zero fallback is a matter of drawing: a rule that ends in one records a value.
            finding = Finding(source, name, code, message)
            if code != "zero-fallback" and finding not in found:
                found.append(finding)

        try:
            tree = promql.parse(expression)
        except promql.PromQLError as error:
            add("promql", str(error))
            continue
        series.infer(tree, catalogue, add)
        for selector in promql.selectors(tree):
            if selector.name and catalogue.info(selector.name).metric in unwritten:
                add("no-writer", f"{selector.name}: nothing in the code writes this metric")
    return found


def loaded_rules() -> list[tuple[str, str, str]]:
    """``(file, rule name, expression)`` of every rule ``prometheus.yml`` loads."""
    found: list[tuple[str, str, str]] = []
    for path in measurer.coverage_rule_files():
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for group in document.get("groups") or []:
            for rule in group.get("rules") or []:
                name = str(rule.get("record") or rule.get("alert"))
                found.append((path.name, name, str(rule.get("expr") or "")))
    return found


def lint(directory: Path | None = None) -> list[Finding]:
    """Every finding of the dashboards of ``directory`` and of the loaded rules.

    Args:
        directory: Dashboards to read; the provisioned ones by default, and only
            then are the rule files read too.

    Returns:
        The findings; none when everything follows the conventions.
    """
    root = directory or DASHBOARD_DIR
    catalogue = series.SeriesCatalogue()
    unwritten = frozenset(measurer.metrics_without_writer())
    found: list[Finding] = []
    loaded: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("*.json")):
        text = path.read_text(encoding="utf-8")
        found += check_dashboard(path.name, text, catalogue, unwritten)
        try:
            loaded[path.name] = json.loads(text)
        except json.JSONDecodeError:
            continue
    found += check_set(loaded)
    if directory is None:
        found += check_rules(loaded_rules(), catalogue, unwritten)
        if CATALOGUE.exists():
            found += check_catalogue(loaded, CATALOGUE.read_text(encoding="utf-8"))
    return found


def check_catalogue(dashboards: dict[str, dict[str, Any]], document: str) -> list[Finding]:
    """A dashboard nobody lists is a dashboard nobody opens: the reference names each one.

    Args:
        dashboards: The dashboards by file name.
        document: The text of the reference document.

    Returns:
        One finding per dashboard the catalogue omits, and per uid it lists that no file holds.
    """
    listed = set(re.findall(r"^\|[^|\n]*\|[^|\n]*\| `([^`\n]+)` \|", document, flags=re.MULTILINE))
    held = {str(dashboard.get("uid")): name for name, dashboard in dashboards.items()}
    found = [
        Finding(name, "", "catalogue", f"`{uid}` is absent from the catalogue of {CATALOGUE.name}")
        for uid, name in sorted(held.items())
        if uid not in listed
    ]
    found += [
        Finding(CATALOGUE.name, "", "catalogue", f"`{uid}` is listed and no dashboard holds it")
        for uid in sorted(listed - set(held))
        if UID.fullmatch(uid)
    ]
    return found


def write_atomically(path: Path, text: str) -> None:
    """Replace a file's content in one step.

    Grafana re-reads the provisioned directory every few seconds and must never meet half a
    dashboard; and on a synchronised folder the file may be held for an instant by whatever
    synchronises it — opening it for writing then fails (measured 2026-12-04, ``EINVAL``),
    after ``write_text`` may already have emptied it. The text is written beside the file
    and moved over it, a held file being retried a few times.

    Args:
        path: The file to replace.
        text: Its new content.

    Raises:
        OSError: The file could not be replaced; it is left as it was.
    """
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8", newline="\n")
        for attempt in range(WRITE_ATTEMPTS):
            try:
                os.replace(temporary, path)
                return
            except OSError:
                if attempt == WRITE_ATTEMPTS - 1:
                    raise
                time.sleep(WRITE_RETRY_SECONDS)
    finally:
        temporary.unlink(missing_ok=True)


def fix(directory: Path | None = None) -> list[str]:
    """Rewrite every dashboard that is not in its canonical form; return their names."""
    changed: list[str] = []
    for path in sorted((directory or DASHBOARD_DIR).glob("*.json")):
        text = path.read_text(encoding="utf-8")
        repaired = canonical_text(normalize(json.loads(text)))
        if repaired != text:
            write_atomically(path, repaired)
            changed.append(path.name)
    return changed


def main(argv: list[str] | None = None) -> int:
    """Check the dashboards; ``--fix`` repairs what a machine can first."""
    args = argv if argv is not None else sys.argv[1:]
    # Titles carry arrows and dashes a Windows console's code page cannot encode.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--fix" in args:
        for name in fix():
            print(f"  normalised: {name}")
    found = lint()
    if "--json" in args:
        print(json.dumps([finding._asdict() for finding in found], indent=1, ensure_ascii=False))
        return 1 if found else 0
    if not found:
        print(
            f"dashboards: {len(list(DASHBOARD_DIR.glob('*.json')))} follow the conventions, "
            f"and so do the {len(loaded_rules())} loaded rules."
        )
        return 0
    counts: dict[str, int] = {}
    for finding in found:
        counts[finding.code] = counts.get(finding.code, 0) + 1
        print(finding)
    summary = ", ".join(f"{code} {count}" for code, count in sorted(counts.items()))
    print(f"::error::{len(found)} finding(s) — {summary}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
