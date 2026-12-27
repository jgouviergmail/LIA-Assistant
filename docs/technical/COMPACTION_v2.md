# Conversation History Compaction v2 — Technical Reference

**Status**: Implemented (2026-05-19) — see ADR-086.

This document is the operational and developer reference for the v2 compaction
hardening shipped in May 2026. It complements the architectural rationale
([ADR-086](../architecture/ADR-086-Conversation-History-Compaction-v2.md)) and
the original F4 implementation (`compaction_service.py`, 2026-03).

---

## 1. When and why compaction runs

The `compaction_node` is the entry point of the LangGraph agent graph. On each
turn, before any router/planner runs, it asks `CompactionService.should_compact`
whether the conversation has exceeded its token budget. Two settings drive the
trigger:

- `COMPACTION_TOKEN_THRESHOLD` (absolute) — `0` to disable absolute override.
- `COMPACTION_THRESHOLD_RATIO` (dynamic, default `0.4`) — the threshold is then
  `0.4 × context_window(response_model)`. With a 128 K model that gives ~51 K.

If the threshold is exceeded **and** no HITL state would be corrupted (draft
critique pending, entity disambiguation, etc.), compaction runs.

The user can also force a compaction with the slash command `/resume` (handled
by `_is_resume_command`).

### A turn the model's window refused (2026-11-15, lot 15)

The threshold is a share of the **response** slot's window, so a slot on a smaller
window can be refused (`ContextOverflowError`) before any compaction triggers, turn
after turn — and « please try again » failed the same way. A refusal is a KNOWN
outcome: the provider generated nothing. `overflow_replay.stream_fresh_turn` then
replays the turn once:

- **from the checkpoint the turn was restored from** (`turn_input`'s
  `remember_restored_checkpoint` / `pop_restored_checkpoint`): the refused
  attempt's writes stay on a branch nobody reads, and the replay is the turn as the
  person sent it;
- **with its compaction forced by the run's context** (`LiaRuntimeContext.compaction_forced`,
  never checkpointed, so the instruction cannot outlive the replay); unlike
  `/resume`, nothing is consumed and no confirmation is asked;
- **only where a compaction can help** (`replay_refusal`): compaction on, a
  checkpoint to fork from, messages beyond the kept tail
  (`compaction_service.compactable_messages`, the rule the compaction itself
  applies), no question pending (`CompactionService.pending_question`);
- **never after an act**: the register is read last, through the one door every
  replay of a run asks (`effects/replay_guard.run_may_have_acted`, shared with the
  out-of-turn retry); doubt counts as an act.

A resumed question is never replayed (its value is the person's answer). When no
replay can run, or the replay is refused too, the person reads what helps instead
of « try again »: `/resume`, or a new discussion (`SSEErrorMessages`, category
`context_overflow`, which wins over the provider's 400).

Measured before it was written (read-only): neither production — twelve weeks of
recorded call failures, seven days of logs — nor dev had ever hit an overflow; the
longest prompts reached a quarter of their window. The path is reachable by
configuration, which is why it exists.

### What a compaction keeps, measured (2026-11-15, lot 16)

`task agents:compaction:measure` (`apps/api/scripts/agents/measure_compaction_recall.py`)
plants facts in five fictional discussions, where the compaction summarises: the
person's own words, a tool's result the answer did not repeat, an identifier, a
decision LIA took (`compaction_recall_corpus.py`; one discussion buries the person's
constraints among thirty long searches, another ends on a turn heavy in tool calls).
The production entry node runs on each, forced as a replay forces it, through the real
reducer; each fact is then read by a rule in the response model's view before and after
(`held_after`, free), and asked as a question (`--answer`, paid).
`--compaction-models` names other families for the summary, `--models` for the answer.

Two defects were measured and fixed; the lot's third idea was measured and not built.

- **A tail counted in messages cut exchanges in two.** Two discussions out of five
  kept a tail beginning on LIA's answer or a tool result, its request summarised: both
  summaries then listed that request as unanswered (« no result recorded »), and the
  response model read an answer without its question. The tail now keeps at least
  `COMPACTION_PRESERVE_RECENT_MESSAGES` messages and begins on the person's message of
  the exchange it would cut (`compaction_service.compactable_messages`, the one rule the
  summary, the node's removals, the truncation fallback and the overflow replay read).
  Measured after: five tails out of five begin on the person, no false pending request.
- **The person's words depend on the model that summarises.** The slot configured on
  dev and a summarizer of another family kept all 17 planted words of the person (one
  apparent loss was the bench's own rule refusing « 10 h 00 », since fixed); a small
  summarizer kept 12 (four constraints of the dense discussion vanished in the
  multi-chunk merge), and the truncation fallback, which writes no summary, none. What the person
  wrote (a human message stamped with when it was written, ADR-381; a scaffold the node
  writes is not theirs) is now quoted as written under the summary and in the truncation
  notice, the most recent first within `COMPACTION_PERSON_WORDS_MAX_TOKENS`, the rest
  counted. The quotes ride on the summary message (`additional_kwargs`,
  `COMPACTION_PERSON_WORDS_KEY`): a later compaction carries them as written, and the
  merge is given the earlier summaries without them, so they never cost its budget.
  Measured after: 17 out of 17 for every family, the fallback included. Quoted under
  the system summary, they remain the person's words and grant nothing: what an act may
  do is enforced by the gate and its confirmations (ADR-263), never by a sentence.
- **A tail counted in tokens** (the third idea of the lot) was not built: no fact was
  lost to the tail's size once it stopped cutting exchanges.

The budget comes from production (read-only, lengths only): a person's message weighs
121 characters at the median and 372 at the 90th percentile, so 2,000 tokens hold about
forty-five recent messages of median length, each with its stamp. The whole bench cost
0.64 EUR across its seven runs, the corpus is
fictional, and every rule reads its own exchange and nothing else
(`tests/unit/scripts/test_compaction_recall_measure.py`).

## 2. Pipeline (v2)

```
graph entry → compaction_node
  │
  ├─ writer({compaction_start, estimated_duration_seconds, is_resume})  ← custom mode
  │
  ├─ CompactionService.compact(messages, preserve_recent_n, language, config,
  │     │                        zone=resolve_zone(state["user_timezone"]))
  │     │
  │     ├─ asyncio.wait_for(compact_impl_llm, timeout=run_bound_seconds(COMPACTION_GLOBAL_TIMEOUT_SECONDS, "compaction"))
  │     │     │
  │     │     ├─ collect prior "compaction #N" SystemMessages (consolidation)
  │     │     ├─ split to_compact into chunks (≤ CHUNK_MAX_TOKENS=20k)
  │     │     ├─ for each chunk: _summarize_chunk()
  │     │     │     ├─ asyncio.wait_for(llm.ainvoke, timeout=llm_call_timeout_seconds("compaction"))
  │     │     │     └─ tenacity retry × MAX_RETRIES=3, only a call that never left (caller_may_relaunch)
  │     │     ├─ if multi-chunk OR prior summaries present: merge step (1 more LLM call)
  │     │     └─ return CompactionResult(strategy=single_chunk|multi_chunk,
  │     │            consolidated_previous_summaries=bool)
  │     │
  │     ├─ on TimeoutError  → _truncation_fallback(reason="global_timeout")
  │     ├─ on NoFinishedAnswer → _truncation_fallback(reason="no finished answer: …")
  │     ├─ on Exception     → _truncation_fallback(reason=f"unexpected:{type}")
  │     │
  │     └─ _truncation_fallback: LLM-less, deterministic, produces a
  │           user-readable SystemMessage and sets
  │           consolidated_previous_summaries=False so the node leaves
  │           prior "compaction #N" SystemMessages in place.
  │
  ├─ node applies RemoveMessage for compacted messages
  ├─ if consolidated_previous_summaries=True, ALSO RemoveMessage for prior summaries
  ├─ writer({compaction_done, strategy, tokens_saved, duration_ms})  ← custom mode
  │
  └─ continues to router → planner → ... → response
```

Each message that carries the moment it was written reaches the summarizer with it,
in the person's zone (`[Tue 10 Nov 2026, 09:12] …`, `message_view.written_prefix`,
[ADR-381](../architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md)).
The prompt's Heuristic 3 turns a relative date into an absolute one whenever the
conversation states the reference date: the stamp is that date, so a summary keeps
the dates of the messages it replaces. The zone is a required argument of `compact`:
a caller cannot summarise an undated history by forgetting it.

What the summarizer reads of a message is what every model reads of it
(`message_view.content_for_model`), then the calls it made. The rest of a list-shaped
content — the signature of a reasoning, a provider's own tool traffic — is no part of
the conversation: measured 2026-12-22 on the dev threads, 110 913 characters instead
of 313 004.

## 3. SSE events on the wire

Both events are typed as `execution_step` on the wire (the `ChatStreamChunk`
type union is fixed), but they carry `metadata.step_type === "compaction"`
which the frontend handler `handleCompactionStep` uses to intercept them.

```json
// compaction_start
{
  "type": "execution_step",
  "content": "",
  "metadata": {
    "step_type": "compaction",
    "step_label": "compaction_start",
    "phase": "start",
    "estimated_duration_seconds": 30,
    "is_resume": false
  }
}

// compaction_done — success
{
  "type": "execution_step",
  "content": "",
  "metadata": {
    "step_type": "compaction",
    "step_label": "compaction_done",
    "phase": "done",
    "strategy": "multi_chunk",
    "tokens_saved": 49600,
    "duration_ms": 28734
  }
}

// compaction_done — truncation fallback
{
  "type": "execution_step",
  "content": "",
  "metadata": {
    "step_type": "compaction",
    "step_label": "compaction_done",
    "phase": "done",
    "strategy": "truncation",
    "tokens_saved": 0,
    "duration_ms": 1
  }
}
```

In addition, the SSE generator emits `: keepalive\n\n` comment lines every
`SSE_HEARTBEAT_INTERVAL` (15 s default) **during silent phases**, including
inside the compaction LLM call. The `iter_with_keepalive` wrapper does this
without cancelling the upstream task — see
`apps/api/src/domains/agents/api/sse_keepalive.py`.

## 4. Settings reference

All settings live in `apps/api/src/core/config/agents.py`. Defaults in
`apps/api/src/core/constants.py`. Documented in `.env.example` and
`.env.prod.example` (intentionally **not** in `.env.min.prod` — sane defaults
cover production).

| Setting | Default | Range | Effect |
|---|---|---|---|
| `COMPACTION_ENABLED` | `true` | bool | Master switch. |
| `COMPACTION_THRESHOLD_RATIO` | `0.4` | 0.1–0.9 | Dynamic threshold ratio of the response model context window. |
| `COMPACTION_TOKEN_THRESHOLD` | `0` | `0` or ≥1 | Absolute override (`0` = use dynamic ratio). |
| `COMPACTION_PRESERVE_RECENT_MESSAGES` | `10` | 2–50 | Never-compacted recent messages: at least this many, extended back to the person's message of the exchange they would cut. |
| `COMPACTION_PERSON_WORDS_MAX_TOKENS` | `2000` | 0–20000 | Token budget of the person's own words quoted as written under the summary and in the truncation notice, the most recent first, the rest counted (`0` = none). |
| `COMPACTION_CHUNK_MAX_TOKENS` | `20000` | 1k–100k | Max input tokens per LLM chunk. |
| `COMPACTION_MIN_MESSAGES` | `20` | 5–200 | Fast-path skip below this count. |
| `COMPACTION_GLOBAL_TIMEOUT_SECONDS` | `120` | 10–600 | Whole `compact()` budget; it yields to one whole call of the `compaction` slot, whose own timeout bounds each chunk (ADR-221 amendment 2026-11-05). |
| `COMPACTION_MAX_RETRIES` | `3` | 1–10 | Tenacity attempts per chunk — a relaunch only for a call that never reached the provider, on a client without a retry loop of its own, within `LLM_TRANSIENT_RETRY_MAX` (ADR-221 amendment 2026-10-28). |
| `COMPACTION_RETRY_BACKOFF_BASE_SECONDS` | `1.0` | 0.1–10 | Exponential backoff base. |
| `COMPACTION_INCLUDE_PREVIOUS_SUMMARIES` | `true` | bool | Consolidate prior `"compaction #N"`. |
| `COMPACTION_IDENTIFIERS_REINSERT_MAX` | `30` | 0–200 | Identifiers written back per list when the summary dropped them (`0` = none). |
| `SSE_HEARTBEAT_INTERVAL` | `15` | >0 | Reused for keepalive cadence. |

## 5. Metrics

Defined in `apps/api/src/infrastructure/observability/metrics_compaction.py`.

| Metric | Type | Labels | Use |
|---|---|---|---|
| `compaction_executions_total` | Counter | `strategy` (`single_chunk`/`multi_chunk`/`truncation`/`noop`) | Volume + mix |
| `compaction_skipped_total` | Counter | `reason` | Why threshold/safety blocked |
| `compaction_chunk_timeouts_total` | Counter | — | New v2 — per-chunk timeouts fired |
| `compaction_global_timeouts_total` | Counter | — | New v2 — global budget exceeded → truncation |
| `compaction_total_duration_seconds` | Histogram | — | New v2 — buckets 1..180s |
| `compaction_duration_seconds` | Histogram | — | Legacy (kept for backward-compat) |
| `compaction_tokens_saved` | Histogram | — | Per-compaction savings |
| `compaction_cost_tokens_total` | Counter | `token_type` (prompt/completion) | LLM cost |
| `compaction_errors_total` | Counter | `error_type` (llm_failure/unexpected) | Failures; `llm_failure` counts a summary its provider did not finish too |
| `compaction_writer_unavailable_total` | Counter | `reason` | Start/done events dropped (no stream writer) |
| `compaction_overflow_replays_total` | Counter | `outcome` (`replayed`/`replay_overflowed`/`refused_<reason>`) | Turns the model's window refused, and what became of their one replay |

Dashboard: **"22 - Compaction"** (Grafana, auto-loaded). 14 panels covering
the 24 h health stats, strategy mix, latency percentiles, chunk timeouts, global
timeouts (red), errors by type, skipped reasons, tokens saved, compaction cost,
per-chunk call duration and the turns the window refused, by outcome.

## 6. Failure modes

| Scenario | Detection | Response |
|---|---|---|
| Single LLM call past the `compaction` slot's timeout | `asyncio.wait_for(per_chunk)` | Never sent again — the summary may be running and billed (Q3 of 2026-10-28); `TimeoutError` → `_truncation_fallback` |
| Provider down (retries exhausted) | `tenacity.reraise=True` | Re-raised inside `_compact_impl_llm` → caught by outer `compact()` → `_truncation_fallback` |
| The summary comes back declined, cut or empty | `NoFinishedAnswer` out of `_summarize_chunk` (`llm/answer_text.required_answer`, ADR-285) | `_truncation_fallback` with the reason, never asked again: a summary replaces the messages it covers, so what it lacks would be lost for good (before 2026-12-22 an empty one did replace them) |
| Compaction global budget exceeded (lifted to one whole `compaction` call) | `asyncio.wait_for(global)` in `compact()` | `TimeoutError` → `_truncation_fallback` with `reason="global_timeout"` |
| Cloudflare-style idle cut | `iter_with_keepalive` pulses every 15 s | Stream stays open |
| Unexpected non-LLM exception | `except Exception` in `compact()` | `_truncation_fallback` with `reason="unexpected:<Type>"` |
| Frontend disconnects mid-compaction | `iter_with_keepalive` cancels pending task | Clean shutdown, no leaked task |
| The model's window refuses the turn | `ContextOverflowError` out of `graph.astream` (`overflow_replay.stream_fresh_turn`) | One replay from the restored checkpoint, compaction forced; refused when it cannot help or the run acted; a second refusal is the turn's failure, said with `/resume` |

The truncation fallback's notice (rendered as a SystemMessage in the
conversation) reads:

```
[Older conversation truncated — N messages removed because the automatic
summary could not complete (global_timeout). Key identifiers preserved:
email_hash_a8f3..., people/c123..., 08dfb351-..., ...]
```

Since ADR-257 (Lot B), identifiers harvested from inside third-party content
(`<external_content>` spans — email bodies, fetched pages) are listed on a
separate line labelled untrusted instead of being presented as plain key
identifiers, and any summary produced from third-party-carrying messages
inherits a provenance banner (`COMPACTION_EXTERNAL_PROVENANCE_BANNER`) placed
AFTER `COMPACTION_SUMMARY_MARKER` — the marker must stay the prefix, four
readers recognise the summary via `startswith`.

Since the ADR-086 amendment of 2026-10-13, the LLM summary is checked as well:
every identifier of the compacted messages it does not mention is written back
under it — trusted ones on a `[Key identifiers preserved: …]` line, third-party
ones on the untrusted line — including those of a prior summary merged into it
(as untrusted when that summary carried the banner). Both lists, and the
truncation notice's, are bounded by `COMPACTION_IDENTIFIERS_REINSERT_MAX`; the
scaffolds live in `prompts/v1/compaction_identifier_lines.txt`.

The frontend `toast.warning` (driven by `handleCompactionStep` on
`strategy === "truncation"`) carries the localized equivalent of:

> The older conversation was truncated because the summary could not be generated.

The toast uses a stable id (`COMPACTION_TOAST_ID = "compaction-progress"`)
so the in-flight `toast.loading` morphs in place into the warning instead
of stacking a new notification.

## 7. Operator runbook

### Stuck conversation recovery

If a user reports a conversation they cannot use any more (regardless of
cause), the fastest reset path is:

```bash
# In dev (Docker stack up):
docker exec -i lia-postgres-dev \
  psql -U lia -d lia \
  -v thread_id="'<user-uuid>'" \
  < scripts/admin/reset_user_checkpoints.sql

# In prod (RPi5):
ssh -p 2222 <user>@<prod-host>
docker exec -i lia-postgres-prod \
  psql -U lia -d lia \
  -v thread_id="'<user-uuid>'" \
  < /path/to/reset_user_checkpoints.sql
```

The script runs inside a transaction, shows before/after counts, and only
touches LangGraph's `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`
tables — application data (messages, conversations) is untouched.

### Threshold tuning during a local repro

To reach the compaction code path without seeding a huge conversation,
temporarily lower the threshold in `apps/api/.env.dev`:

```
COMPACTION_TOKEN_THRESHOLD=2000
```

Restart the backend; 4–5 short messages will trigger compaction on the next
turn. **Don't forget to reset to `0` (dynamic) when finished.**

### Forcing compaction on demand

Send the literal text `/resume` as a chat message. The node detects it
(`_is_resume_command`), forces compaction regardless of the threshold, then
consumes the `/resume` message (it is not forwarded to the router).

### Diagnosing in Grafana

- **"Strategy mix"** showing a red `truncation` line → global timeouts firing.
  Cross-check with **"Global timeouts → truncation"** panel.
- **"Per-chunk timeouts"** consistently > 0 → raise the `compaction` slot's
  timeout in admin-llm-config or switch LLM provider.
- **"Latency p99"** drifting above 90 s → compaction LLM is the bottleneck;
  consider a faster model or smaller chunks.
- **"Skipped reasons"** dominated by `hitl_pending_*` → conversations are
  blocked on HITL interactions, not a compaction issue.

### Cloudflare tunnel

The 15 s SSE keepalive (`iter_with_keepalive`) is sufficient to neutralize
the ~100 s idle cut of a default `cloudflared` tunnel. **No `cloudflared`
configuration change is needed.** If the keepalive ever gets disabled (eg
`SSE_HEARTBEAT_INTERVAL` set to 0 — which the Pydantic validation refuses, so
this requires code surgery), `idleTimeout` should be raised to 180 s in
`/etc/cloudflared/config.yml` on the RPi5.

---

## 8. Test coverage

Unit tests (backend):
- `apps/api/tests/unit/agents/services/test_compaction_service.py` — 22 tests
  (existing v1, updated mocks for new settings).
- `apps/api/tests/unit/agents/services/test_compaction_service_v2.py` — 7 new
  tests: per-chunk timeout, retry-then-succeed, retry exhaustion, global
  timeout fallback, unexpected error fallback, truncation preserves
  `consolidated_previous_summaries=False` flag, previous summaries
  consolidated on success.
- `apps/api/tests/unit/agents/nodes/test_compaction_node.py` — 16 tests
  including 2 new (Task 1.5): RemoveMessage emitted iff consolidated;
  RemoveMessage NOT emitted on truncation fallback; and 2 new (Task 2.2):
  compaction_start/done events emitted.
- `apps/api/tests/unit/services/test_streaming_service.py` — 4 new tests
  `TestProcessCustomChunk`: well-formed forward, non-dict rejection,
  missing metadata, root-vs-metadata precedence.
- `apps/api/tests/unit/agents/api/test_sse_keepalive.py` — 8 tests for the
  concurrent keepalive wrapper.
- `apps/api/tests/unit/agents/api/test_custom_stream_mode_integration.py` —
  1 integration test exercising the full LangGraph custom-mode →
  `_process_custom_chunk` path.
- `apps/api/tests/unit/domains/agents/services/orchestration/test_overflow_replay.py`
  — the replay on a real graph and checkpointer (the refused attempt's writes
  absent from the state, one replay at most, none after an act) and every refusal
  read before the register; `test_turn_input.py` pins the restored checkpoint
  riding on the state and never reaching the graph input;
  `test_compaction_node.py` the forcing by the run's context;
  `apps/api/tests/unit/domains/agents/api/test_error_classification.py` the
  person's message in six languages.
- `apps/api/tests/unit/agents/services/test_compaction_tail.py` — the kept tail begins
  on the person's message whatever the setting, and the node and the truncation
  fallback remove what the summary replaced; `test_compaction_person_words.py` — the
  person's words quoted whatever the summary kept, within the budget with the cut
  counted, carried by a later compaction, in the truncation notice, on the summary
  message.

Unit tests (frontend):
- `apps/web/src/reducers/__tests__/chat-reducer.compaction.test.ts` — 6 tests.
- `apps/web/src/lib/sse-handlers/__tests__/compaction-handler.test.ts` —
  5 tests (compaction event interception + non-compaction regression guard).
- `apps/web/src/components/chat/__tests__/ContextUsagePill.test.tsx` — the
  gauge and its ratio-overshoot clamping, and how its panel opens (a mouse's
  hover, a tap), closes (a tap elsewhere, Escape) and stands (centred in the
  discussion, never against the pill).

Manual smoke test (Day 5):
1. Set `COMPACTION_TOKEN_THRESHOLD=2000` in `.env.dev`; restart backend.
2. Open a fresh chat, send 5–6 short messages.
3. On the next message: a sonner `toast.loading` appears < 1 s with the
   localized "Summarizing the conversation…" copy; textarea is disabled
   (driven by `status === 'compacting'` → `isTyping`).
4. The toast morphs into a `toast.success` with token count; real response
   streams in.
5. Test failure path: set the `compaction` slot's timeout to 1 s in
   admin-llm-config, trigger again; the toast morphs into a `toast.warning` carrying the
   truncated notice, the real response still streams.
6. Test `/resume`: type `/resume` in a small conversation; toast appears
   briefly, assistant confirms the compaction.
7. Reset `.env.dev` to defaults.

---

## 9. References

- [ADR-086](../architecture/ADR-086-Conversation-History-Compaction-v2.md) —
  full architectural rationale and decision log.
- [F4 commit history](#) — original 2026-03 implementation.
- [`compaction_service.py`](../../apps/api/src/domains/agents/services/compaction_service.py)
- [`compaction_node.py`](../../apps/api/src/domains/agents/nodes/compaction_node.py)
- [`sse_keepalive.py`](../../apps/api/src/domains/agents/api/sse_keepalive.py)
- [`handlers.ts → handleCompactionStep`](../../apps/web/src/lib/sse-handlers/handlers.ts)
  — frontend SSE handler that drives the sonner toast lifecycle.
- [`ContextUsagePill.tsx`](../../apps/web/src/components/chat/ContextUsagePill.tsx)
  — discreet progress indicator showing tokens vs the compaction threshold.
