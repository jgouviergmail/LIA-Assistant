# BackgroundJobFailing - Runbook

**Severity**: Warning
**Component**: Scheduler
**Impact**: What the job does in the background is not done, and nobody is waiting for it to notice
**SLA Impact**: No — but a reminder is not sent, a token is not renewed, a purge does not happen

---

## Alert Definition

**Alert Name**: `BackgroundJobFailing` (core tier, `alerts-core.yml` — ADR-119, amendment 2026-12-26)

Errors against runs, per `job_name`, over two windows:

| Window | Fires when | For |
|---|---|---|
| 3 hours | at least `ALERT_CORE_BACKGROUND_JOB_FAILURES_3H` errors, and at least `ALERT_CORE_BACKGROUND_JOB_FAILURE_PERCENT` % of the runs | jobs that run every minute to every hour |
| 25 hours | at least one error, and the same share | jobs that run about once a day: one failure is a day without what they do |

`for: 0m`: the windows already hold the patience. Counters: `background_job_errors_total` and
`background_job_duration_seconds_count`, filed by the job itself.

**Labels**: `severity: warning`, `component: scheduler`, `tier: core`, `job_name`

---

## Which jobs it covers

Only those that file their errors, listed in `BACKGROUND_JOBS_FILING_ERRORS`
(`apps/api/src/infrastructure/observability/metrics.py`, held to the source by
`test_background_job_series_guard.py`):

| `job_name` | Not done while it fails | Failure event in the API log |
|---|---|---|
| `reminder_notification` | reminders are not sent | `reminder_notification_failed` |
| `scheduled_action_executor` | routines do not run | `scheduled_action_executor_failed` |
| `token_refresh`, `oauth_health_check` | connectors drift towards a disconnection | `token_refresh_failed`, `oauth_health_check_failed` |
| `proactive_heartbeat`, `proactive_interest` | LIA no longer writes first | `proactive_batch_failed` |
| `lia_mailbox_sweep` | e-mails sent to LIA's own mailbox wait | none of its own: the scheduler's line « raised an exception » |
| `resident_sweep` | accounts lived in by a model do not wake | `resident_arrivals_not_read` for one account, the scheduler's line « raised an exception » for the tick |
| `currency_sync` | costs are converted at an old rate | `currency_sync_failed`, `currency_sync_failed_api_unavailable` |
| `product_analytics_rollup` | dashboard 26 stands still | `product_rollup_failed` |
| `diagnostics_self_check` | LIA no longer checks itself | `diagnostics_self_check_failed` |
| `devops_run_recovery` | operations runs stay open | `devops_run_recovery_failed` |
| `checkpoint_prune` | the history of idle conversations keeps growing in the database | `checkpoint_prune_failed` for one conversation, `checkpoint_prune_sweep_failed` for the run |
| the cleanups (conversations, memories, interests, attachments, unverified accounts) and `memory_consolidation` | data that should go stays | `…_cleanup_failed`, `conversation_cleanup_sweep_failed`, `memory_consolidation_failed` |

`checkpoint_prune`, `resident_sweep` and `conversation_cleanup` count one error per item that
failed, not per run: a single conversation or account that fails every time is enough to raise
the alert, while the others are served.

**A job outside this list files no error**, and this alert says nothing about it. A job that no
longer runs at all files none either: `ProductAggregatesStale`, `PushWakeSweepStalled`,
`RadioNewsroomStalled`, `LiaMailboxSweepStalled` and `DevOpsRecoveryStalled` watch the ones whose
silence matters.

---

## Diagnosis

```promql
# How often, and since when
sum by (job_name) (increase(background_job_errors_total[3h]))
sum by (job_name) (increase(background_job_duration_seconds_count[3h]))
```

```bash
docker logs --since 25h lia-api-prod 2>&1 | grep '<failure event>' | tail -5
```

The line carries `error_type`. The usual ones: a refused database connection, a migration not
applied, a provider that no longer answers.

Several jobs at once: the cause is common. Read `DatabaseDown`, `RedisPersistenceFailing` and
`DatabaseBoundReached` first.

---

## Resolution

Fix the cause. Then:

- reminders and routines: what is due is taken up at the next good run, one minute later. It
  arrives late, and the people concerned have not been told;
- a daily job: its next run is tomorrow. Restarting the API does not run it.

---

## Verification

The share falls as good runs enter the window. After a daily job's failure the alert may stay
until its next success: it is right to.

---

## Related

- [ProductAggregatesStale](ProductAggregatesStale.md), [PushWakeSweepStalled](PushWakeSweepStalled.md), [RadioNewsroomStalled](RadioNewsroomStalled.md), [LiaMailbox](LiaMailbox.md), [DevOpsRuns](DevOpsRuns.md)
- [OutOfTurnRunsFailing](OutOfTurnRunsFailing.md) — a feature that calls a model outside the conversation
