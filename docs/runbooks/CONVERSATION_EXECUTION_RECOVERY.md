# Recover a stopped conversation execution

An unfinished graph keeps its account occupied in `running`, `draining` or
`recovering`. A missing Redis key, old heartbeat, disconnected browser or SSE
terminal event does **not** prove its worker stopped. Nothing automatically
replays an instruction whose provider result is unknown.

This privileged server procedure is for a worker that cannot finish its own
supervised shutdown. Ordinary cancellation stays in the chat. Live reservations
are deliberately refused here: their provider session and relay must close
through the voice-session protocol.

A worker that stops gracefully — a `--reload`, `docker stop`, a deploy, worker
recycling — closes what it holds before its pools close: its lifespan drain
waits, then stops and joins every execution still running and declares it
interrupted ([ADR-117 amendment 2026-12-04](../architecture/ADR-117-Background-Chat-Runs.md)).
What is left for this procedure is what that drain could not close — an owner
whose writers did not join, left `recovering` — and every worker killed outright
(SIGKILL, OOM, segfault, host loss), whose activities stay `running`.

Most of those no longer need it either: each worker boot holds a PostgreSQL
session lock for its whole life, and every durable claim records whether the
server saw its boot holding it when the claim was created (`liveness_attested`,
`io_liveness_attested` for an upload). Such a claim is freed by whoever next
needs what it holds once that lock is free — the server ended the dead boot's
session ([ADR-378 amendment 2026-12-04](../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)):
a turn by the account's next admission, reset or erasure; a Live contribution
by the next Live start, reset or erasure, or a start finding every awake slot
taken; a coaching or training slot by the next request; a file effect by the
account's erasure or the RAG cleanup that waits for it. A worker attests no
death until it has held its own lock for its settle time
(`WORKER_LIVENESS_SETTLE_PERIODS` periods of `WORKER_LIVENESS_CHECK_SECONDS`,
in `core/constants.py`): after a restart, ask again past it. These procedures stay the way out for a claim nobody
attested — written before that release, created while its worker had lost its
liveness session, or with `ORPHAN_WORK_RECOVERY_ENABLED` off — and for a worker
alive but blocked, whose session still exists. Read the attestation first:

```sql
SELECT id, worker_id, phase, liveness_attested
FROM conversation_executions WHERE phase <> 'closed';
SELECT id, activity_id, worker_id, purpose, phase, liveness_attested
FROM conversation_reservation_work WHERE phase <> 'closed';
SELECT id, worker_boot_id, liveness_attested FROM focus_executions WHERE closed_at IS NULL;
SELECT id, worker_boot_id, liveness_attested FROM training_executions WHERE closed_at IS NULL;
SELECT id, worker_id, liveness_attested FROM account_file_writers;
SELECT id, io_worker_id, io_liveness_attested FROM attachments WHERE status = 'uploaded';
SELECT id, worker_id, status, liveness_attested FROM rag_file_intents
WHERE status IN ('writing', 'removing');
```

Each freed claim is logged as `orphan_work_recovered` (its kind, account and
dead boot) and counted by `lia_orphan_work_recovered_total{work}`; the alert
`OrphanWorkRecovered` asks why the worker died
([ConversationLifecycle.md](alerts/ConversationLifecycle.md)).

## Identify the exact invocation

Use the execution's `activity_id` and `worker_id` from the structured
`conversation_execution_reserved` / `conversation_execution_recovering` logs.
The reservation log also records the process ID; use the log's container/host
identity to locate it. A PID alone is reusable and proves nothing about a boot.
After a graceful stop, the worker's own last lines name what it left:
`held_executions_unjoined` (a stopped owner that had not unwound in time) and
`held_executions_left_open` (its open activities, read from SQL just before its
pools closed). A worker killed outright writes neither.

A read-only database query can identify candidates without reading content:

```sql
SELECT id, worker_id, user_id, conversation_id, kind, phase, heartbeat_at
FROM conversation_executions
WHERE phase <> 'closed'
ORDER BY heartbeat_at, id;
```

From the API environment, inspect one candidate:

```console
python -m scripts.data.recover_execution inspect --activity ACTIVITY_UUID --worker BOOT_UUID
```

The command reports operational identifiers and the observed phase only. It
never publishes the private owner token or changes messages, billing or effects.

## Revoke, establish the stop, close

1. Quarantine the exact graph:

   ```console
   python -m scripts.data.recover_execution quarantine --activity ACTIVITY_UUID --worker BOOT_UUID
   ```

   SQL commits `recovering` before the bounded Redis revocation. New guarded
   writes and external work refuse; occupancy remains. A failed Redis operation
   leaves the graph occupied and the command exits nonzero. Retry the same
   command after restoring the dependency. No transaction spans that I/O.

2. Establish that the identified worker **and its owned children** have actually
   stopped, from the process supervisor/container runtime. Wait for their exit.
   A heartbeat timeout, a cancellation signal, an unreachable host or the phase
   `recovering` is insufficient. If the exact process cannot be identified,
   stop **all** API/runner replicas for this deployment and verify their exit
   before using an isolated one-off API environment for the following command.
   Do not restart the stopped boot or restore its old memory snapshot.

3. Attest that verified stop and close only this activity:

   ```console
   python -m scripts.data.recover_execution close --activity ACTIVITY_UUID --worker BOOT_UUID --confirm-worker-stopped BOOT_UUID
   ```

   The repeated UUID is an explicit operator attestation, **not automatic
   process-death detection**. Missing/mismatched confirmation is refused before
   any connection. A graph not quarantined is refused. Redis closure precedes
   conditional SQL closure; a timeout leaves occupancy intact. Every transition
   retains the original owner token and fence, so retrying an old command cannot
   close a newer invocation. A lost successful acknowledgement can be retried.

4. Re-inspect and require `closed`. Restart any replicas deliberately stopped,
   then verify that a new ordinary chat turn completes and its activity closes.
   Keep the command logs and supervisor stop evidence with the incident record.

## Reconcile the unknown outcome separately

Closing occupancy does not report an action as successful, cancelled or refunded.
The structured recovery event states `provider_outcome=unresolved`. Preserve the
run ID, decision/effect records, billing, partial answer and pending questions.
Inspect the provider and LIA's registers to establish what happened. Never
resubmit the original instruction merely to discover its result. A later user
request is a separate act, subject to the normal confirmations and admission.

## Recover an interrupted file writer

Uploads and owned copies persist `uploaded` with their exact worker boot before
writing to disk. Neither the TTL sweep nor a removal lease may retire that writer:
an old thread could still be writing. The `attachment_write_reserved` event names
the boot, process and attachment IDs, without content or a filesystem path.
Imports and knowledge-space writes also retain a content-free account writer
until every disk write and rollback has joined (`account_file_writer_started`).
The inspection reports attachment uploads, account writers and RAG file effects
separately (`file_count`, `writer_count`, `rag_file_count`).

```console
python -m scripts.data.recover_file_writes inspect --worker BOOT_UUID
```

Establish the same complete worker/child-process stop described above. Then:

```console
python -m scripts.data.recover_file_writes retire --worker BOOT_UUID --confirm-worker-stopped BOOT_UUID
```

This atomically marks only that boot's unfinished uploads for deletion. It never
publishes an incomplete file, retries an upload, changes another boot's files or
removes a directory. The existing attachment sweep removes each recorded path;
failure preserves the row and its path for retry. Repeating the command is safe.
An attachment already published `ready` is outside this recovery operation.
The same transaction releases that boot's account writer records. It does not
restore an import or run it again. A pending account erasure can then resume its
normal complete directory removal; a failed removal remains an explicit failure.

The same transaction retires that boot's unpublished knowledge-space file
candidates and interrupted removals. It preserves canonical published files,
including a publication whose caller lost the commit acknowledgement. The RAG
maintenance tick processes the recorded retirements even when new RAG use is
disabled; an unresolved file effect retains its exact coordinates. A whole-space
retirement waits for its existing writers/removers before touching the tree.
Neither command scans for historical untracked files or resumes a provider call.

An upload, a writer or a RAG path whose claim the server attested needs none of
this once its boot's lock is free: the account's erasure applies these same
transitions to that account's claims of dead boots before it takes any lock, and
a RAG cleanup to the paths of the spaces it waits for (the maintenance tick, to
every path). This command stays for claims nobody attested.

## Recover a Live, coaching or training slot

A Live reservation is recovered through `scripts.data.recover_live_session`
(`inspect`, `quarantine`, then `close` with a `--confirm-worker-stopped` for
every outstanding worker `inspect` reports). A coaching or training slot an
unjoined producer still holds is closed per stopped boot:

```console
python -m scripts.data.recover_focus inspect --worker BOOT_UUID
python -m scripts.data.recover_focus close --worker BOOT_UUID --confirm-worker-stopped BOOT_UUID
python -m scripts.data.recover_training close --worker BOOT_UUID --confirm-worker-stopped BOOT_UUID
```

Establish the same complete stop as above first. A contribution or a slot the
server attested is closed by the same transitions, for its dead boot alone, the
next time someone needs it (see above); an automatic close leaves
`operator_closed` false. A Live contribution a LIVING worker quarantined as
`unknown` (an unanswered provider act) stays this procedure's alone.

## Retry a retired runtime's cleanup

A reset retires its old runtime in one committed transaction. The new revision
may serve immediately; an incomplete physical cleanup remains in
`conversation_operations`. Its phases remove the native checkpoint, exact tool
context, pending runtime state and eligible files. An unsuccessful operation
never expires. Only successful receipts have a configurable retention period.

The private HTTP status/retry endpoints use the client's `operation_id`. The
operator command below uses the **internal row ID**, as recorded by cleanup
events, and remains available after account deactivation or removal:

```console
python -m scripts.data.recover_conversation_cleanup inspect --operation ROW_UUID
python -m scripts.data.recover_conversation_cleanup retry --operation ROW_UUID
```

Retry only rearms `needs_attention`, preserving the exact old runtime and next
unfinished phase. It cannot take a running claim, reset the new discussion or
repeat an external assistant action. Resolve the reported storage/Redis failure
first, then inspect for `succeeded`. Pending and retry-wait operations are served
by the scheduler; an expired cleanup lease may be reclaimed because its work is
idempotent removal of already retired state. This never proves a graph writer
dead: interrupted graph and file writers still require the separate stop-proof
procedure above.

The legacy reset route waits for bounded physical completion. On a pending
response, reconcile its returned operation ID instead of sending another reset.
Legacy clients without an explicit request identity must never automatically
repeat a lost destructive request. The versioned client sends both the operation
identity and the revision the person reviewed.

## Evidence and implementation

- Admission and conditional transitions:
  [execution_repository.py](../../apps/api/src/domains/conversations/execution_repository.py).
- Operator composition and bounded Redis revocation:
  [run_recovery.py](../../apps/api/src/infrastructure/streaming/run_recovery.py).
- The liveness door and the automatic recoveries:
  [worker_liveness.py](../../apps/api/src/infrastructure/database/worker_liveness.py),
  [orphan_recovery.py](../../apps/api/src/infrastructure/streaming/orphan_recovery.py),
  [live_orphans.py](../../apps/api/src/infrastructure/streaming/live_orphans.py),
  [account_cleanup_runtime.py](../../apps/api/src/infrastructure/account_cleanup_runtime.py).
- Actual PostgreSQL/Redis and terminated-process scenarios:
  [test_execution_recovery.py](../../apps/api/tests/integration/domains/conversations/test_execution_recovery.py).
- Stop-attestation and pool-ownership contracts:
  [test_recover_execution_cli.py](../../apps/api/tests/unit/scripts/test_recover_execution_cli.py).
- Transport/admission distinction:
  [ADR-117](../architecture/ADR-117-Background-Chat-Runs.md).
