"""Guard: the dashboards are right, not only well-formed (``dashboard_lint.py``).

On 2026-12-03 every query of every panel answered without an error, and the
panels were wrong all the same: twenty-four read a metric nothing wrote, a
division could not pair its two sides, legends named labels their result did
not carry, seventy-five graphs read five minutes out of every ten to thirty,
single figures showed a value several days old as if it were current. Nothing
of that is a syntax error, so nothing saw it.

``scripts/observability/dashboard_lint.py`` holds the conventions; this guard
holds the tree to them and pins each rule on a dashboard that breaks it — a
rule that fires for no case guards nothing. What a machine can decide is not
argued here: ``task dashboards:fix`` rewrites it, and the check compares each
file to its own repaired form.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
LINT_PATH = REPO_ROOT / "scripts" / "observability" / "dashboard_lint.py"
#: A graph, in a row, that every rule accepts: each case below breaks one thing of it.
GOOD_QUERY = "sum by (status) (rate(http_requests_total[$__rate_interval]))"
DESCRIPTION = "HTTP requests per second by status; empty when the API served nothing."


def _load(name: str, path: Path) -> ModuleType:
    """Load a script by path, registered: its dataclasses resolve their own module."""
    if not path.exists():
        pytest.skip("guard needs the full repository checkout (scripts/observability/).")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def lint() -> ModuleType:
    return _load("dashboard_lint", LINT_PATH)


@pytest.fixture(scope="module")
def judged(lint: ModuleType) -> Any:
    """``judged(dashboard) -> codes``: the finding codes of one dashboard, canonical text included.

    One real metric is declared as having no writer, so that the rule about
    such metrics can be seen firing: the tree itself holds none any more.
    """
    catalogue = lint.series.SeriesCatalogue()
    unwritten = frozenset({"db_query_errors_total"})

    def run(dashboard: dict[str, Any], name: str = "90-sample.json") -> list[str]:
        text = lint.canonical_text(lint.normalize(dashboard))
        return [f.code for f in lint.check_dashboard(name, text, catalogue, unwritten)]

    return run


def _panel(expr: str = GOOD_QUERY, kind: str = "timeseries", **changes: Any) -> dict[str, Any]:
    panel: dict[str, Any] = {
        "type": kind,
        "title": "Requests by status",
        "description": DESCRIPTION,
        "gridPos": {"h": 8, "w": 12, "x": 0, "y": 1},
        "fieldConfig": {"defaults": {"unit": "reqps"}, "overrides": []},
        "targets": [{"refId": "A", "expr": expr, "legendFormat": "{{status}}"}],
    }
    panel.update(changes)
    return panel


def _dashboard(*panels: dict[str, Any], **changes: Any) -> dict[str, Any]:
    dashboard: dict[str, Any] = {
        "uid": "90-sample",
        "title": "90 - Sample",
        "tags": ["lia", "sample"],
        "description": "A dashboard that follows every convention, to break one at a time.",
        "panels": [
            {"type": "row", "title": "Traffic", "gridPos": {"h": 1, "w": 24, "x": 0, "y": 0}},
            *(panels or (_panel(),)),
        ],
        "templating": {"list": []},
    }
    dashboard.update(changes)
    return dashboard


# --------------------------------------------------------------------------- the tree


def test_every_dashboard_and_every_loaded_rule_follows_the_conventions(lint: ModuleType) -> None:
    found = lint.lint()

    assert not found, "run `task dashboards:fix`, then repair by hand what remains:\n" + "\n".join(
        str(finding) for finding in found
    )


def test_the_owner_s_choices_are_the_ones_the_repair_writes(lint: ModuleType) -> None:
    """Seven days, five minutes, logs on four hours, one shared menu (2026-10-03)."""
    assert (lint.DEFAULT_RANGE, lint.WEEK_REFRESH) == ("now-7d", "5m")
    assert lint.SHORT_RANGE == {"06-logs-traces": ("now-4h", "30s")}
    assert (lint.LINK["type"], lint.LINK["tags"], lint.LINK["keepTime"]) == (
        "dashboards",
        ["lia"],
        False,
    )


def test_the_sample_follows_every_convention(judged: Any) -> None:
    """The control: without it every case below would pass by failing for another reason."""
    assert judged(_dashboard()) == []


# ------------------------------------------------------------------ one case per rule


@pytest.mark.parametrize(
    ("expr", "code"),
    [
        ('sum(rate(http_requests_total{nope="x"}[$__rate_interval]))', "unknown-label-matcher"),
        ("sum by (nope) (rate(http_requests_total[$__rate_interval]))", "unknown-label-grouping"),
        (
            "sum by (status) (rate(http_requests_total[$__rate_interval])) "
            "/ sum by (method) (rate(http_requests_total[$__rate_interval]))",
            "vector-matching",
        ),
        ("sum by (status) (http_requests_total)", "raw-counter"),
        ("sum by (status) (rate(http_requests_in_progress[$__rate_interval]))", "rate-on-gauge"),
        (
            "histogram_quantile(0.95, sum by (endpoint) "
            "(rate(http_request_duration_seconds_bucket[$__rate_interval])))",
            "quantile-without-le",
        ),
        ("sum by (status) (rate(http_requests_total[5m]))", "window"),
        ("sum by (status) (irate(http_requests_total[$__rate_interval]))", "window"),
        ("http_requests:rate5m", "window"),
        ("sum by (status) (rate(http_requests_total[30s]))", "window"),
        ("sum(rate(db_query_errors_total[$__rate_interval]))", "no-writer"),
        ("sum(rate(http_requests_total[5m])", "promql"),
    ],
)
def test_a_query_that_cannot_say_what_its_panel_claims_is_found(
    judged: Any, expr: str, code: str
) -> None:
    assert code in judged(_dashboard(_panel(expr)))


def test_a_rule_read_over_the_step_is_accepted(judged: Any) -> None:
    """The repair the window rule asks for: read the five-minute rule over the whole step."""
    panel = _panel("avg_over_time(http_requests:rate5m[$__rate_interval])")
    panel["targets"][0]["legendFormat"] = "Requests/s"

    assert judged(_dashboard(panel)) == []


def test_a_single_figure_states_its_horizon(judged: Any) -> None:
    stat = _panel("sum(rate(http_requests_total[$__rate_interval]))", kind="stat")
    stat["targets"][0]["legendFormat"] = " "
    over_the_range = copy.deepcopy(stat)
    over_the_range["targets"][0]["expr"] = "sum(increase(http_requests_total[$__range]))"
    over_the_range["fieldConfig"]["defaults"]["unit"] = "short"

    assert "window" in judged(_dashboard(stat))
    assert judged(_dashboard(over_the_range)) == []


def test_a_window_chosen_by_a_variable_is_read_as_its_shortest_option(judged: Any) -> None:
    variable = {"name": "window", "type": "custom", "query": "24h,7d"}
    panel = _panel("sum by (status) (increase(http_requests_total[$window]))")
    panel["fieldConfig"]["defaults"]["unit"] = "short"
    short = dict(variable, query="5m,1h")

    assert judged(_dashboard(panel, templating={"list": [variable]})) == []
    assert "window" in judged(_dashboard(panel, templating={"list": [short]}))


def test_a_legend_names_only_what_the_result_carries(judged: Any) -> None:
    panel = _panel()
    panel["targets"][0]["legendFormat"] = "{{endpoint}}"

    assert judged(_dashboard(panel)) == ["unknown-label-legend"]


def _figure(expr: str, unit: str) -> dict[str, Any]:
    panel = _panel(expr, kind="stat")
    panel["targets"][0]["legendFormat"] = ""
    panel["fieldConfig"]["defaults"]["unit"] = unit
    return _dashboard(panel)


def test_an_age_is_never_read_from_a_stamp_nothing_wrote_yet(judged: Any) -> None:
    """A gauge reads zero until its first write: ``time() - 0`` is the age of the epoch.

    Three panels showed "56 years" between a start of the API and the first run of their
    job (2026-12-03). Filtered, the panel says it has no value; multiplied by a ``bool``
    comparison, the age is zeroed. An exporter's stamp is not judged.
    """
    stamp = "lifetime_metrics_last_update_timestamp"

    assert judged(_figure(f"time() - max({stamp})", "s")) == ["age"]
    assert judged(_figure(f"time() - max({stamp} > 0)", "s")) == []
    assert judged(_figure(f"max((time() - {stamp}) * ({stamp} > bool 0))", "s")) == []
    assert judged(_figure("time() - max(container_start_time_seconds)", "s")) == []


def test_a_date_unit_is_fed_milliseconds(judged: Any) -> None:
    """Grafana's date units read milliseconds: seconds drawn as a date land in January 1970."""
    stamp = "max(lifetime_metrics_last_update_timestamp > 0)"

    assert judged(_figure(stamp, "dateTimeFromNow")) == ["unit"]
    assert judged(_figure(f"{stamp} * 1000", "dateTimeFromNow")) == []
    assert judged(_figure(f"1000 * ({stamp})", "dateTimeAsIso")) == []


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"description": ""}, "description"),
        ({"title": "Requêtes par statut"}, "language"),
        ({"title": "Requests par status"}, "language"),
        ({"fieldConfig": {"defaults": {}, "overrides": []}}, "unit"),
        ({"type": "graph"}, "panel"),
        ({"targets": []}, "panel"),
    ],
)
def test_a_panel_that_does_not_explain_itself_is_found(
    judged: Any, change: dict[str, Any], code: str
) -> None:
    assert code in judged(_dashboard(_panel(**change)))


@pytest.mark.parametrize(
    ("change", "name", "code"),
    [
        ({"uid": "lia-sample"}, "lia-sample.json", "identity"),
        ({}, "sample.json", "identity"),
        ({"title": "Sample"}, "90-sample.json", "identity"),
        ({"tags": ["lia", "Sample Tag"]}, "90-sample.json", "identity"),
        ({"description": ""}, "90-sample.json", "description"),
    ],
)
def test_a_dashboard_that_cannot_be_found_or_read_is_found(
    judged: Any, change: dict[str, Any], name: str, code: str
) -> None:
    assert code in judged(_dashboard(**change), name)


def test_a_variable_is_declared_used_and_matched_as_several_values(judged: Any) -> None:
    status = {
        "name": "status",
        "type": "query",
        "query": "label_values(http_requests_total, status)",
        "multi": True,
        "includeAll": True,
    }
    filtered = _panel(
        'sum by (status) (rate(http_requests_total{status=~"$status"}[$__rate_interval]))'
    )
    equal = _panel(
        'sum by (status) (rate(http_requests_total{status="$status"}[$__rate_interval]))'
    )
    wrong_label = dict(status, query="label_values(http_requests_total, nope)")

    assert judged(_dashboard(filtered, templating={"list": [status]})) == []
    assert "variable" in judged(_dashboard(templating={"list": [status]})), "declared, unused"
    assert "variable" in judged(_dashboard(filtered)), "used, undeclared"
    assert "variable" in judged(_dashboard(equal, templating={"list": [status]})), "`=` on a list"
    assert "variable" in judged(_dashboard(filtered, templating={"list": [wrong_label]}))


def test_two_panels_under_one_title_are_found(judged: Any) -> None:
    assert "layout" in judged(_dashboard(_panel(), _panel()))


def test_a_dashboard_with_no_row_is_found(judged: Any) -> None:
    assert "layout" in judged(_dashboard(panels=[_panel()]))


def test_a_file_that_is_not_in_its_repaired_form_is_found(lint: ModuleType) -> None:
    catalogue = lint.series.SeriesCatalogue()
    canonical = lint.canonical_text(lint.normalize(_dashboard()))
    by_hand = json.dumps(json.loads(canonical), indent=4)

    codes = [
        f.code for f in lint.check_dashboard("90-sample.json", by_hand, catalogue, frozenset())
    ]

    assert codes == ["normal-form"]


# ----------------------------------------------------------------------- the repair


def test_the_repair_is_stable_and_keeps_every_panel(lint: ModuleType) -> None:
    """Repairing twice changes nothing, and an open row that holds panels is opened out."""
    nested = _dashboard()
    nested["panels"] = [
        {
            "type": "row",
            "title": "Traffic",
            "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": 0},
            "panels": [_panel(), _panel(title="Requests by method")],
        }
    ]

    once = lint.normalize(nested)

    assert lint.normalize(once) == once
    assert [p["title"] for p in lint.all_panels(once)] == [
        "Traffic",
        "Requests by status",
        "Requests by method",
    ]


def test_the_repair_gives_every_panel_its_own_id_and_its_own_cells(lint: ModuleType) -> None:
    first = _panel(id=7)
    second = _panel(title="Requests by method", id=7)  # the same id, the same cells

    repaired = lint.normalize(_dashboard(first, second))
    panels = lint.all_panels(repaired)

    assert len({p["id"] for p in panels}) == len(panels) and all(p["id"] > 0 for p in panels)
    assert [(p["gridPos"]["x"], p["gridPos"]["y"]) for p in panels] == [(0, 0), (0, 1), (12, 1)]


def test_the_repair_writes_the_references_and_the_query_mode(lint: ModuleType) -> None:
    graph = _panel(datasource="$datasource")
    figure = _panel("sum(increase(http_requests_total[24h]))", kind="stat", title="Requests (24h)")
    figure["options"] = {"graphMode": "area"}

    repaired = lint.normalize(_dashboard(graph, figure))
    _, drawn, stated = lint.all_panels(repaired)

    assert drawn["datasource"] == {"type": "prometheus", "uid": "${datasource}"}
    assert (drawn["targets"][0]["range"], drawn["targets"][0]["instant"]) == (True, False)
    assert (stated["targets"][0]["range"], stated["targets"][0]["instant"]) == (False, True)
    assert stated["options"]["graphMode"] == "none", "a 24-hour total draws no sparkline"
    assert repaired["templating"]["list"][0]["name"] == "datasource"
    assert repaired["time"] == {"from": "now-7d", "to": "now"} and repaired["refresh"] == "5m"


@pytest.mark.parametrize(
    ("written", "repaired"),
    [
        (
            "sum by (kind) (increase(x_total[1h])) or vector(0)",
            "sum by (kind) (increase(x_total[1h])) or on() vector(0)",
        ),
        ("sum(increase(x_total[1h])) or vector(0)", "sum(increase(x_total[1h])) or on() vector(0)"),
        ("x_bytes or (vector(0))", "x_bytes or on() (vector(0))"),
        ("a or on() vector(0)", "a or on() vector(0)"),
        ("a or b", "a or b"),
        ("not promql (", "not promql ("),
    ],
)
def test_the_zero_fallback_appears_only_when_nothing_else_is_there(
    lint: ModuleType, written: str, repaired: str
) -> None:
    """``A or vector(0)`` always adds an unnamed zero beside a labelled ``A``; ``or on()`` never."""
    assert lint.with_zero_fallback_on_nothing(written) == repaired


QUANTILE = "histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1h])))"
RATIO = 'sum(increase(http_requests_total{status="200"}[24h])) / sum(increase(http_requests_total[24h]))'


@pytest.mark.parametrize(
    ("expression", "reading"),
    [
        ("sum(increase(http_requests_total[24h]))", "events"),
        ("topk(5, sum by (status) (rate(http_requests_total[5m]))) * 60", "events"),
        ("sum(increase(http_requests_total[24h])) or on() vector(0)", "events"),
        (QUANTILE, "quantile"),
        (RATIO, "ratio"),
        (f"({RATIO}) * 100", "ratio"),
        ("sum(http_requests_in_progress)", None),
        ("100 - avg(rate(node_cpu_seconds_total[5m])) * 100", None),
        ("sum(increase(a_total[1h])) + sum(increase(b_total[1h]))", None),
        ("sum(increase(http_requests_total[24h])) > 0", None),
    ],
)
def test_what_an_expression_measures_is_read_from_its_shape(
    lint: ModuleType, expression: str, reading: str | None
) -> None:
    assert lint.series.reading(lint.promql.parse(expression)) == reading


def test_a_quantile_never_falls_back_to_zero(lint: ModuleType) -> None:
    """« p95 = 0 s » where nothing was observed is a duration nobody measured."""
    assert lint.without_zero_fallback_on_a_quantile(f"{QUANTILE} or on() vector(0)") == QUANTILE
    assert lint.without_zero_fallback_on_a_quantile(f"({QUANTILE}) or vector(0)") == f"({QUANTILE})"
    kept = "sum(increase(http_requests_total[24h])) or on() vector(0)"
    assert lint.without_zero_fallback_on_a_quantile(kept) == kept
    assert lint.without_zero_fallback_on_a_quantile("not promql (") == "not promql ("


def test_a_single_figure_with_nothing_to_show_says_what_that_means(lint: ModuleType) -> None:
    """« No data » in letters as large as a figure reads as a failure, and in red as an alarm."""

    def repaired(expression: str, **defaults: Any) -> dict[str, Any]:
        panel = _panel(expression, kind="stat")
        panel["fieldConfig"]["defaults"].update(unit="short", **defaults)
        return lint.all_panels(lint.normalize(_dashboard(panel)))[1]["fieldConfig"]["defaults"]

    count = repaired("sum(increase(http_requests_total[24h]))")
    per_second = repaired("sum(rate(http_requests_total[1h]))")
    ratio = repaired(RATIO)
    said = repaired(RATIO, noValue="none yet")
    state = repaired("sum(http_requests_in_progress)")

    assert count["noValue"] == "0" and "mappings" not in count
    assert count["decimals"] == 0, "increase() extrapolates: two events must not read 2.03"
    assert per_second["noValue"] == "0" and "decimals" not in per_second
    assert ratio["noValue"] == "n/a"
    assert ratio["mappings"] == [
        {
            "type": "special",
            "options": {"match": "null", "result": {"color": "text", "index": 0, "text": "n/a"}},
        }
    ]
    assert said["noValue"] == "none yet"
    assert said["mappings"][0]["options"]["result"]["text"] == "none yet"
    assert "noValue" not in state and "mappings" not in state

    zeroed = repaired(QUANTILE, noValue="0", mappings=copy.deepcopy(ratio["mappings"]))
    theirs = {"type": "special", "options": {"match": "null", "result": {"color": "red"}}}
    kept = repaired(QUANTILE, mappings=[theirs])
    assert zeroed["noValue"] == "n/a", "« 0 » under a p95 is a duration nobody measured"
    assert zeroed["mappings"][0]["options"]["result"]["text"] == "n/a"
    assert kept["mappings"] == [theirs], "a mapping a person wrote is theirs"


def test_the_zero_fallback_of_a_labelled_graph_stays_out_of_its_legend(lint: ModuleType) -> None:
    """The fallback carries no label: under ``{{status}}`` it is drawn as « Value »."""
    fallback = "sum by (status) (increase(http_requests_total[1h])) or on() vector(0)"
    labelled = _panel(fallback)
    labelled["fieldConfig"]["defaults"]["unit"] = "short"
    paired = copy.deepcopy(labelled)
    paired["title"] = "Requests by method and status"
    paired["targets"][0][
        "expr"
    ] = "sum by (method, status) (increase(http_requests_total[1h])) or on() vector(0)"
    paired["targets"][0]["legendFormat"] = "{{method}} ({{status}})"
    plain = copy.deepcopy(labelled)
    plain["title"] = "Requests"
    plain["targets"][0]["expr"] = "sum(increase(http_requests_total[1h])) or on() vector(0)"
    plain["targets"][0]["legendFormat"] = "Requests"

    once = lint.normalize(_dashboard(labelled, paired, plain))
    twice = lint.normalize(once)
    _, first, second, third = lint.all_panels(twice)
    hidden = {"id": "custom.hideFrom", "value": {"legend": True, "tooltip": True, "viz": False}}

    assert first["fieldConfig"]["overrides"] == [
        {"matcher": {"id": "byRegexp", "options": r"/^(Value|\s*)$/"}, "properties": [hidden]}
    ]
    assert second["fieldConfig"]["overrides"] == [
        {"matcher": {"id": "byRegexp", "options": r"/^\s*\(\)\s*$/"}, "properties": [hidden]}
    ]
    assert third["fieldConfig"]["overrides"] == [], "an unlabelled fallback joins its series"
    assert lint.canonical_text(once) == lint.canonical_text(twice), "the repair is stable"


def test_a_per_second_unit_is_not_put_on_a_count(judged: Any) -> None:
    counted = _panel("sum by (status) (increase(http_requests_total[1h]))")
    per_minute = _panel("sum by (status) (rate(http_requests_total[$__rate_interval])) * 60")

    assert judged(_dashboard(counted)) == ["unit"]
    assert judged(_dashboard(per_minute)) == ["unit"]
    per_minute["fieldConfig"]["defaults"]["unit"] = "reqpm"
    assert judged(_dashboard(per_minute)) == []


def test_a_row_holds_a_panel(judged: Any) -> None:
    empty = {"type": "row", "title": "Emptied", "gridPos": {"h": 1, "w": 24, "x": 0, "y": 9}}
    dashboard = _dashboard()
    dashboard["panels"].append(empty)

    assert judged(dashboard) == ["layout"]


def test_a_dashboard_is_replaced_in_one_step(lint: ModuleType, tmp_path: Path) -> None:
    """Grafana re-reads the directory every few seconds: it never meets half a file."""
    target = tmp_path / "90-sample.json"
    target.write_text("{}\n", encoding="utf-8")

    lint.write_atomically(target, '{"uid": "90-sample"}\n')

    assert target.read_text(encoding="utf-8") == '{"uid": "90-sample"}\n'
    assert [path.name for path in tmp_path.iterdir()] == ["90-sample.json"]


def test_fix_rewrites_the_files_and_the_check_then_accepts_them(
    lint: ModuleType, tmp_path: Path
) -> None:
    messy = _dashboard(
        _panel(GOOD_QUERY + " or vector(0)", datasource={"uid": "prometheus"}),
        uid="01-sample",
        title="01 - Sample",
    )
    (tmp_path / "01-sample.json").write_text(json.dumps(messy, indent=4), encoding="utf-8")

    assert lint.fix(tmp_path) == ["01-sample.json"]
    assert lint.fix(tmp_path) == [], "a second pass has nothing left to write"
    assert lint.lint(tmp_path) == []


def test_the_numbering_has_no_hole_and_no_twin(lint: ModuleType) -> None:
    first = _dashboard(uid="01-one", title="01 - One")
    third = _dashboard(uid="03-three", title="03 - Three")
    twin = _dashboard(uid="03-again", title="03 - Again")

    holes = lint.check_set({"01-one.json": first, "03-three.json": third})
    twins = lint.check_set({"01-one.json": first, "03-three.json": third, "03-again.json": twin})

    assert [f.message for f in holes] == ["the numbering has holes: [2]"]
    assert any("is also" in f.message for f in twins)


def test_the_reference_lists_every_dashboard_and_no_other(lint: ModuleType) -> None:
    """A dashboard the catalogue omits is a dashboard nobody is told to open."""
    document = (
        "| # | Dashboard | UID | Tags | What it answers |\n"
        "|---|-----------|-----|------|-----------------|\n"
        "| 01 | One | `01-one` | lia | The first. |\n"
        "| 09 | Gone | `09-gone` | lia | Removed since. |\n"
        "| Loki | `loki` | Logs | 06 |\n"
    )
    dashboards = {"01-one.json": {"uid": "01-one"}, "02-two.json": {"uid": "02-two"}}

    found = lint.check_catalogue(dashboards, document)

    assert [(f.dashboard, f.code) for f in found] == [
        ("02-two.json", "catalogue"),
        (lint.CATALOGUE.name, "catalogue"),
    ]
    assert "`09-gone` is listed and no dashboard holds it" in found[1].message


# ------------------------------------------------------------------------ the rules


def test_a_rule_is_read_as_a_panel_s_query_is(lint: ModuleType) -> None:
    catalogue = lint.series.SeriesCatalogue()
    rules = [
        ("r.yml", "by_provider", "sum by (provider) (rate(llm_api_calls_total[5m]))"),
        ("r.yml", "never_pairs", "rate(http_requests_total[5m]) / rate(llm_api_calls_total[5m])"),
        ("r.yml", "ghost", "sum(rate(db_query_errors_total[5m]))"),
        ("r.yml", "fine", "(sum(rate(http_requests_total[5m])) or vector(0))"),
        ("r.yml", "exact_delta", "http_requests_total - http_requests_total offset 1h"),
    ]

    found = lint.check_rules(rules, catalogue, frozenset({"db_query_errors_total"}))

    assert sorted((f.panel, f.code) for f in found) == [
        ("by_provider", "unknown-label-grouping"),
        ("ghost", "no-writer"),
        ("never_pairs", "vector-matching"),
    ]
