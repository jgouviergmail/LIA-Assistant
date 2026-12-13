# Operations runs — Runbook

One runbook for the three alerts of the operations runs (ADR-408):
`DevOpsRunOutcomeUntold`, `DevOpsRunStuckOpen` and `DevOpsRecoveryStalled`.

**Severity**: warning
**Component**: devops
**Impact**: an administrator asked LIA to inspect or act on a host and is waiting
for the answer. The run itself is never lost — it is a row of `devops_runs`,
closed from its host's verdict — but its answer is not reaching the person who
asked. Nothing else of the platform is affected.

---

## What is watched

A run of the Claude CLI on a host outlives the worker that asked for it: the
action may restart LIA itself. Its answer is brought back by a pass of the
scheduler's leader (`devops_run_recovery`, every `DEVOPS_RECOVERY_INTERVAL_SECONDS`),
which closes each run nobody follows from its host's verdict, tells its outcome
in the discussion it was asked from, then sets three figures **from the rows**
and stamps its own end.

| Alert | Reads | Means |
|---|---|---|
| `DevOpsRunOutcomeUntold` | `max(lia_devops_runs_untold) > 0` for 10 minutes | a closed run's outcome reached nobody: the notification door keeps refusing it |
| `DevOpsRunStuckOpen` | `max(lia_devops_oldest_open_run_seconds)` above `ALERT_CORE_DEVOPS_RUN_OPEN_SECONDS` | a run is open for longer than a host lets one live: no pass will close it |
| `DevOpsRecoveryStalled` | the age of `lia_devops_recovery_last_pass_timestamp_seconds` above `ALERT_CORE_DEVOPS_RECOVERY_STALL_SECONDS`, the API being up | the pass no longer completes a round: nothing is closed, nothing is told, and the two figures above are no longer refreshed |

The thresholds are in `infrastructure/observability/prometheus/thresholds/*.env`.
The series only exist where the deployment runs operations (`DEVOPS_ENABLED`):
elsewhere none of the three can fire.

The same figures are on the dashboard **19 - Sub-agents & Skills**, row
« Operations runs », and in **Administration › Operations** (the journal's
header and its open runs).

---

## Diagnosis

Start with `DevOpsRecoveryStalled` when it fires with another one: a stalled
pass explains the two others.

### 1. `DevOpsRecoveryStalled` — do the rounds fail, or do they no longer run?

```promql
sum(increase(background_job_errors_total{job_name="devops_run_recovery"}[30m]))
sum(increase(background_job_duration_seconds_count{job_name="devops_run_recovery"}[30m]))
```

- errors and rounds both growing: the rounds **fail**. Each failure leaves a line
  `devops_run_recovery_failed` with its `error_type`, and `devops_recovery_failed`
  names the run a round broke on:

  ```bash
  docker logs lia-api-prod --since 30m 2>&1 | grep -E "devops_run_recovery_failed|devops_recovery_failed"
  ```

  A database error type points at PostgreSQL (unreachable, saturated, or the
  migration of `devops_runs` not applied: `alembic current` against `alembic heads`).
- no round at all: the job **does not run**. It runs on the scheduler's leader
  only — read the jobs' agenda in **Administration › Scheduled jobs**: with no
  leader, no job runs, and the agenda says so.

### 2. `DevOpsRunOutcomeUntold` — why is the outcome refused?

```bash
docker logs lia-api-prod --since 1h 2>&1 | grep -E "devops_run_not_told|devops_run_tell_failed|devops_run_told"
```

- `devops_run_not_told`: the notification door delivered it nowhere durable — no
  message archived, no push, no channel. Check that the account that asked still
  exists and is active, and the notification lines of the same instant.
- `devops_run_tell_failed`: the telling itself broke; the line that follows
  carries the traceback.

The outcome is not lost meanwhile: open the run in **Administration ›
Operations**, in the journal (its report, its commands, what was refused and why).

### 3. `DevOpsRunStuckOpen` — why does no pass close it?

Open **Administration › Operations**, journal, « open runs ». For the oldest one:

```bash
docker logs lia-api-prod --since 2h 2>&1 | grep -E "devops_recovery_host_silent|devops_recovery_refused|devops_run_handed_over"
```

- `devops_recovery_host_silent` at every round: its host does not answer. Read
  the host's card on the same screen — it says why (unreachable, another host
  key, LIA's key refused);
- no line at all for that run: either its host is no longer declared
  (`DEVOPS_SERVERS`), or a worker still holds it. A worker that died after taking
  the run at a moment PostgreSQL could not attest leaves it held for good
  (ADR-378): this is the case an operator decides.

---

## Remediation

1. **The pass does not run** (no leader): restart the API
   (`docker restart lia-api-prod`); a worker takes the lease and the next round
   closes and tells what waited.
2. **The pass fails on the database**: restore PostgreSQL, or apply the
   migrations; the next round starts from the rows.
3. **An outcome is refused**: fix what the notification lines name, then let the
   pass tell it — it tries again at every round, and tells it once.
4. **A run is stuck open**: once its host is reachable and declared again, the
   next round closes it from the host's verdict. When the host will never
   answer for it, close the run from **Administration › Operations** (« Close
   this run »): the host is asked one last time when it can be; a run it says is
   still going is left open; a run nobody can speak for is closed without a
   result (`lost`, `abandoned`) and the person who asked is told so. The decision
   is written to the admin audit log.

« Nothing was closed: a worker still holds it, or its end cannot be attested
yet » means PostgreSQL does not attest that the run's follower is gone: it
lives, or this API worker has just started (try again in a minute), or the
attestation is switched off (`ORPHAN_WORK_RECOVERY_ENABLED=false`: no recovery
of LIA frees held work then, this one included — switch it back on). A worker
that lives but follows nothing any more is ended by restarting the API
(`docker restart lia-api-prod`): once the new workers have held their own lock
for the settle time, the pass closes the run by itself when the server had
attested its claim, and « Close this run » closes it otherwise.

Never close a run by editing `devops_runs`: the screen's decision is the one
door that judges the follower where every death is judged and asks the run's
host first.

---

## Verification

```promql
max(lia_devops_runs_untold)
max(lia_devops_oldest_open_run_seconds)
time() - max(lia_devops_recovery_last_pass_timestamp_seconds > 0)
```

The first returns to zero, the second falls back under a run's wall clock
(`DEVOPS_COMMAND_TIMEOUT`), and the third stays under the pass's interval.
