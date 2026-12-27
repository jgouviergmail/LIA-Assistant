# News recovery

Use the [technical contract](../technical/NEWS.md) and [ADR-402](../architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md) before intervening. The [implementation journal](../superpowers/plans/2026-12-01-news-implementation-evidence.md) records tested failure boundaries.

## Observe before changing state

Check the News dashboard in Grafana, scheduler health and structured error codes. Separate collection failures, refused admission, waiting work, unknown provider outcomes and received-but-unapplied native usage. The News receipt state is not itself proof of delivery or billing.

Inspect identifiers, owner scope, timestamps, state, fencing token and financial amounts. Do not copy encrypted content, URL credentials, article text, topics or model output into incident logs. Verify that a target database/container belongs to the intended environment before running any mutation.

## Recovery paths

| Observation | Supported response |
|---|---|
| A source fails, times out or returns malformed data | Keep its last usable record. Inspect the error code and source policy; let bounded backoff apply. An unsupported site needs a supported source, not a security bypass. |
| Work was reserved but certainly never dispatched | The existing admission/claim recovery can release or reclaim it under its owner token. Never blindly reset every running job. |
| A call stays `dispatched` after its worker died (a restart, a deploy, an out-of-memory kill) | Nothing to do: every dispatch declares `dispatch_deadline_at` (the request's own time, then the settlement margin) and the work pass closes it at that instant — the call `unknown`, its job `uncertain` (`news_lost_dispatch_closed` in the logs). Until then the account's other work waits and the call holds one place of the instance's concurrency. A call that stays dispatched past its deadline means the work pass is not running: check the scheduler leader. |
| A call was dispatched and its outcome is unknown | Keep the financial hold and immutable identity. Never change it to queued/reserved. Resolve from a trustworthy provider/native receipt, or use the UI's explicit replacement path with its extra-cost acknowledgement. The account's other work, and the same automatic function on other articles, are served meanwhile. |
| An article whose words are already in the reader's language stays « being prepared » | The titles' pass examines `NEWS_METADATA_SCAN_ARTICLES` articles per account and per sweep, and shows the ones that need no model whatever the paid queue's state. Check that the account's sweep runs (`news_preferences.last_translation_attempt_at`) and count the articles without a `news_translations` row. |
| A paid answer was refused by the evidence rules | `news_paid_answer_unusable` carries the refusing rule's code (`refusal`), never a word. The person may ask again once the cost is settled. |
| A translation came back whole and is not shown | It was left in another language than the reader's, the one verdict that refuses at publication: `news_translation_judged` carries the counts it was rendered on (`figure_doubts`, `foreign`, `quoted`, `untranslated_share`) and the refusing rule's code, `news_translation_unpublished` any other refused assembly. A refused title is offered again by the automatic pass; its answer stays with its job (`news_jobs.results_encrypted`) until the job is cleaned, so it can be read again without a new call. |
| A title or a passage reads « Figure to check » | Expected: a figure of its translation could not be found in the publisher's text, and the article's page shows that text. Nothing to repair; many signs at once on one source point at a way of writing figures the rule does not read (`translation/figures.py`), to measure on the stored words before any change. |
| Native usage was received but not applied | Run the existing native batch reconciliation. The usage batch identity makes replay idempotent; do not make a new provider request. |
| Usage applied before the worker crashed | Resume the canonical job through its existing receipt. Publication can recover without a second invoice or model request. |
| Translation publication is pending | Recovery checks current owner, language, revision, subscription/visibility and consent before publishing. Revoked evidence stays unavailable. |
| Retention has removed a job | An absent result is expected past its horizon. Native billing remains separate. Never fabricate a replacement zero-cost record. |
| A saved article remains after source expiry | Expected: the independent copy and its paid projections remain until the person removes the copy. |

Collection switches do not disable housekeeping of existing records. Unknown outcomes have no TTL; only their content expires, while the minimal financial/idempotency facts remain. Closed receipt cleanup waits until its owning job is gone.

## Verify recovery

Use disposable PostgreSQL and Redis for rehearsals. Exercise interruption before dispatch, after dispatch, after receipt persistence, after native application and before publication. Include rollback, competing workers, stale owner tokens, account/source removal and language changes. Confirm one provider send, one native invoice, exact visible amounts and no open database transaction across a simulated network wait.

The relevant suites are under `apps/api/tests/integration/domains/news/`, particularly native receipts, job ownership, cleanup/retention, translation publication and assist jobs. Browser coverage is under `apps/web/e2e/`. Use the canonical Task gates and the exact commands in the dated journal.

The tombstone migration refuses downgrade if wordless canonical jobs still exist. Review those records and outstanding obligations first; erasing unknown debt or substituting invented source text is not a downgrade strategy. A clean migration replay is a disposable-environment proof, not authorization to migrate a personal or production database.
