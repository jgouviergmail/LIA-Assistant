"""
Prometheus metrics for error taxonomy and observability.

Tracks application errors by type, LLM API failures, and external service errors.
Critical for incident response, debugging, and error budget tracking.

Error Taxonomy:
- HTTP errors: 4xx (client) vs 5xx (server) with exception type breakdown
- LLM API errors: Rate limits, timeouts, invalid requests, context length
- External service errors: Google API, OAuth providers, etc.

Reference:
- OWASP API Security Top 10
- Site Reliability Engineering (Google SRE Book) - Error Budgets
- OpenAI API Error Codes
- Anthropic API Error Handling
"""

from prometheus_client import Counter

# ============================================================================
# HTTP ERROR METRICS
# ============================================================================

http_errors_total = Counter(
    "http_errors_total",
    "Total HTTP errors by status code and exception type",
    ["status_code", "exception_type", "endpoint"],
    # status_code: 400, 401, 403, 404, 409, 422, 500, 503, etc.
    # exception_type: AuthenticationError, AuthorizationError, ValidationError, etc.
    # endpoint: /api/v1/chat, /api/v1/auth/login, etc.
)

http_client_errors_total = Counter(
    "http_client_errors_total",
    "Total HTTP 4xx client errors by specific type",
    ["error_type"],
    # error_type: authentication_failed, authorization_failed, validation_failed,
    #             resource_not_found, resource_conflict, rate_limit_exceeded
)

http_server_errors_total = Counter(
    "http_server_errors_total",
    "Total HTTP 5xx server errors by specific type",
    ["error_type"],
    # error_type: internal_server_error, database_error, external_service_error,
    #             llm_service_error, timeout_error
)

# ============================================================================
# LLM API ERROR METRICS
# ============================================================================

llm_api_errors_total = Counter(
    "llm_api_errors_total",
    "Total LLM API errors by provider and error type",
    ["provider", "error_type"],
    # provider: the provider the call was made on
    # error_type: a member of error_taxonomy.LLM_FAILURE_KINDS, the one reader's
    #             vocabulary. A cancelled call is never counted here.
)

llm_rate_limit_hit_total = Counter(
    "llm_rate_limit_hit_total",
    "Total LLM rate limit hits by provider and limit type",
    ["provider", "limit_type"],
    # provider: openai, anthropic, google
    # limit_type: requests_per_minute, tokens_per_minute, requests_per_day
)

llm_context_length_exceeded_total = Counter(
    "llm_context_length_exceeded_total",
    "Total context length exceeded errors by provider and model",
    ["provider", "model"],
    # Tracks when prompts exceed model's context window
    # Critical for cost optimization (signals need for prompt compression)
)

llm_content_filter_violations_total = Counter(
    "llm_content_filter_violations_total",
    "Total content filter violations by provider",
    ["provider"],
    # Tracks when LLM refuses to generate response due to content policy
)

llm_structured_output_outcomes_total = Counter(
    "llm_structured_output_outcomes_total",
    "Structured-output answers by schema and how the door settled them",
    ["provider", "schema", "outcome"],
    # outcome: parsed (whole, read as it came), absent_values_dropped,
    #          structures_decoded, invalid_call_repaired, text_rescued (the four
    #          mechanical rescues of a COMPLETE answer that did not read as it
    #          came, ADR-184, ADR-388 — one chain, tool_call_rescue.RepairOutcome;
    #          the last reads an object inside a text: a fence, a sentence),
    #          truncated (cut by its provider: a refusal, ADR-275),
    #          rejected (declined, out of the schema it was asked for, or nothing
    #          usable in it), call_failed
    #          (the call itself raised: a provider or transport failure, never
    #          the model's answer — ADR-100, 2026-10-23), form_rescued / form_refused
    #          (a request SHAPE the provider refused, sent once in its form with no
    #          grammar, answered or not — ADR-306, 2026-11-24, alert
    #          StructuredOutputFormRefused). Every door counts, once per answer
    #          (structured_output_results.settle_answer): the native request, the
    #          auto-tool call, which a Claude refusing a forced tool takes for every
    #          call (ADR-100, 2026-10-22), and the prompted JSON (2026-12-22).
    # schema is the Pydantic class name — a closed set declared in code.
    # A rise in `rejected` or in a rescue on one schema names a provider that
    # stopped answering the shape: production lost 15 % of its query analyses
    # to a bare word in a JSON value (2026-09-20) with nothing to show it.
)

# ============================================================================
# EXTERNAL SERVICE ERROR METRICS
# ============================================================================

external_service_errors_total = Counter(
    "external_service_errors_total",
    "Total external service errors by service and error type",
    ["service_name", "error_type"],
    # service_name: google_api, google_people, google_oauth, currency_api, etc.
    # error_type: api_error, unauthorized, timeout, rate_limit, not_found
)

external_service_timeouts_total = Counter(
    "external_service_timeouts_total",
    "Total external service timeouts by service",
    ["service_name"],
    # Separate counter for timeouts (critical for SLA tracking)
)

# ============================================================================
# VALIDATION ERROR METRICS
# ============================================================================

validation_errors_total = Counter(
    "validation_errors_total",
    "Total validation errors by field and error type",
    ["field", "error_type"],
    # field: a name the code declared (email, content, memory_id...); `<withheld>` when
    #        `loc` holds what a client typed, `private_input` on a private route
    # error_type: Pydantic's (missing, string_too_long, json_invalid, extra_forbidden...)
)

# ============================================================================
# SECURITY ERROR METRICS
# ============================================================================

security_violations_total = Counter(
    "security_violations_total",
    "Total security violations by violation type",
    ["violation_type"],
    # violation_type: csrf_token_mismatch, oauth_state_mismatch, pkce_failed,
    #                 invalid_session, expired_token, unauthorized_access
)
