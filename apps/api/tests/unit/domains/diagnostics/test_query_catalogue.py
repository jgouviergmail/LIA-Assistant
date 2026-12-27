"""Named-query catalogue — the ONLY producer of PromQL in the subsystem.

Three properties are load-bearing:

1. structural completeness (asserted at boot): placeholders ⊆ declared params,
   params bounded, declared metrics actually present in the template;
2. every LIA-owned metric name resolves to a real producer (asserted HERE, in
   CI, against the live prometheus_client registry — the "dashboard query must
   resolve to an actual producer" rule, applied mechanically);
3. rendering clamps out-of-bounds parameters instead of erroring (ADR-184
   repair doctrine).
"""

from __future__ import annotations

import re

import pytest

from src.domains.diagnostics.query_catalogue import (
    EXTERNAL_METRICS_ALLOWLIST,
    QUERY_CATALOGUE,
    NamedQuery,
    QueryParam,
    assert_query_catalogue_completeness,
    render_query,
)


@pytest.mark.unit
class TestCatalogueStructure:
    def test_real_catalogue_passes_the_boot_assert(self) -> None:
        assert_query_catalogue_completeness()

    def test_catalogue_is_not_empty_and_keys_are_snake_case(self) -> None:
        assert QUERY_CATALOGUE
        for key in QUERY_CATALOGUE:
            assert re.fullmatch(r"[a-z0-9_]+", key), key

    def test_undeclared_placeholder_is_refused_by_the_assert(self) -> None:
        bad = NamedQuery(
            query_id="bad_query",
            title="Bad",
            promql_template="sum(rate(http_requests_total[{undeclared}m]))",
            params=(),
            unit="rps",
            lia_metrics=("http_requests_total",),
            external_metrics=(),
        )
        with pytest.raises(AssertionError):
            assert_query_catalogue_completeness({"bad_query": bad})

    def test_declared_metric_missing_from_template_is_refused(self) -> None:
        bad = NamedQuery(
            query_id="bad_query",
            title="Bad",
            promql_template="vector(1)",
            params=(),
            unit="count",
            lia_metrics=("http_requests_total",),
            external_metrics=(),
        )
        with pytest.raises(AssertionError):
            assert_query_catalogue_completeness({"bad_query": bad})

    def test_unknown_external_metric_is_refused(self) -> None:
        bad = NamedQuery(
            query_id="bad_query",
            title="Bad",
            promql_template="sum(mystery_exporter_bytes)",
            params=(),
            unit="bytes",
            lia_metrics=(),
            external_metrics=("mystery_exporter_bytes",),
        )
        with pytest.raises(AssertionError):
            assert_query_catalogue_completeness({"bad_query": bad})

    def test_every_external_metric_has_a_written_reason(self) -> None:
        for name, reason in EXTERNAL_METRICS_ALLOWLIST.items():
            assert isinstance(reason, str) and len(reason) > 10, name


@pytest.mark.unit
class TestLiaMetricsResolveToProducers:
    def test_lia_metric_names_exist_in_the_live_registry(self) -> None:
        # Importing the modules registers their metrics on the default REGISTRY.
        import prometheus_client

        # Every module a catalogue query names a metric of — the list is what
        # makes this test hold when the file runs ALONE (a sibling test used
        # to import the sandbox module for it, so it passed in the suite and
        # failed in isolation).
        import src.infrastructure.observability.lifetime_metrics  # noqa: F401
        import src.infrastructure.observability.metrics  # noqa: F401
        import src.infrastructure.observability.metrics_agents  # noqa: F401
        import src.infrastructure.observability.metrics_chat_journey  # noqa: F401
        import src.infrastructure.observability.metrics_errors  # noqa: F401
        import src.infrastructure.observability.metrics_ingestion  # noqa: F401
        import src.infrastructure.observability.metrics_mail_analysis  # noqa: F401
        import src.infrastructure.observability.metrics_push_channels  # noqa: F401
        import src.infrastructure.observability.metrics_react  # noqa: F401
        import src.infrastructure.observability.metrics_resident  # noqa: F401
        import src.infrastructure.observability.metrics_semantic_links  # noqa: F401
        import src.infrastructure.observability.metrics_usage_limits  # noqa: F401
        import src.infrastructure.observability.metrics_voice  # noqa: F401
        import src.infrastructure.observability.process_memory  # noqa: F401
        import src.infrastructure.resilience.circuit_breaker  # noqa: F401

        # A labelled metric with zero observations exposes NO samples, so we
        # resolve against family names + the sample suffixes their TYPE emits.
        suffixes_by_type = {
            "counter": ("_total",),
            "histogram": ("_bucket", "_count", "_sum"),
            "summary": ("_count", "_sum"),
            "gauge": ("",),
            "unknown": ("",),
        }
        resolvable: set[str] = set()
        for family in prometheus_client.REGISTRY.collect():
            for suffix in suffixes_by_type.get(family.type, ("",)):
                resolvable.add(f"{family.name}{suffix}")
        for query in QUERY_CATALOGUE.values():
            for metric in query.lia_metrics:
                assert (
                    metric in resolvable
                ), f"{query.query_id} references '{metric}' which no producer registers"


@pytest.mark.unit
class TestBootWiring:
    def test_failfast_validations_wire_the_catalogue_assert(self) -> None:
        """The validator only protects boot if the lifespan actually calls it."""
        import inspect

        import src.infrastructure.startup.registries as registries

        assert "_validate_diagnostics_registries" in inspect.getsource(
            registries.run_failfast_validations
        )
        assert "assert_query_catalogue_completeness" in inspect.getsource(
            registries._validate_diagnostics_registries
        )


@pytest.mark.unit
class TestRendering:
    def test_nominal_render_substitutes_the_window(self) -> None:
        promql = render_query("api_error_rate", window_minutes=15)
        assert "[15m]" in promql
        assert "{" not in promql.replace('{status=~"5.."}', "")  # no leftover placeholder

    def test_out_of_bounds_window_is_clamped_not_rejected(self) -> None:
        query = QUERY_CATALOGUE["api_error_rate"]
        max_window = int(query.params[0].max_value)
        promql = render_query("api_error_rate", window_minutes=10_000_000)
        assert f"[{max_window}m]" in promql
        promql_low = render_query("api_error_rate", window_minutes=0)
        min_window = int(query.params[0].min_value)
        assert f"[{min_window}m]" in promql_low

    def test_missing_param_uses_the_declared_default(self) -> None:
        query = QUERY_CATALOGUE["api_error_rate"]
        default = int(query.params[0].default)
        assert f"[{default}m]" in render_query("api_error_rate")

    def test_unknown_key_raises_key_error(self) -> None:
        with pytest.raises(KeyError):
            render_query("no_such_query")

    def test_param_bounds_are_published_on_the_definition(self) -> None:
        """An enforced bound is a published bound (ADR-184): tools read these."""
        param = QUERY_CATALOGUE["api_error_rate"].params[0]
        assert isinstance(param, QueryParam)
        assert param.min_value < param.max_value


@pytest.mark.unit
class TestRatioQueriesAreTotal:
    """A ratio whose numerator has no series must read 0, never "no data".

    Measured in production on 2026-08-28 (v1.34.0 first tick): on a healthy
    instance NO 5xx series exists, so `sum(rate(http_requests_total{status=~
    "5.."}[15m]))` is an EMPTY vector, the division yields empty, the check
    reports `unknown/no_data` — and `unknown` caps the snapshot at `degraded`.
    A permanently degraded panel on a perfectly healthy platform is a false
    alarm that teaches administrators to ignore it.
    """

    #: DERIVED, never hand-listed: a ratio query added tomorrow is covered the
    #: day it is added. The hand-written tuple this replaces named two of the
    #: three ratio queries, and the third arrived with the same defect.
    RATIO_KEYS = tuple(
        query_id
        for query_id, query in QUERY_CATALOGUE.items()
        if "clamp_min(" in query.promql_template
    )

    def test_the_derived_list_is_not_empty(self) -> None:
        """A derivation that silently matches nothing tests nothing."""
        assert len(self.RATIO_KEYS) >= 3

    @pytest.mark.parametrize("query_id", RATIO_KEYS)
    def test_numerator_falls_back_to_zero(self, query_id: str) -> None:
        promql = render_query(query_id, window_minutes=15)
        assert "or vector(0)" in promql, f"{query_id}: an absent numerator must read 0, not nothing"

    @pytest.mark.parametrize("query_id", RATIO_KEYS)
    def test_the_denominator_falls_back_to_zero_too(self, query_id: str) -> None:
        """BOTH sides, not just the one the 2026-08-28 incident exposed.

        An empty vector on either side empties the division. The denominator's
        hole opens exactly where an idle self-hosted instance lives: nothing has
        been embedded yet, so `embedding_call_outcomes_total` has no series, and
        the panel would report "unknown" — degrading a healthy platform — for a
        failure rate that is plainly zero.
        """
        promql = render_query(query_id, window_minutes=15)
        denominator = promql.split("/", 1)[1]
        assert "or vector(0)" in denominator, f"{query_id}: an absent denominator must read 0"
        assert "clamp_min(" in denominator, f"{query_id}: zero traffic must not divide by zero"


@pytest.mark.unit
class TestBreakdownQueriesForTheDiagnosisContext:
    """The evidence pack (ADR-266) reads WHICH outcome, status, shaper verdict
    and provider reason moved, not only a ratio: 25 % said nothing about the
    two failed operations behind it, nor that both were `http_500`."""

    BREAKDOWN_KEYS = (
        "embedding_outcomes_by_result",
        "embedding_calls_by_status",
        "embedding_shaper_by_outcome",
        "embedding_errors_by_reason",
    )

    @pytest.mark.parametrize("query_id", BREAKDOWN_KEYS)
    def test_renders_with_the_requested_window(self, query_id: str) -> None:
        promql = render_query(query_id, window_minutes=30)
        assert "[30m]" in promql
        assert promql.startswith("sum by ("), "a breakdown is a grouped increase, not a ratio"
        assert "increase(" in promql

    @pytest.mark.parametrize("query_id", BREAKDOWN_KEYS)
    def test_is_a_count_the_reader_can_add_up(self, query_id: str) -> None:
        assert QUERY_CATALOGUE[query_id].unit == "count"

    def test_the_reason_breakdown_reads_the_provider_error_counter(self) -> None:
        """The one series that tells a quota from a provider outage without Loki."""
        assert QUERY_CATALOGUE["embedding_errors_by_reason"].lia_metrics == (
            "embedding_provider_errors_total",
        )


@pytest.mark.unit
class TestDiskUsageReadsWhatCanFill:
    """The disk the diagnostician reads is the disk the alert watches.

    A read-only filesystem is full by construction (WSL's read-only system image
    reads 100%): the core alert stopped watching it, and the self-diagnostics check
    and the evidence pack of that alert read this query — so they stop too.
    """

    _EXCLUSION = "unless node_filesystem_readonly == 1"

    def test_the_query_leaves_read_only_filesystems_out(self) -> None:
        query = QUERY_CATALOGUE["disk_usage_percent"]
        assert self._EXCLUSION in render_query("disk_usage_percent")
        assert "node_filesystem_readonly" in query.external_metrics
        assert "node_filesystem_readonly" in EXTERNAL_METRICS_ALLOWLIST

    def test_the_core_alert_says_the_same(self) -> None:
        from pathlib import Path

        template = (
            Path(__file__).resolve().parents[6]
            / "infrastructure/observability/prometheus/alerts-core.yml.template"
        ).read_text(encoding="utf-8")
        rule = template.split("- alert: DiskSpaceCritical", 1)[1].split("- alert:", 1)[0]
        assert self._EXCLUSION in rule
