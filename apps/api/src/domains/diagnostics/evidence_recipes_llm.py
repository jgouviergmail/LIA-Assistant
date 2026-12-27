"""The « LLM & embeddings » section of the evidence recipes (ADR-266).

Split from ``evidence_recipes`` when that module reached its size cap: the registry stays
ONE (``evidence_recipes.EVIDENCE_RECIPES``, its boot assert and its test), and splices
these in where the section stood, with the log recipes and breakdowns only it reads: the
model calls, and what they feed (embeddings, structured answers, semantic links,
indexation, the recurrence ledger).
"""

from __future__ import annotations

from src.domains.diagnostics.evidence_types import EvidenceRecipe, LogRecipe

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

LLM_RECIPES: tuple[EvidenceRecipe, ...] = (
    EvidenceRecipe(
        "LLMAPIFailureRateHigh",
        prom_queries=("llm_failure_rate", "llm_errors_by_kind", "circuit_breakers_open"),
        logs=_LLM_LOGS,
    ),
    EvidenceRecipe("LLMCallsWithoutUsage", prom_queries=("llm_errors_by_kind",), logs=_LLM_LOGS),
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
        logs=LogRecipe(events=("structured_output_form_refused", "structured_output_form_rescued")),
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
)

__all__ = ["LLM_RECIPES"]
