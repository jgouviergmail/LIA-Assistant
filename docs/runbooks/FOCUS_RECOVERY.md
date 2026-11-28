# Focus execution and accounting recovery

Focus has no timeout-based producer takeover. An unclosed SQL execution occupies
capacity even after its private payload expires or the account is erased.

Read `focus_unclosed_producers`, `focus_oldest_producer_seconds`,
`usage_batches_pending` and `focus_retention_last_success_timestamp_seconds`.
The Focus operations panels require investigation, not automatic release.
No age threshold authorizes taking over a producer.

Before a rolling replacement, withdraw the native `focus_coaching` capability
while the old workers still run. Its SQL revision fences reservations and late
publication; changing only the environment of future workers does not withdraw
the old workers' deployment ceiling. Cancel live requests through their ordinary
owner routes and wait for their executions to close. Set the replacement's
`FOCUS_COACHING_ENABLED` ceiling as intended, then inspect any remaining ownership
before considering re-enablement. Retained reads, private finish and erasure
remain available while coaching is disabled. A deployment is a separately
authorized operation, not a step of the local qualification command.

1. Identify the exact `worker_boot_id` from `focus_executions` or the worker's
   content-free execution logs. Cancel a live request through its ordinary owner
   route first. Cancellation alone does not prove that it has joined.
2. Verify that the specific process boot and all its owned work have stopped.
   A missing connection, old timestamp, absent Redis key or elapsed timeout is
   insufficient. Do not attest a still-running worker.
3. From `apps/api`, inspect with
   `python -m scripts.data.recover_focus inspect --worker <boot-uuid>`.
4. Only after the independent stop evidence, run
   `python -m scripts.data.recover_focus close --worker <boot-uuid> --confirm-worker-stopped <same-boot-uuid>`.
   Record the stop evidence in the operational incident. The SQL transition is
   conditional on that boot and an unclosed execution. It never calls a model.
5. A pre-dispatch reservation closes `not_sent`. A dispatched request closes
   `unknown`; provider billing may still exist. Never retry that generation.

The standalone command installs its native account-export adapter independently
of web startup. Closing ownership also withdraws the affected account exports
in the same SQL transaction; a missing adapter or failed withdrawal must roll
back closure. The command restores its adapter and closes its database pool on
exit. Repeating closure for the same stopped boot is harmless and closes zero
additional executions.

The disposable-process exercise is
`apps/api/tests/integration/domains/focus/test_recovery_cli.py`: it records the
boot of a real child process, kills and joins that process before attestation,
checks both dispatch states, refuses a mismatched attestation, and verifies
export withdrawal and repeated closure. The qualification ledger records the
actual commands and remaining deployment/device/provider limits.

The native usage batch pump re-ingests only already-received immutable envelopes.
It applies detailed logs, run summary, account statistics and the instance ledger
atomically once per batch. It cannot reconstruct a provider response which the
worker never received. A missing usage response remains unavailable, not free.
Inspect `usage_persistence_batches.applied_at`; do not edit its envelope, digest,
identity or receipt manually. Recovery never opens a new provider request.

Private attempts expire with their interval. Retained copies are independent.
Capability switches prevent new work and stale publication but do not hide retained
owner records. Source ACL changes withdraw transient derived text and invalidate
account exports in the same SQL transaction. No recovery process restores it.
