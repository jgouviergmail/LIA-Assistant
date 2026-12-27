"""The named-query catalogue: the ONLY producer of PromQL in the subsystem.

Free-form query languages never reach a telemetry backend (spec §5, pillar 1):
an LLM or an admin picks a query by key and supplies bounded parameters; this
module renders the PromQL, clamping out-of-bounds values (ADR-184 repair
doctrine — what is mechanically repairable is repaired, never reported).

Every metric a query references is DECLARED on the query:

- ``lia_metrics`` — names this codebase registers; a CI test resolves each one
  against the live prometheus_client registry, so a renamed metric breaks the
  build, not the dashboardless admin at 2 a.m.;
- ``external_metrics`` — exporter-owned names, each carried by
  ``EXTERNAL_METRICS_ALLOWLIST`` with a written reason (audit rule: exclusions
  require a rationale).

``assert_query_catalogue_completeness`` runs at boot (flag on): a query that
uses an undeclared placeholder or metric refuses to start the app rather than
failing at query time (ADR-085 doctrine).
"""

from __future__ import annotations

import re

from src.domains.diagnostics.query_catalogue_accounts import ACCOUNT_QUERIES
from src.domains.diagnostics.query_catalogue_capacity import CAPACITY_QUERIES
from src.domains.diagnostics.query_catalogue_deliveries import DELIVERY_QUERIES
from src.domains.diagnostics.query_catalogue_operations import OPERATIONS_QUERIES
from src.domains.diagnostics.query_catalogue_turns import TURN_QUERIES
from src.domains.diagnostics.query_catalogue_upkeep import UPKEEP_QUERIES
from src.domains.diagnostics.query_types import WINDOW as _WINDOW
from src.domains.diagnostics.query_types import NamedQuery as NamedQuery
from src.domains.diagnostics.query_types import QueryParam as QueryParam
from src.domains.diagnostics.query_types import (
    failure_rate_promql as _failure_rate_promql,
)

#: Exporter-owned metric names this catalogue may reference, each with the
#: reason it cannot be resolved against our own registry.
EXTERNAL_METRICS_ALLOWLIST: dict[str, str] = {
    "up": "Synthesised by Prometheus itself for every scrape target.",
    "node_filesystem_avail_bytes": "Produced by node-exporter (host disk telemetry).",
    "node_filesystem_size_bytes": "Produced by node-exporter (host disk telemetry).",
    "node_filesystem_readonly": "Produced by node-exporter (host disk telemetry).",
    "node_memory_MemAvailable_bytes": "Produced by node-exporter (host memory telemetry).",
    "node_memory_MemTotal_bytes": "Produced by node-exporter (host memory telemetry).",
    "probe_success": (
        "Produced by the blackbox exporter for every probed target — the egress "
        "proxy's liveness (ADR-298), which exposes no series of its own."
    ),
    "loki_write_dropped_entries_total": (
        "Produced by Grafana Alloy (the log shipper): lines it gave up on once "
        "its retries to Loki ran out."
    ),
    "loki_discarded_samples_total": (
        "Produced by Loki: lines it refused, by reason (rate limit, stream limit, " "age, size)."
    ),
    "lia_tunnel_responses_total": (
        "Written every minute by the host's lia-tunnel-metrics timer for node-exporter's "
        "textfile collector: the Cloudflare tunnel's responses by status (ADR-119)."
    ),
    "pg_stat_database_numbackends": (
        "Produced by postgres-exporter: the backends connected to each database."
    ),
    "pg_settings_max_connections": (
        "Produced by postgres-exporter: the cluster's max_connections setting."
    ),
    "lia_backup_last_success_timestamp_seconds": (
        "Written by the backup sidecar's hook after each successful dump, for "
        "node-exporter's textfile collector (ADR-119)."
    ),
    "lia_backup_last_size_bytes": (
        "Written by the same hook: the size of the dump it just finished."
    ),
    "redis_rdb_last_bgsave_status": (
        "Produced by redis-exporter: whether the last snapshot reached the disk."
    ),
    "redis_aof_last_write_status": (
        "Produced by redis-exporter: whether the last append-only write succeeded."
    ),
    "prometheus_rule_evaluation_failures_total": (
        "Produced by Prometheus about itself: rule evaluations that raised an error."
    ),
    "prometheus_notifications_dropped_total": (
        "Produced by Prometheus about itself: alerts it gave up on sending."
    ),
    "container_start_time_seconds": (
        "Produced by cAdvisor: when each container instance started (a recreation is a "
        "new series, a restart a new value)."
    ),
    "container_memory_working_set_bytes": (
        "Produced by cAdvisor: the memory the kernel counts against each container "
        "(its usage minus the inactive page cache)."
    ),
}

#: Tokens that look metric-shaped inside templates but are PromQL functions,
#: label names or placeholder names — never metric references.
_NON_METRIC_TOKENS: frozenset[str] = frozenset(
    {
        "histogram_quantile",
        "clamp_min",
        "api_name",
        "error_type",
        "execution_mode",
        "job_name",
        "status_code",
        "window_minutes",
        "label_replace",
    }
)

_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")
_METRIC_TOKEN_RE = re.compile(r"\b([a-z][a-zA-Z0-9]*(?:_[a-zA-Z0-9]+)+)\b")


QUERY_CATALOGUE: dict[str, NamedQuery] = {
    query.query_id: query
    for query in (
        NamedQuery(
            query_id="api_error_rate",
            title="HTTP 5xx rate",
            promql_template=_failure_rate_promql(
                failures='http_requests_total{status=~"5.."}',
                total="http_requests_total",
            ),
            params=(_WINDOW,),
            unit="percent",
            lia_metrics=("http_requests_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="api_latency_p95",
            title="HTTP p95 latency",
            promql_template=(
                "histogram_quantile(0.95, sum(rate("
                "http_request_duration_seconds_bucket[{window_minutes}m])) by (le))"
            ),
            params=(_WINDOW,),
            unit="seconds",
            lia_metrics=("http_request_duration_seconds_bucket",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="http_request_rate",
            title="HTTP request rate",
            promql_template="sum(rate(http_requests_total[{window_minutes}m]))",
            params=(_WINDOW,),
            unit="rps",
            lia_metrics=("http_requests_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="llm_failure_rate",
            title="LLM API failure rate",
            promql_template=_failure_rate_promql(
                failures="llm_api_errors_total",
                total="llm_api_calls_total",
            ),
            params=(_WINDOW,),
            unit="percent",
            lia_metrics=("llm_api_errors_total", "llm_api_calls_total"),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="embedding_failure_rate",
            title="Embedding failure rate",
            # OUTCOMES, not provider calls. With ADR-254's retries a single
            # recovered failure is several attempts, so a rate built on attempts
            # would open an incident for something that repaired itself before
            # anyone looked.
            promql_template=_failure_rate_promql(
                failures='embedding_call_outcomes_total{outcome="failed"}',
                total="embedding_call_outcomes_total",
            ),
            params=(_WINDOW,),
            unit="percent",
            lia_metrics=("embedding_call_outcomes_total",),
            external_metrics=(),
        ),
        # The BREAKDOWNS behind the ratio above, for the diagnosis evidence pack
        # (ADR-266). 25 % said nothing about the two failed operations behind
        # it, nor that both were `http_500`: a diagnostician reasons from
        # counts by label, never from a percentage alone. Grouped increases,
        # deliberately without `or vector(0)`: an absent label means zero of
        # that label, which the collector writes as an empty series list.
        NamedQuery(
            query_id="embedding_outcomes_by_result",
            title="Embedding operations by outcome",
            promql_template=(
                "sum by (outcome) (increase(embedding_call_outcomes_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("embedding_call_outcomes_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="embedding_calls_by_status",
            title="Embedding provider attempts by status",
            promql_template=(
                "sum by (status) (increase(embedding_api_calls_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("embedding_api_calls_total",),
            external_metrics=(),
        ),
        # ADR-163 amendment 2026-11-26: the least ready live worker's selector.
        NamedQuery(
            query_id="semantic_tool_selector_ready",
            title="Semantic tool selector readiness (least ready live worker)",
            promql_template="min(semantic_tool_selector_ready)",
            params=(),
            unit="bool",
            lia_metrics=("semantic_tool_selector_ready",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="embedding_shaper_by_outcome",
            title="Embedding rate-shaper verdicts by outcome",
            promql_template=(
                "sum by (outcome) (increase(embedding_shaper_outcomes_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("embedding_shaper_outcomes_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="embedding_errors_by_reason",
            title="Embedding provider refusals by classified reason",
            promql_template=(
                "sum by (reason) (increase(embedding_provider_errors_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("embedding_provider_errors_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="llm_errors_by_kind",
            title="LLM API errors by kind",
            promql_template=(
                "sum by (error_type) (increase(llm_api_errors_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("llm_api_errors_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="google_api_unaccounted_by_api",
            title="Paid Google Maps Platform calls that reached no ledger, by API",
            promql_template=(
                "sum by (api_name) "
                "(increase(google_api_calls_unaccounted_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("google_api_calls_unaccounted_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="semantic_link_refusals_by_door",
            title="Chained values refused for their meaning, by the door that refused them",
            promql_template=(
                "sum by (door) (increase(semantic_link_refusals_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("semantic_link_refusals_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="llm_cache_write_lifetime_unreported_by_model",
            title="Streamed Claude responses that wrote to the prompt cache without their lifetime",
            promql_template=(
                "sum by (model) "
                "(increase(llm_cache_write_breakdown_missing_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("llm_cache_write_breakdown_missing_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="llm_cache_writes_by_lifetime",
            title="Prompt tokens written to the provider's prompt cache, by lifetime",
            promql_template=(
                "sum by (lifetime) (increase(llm_cache_write_tokens_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="tokens",
            lia_metrics=("llm_cache_write_tokens_total",),
            external_metrics=(),
        ),
        # A request shape a provider refused, and whether the door's tolerant form saved it
        # (ADR-306 amendment 2026-11-24, the StructuredOutputFormRefused alert's breakdown):
        # form_rescued and form_refused are the only outcomes the prefix names.
        NamedQuery(
            query_id="structured_output_forms_by_schema",
            title="Structured calls whose request shape a provider refused, by schema",
            promql_template=(
                "sum by (provider, schema, outcome) (increase(llm_structured_output_outcomes_total"
                '{outcome=~"form.+"}[{window_minutes}m]))'
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("llm_structured_output_outcomes_total",),
            external_metrics=(),
        ),
        # Each step of the inbox analysis of one mail (« Tools › Mail », 2026-11-24): a failed
        # rise with no success is the MailAnalysisModelFailing alert.
        NamedQuery(
            query_id="mail_analysis_steps_by_outcome",
            title="Steps of the inbox analysis by step and outcome",
            promql_template=(
                "sum by (step, outcome) (increase(mail_analysis_steps_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("mail_analysis_steps_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="recurrence_ledger_writes_by_outcome",
            title="Recurrence ledger writes by outcome",
            promql_template=(
                "sum by (outcome) (increase(recurrence_ledger_writes_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("recurrence_ledger_writes_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="recurrence_extraction_by_outcome",
            title="Recurrence ledger gate decisions by outcome",
            promql_template=(
                "sum by (outcome) (increase(post_response_extraction_scheduled_total"
                '{kind="recurrence"}[{window_minutes}m]))'
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("post_response_extraction_scheduled_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="background_job_errors",
            title="Background job errors by job",
            promql_template=(
                "sum by (job_name) (increase(background_job_errors_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("background_job_errors_total",),
            external_metrics=(),
        ),
        *ACCOUNT_QUERIES,
        *TURN_QUERIES,
        NamedQuery(
            query_id="dependency_up",
            title="Scrape-target availability",
            promql_template="up",
            params=(),
            unit="bool",
            lia_metrics=(),
            external_metrics=("up",),
        ),
        *CAPACITY_QUERIES,
        *UPKEEP_QUERIES,
        NamedQuery(
            query_id="sandbox_egress_runs_by_outcome",
            title="Network sandbox runs by outcome (ADR-298)",
            promql_template=(
                "sum by (outcome) (increase(python_sandbox_egress_runs_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("python_sandbox_egress_runs_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="log_delivery_losses",
            title="Log lines lost on the way to Loki, by stage and reason",
            promql_template=(
                "label_replace(sum by (reason) (increase("
                'loki_write_dropped_entries_total{job="alloy"}[{window_minutes}m])),'
                ' "stage", "dropped", "", "")'
                " or "
                "label_replace(sum by (reason) (increase("
                'loki_discarded_samples_total{job="loki"}[{window_minutes}m])),'
                ' "stage", "refused", "", "")'
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=(),
            external_metrics=("loki_write_dropped_entries_total", "loki_discarded_samples_total"),
        ),
        NamedQuery(
            query_id="trace_delivery_losses",
            title="Spans the API handed to the trace store, by outcome (dropped: lost)",
            promql_template=(
                "sum by (outcome) (increase(trace_spans_export_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("trace_spans_export_total",),
            external_metrics=(),
        ),
        *DELIVERY_QUERIES,
        NamedQuery(
            query_id="conversation_cleanup_backlog",
            title="Outstanding discussion cleanups by durable state",
            promql_template="max by (state) (conversation_cleanup_operations)",
            params=(),
            unit="count",
            lia_metrics=("conversation_cleanup_operations",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="conversation_cleanup_oldest_age",
            title="Age of the oldest unfinished cleanup per state",
            promql_template=(
                "max by (state) ((time() - conversation_cleanup_oldest_timestamp_seconds) "
                "* (conversation_cleanup_operations > bool 0))"
            ),
            params=(),
            unit="seconds",
            lia_metrics=(
                "conversation_cleanup_oldest_timestamp_seconds",
                "conversation_cleanup_operations",
            ),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="conversation_executions_in_recovery",
            title="Discussion execution slots awaiting recovery",
            promql_template="max(conversation_executions_recovering)",
            params=(),
            unit="count",
            lia_metrics=("conversation_executions_recovering",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="orphan_work_recovered",
            title="Work freed in the last hour because its worker died, by kind",
            promql_template="sum by (work) (increase(lia_orphan_work_recovered_total[1h]))",
            params=(),
            unit="count",
            lia_metrics=("lia_orphan_work_recovered_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="conversation_cleanup_snapshot_age",
            title="Age of the last successful discussion cleanup snapshot",
            promql_template="time() - max(conversation_cleanup_snapshot_timestamp_seconds > 0)",
            params=(),
            unit="seconds",
            lia_metrics=("conversation_cleanup_snapshot_timestamp_seconds",),
            external_metrics=(),
        ),
        *OPERATIONS_QUERIES,
        NamedQuery(
            query_id="radio_newsroom_ticks",
            title="Radio newsroom ticks by outcome (ADR-324)",
            promql_template=(
                "sum by (outcome) (increase(radio_newsroom_passes_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("radio_newsroom_passes_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="radio_newsroom_feed_readings",
            title="Radio newsroom feed readings by outcome (ADR-324)",
            promql_template=(
                "sum by (outcome) "
                "(increase(radio_newsroom_feed_readings_total[{window_minutes}m]))"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=("radio_newsroom_feed_readings_total",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="sandbox_egress_proxy_probe",
            title="Egress proxy liveness (blackbox probe of /healthz)",
            promql_template='probe_success{job="blackbox-egress"}',
            params=(),
            unit="bool",
            lia_metrics=(),
            external_metrics=("probe_success",),
        ),
        NamedQuery(
            query_id="disk_usage_percent",
            title="Host disk usage",
            # A read-only filesystem is full by construction (WSL's system image
            # reads 100%): left out, as the DiskSpaceCritical alert leaves it out.
            promql_template=(
                '100 * (1 - (node_filesystem_avail_bytes{fstype!~"tmpfs|overlay"}'
                ' / node_filesystem_size_bytes{fstype!~"tmpfs|overlay"}))'
                " unless node_filesystem_readonly == 1"
            ),
            params=(),
            unit="percent",
            lia_metrics=(),
            external_metrics=(
                "node_filesystem_avail_bytes",
                "node_filesystem_size_bytes",
                "node_filesystem_readonly",
            ),
        ),
        NamedQuery(
            query_id="memory_usage_percent",
            title="Host memory usage",
            promql_template=(
                "100 * (1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes))"
            ),
            params=(),
            unit="percent",
            lia_metrics=(),
            external_metrics=("node_memory_MemAvailable_bytes", "node_memory_MemTotal_bytes"),
        ),
        NamedQuery(
            query_id="api_worker_heap_mb",
            title="API worker heap (anonymous memory) by process",
            promql_template='max by (pid) (lia_worker_memory_bytes{kind="anon"}) / 1048576',
            params=(),
            unit="megabytes",
            lia_metrics=("lia_worker_memory_bytes",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="stt_recognizers_by_worker",
            title="Resident STT recognizers by worker process",
            promql_template="max by (pid) (voice_stt_recognizers_loaded)",
            params=(),
            unit="count",
            lia_metrics=("voice_stt_recognizers_loaded",),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="circuit_breakers_open",
            title="Circuit-breaker states by service",
            promql_template="max by (service) (circuit_breaker_state)",
            params=(),
            unit="state",
            lia_metrics=("circuit_breaker_state",),
            external_metrics=(),
        ),
        # ADR-263. Two questions an operator asks of the register itself, and
        # they are different questions: "is the account of what the assistant
        # did complete?" (a gap means an effect nobody can vouch for) and
        # "what does that account COST?" (no purge ships, so the day one is
        # needed is decided on this figure, per the owner's arbitration).
        NamedQuery(
            query_id="effect_register_gaps",
            title="Effects performed with no record, or claimed and never closed",
            promql_template=(
                "sum(increase(lia_effect_unrecorded_total[{window_minutes}m])) "
                "+ sum(increase(lia_effect_ledger_failures_total[{window_minutes}m])) "
                "+ max(lia_effect_claimed_orphans)"
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=(
                "lia_effect_unrecorded_total",
                "lia_effect_ledger_failures_total",
                "lia_effect_claimed_orphans",
            ),
            external_metrics=(),
        ),
        NamedQuery(
            query_id="transparency_register_bytes",
            title="What each transparency register occupies on disk",
            promql_template="max by (table) (lia_ledger_bytes)",
            params=(),
            unit="bytes",
            lia_metrics=("lia_ledger_bytes",),
            external_metrics=(),
        ),
        # The tunnel's traffic (ADR-119 amendment 2026-11-20): what users
        # received from BOTH origins — the web's 5xx included, which the API's
        # own counter cannot see — and how long ago each origin last started (a
        # deployment's recreation or a crash's restart).
        NamedQuery(
            query_id="tunnel_server_errors_by_code",
            title="Server errors the tunnel delivered, by status code",
            promql_template=(
                "sum by (status_code) (increase("
                'lia_tunnel_responses_total{status_code=~"5.."}[{window_minutes}m]))'
            ),
            params=(_WINDOW,),
            unit="count",
            lia_metrics=(),
            external_metrics=("lia_tunnel_responses_total",),
        ),
        NamedQuery(
            query_id="origin_container_uptime",
            title="Seconds since the API and the web containers last started",
            promql_template=(
                'min by (name) (time() - container_start_time_seconds{name=~"lia-(api|web)-.+"})'
            ),
            params=(),
            unit="seconds",
            lia_metrics=(),
            external_metrics=("container_start_time_seconds",),
        ),
    )
}


def assert_query_catalogue_completeness(
    catalogue: dict[str, NamedQuery] | None = None,
) -> None:
    """Refuse to run with a structurally broken catalogue (boot assert).

    Args:
        catalogue: Override for tests; defaults to the real catalogue.

    Raises:
        AssertionError: Undeclared placeholder, unbounded param, declared
            metric absent from its template, or a metric-shaped token that is
            neither declared nor allowlisted.
    """
    for key, query in (catalogue if catalogue is not None else QUERY_CATALOGUE).items():
        assert key == query.query_id, f"catalogue key '{key}' != query.query_id '{query.query_id}'"
        _assert_params_and_placeholders(query)
        _assert_declared_metrics(query)


def _assert_params_and_placeholders(query: NamedQuery) -> None:
    """Params bounded and every template placeholder declared.

    Args:
        query: The catalogue entry under validation.

    Raises:
        AssertionError: Unbounded default or undeclared placeholder.
    """
    declared_params = {param.name for param in query.params}
    for param in query.params:
        assert (
            param.min_value <= param.default <= param.max_value
        ), f"{query.query_id}: param '{param.name}' default outside [min, max]"
    placeholders = set(_PLACEHOLDER_RE.findall(query.promql_template))
    undeclared = placeholders - declared_params
    assert not undeclared, f"{query.query_id}: undeclared placeholders {sorted(undeclared)}"


def _assert_declared_metrics(query: NamedQuery) -> None:
    """Every metric referenced ⊆ declared ∪ allowlist, and declarations live.

    Args:
        query: The catalogue entry under validation.

    Raises:
        AssertionError: Stale declaration, unlisted external, or a
            metric-shaped token neither declared nor allowlisted.
    """
    declared_params = {param.name for param in query.params}
    declared_metrics = set(query.lia_metrics) | set(query.external_metrics)
    for metric in declared_metrics:
        assert (
            metric in query.promql_template
        ), f"{query.query_id}: declares metric '{metric}' its template never references"
    for external in query.external_metrics:
        assert (
            external in EXTERNAL_METRICS_ALLOWLIST
        ), f"{query.query_id}: external metric '{external}' missing from the allowlist"
    for token in _METRIC_TOKEN_RE.findall(query.promql_template):
        if token in _NON_METRIC_TOKENS or token in declared_params:
            continue
        assert (
            token in declared_metrics or token in EXTERNAL_METRICS_ALLOWLIST
        ), f"{query.query_id}: metric-shaped token '{token}' is neither declared nor allowlisted"
    # 'up' has no underscore so the token regex cannot see it; the
    # declared-in-template assertion above already covers it.


def render_query(query_id: str, **params: float) -> str:
    """Render a catalogue query, clamping every parameter into its bounds.

    Args:
        query_id: Catalogue identifier.
        **params: Parameter values by name; missing ones use their default,
            unknown ones are ignored (the catalogue is the authority).

    Returns:
        The rendered PromQL string.

    Raises:
        KeyError: Unknown catalogue key (callers translate for their surface).
    """
    query = QUERY_CATALOGUE[query_id]
    values: dict[str, int] = {}
    for param in query.params:
        raw = params.get(param.name, param.default)
        clamped = min(max(float(raw), param.min_value), param.max_value)
        values[param.name] = int(clamped)
    rendered = query.promql_template
    for name, value in values.items():
        rendered = rendered.replace("{" + name + "}", str(value))
    return rendered
