"""Guards on the alerting core — the file Prometheus actually loads (ADR-119).

Written after a security alert shipped in v1.25.20 that could never fire. It was
added to ``alerts.yml``, which was BOTH a generated artifact (``prepare_config.sh``
re-rendered it from ``alerts.yml.template``, silently discarding hand edits) AND
commented out of ``prometheus.yml``'s ``rule_files``. Documentation, CHANGELOG
and ADR all claimed the control existed. Every test was green, because no test
looked at whether an alert was reachable at all. The unloaded files themselves
were deleted on 2026-12-04; a guard below refuses a new one.

These guards close that class:

* an edit to the rendered core file that is not in its template is caught;
* an alert whose runbook link points nowhere is caught;
* an alert with no promtool test case is caught;
* a threshold declared for one environment but not the others is caught, which
  would otherwise only surface as a ``StrictUndefined`` crash at deploy time on
  whichever environment was forgotten;
* an Alertmanager inhibition naming an alert the core does not define is caught:
  until 2026-12-04 every one of them named the legacy catalog, and none ever
  silenced anything;
* a figure that can be misread by a thousand is caught: one lock wait reached a
  person as « 1.034 », then, once translated, as « 1 034 ».

They do NOT re-test what promtool already covers (firing behaviour, rendered
annotations) — that suite runs in the ``observability`` CI job.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

import pytest
import yaml
from dotenv import dotenv_values
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from tests._repo_paths import repo_root_or_skip

REPO_ROOT = repo_root_or_skip()
PROMETHEUS_DIR = REPO_ROOT / "infrastructure" / "observability" / "prometheus"
CORE_TEMPLATE = PROMETHEUS_DIR / "alerts-core.yml.template"
CORE_RENDERED = PROMETHEUS_DIR / "alerts-core.yml"
CORE_RENDERED_DEVELOPMENT = PROMETHEUS_DIR / "alerts-core.development.yml"
PROMTOOL_TESTS = PROMETHEUS_DIR / "tests" / "alerts_core_test.yml"
THRESHOLDS_DIR = PROMETHEUS_DIR / "thresholds"
ALERTMANAGER_TEMPLATE = (
    REPO_ROOT / "infrastructure" / "observability" / "alertmanager" / "alertmanager.yml.template"
)
DASHBOARDS_DIR = REPO_ROOT / "infrastructure" / "observability" / "grafana" / "dashboards"
ENVIRONMENTS = ("production", "staging", "development")

# The environment whose render the deployment ships: ``alerts-core.yml`` is the
# production render, and the promtool suite asserts its values. The dev stack
# loads the development render instead (``alerts-core.development.yml``, mounted
# where prometheus.yml reads the core — ADR-119 amendment 2026-12-04 (b)); every
# environment's thresholds are held complete below.
RENDERED_ENVIRONMENT = "production"

#: The one rule that fires for as long as the alerting chain works: an outside
#: monitor speaks when it stops (dead-man's switch, ADR-119).
HEARTBEAT_ALERT = "AlertingHeartbeat"

#: The render each stack loads, by the compose file that runs its Prometheus.
STACK_RENDERS: dict[str, str] = {
    "docker-compose.prod.yml": CORE_RENDERED.name,
    "docker-compose.dev.yml": CORE_RENDERED_DEVELOPMENT.name,
}


def _rule_files_mounted(compose_file: str) -> dict[str, str]:
    """What a stack mounts where ``prometheus.yml`` reads its rule files.

    Args:
        compose_file: A compose file at the repository root that runs Prometheus.

    Returns:
        The rule file name read inside the container -> the repository file mounted there.
    """
    document = yaml.safe_load((REPO_ROOT / compose_file).read_text(encoding="utf-8"))
    config = yaml.safe_load((PROMETHEUS_DIR / "prometheus.yml").read_text(encoding="utf-8"))
    rule_files = set(config["rule_files"])
    mounted: dict[str, str] = {}
    for service in document["services"].values():
        if "prom/prometheus" not in str(service.get("image", "")):
            continue
        for volume in service.get("volumes", []):
            source, _, target = str(volume).partition(":")
            target = target.split(":")[0]
            if target.startswith("/etc/prometheus/") and target.rsplit("/", 1)[-1] in rule_files:
                mounted[target.rsplit("/", 1)[-1]] = source.rsplit("/", 1)[-1]
    return mounted


def _render(environment: str) -> str:
    """Render the core template exactly as ``prepare_config.sh`` does.

    Args:
        environment: Threshold set to render with.

    Returns:
        The rendered YAML text, newline-normalised.
    """
    env = Environment(
        loader=FileSystemLoader(str(CORE_TEMPLATE.parent)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        variable_start_string="<<<",
        variable_end_string=">>>",
    )
    values = dotenv_values(THRESHOLDS_DIR / f"{environment}.env")
    rendered = env.get_template(CORE_TEMPLATE.name).render(**values)
    return rendered.replace("\r\n", "\n")


def _core_alerts() -> list[dict[str, Any]]:
    """Every alert rule in the rendered core file.

    Returns:
        The alert rule mappings, across all groups.
    """
    parsed = yaml.safe_load(CORE_RENDERED.read_text(encoding="utf-8"))
    return [rule for group in parsed["groups"] for rule in group["rules"] if "alert" in rule]


def _alert_names() -> list[str]:
    """Alert names in the rendered core file, in declaration order."""
    return [rule["alert"] for rule in _core_alerts()]


#: An alertname pattern a list can enumerate: literals, optionally alternated and grouped.
_LITERAL_NAMES = re.compile(r"^\(?([A-Za-z0-9_]+(?:\|[A-Za-z0-9_]+)*)\)?$")


def unknown_inhibition_names(rules: Iterable[Mapping[str, Any]], known: Iterable[str]) -> list[str]:
    """The alert names an inhibition reads that no core rule carries.

    A pattern that is not a list of literals (``.*Latency.*``) cannot be checked
    against the rule file and is reported whole: an inhibition names what it
    silences.

    Args:
        rules: Alertmanager ``inhibit_rules`` entries.
        known: The alert names the core defines.

    Returns:
        The unknown names and unenumerable patterns, sorted.
    """
    names: list[str] = []
    for rule in rules:
        for key in ("source_match", "target_match"):
            value = (rule.get(key) or {}).get("alertname")
            if value is not None:
                names.append(str(value))
        for key in ("source_match_re", "target_match_re"):
            pattern = (rule.get(key) or {}).get("alertname")
            if pattern is None:
                continue
            literal = _LITERAL_NAMES.match(str(pattern))
            names.extend(literal.group(1).split("|") if literal else [str(pattern)])
    return sorted(set(names) - set(known))


class TestRenderedCoreMatchesItsTemplate:
    """The committed artifact must be the template's output, never a hand edit."""

    def test_rendered_file_is_the_production_render_of_the_template(self):
        """A hand edit to alerts-core.yml would be erased by the next deploy.

        ``prepare_config.sh`` overwrites this file from the template on every
        run. An alert added only to the rendered side therefore exists until
        someone deploys, and silently disappears afterwards — while the docs
        keep claiming it. Compared newline-normalised: the renderer writes with
        the platform's line ending, so CRLF/LF is not a meaningful difference.
        """
        expected = _render(RENDERED_ENVIRONMENT)
        actual = CORE_RENDERED.read_text(encoding="utf-8").replace("\r\n", "\n")

        assert actual == expected, (
            "alerts-core.yml is not the production render of alerts-core.yml.template. "
            "Edit the TEMPLATE, then run ./prepare_config.sh production."
        )

    def test_the_development_render_is_the_development_render_of_the_template(self):
        """The dev stack loads its own thresholds, rendered from the same template.

        Until 2026-12-04 every stack loaded the production render, so a Docker
        Desktop machine near full memory paged for ``HighMemoryUsage`` at the
        production value, and development.env was read by nothing.
        """
        expected = _render("development")
        actual = CORE_RENDERED_DEVELOPMENT.read_text(encoding="utf-8").replace("\r\n", "\n")

        assert actual == expected, (
            "alerts-core.development.yml is not the development render of the template. "
            "Edit the TEMPLATE, then run ./prepare_config.sh development."
        )

    @pytest.mark.parametrize("compose_file", sorted(STACK_RENDERS))
    def test_each_stack_loads_the_render_of_its_own_environment(self, compose_file: str):
        """The core is read at /etc/prometheus/alerts-core.yml: each stack mounts its own."""
        mounted = _rule_files_mounted(compose_file)

        assert mounted.get(CORE_RENDERED.name) == STACK_RENDERS[compose_file], (
            f"{compose_file} mounts {mounted.get(CORE_RENDERED.name)!r} as the core, "
            f"not {STACK_RENDERS[compose_file]!r}"
        )

    def test_no_unsubstituted_template_delimiter_survives(self):
        """A typo'd variable name must not ship as literal text.

        StrictUndefined catches an unknown variable, but a malformed delimiter
        (``<<<VAR>>`` and the like) renders as-is and Prometheus would reject
        the rule file at load time — after deployment.
        """
        for rendered in (CORE_RENDERED, CORE_RENDERED_DEVELOPMENT):
            content = rendered.read_text(encoding="utf-8")

            assert "<<<" not in content, rendered.name
            assert ">>>" not in content, rendered.name


class TestEveryCoreAlertIsWiredEndToEnd:
    """An alert is only real if it is reachable, documented and tested."""

    def test_the_core_file_is_the_one_prometheus_loads(self):
        """Guards against alerts landing in a rule file nobody loads.

        ``alerts.yml`` and ``alert_rules.yml`` were rendered and commented out
        of ``rule_files`` for eleven months (ADR-119: their thresholds were
        corrupted). An alert added there was dead on arrival — the mistake this
        suite exists for. They were deleted on 2026-12-04: Prometheus loads the
        recording rules and the core, and nothing else.
        """
        config = yaml.safe_load((PROMETHEUS_DIR / "prometheus.yml").read_text(encoding="utf-8"))

        assert config["rule_files"] == ["recording_rules.yml", "alerts-core.yml"]

    def test_no_rule_file_exists_that_prometheus_does_not_load(self):
        """A rule file nobody loads is where an alert goes to never fire.

        Every YAML rule file beside ``prometheus.yml`` is loaded, by a stack that
        mounts it where ``prometheus.yml`` reads a rule file (the development
        render is mounted as ``alerts-core.yml`` by the dev stack), with one
        declared exception: ``alerts-product.yml``, prepared and held back by a
        dated decision its own header states (ADR-178). A template renders to a
        loaded file or does not exist.
        """
        config = yaml.safe_load((PROMETHEUS_DIR / "prometheus.yml").read_text(encoding="utf-8"))
        loaded = set(config["rule_files"]) | {
            source for stack in STACK_RENDERS for source in _rule_files_mounted(stack).values()
        }
        held_back = {"alerts-product.yml"}
        present = {
            path.name
            for path in PROMETHEUS_DIR.glob("*.yml")
            if path.name != "prometheus.yml"
            and "groups" in (yaml.safe_load(path.read_text("utf-8")) or {})
        }
        templates = {
            path.name.removesuffix(".template") for path in PROMETHEUS_DIR.glob("*.template")
        }

        assert present - loaded == held_back
        assert templates <= loaded, f"a template renders to no loaded file: {templates - loaded}"
        assert not [
            path for path in PROMETHEUS_DIR.iterdir() if path.is_dir() and path.name == "alerts"
        ]

    @pytest.mark.parametrize("rule", _core_alerts(), ids=_alert_names())
    def test_alert_links_to_a_runbook_that_exists(self, rule: dict[str, Any]):
        """Every core alert points an on-call operator at a real document."""
        runbook = rule.get("annotations", {}).get("runbook")

        assert runbook, f"{rule['alert']} carries no runbook annotation"
        assert (REPO_ROOT / runbook).is_file(), f"{rule['alert']} links to a missing {runbook}"

    @pytest.mark.parametrize("rule", _core_alerts(), ids=_alert_names())
    def test_alert_carries_the_core_tier_and_a_known_severity(self, rule: dict[str, Any]):
        """`tier: core` is what Alertmanager routes on; severity drives urgency."""
        labels = rule.get("labels", {})

        assert labels.get("tier") == "core", f"{rule['alert']} is not labelled tier: core"
        expected = {"none"} if rule["alert"] == HEARTBEAT_ALERT else {"critical", "warning"}
        assert (
            labels.get("severity") in expected
        ), f"{rule['alert']} has severity {labels.get('severity')!r}"

    def test_the_heartbeat_is_the_one_rule_that_always_fires(self):
        """A rule that never stops firing is noise everywhere but in one place.

        ``severity: none`` is what keeps it out of the e-mails, of the incidents
        LIA opens and of the daily report, so nothing else may carry it, and the
        rule that carries it holds whatever the data say: a heartbeat that
        depended on a metric would stop with that metric.
        """
        permanent = [r for r in _core_alerts() if r.get("labels", {}).get("severity") == "none"]

        assert [r["alert"] for r in permanent] == [HEARTBEAT_ALERT]
        assert permanent[0]["expr"] == "vector(1)"
        assert "for" not in permanent[0]

    @pytest.mark.parametrize("name", _alert_names())
    def test_alert_has_at_least_one_promtool_case(self, name: str):
        """Adding an alert without a test case must not be possible.

        The promtool suite is what proves an expression fires on the series it
        claims to watch and that its description quotes the threshold it
        actually uses. An untested alert is an assertion about production that
        nobody has ever checked.
        """
        suite = yaml.safe_load(PROMTOOL_TESTS.read_text(encoding="utf-8"))
        tested = {
            case["alertname"]
            for block in suite["tests"]
            for case in block.get("alert_rule_test", [])
        }

        assert name in tested, f"{name} has no case in tests/alerts_core_test.yml"


class TestThresholdParityAcrossEnvironments:
    """A threshold missing from one environment breaks that environment only."""

    def test_every_environment_declares_the_same_core_thresholds(self):
        """StrictUndefined turns a forgotten key into a deploy-time crash.

        The failure is asymmetric and therefore easy to miss: rendering with
        production thresholds succeeds locally while staging or development
        aborts ``prepare_config.sh``, which stops the whole config preparation.
        """
        keys = {
            environment: {
                k
                for k in dotenv_values(THRESHOLDS_DIR / f"{environment}.env")
                if k.startswith("ALERT_CORE_")
            }
            for environment in ENVIRONMENTS
        }
        reference = keys[RENDERED_ENVIRONMENT]

        for environment in ENVIRONMENTS:
            assert keys[environment] == reference, (
                f"{environment}.env core thresholds differ from {RENDERED_ENVIRONMENT}.env: "
                f"missing={sorted(reference - keys[environment])}, "
                f"extra={sorted(keys[environment] - reference)}"
            )

    @pytest.mark.parametrize("environment", ENVIRONMENTS)
    def test_template_renders_for_every_environment(self, environment: str):
        """Each environment's threshold set must actually satisfy the template."""
        rendered = _render(environment)

        assert yaml.safe_load(rendered)["groups"], f"{environment} rendered no alert groups"


class TestBucketBoundsExist:
    """A share read from a histogram names one of its buckets, or reads nothing."""

    @pytest.mark.parametrize("environment", ENVIRONMENTS)
    def test_the_first_answer_bound_is_a_bucket_of_its_histogram(self, environment: str):
        """``_bucket{le="50.0"}`` has no series when no bucket stops at 50 seconds.

        The subtraction would then be empty and the alert could never fire. The label
        is compared as the exposition writes it (``60.0``, never ``60``).
        """
        from src.infrastructure.observability.metrics_chat_journey import (
            chat_journey_first_token_seconds,
        )

        buckets = {
            sample.labels["le"]
            for family in chat_journey_first_token_seconds.collect()
            for sample in family.samples
            if sample.name.endswith("_bucket")
        }
        bound = dotenv_values(THRESHOLDS_DIR / f"{environment}.env")[
            "ALERT_CORE_CHAT_FIRST_ANSWER_SECONDS"
        ]
        assert bound in buckets - {"+Inf"}, (
            f"{environment}: ALERT_CORE_CHAT_FIRST_ANSWER_SECONDS={bound} is not a bucket of "
            f"chat_journey_first_token_seconds {sorted(buckets)}"
        )


# How an annotation may print a figure. ``humanize`` keeps four significant digits
# and ``increase()`` extrapolates, so one event prints as « 1.034 »: three decimals
# after a point, which French and German read as one thousand and thirty-four.
# ``humanize1024`` is the one exception: Prometheus rounds no scaled size, and its
# unit stands beside it.
_READABLE_FIGURE = re.compile(r'^(?:printf\s+"%\.[012]f"|humanizeDuration|humanize1024)$')
_PRINTED_VALUE = re.compile(r"\{\{\s*\$value\s*(?:\|\s*(.*?))?\s*\}\}")


def misreadable_figures(annotations: Mapping[str, str]) -> list[str]:
    """List how an alert prints ``$value`` when a reader may take it for a thousand times more.

    Args:
        annotations: The alert's annotations, as the rule file holds them.

    Returns:
        ``<annotation>: <format>`` for each figure printed another way than those allowed.
    """
    return [
        f"{name}: {printed or 'raw'}"
        for name, text in annotations.items()
        for printed in _PRINTED_VALUE.findall(text)
        if not _READABLE_FIGURE.match(printed)
    ]


def _expressions(node: Any) -> Iterable[str]:
    """Yield every ``expr`` of a dashboard, its annotations included."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "expr" and isinstance(value, str):
                yield value
            else:
                yield from _expressions(value)
    elif isinstance(node, list):
        for item in node:
            yield from _expressions(item)


class TestDashboardsLeaveTheHeartbeatOut:
    """``AlertingHeartbeat`` fires while all is well: a panel must not call it an alert."""

    def test_every_reader_of_alerts_excludes_the_permanent_one(self):
        """``ALERTS`` holds the heartbeat for ever: counted, « Alerts firing » is never 0."""
        readings = [
            (path.name, expression)
            for path in sorted(DASHBOARDS_DIR.glob("*.json"))
            for expression in _expressions(json.loads(path.read_text(encoding="utf-8")))
            if re.search(r"\bALERTS\b", expression)
        ]

        assert readings, "no dashboard reads ALERTS: this guard would check nothing"
        assert [r for r in readings if 'severity!="none"' not in r[1]] == []


class TestFiguresAreReadForWhatTheyAre:
    """An e-mail is translated and read in six languages: « 1.034 » is not one everywhere."""

    @pytest.mark.parametrize("printed", ["$value", "$value | humanize", '$value | printf "%.3f"'])
    def test_a_figure_with_free_decimals_is_refused(self, printed):
        """The three ways the core could print « 1.034 »."""
        assert misreadable_figures({"summary": f"{{{{ {printed} }}}} blocked"})

    @pytest.mark.parametrize(
        "printed", ['$value | printf "%.0f"', '$value | printf "%.1f"', "$value | humanizeDuration"]
    )
    def test_a_rounded_figure_passes(self, printed):
        """What a count, a percentage and a delay use."""
        assert misreadable_figures({"summary": f"{{{{ {printed} }}}} blocked"}) == []

    def test_no_core_alert_prints_a_misreadable_figure(self):
        """Production, 2026-12-26: one lock wait was read as 1 034 of them."""
        offenders = {
            alert["alert"]: figures
            for alert in _core_alerts()
            if (figures := misreadable_figures(alert["annotations"]))
        }

        assert offenders == {}


class TestInhibitionsNameRealAlerts:
    """An inhibition silences alerts by NAME: a name nothing carries silences nothing."""

    def test_every_inhibition_names_alerts_the_core_defines(self):
        document = yaml.safe_load(ALERTMANAGER_TEMPLATE.read_text(encoding="utf-8"))
        rules = document.get("inhibit_rules", [])

        assert rules, "the Alertmanager template declares no inhibition"
        assert unknown_inhibition_names(rules, _alert_names()) == []

    def test_a_name_the_core_does_not_carry_is_found(self):
        rules = [
            {"source_match": {"alertname": "Gone"}},
            {"target_match_re": {"alertname": "(ServiceDown|AlsoGone)"}},
        ]

        assert unknown_inhibition_names(rules, ["ServiceDown"]) == ["AlsoGone", "Gone"]

    def test_a_pattern_no_list_can_enumerate_is_reported_whole(self):
        rules = [{"target_match_re": {"alertname": ".*Latency.*"}}]

        assert unknown_inhibition_names(rules, ["SSELatencyP95High"]) == [".*Latency.*"]

    def test_a_severity_only_inhibition_names_no_alert(self):
        rules = [
            {"source_match": {"severity": "critical"}, "target_match": {"severity": "warning"}}
        ]

        assert unknown_inhibition_names(rules, []) == []
