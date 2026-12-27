# LLMAPIFailureRateHigh - Runbook

**Severity**: Critical
**Component**: LLM
**Impact**: Most model calls fail: chat turns, briefings and background writers answer from fallbacks or not at all
**SLA Impact**: Yes — the assistant's core function is degraded for everyone

---

## 📊 Alert Definition

**Alert Name**: `LLMAPIFailureRateHigh` (core tier, `alerts-core.yml` — ADR-119)

**Prometheus Expression**:
```promql
(
  100 * sum(increase(llm_api_errors_total[30m]))
  / sum(increase(llm_api_calls_total[30m]))
) > ALERT_CORE_LLM_FAILURE_RATE_PERCENT
and sum(increase(llm_api_calls_total[30m])) >= ALERT_CORE_LLM_FAILURE_MIN_CALLS_30M
```

Held for 10 minutes. The share is read over every provider, model and node at once, and
only from a floor of calls: a handful of failures while nobody is talking is not an
outage.

A call LIA cancelled (a person stopping a turn, a wall clock ending a wait, the drain at
shutdown) is no failure of its provider and never enters `llm_api_errors_total`
(ADR-303 amendment 2026-12-23): a share that climbs is a provider or a configuration
failing, not people stopping their turns.

The same measure exists inside the application: the self-check `llm_failure_rate`
(`domains/diagnostics/checks.py`) reads the same two counters over the same 30 minutes,
degrades at `DIAGNOSTICS_CHECK_LLM_FAILURE_RATE_WARN` and turns critical at
`DIAGNOSTICS_CHECK_LLM_FAILURE_RATE_CRIT`. The alert fires at the critical value, under
the name the check mirrors, so an alert and a self-check describe ONE incident.

**Thresholds**: `ALERT_CORE_LLM_FAILURE_RATE_PERCENT`,
`ALERT_CORE_LLM_FAILURE_MIN_CALLS_30M` (`infrastructure/observability/prometheus/thresholds/`).

**Labels**:
- `severity`: critical
- `component`: llm
- `tier`: core

---

## 🔍 Symptoms

- Answers that say a step could not be completed, slow answers ending in a fallback, a
  briefing synthesis missing, background writers skipping.
- The API log carries `llm_api_call_failed` with `provider`, `model`, `node_name` and
  `classified_error`.
- Dashboard 05: « API Errors by Provider », « Rate Limit Hits », « Model call success
  rate by model (over the range) ». Dashboard 16: « LLM API Errors (by provider) ».

---

## 🎯 Possible Causes

The KIND of error says where to look (`llm_api_errors_total{provider, error_type}`, one
vocabulary in `infrastructure/observability/error_taxonomy.py`):

### `authentication` — a key is refused
Revoked, expired or pasted wrong. Every call on that provider fails until the key
changes: nothing retries its way out of it.

### `quota` — a key's balance is spent
The provider says the account has no credit left (a 402, or a 429 whose own code names
an exhausted quota). No wait heals it: every call on that key fails until the balance is
topped up, and nothing is retried.

### `model_not_found` — a configured model no longer exists
A slot names a model its provider retired or renamed. Every call of that slot fails;
the other slots are fine.

### `api_error`, `timeout` — the provider is failing
Server errors or calls that never come back. A transient failure is retried a bounded
number of times (`LLM_TRANSIENT_RETRY_MAX`); a call whose outcome is unknown is never
sent again (ADR-221), so a long outage reads as failures, not as a retry storm.

### `rate_limit` — the provider is pushing back
A share this high means the key's quota is spent or far below the instance's traffic.
Backpressure on one key is not the service's health — until most calls hit it.

### `invalid_request`, `context_length_exceeded` — the requests are wrong
A change on our side: a parameter a model generation refuses, a prompt past a window.
Look at what was deployed or reconfigured just before.

---

## 🔧 Diagnosis

1. Which provider and which kind, over the alert's window:
   ```promql
   sum by (provider, error_type) (increase(llm_api_errors_total[30m]))
   ```
2. Which models and nodes carry the failures:
   ```promql
   sum by (model, node_name) (increase(llm_api_calls_total{status="error"}[30m]))
   ```
   One slot failing alone is a configuration; every model of one provider is the
   provider or its key.
3. Read `llm_api_call_failed` in Loki (`container="lia-api-prod"`) for the same window:
   `classified_error`, `provider`, `model`, `node_name`.
4. For a retired model: `task llm:catalogue:sync` prints the retirement report, and
   `GET /admin/llm/catalogue-status` gives the same verdict from the running instance
   (ADR-244).

---

## 🛠️ Resolution

- A refused key: replace it in Settings > Administration > LLM Configuration (the keys
  live in the database, `provider_api_keys`); calls recover at the next request.
- A retired model: point the slot at a model its provider serves, in the same screen
  (`llm_config_overrides`).
- A provider outage: move the affected slots to another provider for its duration, then
  back. Waiting is valid when no other provider is configured.
- A spent quota: raise it at the provider, or lower what the instance asks of that key.
- Wrong requests: revert the change that introduced them.

The alert clears once the share stays under the threshold; the 30-minute window keeps it
firing for a while after the fix.

---

## 🔗 Related

- [EmbeddingOperationsFailing](EmbeddingOperationsFailing.md) — embeddings are not the completion API
- [LLMCallsWithoutUsage](LLMCallsWithoutUsage.md) — calls that complete without their usage
- [MailAnalysisModelFailing](MailAnalysisModelFailing.md) — one background slot failing on its own
- [ADR-119](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md), amendment 2026-12-04
