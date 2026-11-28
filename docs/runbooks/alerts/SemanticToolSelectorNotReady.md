# SemanticToolSelectorNotReady - Runbook

**Severity**: warning
**Component**: llm
**Impact**: Answers keep flowing and look normal. On the degraded worker, turns run
without semantic tool ranking: the planner receives no domain scores and the ReAct
loop binds its tools by fallback instead of relevance. Plans are less precise and
prompts carry more tools than they need.
**SLA Impact**: No. Nothing fails; the turns served by that worker are ranked worse.

---

## 1. Alert Definition

**Alert Name**: `SemanticToolSelectorNotReady`

**Prometheus Expression**:

```promql
min(semantic_tool_selector_ready) == 0
```

**Firing Duration**: `for: 30m`

**Labels**: `severity: warning`, `component: llm`, `tier: core`

**What the gauge says.** `semantic_tool_selector_ready` is 1 once a worker's
selector holds the embeddings of the tool catalogue, 0 before. It is exported in
`livemin` mode: the value Prometheus reads is the least ready **live** worker, so a
single degraded worker reads 0, and a worker that died leaves with its value.

**Why 30 minutes.** A boot builds the selector in seconds from the disk cache, or
in under a minute on a cache miss. A worker whose boot attempt was refused retries
in the background, the first time after `SEMANTIC_TOOL_SELECTOR_RETRY_FIRST_SECONDS`
(60 s), then after a wait that doubles up to `SEMANTIC_TOOL_SELECTOR_RETRY_MAX_SECONDS`
(900 s). A refusal at boot therefore heals well inside the hold; a worker still not
ready after 30 minutes has a provider that keeps refusing.

---

## 2. What Happened Before This Alert Existed

On 2026-11-25, three minutes after a deployment restarted the API, the four workers
built the tool embeddings together, the provider refused six calls (HTTP 429), and
three workers out of four kept running **without their selector for six hours**.
Since 2026-08-15 the boot survives a refused initialisation (a depleted quota had
made every worker refuse to start), but nothing tried again, and nothing said the
worker was degraded: `score_tools_for_turn` returned no scores in silence. See the
ADR-163 amendment of 2026-11-26.

---

## 3. Diagnosis

**Which worker, and is it still retrying?** Each attempt logs one line:

```logql
{service="api"} |= "semantic_tool_selector_" | json
```

- `semantic_tool_selector_recovery_started`: the boot attempt failed, the recovery began.
- `semantic_tool_selector_retry_failed` with `error_type` and `next_wait_seconds`:
  one more refusal; the next attempt is scheduled.
- `semantic_tool_selector_recovered`: the worker is ready again (the alert resolves).
- `semantic_tool_selector_recovery_stopped`: an attempt succeeded without making the
  selector ready — the catalogue was empty. That is a registry problem, not a provider one.

A turn served meanwhile logs `tool_scoring_skipped_selector_not_ready` with its `run_id`.

**What does the provider answer?** The embedding breakdowns of the evidence pack
(`embedding_calls_by_status`, `embedding_errors_by_reason`) say whether the refusals
are a quota (`429 RESOURCE_EXHAUSTED` that lasts), a capacity burst, or a key problem
(`401`/`403`). `EmbeddingOperationsFailing` usually fires beside this alert.

**Is the cache there?** `tool_embeddings_cache_total{result}` shows `hit` on a boot
that read it. A retry reads it first: once any worker wrote it, the others recover
without calling the provider.

---

## 4. Resolution

1. **Quota or billing**: restore the provider's quota or credits. The degraded
   workers recover on their next attempt, at most `SEMANTIC_TOOL_SELECTOR_RETRY_MAX_SECONDS`
   later; nothing needs restarting.
2. **Key**: fix the embeddings key in the LLM administration (or its environment
   fallback). The key is read at every call, so the next attempt uses it; an
   environment variable needs the API restarted to be read.
3. **To heal at once** without waiting for the next attempt, restart the API: the
   boot reads the disk cache a healthy worker wrote.

---

## 5. Related

- [EmbeddingOperationsFailing](EmbeddingOperationsFailing.md)
- [ADR-163 — Tool embeddings cache claim](../../architecture/ADR-163-Tool-Embeddings-Cache-Claim.md)
- [ADR-119 — Alerting core](../../architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md)
