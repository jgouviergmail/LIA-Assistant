# LiaMailbox

**Severity**: warning · **Component**: lia_mailbox · **Rule**: `alerts-core.yml`

Two alerts watch LIA's own mailbox (ADR-427): `LiaMailboxSweepStalled` and
`LiaMailboxVerdictBlockUnread`. Neither exists on a deployment that does not ship the mailbox
(`LIA_MAILBOX_ENABLED=false`): the sweep's job is not registered there, and its series are
never exported.

## LiaMailboxSweepStalled

### What it means

Over the window (30 minutes in production) no tick of the sweep ended and no mailbox was
served, while the API is up. The sweep runs on the scheduler leader every
`LIA_MAILBOX_SWEEP_INTERVAL_SECONDS` (120 by default, 900 at the most); each tick is counted in
`lia_mailbox_sweep_passes_total` by how it ended:

- `completed`: it ran to its end, whatever it found;
- `off`: the capability is switched off by its operator (a decision, not a stall);
- `failed`: it broke on a defect before its end.

A tick that ends `completed` or `off`, or a mailbox served
(`lia_mailbox_sweeps_total`, whatever its outcome), keeps the alert silent. A long pass that is
still serving mailboxes is not a stall.

### Why it matters

E-mails people send LIA wait unanswered; what others send stays in the mailbox instead of
being moved to the trash; a question LIA asked by e-mail is never resumed. Nothing is lost:
the mailbox keeps the messages and the sweep reads them from its last position when it runs
again.

### Diagnose

1. Grafana, dashboard **13 — Proactive & Heartbeat**, row **LIA's own mailbox**: the ticks by
   outcome. Only `failed` rising means every pass breaks; nothing at all means the job does
   not run.
2. `failed`: the scheduler logs the job's exception, and
   `background_job_errors_total{job_name="lia_mailbox_sweep"}` counts it. A pass breaks before
   its first mailbox when the database refuses the read of the connected accounts or of the
   turns a dead worker left (`lia_mailbox_messages`, `connectors`): check that the migrations
   of the release ran (`alembic current`).
3. Nothing at all: the scheduler. Is there a leader (the log line of the leader election)? Is
   the job registered (`lia_mailbox_sweep_scheduled` at boot)? A pass blocked on a call that
   does not return keeps the next ticks skipped (APScheduler runs one at a time):
   `pg_stat_activity` for a transaction held open, the logs for the last
   `lia_mailbox_*` line and its instant.
4. One mailbox failing does not stall the sweep (`lia_mailbox_sweeps_total{outcome="failed"}`,
   `lia_mailbox_sweep_failed` in the logs): that is another reading of the same row, and not
   this alert.

### Resolve

Fix what breaks the pass (a migration that did not run, a database that refuses) or restore
the scheduler (restart the API so a leader is elected). The next tick resumes from each
mailbox's stored position: nothing has to be replayed by hand.

## LiaMailboxVerdictBlockUnread

### What it means

An e-mail naming its owner's address is the person's only when the block the provider writes
above the message at reception proves it (`domains/lia_mailbox/authorship.py`: the headers
above the first `Authentication-Results`, in the measured order). In the last hour at least
one such e-mail arrived:

- `no_google_block`: with no `Authentication-Results` header, or with the headers above it out
  of the measured order;
- `unknown_block_header`: with a header above it the provider never wrote there;
- `unreadable_stamp`: with a verdict in that block written in a way the reader does not know —
  a quote, a backslash, a comment that does not close, two DMARC verdicts.

The e-mail was recorded `discarded` with that reason, never answered, and moved to the trash:
the proof fails closed.

### Why it matters

A forged sender fails DMARC, which is another reason (`dmarc_not_pass`). So either the provider
writes its verdict another way than measured — and then the e-mails of EVERY person end this
way, all of them or a constant share of them — or a message was put in the mailbox without
passing its reception (an import, another client acting on the mailbox), or a sender wrote an
envelope made to be misread (a quoted sender holding a clause: only `unreadable_stamp`).

The share matters as much as the count. On the first real day (2026-12-24) the provider's own
quoting of two values had genuine e-mails refused as `unreadable_stamp` while the others were
answered: a signature fragment — `header.b="…"`, whenever its first characters hold a « / », one
e-mail in eight — and an envelope sender whose local part holds a « = » (`smtp.mailfrom="…"`),
which is every e-mail of a person whose provider rewrites their envelope.

### Diagnose

1. Dashboard **13**, row **LIA's own mailbox**: the arrivals by verdict and reason. Are the
   person's own (`person` / `none`) still recorded beside the unproven ones? None at all since
   the first unproven one is the changed block.
2. Open a recent message of LIA's mailbox in the provider's own interface (« Show original »)
   and compare the names of the headers above the first `Authentication-Results` with
   `_BLOCK_HEAD`, `_BLOCK_DECORATIONS` and `_BLOCK_TAIL` in
   `apps/api/src/domains/lia_mailbox/authorship.py`. Header NAMES only: never copy a message's
   values into a ticket or a log. For `unreadable_stamp`, look at the SHAPE of the two
   `Authentication-Results` values of that block — which property is quoted, where a comment
   opens — with every letter and digit masked.
3. The rows: `SELECT reason, count(*) FROM lia_mailbox_messages WHERE status = 'discarded' AND
   received_at > now() - interval '24 hours' GROUP BY 1;` (read-only).

### Resolve

A changed block is a code change, never a setting: extend the measured vocabulary in
`authorship.py` from messages read on a real mailbox, with their cases added to
`tests/unit/domains/lia_mailbox/test_authorship.py`, and release. An e-mail already set aside
is settled: its row says `discarded`, no later sweep judges it again, and the person was told
nothing (LIA never answers what it could not prove). Once the fix is deployed, tell the people
concerned to send their e-mail again; the ones set aside meanwhile are in the mailbox's trash,
for as long as the provider keeps it. Never loosen the proof to « let them through »: what it
refuses is what a forged sender looks like.
