# ResidentSessionsFailing

**Severity**: warning · **Component**: resident · **Rule**: `alerts-core.yml`

## What it means

An account lived in by a model (ADR-430) ended its last sessions without carrying one
through: three in a row in production (`ALERT_CORE_RESIDENT_FAILURES_IN_A_ROW`). Four ends
count as a failure:

| End | What happened |
|---|---|
| `failed` | a call to its model failed or timed out, or the session broke before one |
| `refused` | the provider declined to answer |
| `truncated` | the provider cut the reply at the slot's output budget |
| `no_gesture` | the model answered in words where a gesture was expected |

A ceiling reached (`quota_blocked`), a pause or a switch (`stopped`) and a worker that went
away (`abandoned`) say nothing of the model and count for nothing.

The alert reads `resident_failures_in_a_row`, the worst count among the accounts that may run,
set from their rows at each tick of the sweep. Each failure doubles the account's rest, from
`RESIDENT_MIN_REST_SECONDS` up to `RESIDENT_MAX_REST_SECONDS` (a week): a count over a window
of time would fall back to zero while the account still fails. This alert ends with the first
session carried through, or once the account no longer may run.

## Why it matters

The account says nothing, answers no card and reads nothing of what arrives for it. The
sessions that reached a provider are billed to it all the same. Nobody waits on a screen for
it, so nobody else will tell.

## Diagnose

1. **Administration, « Autonomous accounts »**: which account, how its last session ended, and
   its journal, newest first, where the sessions that failed follow one another (steps, turns,
   cards of each).
2. Grafana, dashboard **13 - Proactive & Heartbeat**, row **Accounts lived in by a model**:
   sessions by end. One end alone, for every account, is the model or its slot; one account
   alone is that account.
3. The API log, by the session's `session_id`:
   - `resident_session_broke` — the session broke outside its model: `error_type` and the
     traceback say where;
   - `resident_loop_timeout` — its steps lasted longer than their bounds allow;
   - `resident_session_ended` — the end written, and the steps it had made.
4. The model: the **resident_mind** slot in **LLM Configuration**. A model the provider no
   longer serves answers « not found » to every call; a key withdrawn, « unauthorized ».
   `llm_api_errors_total` says which kind. `truncated` at every session is a `max_tokens` too
   small for what the model thinks; `no_gesture`, a model that does not call tools.
5. `OutOfTurnRunsFailing` with `surface="resident_session"` beside it: the runs failed after
   they had called their model. Alone, this alert says the sessions break before.

## Resolve

Repair the slot (model, key, budget), or the defect the log names. Then **Wake now** on the
account's line: its next session may otherwise wait up to a week. The first one carried through
puts the count back to zero, and the alert ends.

To stop trying meanwhile, pause the account: it keeps everything, and no session starts until it
is resumed.
