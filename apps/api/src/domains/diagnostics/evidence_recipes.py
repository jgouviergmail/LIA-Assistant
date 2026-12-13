"""What to fetch for WHICH incident before the diagnostician reads it (ADR-266).

Four diagnoses out of four (2026-09-02 → 2026-09-05) ended in "insufficient
evidence" while Prometheus held the breakdown (two failed operations out of
eight, both ``http_500``) and Loki held the failing path (every failure on
``rag_injection_failed``). The pack the model received had seven fields and no
way to reach either. A recipe declares, per CORRELATION key, the catalogue
queries and the log events worth reading for that incident — nothing free-form
ever reaches a telemetry backend (ADR-247 pillar 1).

Keyed by correlation key on purpose: an alert-sourced and a self-check-sourced
incident for the same outage share one key, so they share one recipe. The boot
assert (ADR-085 doctrine) refuses a registry that leaves a check's key without a
recipe, names a catalogue query that does not exist, or fetches nothing without
saying why. Whether every LOADED alert has a recipe is asserted in CI, where the
rendered rule file is at hand (`test_evidence_recipes.py`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from src.core.constants import DIAGNOSTICS_CONTEXT_WINDOW_MINUTES
from src.domains.diagnostics.logql import DiagService


@dataclass(frozen=True)
class LogRecipe:
    """Which log lines to read for an incident (bounded by the LogQL builder).

    Attributes:
        service: Compose service whose stream is read (closed enum).
        events: structlog event names kept; EMPTY means every line of the
            service — for containers that do not log structlog JSON (the backup
            sidecar), where the level and the raw line are all there is.
        levels: Levels kept when a line carries one; a line without a level
            label (non-structlog container) is kept regardless.
    """

    service: DiagService = DiagService.API
    events: tuple[str, ...] = ()
    levels: tuple[str, ...] = ("error", "warning")


@dataclass(frozen=True)
class EvidenceRecipe:
    """The evidence worth fetching for one correlation key.

    Attributes:
        correlation_key: The alertname a check mirrors, else its check id.
        prom_queries: Catalogue query ids rendered with ``window_minutes``.
        logs: What to read from Loki, or None for no log excerpt.
        window_minutes: Look-back for both sources (clamped by the builders).
        reason_for_none: Written justification when the recipe fetches nothing
            — the boot assert refuses an empty recipe that stays silent.
    """

    correlation_key: str
    prom_queries: tuple[str, ...] = ()
    logs: LogRecipe | None = None
    window_minutes: int = DIAGNOSTICS_CONTEXT_WINDOW_MINUTES
    reason_for_none: str = ""


_EMBEDDING_BREAKDOWNS: tuple[str, ...] = (
    "embedding_outcomes_by_result",
    "embedding_calls_by_status",
    "embedding_shaper_by_outcome",
    "embedding_errors_by_reason",
)

_EMBEDDING_LOGS = LogRecipe(
    events=(
        "gemini_embedding_failed",
        "max_retries_exceeded",
        # A refusal that named a delay its caller does not serve: the
        # operation ended without a retry (ADR-254 amendment 2026-11-10).
        "embedding_retry_not_attempted",
        "rag_injection_failed",
        "system_rag_injection_failed",
    ),
)

_LLM_LOGS = LogRecipe(events=("llm_api_call_failed", "circuit_breaker_opened"))

_HTTP_LOGS = LogRecipe(events=("request_failed", "internal_server_error", "unhandled_exception"))

_REDIS_LOGS = LogRecipe(
    events=(
        "health_check_redis_failed",
        "redis_initialization_failed",
        "scheduler_leader_redis_unavailable",
        "rate_limit_redis_error",
    ),
)

_LEDGER_LOGS = LogRecipe(
    events=(
        "effect_unrecorded",
        "effect_refused_ledger_unavailable",
        "effect_orphans_sync_failed",
        "ledger_volume_sync_failed",
        "ledger_chain_sync_failed",
        "ledger_notary_pass_failed",
        "ledger_notary_account_failed",
    ),
)

#: One recipe per correlation key. Alert names are those of
#: ``alerts-core.yml`` — the only rule file Prometheus loads (ADR-119) — plus
#: the keys of the checks that mirror a legacy alert or no alert at all.
EVIDENCE_RECIPES: dict[str, EvidenceRecipe] = {
    recipe.correlation_key: recipe
    for recipe in (
        # ---- availability -----------------------------------------------
        EvidenceRecipe(
            "ServiceDown",
            prom_queries=("dependency_up", "http_request_rate"),
            logs=_HTTP_LOGS,
        ),
        EvidenceRecipe(
            "DatabaseDown",
            prom_queries=("dependency_up",),
            logs=LogRecipe(
                events=("health_check_database_failed", "db_connection_budget_overcommit")
            ),
        ),
        EvidenceRecipe(
            "DatabaseBoundReached",
            prom_queries=("db_bounds_reached", "dependency_up"),
            logs=LogRecipe(events=("database_bound_reached",)),
        ),
        # Who holds the connections, against the limit they approach; a bound
        # reached beside it names a caller pinning one.
        EvidenceRecipe(
            "PostgresConnectionsNearLimit",
            prom_queries=(
                "postgres_connections_by_database",
                "postgres_max_connections",
                "db_bounds_reached",
            ),
            logs=LogRecipe(
                events=(
                    "db_connection_budget_overcommit",
                    "database_bound_reached",
                    "health_check_database_failed",
                )
            ),
        ),
        EvidenceRecipe("RedisDown", prom_queries=("dependency_up",), logs=_REDIS_LOGS),
        EvidenceRecipe(
            "RedisConnectionPoolExhaustion", prom_queries=("dependency_up",), logs=_REDIS_LOGS
        ),
        EvidenceRecipe(
            "GlobalRateLimitDegraded",
            prom_queries=("dependency_up",),
            logs=LogRecipe(
                events=(
                    "rate_limit_redis_error",
                    "rate_limit_script_load_failed",
                    "http_scan_check_failed",
                )
            ),
        ),
        # ---- host & containers ------------------------------------------
        EvidenceRecipe("DiskSpaceCritical", prom_queries=("disk_usage_percent",)),
        # Memory runs short in one container or in their sum: what each one holds
        # says which grew, the host's share whether the others felt it.
        EvidenceRecipe(
            "ContainerMemoryNearLimit",
            prom_queries=("container_memory_by_container", "memory_usage_percent"),
        ),
        EvidenceRecipe(
            "HighMemoryUsage",
            prom_queries=(
                "memory_usage_percent",
                "container_memory_by_container",
                "api_worker_heap_mb",
            ),
        ),
        # The kernel counts the kill and names no victim: the memory of every
        # container is the first thing to read beside it.
        EvidenceRecipe(
            "OOMKillDetected",
            prom_queries=("container_memory_by_container", "memory_usage_percent"),
        ),
        EvidenceRecipe(
            "ApiWorkerMemoryHigh",
            prom_queries=("api_worker_heap_mb", "stt_recognizers_by_worker"),
        ),
        EvidenceRecipe(
            "ContainerRestartLoop",
            prom_queries=("dependency_up", "http_request_rate", "background_job_errors"),
            logs=_HTTP_LOGS,
        ),
        # ---- API & answer path ------------------------------------------
        EvidenceRecipe(
            "HighErrorRate",
            prom_queries=("api_error_rate", "http_request_rate", "llm_errors_by_kind"),
            logs=_HTTP_LOGS,
        ),
        EvidenceRecipe(
            "SSELatencyP95High",
            prom_queries=("api_latency_p95", "http_request_rate", "llm_errors_by_kind"),
            logs=LogRecipe(events=("sse_stream_error", "llm_api_call_failed")),
        ),
        EvidenceRecipe(
            "api_latency_p95",
            prom_queries=("api_latency_p95", "http_request_rate", "llm_errors_by_kind"),
            logs=LogRecipe(events=("sse_stream_error", "llm_api_call_failed")),
        ),
        # Turns end on an error: the register says in which mode and how many,
        # the model errors and the checkpoint failures whether the provider or
        # the conversation's state is the cause; the log names each exception.
        EvidenceRecipe(
            "ChatTurnsFailing",
            prom_queries=(
                "turn_outcomes_by_mode",
                "llm_errors_by_kind",
                "checkpoint_errors_by_type",
            ),
            logs=LogRecipe(
                events=(
                    "new_service_architecture_error",
                    "chat_run_producer_error",
                    "graph_stream_error",
                    "checkpoint_save_failed",
                    "checkpoint_load_failed",
                )
            ),
        ),
        # A surface outside the graph fails: the register says which one and how
        # often, the model errors whether its provider is the cause; each surface
        # logs why it refused an answer it paid for (a code, never the words).
        EvidenceRecipe(
            "OutOfTurnRunsFailing",
            prom_queries=("out_of_turn_runs_by_surface", "llm_errors_by_kind"),
            logs=LogRecipe(
                events=(
                    "structured_output_retry",
                    "structured_output_all_retries_failed",
                    "tool_assist_failed",
                    "world_call_failed",
                    "journal_consolidation_invalid_output",
                    "journal_consolidation_failed",
                    "telephony_synthesis_failed",
                    "training_answer_invalid",
                )
            ),
        ),
        # The store failed a conversation's state: which operation and why, the
        # fences apart; the connections and the bounds whether PostgreSQL is
        # saturated or held; the failure lines carry SQLSTATE and table.
        EvidenceRecipe(
            "CheckpointOperationsFailing",
            prom_queries=(
                "checkpoint_errors_by_type",
                "postgres_connections_by_database",
                "db_bounds_reached",
            ),
            logs=LogRecipe(
                events=(
                    "checkpoint_save_failed",
                    "checkpoint_load_failed",
                    "database_bound_reached",
                )
            ),
        ),
        # ---- spend ------------------------------------------------------
        # The verdicts say whether the INSTANCE refuses or one person reached
        # their own limit; the events say whether money or an unreadable ledger
        # paused it (`instance_budget_unavailable`).
        EvidenceRecipe(
            "InstanceSpendCeilingReached",
            prom_queries=("usage_limit_checks_by_result", "dependency_up"),
            logs=LogRecipe(
                events=(
                    "instance_daily_budget_blocked",
                    "instance_budget_check_failed",
                    "instance_spend_blocked",
                )
            ),
        ),
        # ---- LLM & embeddings -------------------------------------------
        EvidenceRecipe(
            "LLMAPIFailureRateHigh",
            prom_queries=("llm_failure_rate", "llm_errors_by_kind", "circuit_breakers_open"),
            logs=_LLM_LOGS,
        ),
        EvidenceRecipe(
            "LLMCallsWithoutUsage", prom_queries=("llm_errors_by_kind",), logs=_LLM_LOGS
        ),
        EvidenceRecipe(
            "GoogleApiCallsUnaccounted",
            prom_queries=("google_api_unaccounted_by_api",),
            logs=LogRecipe(events=("google_api_call_unaccounted",)),
        ),
        # A chain refused for its meaning at execution: the guard's refusal names
        # the consumer, the plan check's rejection and the routing's bypass say
        # whether the pre-execution net saw it (ADR-335 amendment 2026-12-06).
        EvidenceRecipe(
            "SemanticLinkRefusedAtExecution",
            prom_queries=("semantic_link_refusals_by_door",),
            logs=LogRecipe(
                events=(
                    "semantic_param_guard_blocked",
                    "semantic_validation_unadmitted_link",
                    "route_from_semantic_validator_max_iterations_bypass",
                )
            ),
        ),
        EvidenceRecipe(
            "LLMCacheWriteLifetimeUnreported",
            prom_queries=(
                "llm_cache_write_lifetime_unreported_by_model",
                "llm_cache_writes_by_lifetime",
            ),
            logs=LogRecipe(events=("llm_cache_write_breakdown_missing",)),
        ),
        # A provider refused a request shape: the census says which schema and whether the
        # tolerant form saved it, the door's own lines say the status and the form tried.
        EvidenceRecipe(
            "StructuredOutputFormRefused",
            prom_queries=("structured_output_forms_by_schema", "llm_errors_by_kind"),
            logs=LogRecipe(
                events=("structured_output_form_refused", "structured_output_form_rescued")
            ),
        ),
        # A page refused an answer the server served (ADR-411): the door's own line names
        # the route and the validator's issue code, and how long ago each origin started
        # says whether a deployment stands just before it.
        EvidenceRecipe(
            "WebAnswerRefused",
            prom_queries=("origin_container_uptime",),
            logs=LogRecipe(events=("web_answer_refused",)),
        ),
        # The inbox analysis got no usable answer: which step fails, whether any succeeds,
        # and why each mail's step ended (the sweep's lines carry the error type).
        EvidenceRecipe(
            "MailAnalysisModelFailing",
            prom_queries=("mail_analysis_steps_by_outcome", "llm_errors_by_kind"),
            logs=LogRecipe(
                events=(
                    "mail_analysis_sort_failed",
                    "mail_analysis_brief_failed",
                    "mail_analysis_row_failed",
                )
            ),
        ),
        EvidenceRecipe(
            "circuit_breakers",
            prom_queries=("circuit_breakers_open", "llm_errors_by_kind"),
            logs=LogRecipe(events=("circuit_breaker_opened", "circuit_breaker_rejected_request")),
        ),
        EvidenceRecipe(
            "EmbeddingOperationsFailing",
            prom_queries=("embedding_failure_rate", *_EMBEDDING_BREAKDOWNS),
            logs=_EMBEDDING_LOGS,
        ),
        # A selector stays unready because its embeddings keep being refused: the
        # recovery's own lines say how often it tried and what it met, the
        # embedding breakdowns say what the provider answered. INFO is read so
        # that a recovery which succeeded meanwhile is seen.
        EvidenceRecipe(
            "SemanticToolSelectorNotReady",
            prom_queries=("semantic_tool_selector_ready", *_EMBEDDING_BREAKDOWNS),
            logs=LogRecipe(
                events=(
                    "v3_semantic_services_initialization_failed",
                    "semantic_tool_selector_recovery_started",
                    "semantic_tool_selector_retry_failed",
                    "semantic_tool_selector_recovered",
                    "semantic_tool_selector_recovery_stopped",
                    *_EMBEDDING_LOGS.events,
                ),
                levels=("info", "warning", "error"),
            ),
        ),
        # The reaper logs each sweep that re-drove a source at INFO: that line
        # is the evidence (how many, how often), so INFO is read here. A lease
        # that could not be renewed while the documents embedded is what
        # precedes a recovery, and says why.
        EvidenceRecipe(
            "RagSourceRecoveryLoop",
            prom_queries=("background_job_errors",),
            logs=LogRecipe(
                events=(
                    "rag_mail_sync_jobs_recovered",
                    "rag_sync_jobs_recovered",
                    "rag_mail_sync_dead_lettered",
                    "rag_sync_dead_lettered",
                    "rag_source_lease_renewal_failed",
                    "rag_source_lease_renewal_refused",
                ),
                levels=("info", "warning", "error"),
            ),
        ),
        EvidenceRecipe(
            "SystemKnowledgeIndexationFailing",
            prom_queries=_EMBEDDING_BREAKDOWNS,
            logs=LogRecipe(
                events=(
                    "gemini_embedding_failed",
                    "max_retries_exceeded",
                    "system_rag_startup_failed",
                    "system_rag_startup_error",
                )
            ),
        ),
        # A ledger that records nothing: the write census says whether the
        # store failed (redis_unavailable / failed) or nothing reached it, and
        # the gate's decision census says which branch swallows every turn.
        # The two events are the only trace a failure leaves (the ledger is
        # advisory and never raises) — at warning / error, the levels
        # production ships; a debug line here was a trace nobody could read.
        EvidenceRecipe(
            "RecurrenceLedgerSilent",
            prom_queries=(
                "recurrence_ledger_writes_by_outcome",
                "recurrence_extraction_by_outcome",
            ),
            logs=LogRecipe(
                events=("recurrence_record_scheduling_failed", "recurrence_record_failed"),
            ),
        ),
        # ---- push wakes (ADR-261, ADR-304) ------------------------------
        # Wakes queued and none served: the sweep does not run. Its own log
        # says whether a wake timed out, failed, or was never served at all.
        EvidenceRecipe(
            "PushWakeSweepStalled",
            prom_queries=("push_wakes_queued_and_served", "background_job_errors"),
            logs=LogRecipe(
                events=("push_wake_timed_out", "push_wake_failed", "push_wake_served"),
            ),
        ),
        # ---- weather alerts (2026-11-20) ---------------------------------
        # Facts claimed and not delivered: the notification census says which
        # kind fails, the sweep census whether people are read at all, and the
        # sweep's own lines whether one person's run failed.
        EvidenceRecipe(
            "WeatherAlertsNotDelivered",
            prom_queries=(
                "weather_alert_notifications_by_outcome",
                "weather_alerts_sweep_by_outcome",
                "background_job_errors",
            ),
            logs=LogRecipe(
                events=(
                    "weather_alerts_sweep_person_failed",
                    "weather_alert_decision_not_recorded",
                ),
            ),
        ),
        EvidenceRecipe(
            "PhoneIngestionDeliveryUncertain",
            prom_queries=("ingestion_delivery_outcomes", "ingestion_delivery_freshness"),
            logs=LogRecipe(events=("fcm_delivery_refused", "ingestion_transport_ack_unknown")),
        ),
        EvidenceRecipe(
            "ConversationCleanupDelayed",
            prom_queries=("conversation_cleanup_backlog", "conversation_cleanup_oldest_age"),
            logs=LogRecipe(
                events=("conversation_cleanup_sweep_failed", "conversation_cleanup_sweep")
            ),
        ),
        EvidenceRecipe(
            "ConversationExecutionRecoveryRequired",
            prom_queries=(
                "conversation_executions_in_recovery",
                "conversation_cleanup_snapshot_age",
            ),
            logs=LogRecipe(
                events=(
                    "conversation_execution_recovering",
                    "conversation_execution_closure_failed",
                    "live_reservation_recovered",
                ),
            ),
        ),
        EvidenceRecipe(
            "OrphanWorkRecovered",
            prom_queries=(
                "orphan_work_recovered",
                "conversation_executions_in_recovery",
            ),
            logs=LogRecipe(
                events=(
                    "orphan_work_recovered",
                    "conversation_execution_orphan_detected",
                    "worker_liveness_lost",
                    "held_executions_left_open",
                ),
            ),
        ),
        EvidenceRecipe(
            "ConversationCleanupSnapshotStale",
            prom_queries=("conversation_cleanup_snapshot_age", "background_job_errors"),
            logs=LogRecipe(
                events=("conversation_cleanup_sweep_failed", "conversation_cleanup_sweep")
            ),
        ),
        # ---- radio newsroom (ADR-324) ------------------------------------
        # No tick ended: the tick census says whether passes FAIL (then the
        # failure line carries the database facts) or nothing runs at all (the
        # scheduler); the feed census tells a dead network from a dead store.
        EvidenceRecipe(
            "RadioNewsroomStalled",
            prom_queries=("radio_newsroom_ticks", "radio_newsroom_feed_readings"),
            logs=LogRecipe(events=("radio_newsroom_pass_failed", "radio_newsroom_pass")),
        ),
        # ---- operations runs (ADR-408) ------------------------------------
        # An outcome nobody was told: the delivery lines say whether the
        # notification door refused it (`not_told`) or the telling broke
        # (`tell_failed`); the closes say which runs are concerned.
        EvidenceRecipe(
            "DevOpsRunOutcomeUntold",
            prom_queries=("devops_runs_untold", "devops_runs_closed", "background_job_errors"),
            logs=LogRecipe(
                events=("devops_run_not_told", "devops_run_tell_failed", "devops_run_told")
            ),
        ),
        # A run no pass closes: the recovery lines say whether its host stays
        # silent or refuses, and whether it was ever handed over.
        EvidenceRecipe(
            "DevOpsRunStuckOpen",
            prom_queries=("devops_oldest_open_run_age", "devops_runs_closed"),
            logs=LogRecipe(
                events=(
                    "devops_recovery_host_silent",
                    "devops_recovery_refused",
                    "devops_run_handed_over",
                    "devops_run_closed_by_operator",
                )
            ),
        ),
        # No round completes: the job errors say whether the rounds FAIL (the
        # failure lines carry the error type) or nothing runs at all (the scheduler).
        EvidenceRecipe(
            "DevOpsRecoveryStalled",
            prom_queries=("devops_recovery_pass_age", "background_job_errors"),
            logs=LogRecipe(events=("devops_run_recovery_failed", "devops_recovery_failed")),
        ),
        # ---- product rollup (ADR-178, AC-006) ----------------------------
        # No complete refresh: the job errors say whether the runs FAIL (the
        # failure line names the query) or nothing runs at all (the scheduler).
        EvidenceRecipe(
            "ProductAggregatesStale",
            prom_queries=("background_job_errors",),
            logs=LogRecipe(events=("product_rollup_failed",)),
        ),
        # ---- account security (ADR-363) ----------------------------------
        # The outcomes say what the reset route did (a budget spent on one
        # account, an administrator named); the events name the account by id
        # and the per-IP limiter's lines the source — never an e-mail address.
        EvidenceRecipe(
            "PasswordResetAbuse",
            prom_queries=("password_reset_outcomes",),
            logs=LogRecipe(
                events=(
                    "password_reset_throttled",
                    "password_reset_refused",
                    "ip_rate_limit_exceeded",
                ),
            ),
        ),
        # Which doors went unanswered, and why: Cloudflare silent (unanswered)
        # or the instance's own secret refused (refused_the_server).
        EvidenceRecipe(
            "TurnstileUnavailable",
            prom_queries=("turnstile_outcomes",),
            logs=LogRecipe(
                events=(
                    "turnstile_siteverify_unanswered",
                    "turnstile_siteverify_refused_the_server",
                    "turnstile_unavailable_sign_in_proceeds",
                ),
            ),
        ),
        EvidenceRecipe(
            "RegistrationBurst",
            prom_queries=("account_registrations",),
            logs=LogRecipe(events=("user_registered", "new_user_created_via_oauth")),
        ),
        # Callbacks refused before any token was exchanged: which provider and
        # which check (a state the API does not hold, a verifier missing); Redis
        # down loses every state at once. The lines carry a fingerprint, never
        # the state itself.
        EvidenceRecipe(
            "OAuthCallbacksRefused",
            prom_queries=("oauth_callback_validations", "dependency_up"),
            logs=LogRecipe(
                events=(
                    "oauth_invalid_state",
                    "oauth_provider_mismatch",
                    "oauth_missing_code_verifier",
                    "google_oauth_callback_failed",
                )
            ),
        ),
        # Personal keys refused at the device door (external access): which refusal (a key
        # unknown or revoked, the person's switch, a rate bucket) and how the door answered
        # the rest. A refused key is counted, never logged: the lines are the door's own
        # failures, never a key or its prefix.
        EvidenceRecipe(
            "ExternalAccessAuthRefusalsHigh",
            prom_queries=(
                "external_access_refusals_by_code",
                "external_access_requests_by_status",
            ),
            logs=LogRecipe(
                events=(
                    "external_access_admission_unavailable",
                    "external_access_request_invalid",
                    "external_access_stamp_failed",
                )
            ),
        ),
        # ---- sandbox egress (ADR-298) -----------------------------------
        # The proxy is the only door a network sandbox run has: down, every
        # such run is refused (counted proxy_unavailable) and the model is told
        # to answer with what it has. The probe says whether /healthz answers;
        # the run census says whether anyone is paying for it.
        EvidenceRecipe(
            "SandboxEgressProxyDown",
            prom_queries=("sandbox_egress_proxy_probe", "sandbox_egress_runs_by_outcome"),
            logs=LogRecipe(
                events=(
                    "sandbox_egress_run_refused",
                    "sandbox_egress_boot_publish_failed",
                    "sandbox_egress_withdraw_publish_failed",
                ),
            ),
        ),
        # ---- schedulers -------------------------------------------------
        EvidenceRecipe(
            "scheduler_tick",
            prom_queries=("background_job_errors",),
            logs=LogRecipe(
                events=("diagnostics_self_check_failed", "diagnostics_diagnosis_pump_failed")
            ),
        ),
        # ---- backup & public path ---------------------------------------
        EvidenceRecipe(
            "BackupFailed",
            prom_queries=("disk_usage_percent",),
            # Not a structlog container: every line of the sidecar is kept.
            logs=LogRecipe(service=DiagService.POSTGRES_BACKUP, levels=()),
        ),
        EvidenceRecipe(
            "PublicEndpointDown",
            prom_queries=("dependency_up", "http_request_rate"),
            # The tunnel is a host process outside every compose stream; the
            # API can only show whether it is itself answering.
        ),
        # The tunnel's traffic (ADR-119 amendment 2026-11-20). The web's own
        # lines are read whole (Next.js logs no structlog levels): a request it
        # relays to the API and cannot deliver says « Failed to proxy … », the
        # 846 server errors of 2026-11-19 every one.
        EvidenceRecipe(
            "TunnelServerErrorRate",
            prom_queries=(
                "tunnel_server_errors_by_code",
                "api_error_rate",
                "origin_container_uptime",
            ),
            logs=LogRecipe(service=DiagService.WEB),
        ),
        EvidenceRecipe(
            "TunnelOriginOutagesRepeated",
            prom_queries=("origin_container_uptime", "dependency_up"),
            logs=LogRecipe(service=DiagService.WEB),
        ),
        EvidenceRecipe(
            "TunnelMetricsStale",
            reason_for_none="the exporter is a systemd timer on the host: what stopped it "
            "is in the host's own journal (journalctl -u lia-tunnel-metrics), which no "
            "catalogue query and no Loki stream reaches",
        ),
        EvidenceRecipe(
            "CertificateExpirySoon",
            reason_for_none="a certificate's expiry is a date, not a signal any "
            "metric or log line of this stack elaborates on",
        ),
        EvidenceRecipe(
            "platform_egress",
            reason_for_none="the probe's own detail already names the failing phase "
            "(name resolution or connect), its timings and its attempts (ADR-361); "
            "nothing in Prometheus or Loki sees further than the socket",
        ),
        # ---- observability tier -----------------------------------------
        EvidenceRecipe("AlertmanagerDown", prom_queries=("dependency_up",)),
        EvidenceRecipe("AlertNotificationsFailing", prom_queries=("dependency_up",)),
        EvidenceRecipe("ObservabilityScrapeTargetMissing", prom_queries=("dependency_up",)),
        EvidenceRecipe(
            "LogsNotDelivered",
            prom_queries=("log_delivery_losses", "dependency_up"),
            # Alloy logs why a batch failed (its own logfmt lines: no level label,
            # so every line of the window is read).
            logs=LogRecipe(service=DiagService.PROMTAIL),
        ),
        # ---- transparency registers (ADR-263) ---------------------------
        EvidenceRecipe(
            "EffectLedgerClaimedOrphans", prom_queries=("effect_register_gaps",), logs=_LEDGER_LOGS
        ),
        EvidenceRecipe(
            "EffectLedgerUnavailable",
            prom_queries=("effect_register_gaps", "dependency_up"),
            logs=_LEDGER_LOGS,
        ),
        EvidenceRecipe("TransparencyRegisterGrowth", prom_queries=("transparency_register_bytes",)),
        EvidenceRecipe(
            "TransparencyRegisterNotOpen",
            prom_queries=("transparency_register_bytes",),
            logs=_LEDGER_LOGS,
        ),
        EvidenceRecipe("LedgerChainBroken", logs=_LEDGER_LOGS),
        EvidenceRecipe(
            "LedgerNotaryStalled",
            prom_queries=("background_job_errors",),
            logs=_LEDGER_LOGS,
        ),
    )
}


def recipe_for(correlation_key: str) -> EvidenceRecipe | None:
    """The declared recipe for a correlation key, or None.

    None is a legitimate answer, never an error: an incident opened under a key
    this build does not know (a newer rule file) is still diagnosed, with the
    runtime block alone.

    Args:
        correlation_key: The incident's correlation key.

    Returns:
        The recipe, or None when none is declared.
    """
    return EVIDENCE_RECIPES.get(correlation_key)


def _required_keys_from_checks() -> frozenset[str]:
    """Correlation keys the self-check registry can open incidents under."""
    from src.domains.diagnostics.checks import ALL_CHECKS

    return frozenset(check.alertname or check.check_id for check in ALL_CHECKS)


def assert_evidence_recipes_completeness(
    recipes: Mapping[str, EvidenceRecipe] | None = None,
    *,
    required_keys: frozenset[str] | None = None,
) -> None:
    """Refuse to boot with a recipe registry that would fetch the wrong thing.

    Args:
        recipes: Override for tests; defaults to the real registry.
        required_keys: Keys that MUST have a recipe; defaults to every key the
            check registry can open an incident under.

    Raises:
        AssertionError: A required key has no recipe, a key does not match its
            recipe, a recipe names an unknown catalogue query, or a recipe
            fetches nothing without a written reason.
    """
    from src.domains.diagnostics.query_catalogue import QUERY_CATALOGUE

    registry = recipes if recipes is not None else EVIDENCE_RECIPES
    required = required_keys if required_keys is not None else _required_keys_from_checks()

    missing = required - set(registry)
    assert not missing, f"no evidence recipe for correlation keys: {sorted(missing)}"
    for key, recipe in registry.items():
        assert key == recipe.correlation_key, (
            f"registry key '{key}' does not match recipe.correlation_key "
            f"'{recipe.correlation_key}'"
        )
        for query_id in recipe.prom_queries:
            assert query_id in QUERY_CATALOGUE, f"{key}: unknown catalogue query '{query_id}'"
        assert recipe.window_minutes >= 1, f"{key}: window_minutes must be positive"
        if not recipe.prom_queries and recipe.logs is None:
            assert recipe.reason_for_none, (
                f"{key}: the recipe fetches nothing and does not say why — a silent "
                "empty recipe is indistinguishable from a forgotten one"
            )
