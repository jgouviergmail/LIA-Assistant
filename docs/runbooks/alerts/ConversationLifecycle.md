# Discussion lifecycle alerts

The **Conversations and Users** dashboard shows unfinished physical cleanup by durable state, the age of the oldest receipt, reservations in `recovering`, the turns freed because their worker died, and the age of the last successful snapshot. A successful reset or deletion can precede physical cleanup. The receipt remains authoritative until it reaches `succeeded`.

## Cleanup delayed

`pending` is queued. `running` holds a renewable cleanup claim. `retry_wait` has a scheduled retry. `needs_attention` has reached the attempt limit and requires a targeted inspection. Compare the state and phase in the receipt with `conversation_cleanup_sweep` and `conversation_cleanup_sweep_failed`. `conversation_cleanup_inventory_refusals_total` identifies a refused runtime inventory. Logs and metrics carry operational facts only.

From `apps/api`, inspect the receipt identified by its internal operation UUID using `python -m scripts.data.recover_conversation_cleanup inspect --operation <operation-id>`. After correcting the failing checkpoint, context, pending-state or file phase, use the same command with `retry`. It retains the original retired generation and resumes its unfinished phase. The latest receipt can be read by the authenticated owner through the operation endpoint with its request UUID.

## Execution recovery required

Identify the `activity_id`, `kind` and exact `worker_id` from the durable execution record and the worker logs. The [graph recovery command](../../../apps/api/scripts/data/recover_execution.py) and [Live recovery command](../../../apps/api/scripts/data/recover_live_session.py) both offer `inspect` and `quarantine`. Before `close`, verify from the supervisor that the exact worker boot and its owned tasks stopped. For Live, verify every outstanding worker reported by `inspect` and supply a `--confirm-worker-stopped` argument for each. Redis TTL expiry alone cannot establish that work ended.

Work the server attested (`liveness_attested` true) needs none of this once its worker is gone: the next person who needs what it holds frees it (see below). What stays occupied either was never attested — written before this release, created while its worker had lost its liveness session — or belongs to a worker whose session still exists: then that worker is alive, and its own close is what to wait for.

## Orphan work recovered

A worker died outright — killed after the stop grace period, by the out-of-memory killer, by a segfault, or with its host — while it held work, and PostgreSQL then ended its session and released its liveness lock (ADR-378 amendment 2026-12-04). The next person who needed what that work held freed it; the `work` label says what:

| `work` | What was held | Freed by |
|---|---|---|
| `conversation_graph` | the account's turn | the account's next message, or a reset or deletion of one of its discussions |
| `live_session` | the account's Live session, and an instance Live slot | the account's next Live session, a reset, the account's erasure, or a Live session refused for lack of slots |
| `focus_coaching` | the account's coaching slot, and an instance producer slot | the account's next coaching request, or one refused for lack of slots |
| `training` | the account's training slot | the account's next training request |
| `file_writes` | the account's directory, which its erasure waits for | the account's erasure |
| `lia_mailbox_turn` | the turn of an e-mail the person sent to LIA's own mailbox | the next sweep of the mailboxes: the e-mail is closed `failed` / `interrupted`, never answered again, and the person is told by e-mail |

The work ended as interrupted; nothing was replayed. Nothing is to be done for the resource; the question is why the worker died.

1. Read `orphan_work_recovered` in the API log: it names the kind, the account, the activity and the dead worker boot (`worker_id`). `provider_outcome="unresolved"` means a model, tool or voice call that was in flight may have completed: check its effect register before replaying anything.
2. Find the worker's end around that time: the container's events (`docker events`, an `oom` or `die` with exit code 137 or 139), the kernel log for an out-of-memory kill, and the last lines the worker wrote. `held_executions_drain_finished` absent from its last lines means it never reached its shutdown.
3. A recovery right after a deployment means the stop grace period cut a drain short: compare the compose `stop_grace_period` with `test_graceful_shutdown_budget_guard.py`.

A worker whose liveness session alone was lost (`worker_liveness_lost` in its log, the worker still running) can also see its work freed: that work was interrupted, never corrupted — a freed claim refuses every guarded write of its former owner.

## Snapshot stale

Check the API scheduler leader, the PostgreSQL connection and the last completed sweep. The alert threshold and hold time are owned by the [alert profiles](../../../infrastructure/observability/prometheus/thresholds/production.env). After recovery, verify a fresh snapshot, the affected receipt's terminal state, and the corresponding account's ability to start work. A missing series means the measurement is unavailable.
