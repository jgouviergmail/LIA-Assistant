# Traceability: what LIA records, and what it can prove

> **Status**: the ADR-263 programme is complete — lots 5 to 9 (the
> tamper-evident chain, the decision register, the inference parameters, the
> integrity register and the unified extraction) are all in place.
> This document states what exists today; a line it does not contain is a line
> LIA does not currently produce.
>
> **Related**: [ADR-263](../architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md),
> [ADR-260](../architecture/ADR-260-Redis-Key-Families-Scope-And-Reset-Purge.md),
> [ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
> runbooks [LedgerChainBroken](../runbooks/alerts/LedgerChainBroken.md) and
> [LedgerNotaryStalled](../runbooks/alerts/LedgerNotaryStalled.md).

---

## 1. Why this document exists

LIA is a self-hosted assistant that acts on a person's own accounts. It sends
mail, moves calendar events, edits documents, reads correspondence. Two
questions follow from that, and they are not the same question:

1. **What did it do, and what did it read?** — answered by the two transparency
   registers (`agent_effects`, `agent_treatments`), since ADR-263 lots 1 to 4.
2. **How do I know those records were not edited afterwards?** — answered, in
   part, by the chain described here.

The distinction matters because the first question has a complete answer and the
second has a *bounded* one. Overstating the second is the failure mode this
whole programme was built to avoid, so the boundaries are stated before the
capabilities.

---

## 2. What LIA is, under the AI Act

LIA's documented purpose is a general personal assistant. That description does
not establish the legal classification of every deployment. The applicable
requirements depend on the intended purpose, context of use and the roles of
the parties involved, assessed against Article 6 and the relevant annexes of the
[EU AI Act](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727).
Adapting or deploying LIA for employment, credit, education, law enforcement or
essential services requires a separate assessment; self-hosting alone does not
resolve that assessment.

Article 12 requires high-risk AI systems to allow automatic event recording over
their lifetime. LIA's registers and bounded integrity mechanisms are deliberate
technical measures for transparency, whether or not that obligation applies to
a particular deployment. An assistant that acts on someone's accounts owes that
person an account of its actions.

This document describes those implemented measures and their limits. It does
not certify compliance with Article 12, provide a legal opinion on a deployment
or claim that every regulatory requirement is satisfied. Where a capability is
not built, the document says so rather than describing an intention as a fact.

---

## 3. What is recorded today

| Recorded | Where | Since |
|---|---|---|
| Every external effect: what capability, under whose authority, with what declared policy, its outcome, its provider reference | `agent_effects` | lot 1 |
| Every capability consulted to answer: which capability, which domain, how long, whether it answered | `agent_treatments` | lot 4 |
| The sealing of both, per account | `ledger_chain` | lot 5 |
| Every TURN: who asked, through which route, in which mode, ending how — and why it stopped short — with POINTERS to the request and the answer | `agent_decisions` | lots 6, 8 |
| Every LLM CALL: model, provider, and the sampling and reasoning parameters actually SENT | `token_usage_logs` | lot 7 |
| Every GAP in the record itself: an effect with no row, consultations nobody collected, a chain break, a notary pass rolled back | `agent_integrity_events` | lot 8 |

Three properties hold across all of them:

- **Automatic.** Nothing is recorded because a caller remembered to. The gate is
  installed on the capability at registration (ADR-263 §3), and a capability
  that bypasses it fails a boot-time completeness assert.
- **Over the lifetime.** No purge job ships. Retention runs to account deletion,
  and the growth is instrumented (`lia_ledger_rows`, `lia_ledger_bytes`) so the
  day a purge becomes necessary is a measured day rather than a guess.
- **The user's own.** Both registers leave with the account archive and die with
  the account.

The administrator's chat diagnostic panel also shows a **live snapshot** of the
turn's decision, consultations and validation verdicts. It is captured before
their recording scopes close and delivered explicitly after accounting ends.
Its `settled: false` marker means that this snapshot is not proof of the segment's
database persistence; a resumed confirmation may already have an earlier segment
in the register. Persisted records remain the source for audits and exports.

### Explicit peer messages and selection assistance

An explicitly requested peer message uses the native `direct` authority policy:
the action is claimed and recorded without manufacturing a confirmation. Ambiguous
recipients still require a choice; other tools keep their own confirmation rules.
Admission returns a pending message, while delivery is settled separately from an
explicit archival result. The lease, generation checkpoint and upgrade constraints
are specified in [ADR-263](../architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md#amendment-2026-11-09--direct-peer-messages-without-fabricated-approval).

Selection assistance uses the existing out-of-turn accounting and decision door.
A generated proposal is not a completed provider action: task/event/memory forms
retain their explicit save boundary. See [the assistance contract](TOOL_ASSISTS.md).

### Native decision diagnostics have a different lifetime

An optional JEV decision made for a discussion whose debug panel is open records a bounded,
encrypted trace in Redis, filed under that discussion in the account's own namespace: the
submitted question and context preview, the provider's validated
answer, the consumer's actual choice or fallback, duration and known cost.
[JEV's diagnostic model](../../apps/api/src/infrastructure/llm/jev_debug_models.py)
owns the count and age limits. These traces support the
administrator's diagnostic panel; they are temporary and are **not** entries
in the tamper-evident `ledger_chain`. A paid native attempt is still attributed
through the normal spend accounting, including when the existing path is then
used as fallback. See the [JEV integration guide](JEV_INTEGRATION.md) for the
per-usage boundaries and activation rules.

### What the graph could not see (ADR-270, 2026-09-07)

The three properties above held for the CONVERSATION. They did not hold for
work that never entered the agent graph, and that turned out to be most of the
activity: joining `token_usage_logs` to the registers by `run_id` showed
**24/24, 22/22, 10/10** for conversational surfaces and **0 of 228** for
out-of-turn runs over fourteen days. Nothing was failing — the registers follow
the graph, and those surfaces call the model directly.

Three consequences, all closed:

- **The record now covers out-of-turn work.** `track_proactive_tokens`, the
  single funnel all thirteen of those sites use, files the turn's row under the
  very `run_id` the cost was filed under.
- **The authorship is declared, never guessed.** A briefing answers a REQUEST
  (nothing schedules it), a reminder is the person's own deferred instruction,
  and only a runner sweep is LIA's own initiative. The parameter has no
  default, because one default would have filed all three identically.
- **Account-less spend has a ledger too.** Self-diagnosis and catalogue
  translations run for no account, so per-account counters must stay untouched;
  they now reach `instance_daily_budget`, which is what a deployment ceiling
  reads. Measured before the fix: 84 personality translations recorded nowhere
  at all, while the ledger held 5 976 rows from 17 other surfaces over the same
  window.

And the list is the guard (ADR-263 amendment, 2026-09-27). The same join, run
again three weeks later, found out-of-turn runs the funnel never saw — 47 radio
sessions, 5 article translations and 84 journal consolidations, each under its
OWN accounting — a reflection billed twice, and a heartbeat's decision filed
apart from what it read. Every module that opens an accounting of its own now
DECLARES who files its run in the decision register, or why that run is no turn
(`agents/effects/decision_filers.py`); `test_decision_filers_guard` walks the code,
so a new accounting cannot ship without answering. A one-shot act that two
parties may close is written once (`record_decision_once`), and a sweep that
spent then failed is billed and filed `failed`. Two acts the person makes by a
click with no model in them — sharing a generated image with a connection,
sending a file or an answer by e-mail — are actions in `agent_effects` (source
`user`, policy `confirm`), through a seam the register installs at import. A click
on the Tools that asks LIA for a proposal (ADR-372) has no effect to file: its read
is a consultation on the `tool_assist` surface, its run a decision, its spend on
the account.

The register's own limit is unchanged and still stated: it records what a
capability was ASKED to do and what came back, never the words of the request.

### The private workspaces and the inbox analysis

Five features call a model outside the conversation graph. Each files its runs
and its reads through the doors above; none performs an action of LIA's, so
none writes an action row, and what the person does there by hand writes
nothing ([ADR-369](../architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md), D5).

| Feature | Decision (`agent_decisions`) | Consultations (`agent_treatments`) | Authorship |
|---|---|---|---|
| Focus coach | One per call that was SENT, route `focus_coach` | `focus:ticket`: the selected ticket read for the model | `user` |
| Theatre, written | One per call that was sent, route the slot that answered (`theatre_actor`, `theatre_feedback`, `theatre_research`) | `training:ticket`; `training:brave` or `training:searxng` for an explicit search | `user` |
| Theatre, voice | One per connection, filed when the person closes it, route `theatre_live`, lasting the connected time it measured | `training:ticket`, read for the voice at the opening, under the connection's run | `user` |
| Language Quarter, written | One per call that was sent, route `language_partner` or `language_coach` | None: the workspace admits no source of the person | `user` |
| Language Quarter, voice | One per connection, filed at its close, route `language_live` | None | `user` |
| Writing assist | One per request that started, route `writing_assist` | `writing:document`; `writing:knowledge` when a space was searched; the search provider that was asked | `user` |
| Inbox analysis | One per run that opened something, route `mail_analysis` | `mail_analysis:mail` and what a brief read around it (address book, calendar, tasks, reminders, the sender's overview) | `scheduled` |

Three rules hold across the seven rows, each proven by a test of the feature:

- **A voice connection is filed although the platform bills nothing for it.**
  It runs on the person's own Live key, so no accounting names its run; it is a
  run LIA set up all the same, and it is filed like an ordinary Live session,
  with no archive, card or learning (`training/decision.file_live_decision`). A
  connection whose credential was never issued files nothing. The row states
  what the connection MEASURED: it lasts the connected time its repetition
  shows, even when the close comes days after a lost transport, and reads
  `answered` only when some was measured. Like an ordinary Live session it is
  filed at its explicit end: one the person never closes is filed when they do,
  and the workspace asks for that close before any new voice connection.
- **Only what was opened is a consultation.** A selected ticket that can no
  longer be read is filed as failed; a manual preview, an address book its cache
  served, an account with no knowledge space, a request with nothing to search
  for and a web search refused before any provider was asked file nothing.
- **A read of the mailbox that opened no new mail files nothing**, and neither
  does one the mailbox refused: the refusal is said on the panel, by its code.

What LIA's OWN context reads of these workspaces is filed by the surface that
reads it: the week of Focus sessions and Theatre rehearsals (`briefing:focus`,
`heartbeat:theatre`, `phone_call:focus`, `discussion:theatre`…), under that
surface's authorship — `proactive` for a sweep or a discussion LIA opens, so
those reads are the ones shown under « LIA's own initiative ». A workspace
switched off — by the deployment, or by the operator's switch its own reader
asks at call time — is opened by none of them and filed by none
(`shared/consultation_surfaces.SourceNotOpened` for a surface that plans its
reads ahead). Nothing of the Language Quarter or of a writing document is read
by any surface.

### What is deliberately NOT recorded

A consultation records the **capability**, never the request. "Consulted your
e-mails" is a record; "searched your e-mails for *Marie*" would be a second
copy of the very data the register exists to make accountable. The same rule
governs the chain (digests and identifiers, never content) and the decision
register (a route, a count, timings and two pointers).

The pointers are the deliberate answer to "the input data of the request": the
words stay in the one place that already holds them and is already purged with
the account. A copy here would double both the storage and the exposure, and
would let the register outlive a deletion the user asked for.

---

## 4. What the chain proves

Each account has its own chain. Each entry carries the SHA-256 digest of an
explicit column allowlist of one register row, bound to the previous entry's
hash. Verification walks the chain and, in deep mode, re-digests every row it
covers.

| Alteration | Detected | How |
|---|---|---|
| A register row rewritten | ✅ | its digest no longer matches (`payload`) |
| A register row deleted | ✅ | its digest cannot be recomputed (`payload`) |
| A chain entry rewritten | ✅ | its own hash no longer matches (`entry_hash`) |
| A chain entry deleted | ✅ | the sequence has a gap (`sequence`) — and this one is noticed **continuously**, by the notary itself, for the price of one index-only scan |
| The chain re-rooted at a later point | ✅ | the first entry must carry no predecessor, and only the first (`sequence` / `prev_hash`) |

Anyone can check: a user through *Registres → Vérifier l'intégrité*, an
administrator through `/admin/effects/chain/verify` over one, several or every
account.

---

## 5. What the chain does NOT prove

Four limits, each of them real. They are stated here because a proof oversold is
a proof that fails in front of the person it was built for.

**It does not prove a row was true when written.** The chain proves that a row
has not changed since it was sealed. Whether the application recorded the truth
in the first place is a different property, held up by the gate's own guards and
tests — not by cryptography.

**It does not cover the window.** Sealing is asynchronous, on a measurement:
6,0 ms per row synchronously against 0,21 ms for the write itself, ×28 on the
user's critical path. A row created at T is sealed at T+δ, and a rewrite inside δ
leaves no trace. δ is published (`lia_ledger_chain_lag_seconds`), alerted
(`LedgerNotaryStalled`), and every surface names how many rows are unsealed
rather than letting « verified » imply « all of it ».

**It does not stop a complete rewrite by someone with database credentials.**
An operator able to rewrite a row, its entry, and every entry after it produces a
chain that verifies. The defence is external: the head fingerprint shown to the
user after a clean verification and carried in their account archive. Comparing
a fingerprint noted last month against the chain today detects exactly that
attack — and it works because the copy lives outside the system being checked.

**It does not survive account deletion, and that is the design.** Deleting an
account removes its complete chain. A global chain would keep an unfixable hole
at every erasure; per account, inalterability and the right to erasure coexist
instead of trading off.

---

## 5 bis. One record does NOT die with the account

The three registers, the chain and the integrity events are purged when an
account is deleted. **`token_usage_logs` is not**: it is classified
`BILLING_RETAINED`, kept for dispute resolution, and lot 7 added the inference
parameters to it rather than duplicating it into a fourth register.

Stated here rather than left to be discovered. The row holds no name, no
content and no request — a model, a provider, sampling values, token counts
(the prompt-cache writes by lifetime among them, ADR-362), a digest — and
its account reference was already retained before lot 7. But a reader entitled
to know what survives an erasure must not have to infer it from a data map.

---

## 6. Article 12 mapped to what exists

| Article 12 expects | LIA today | Lot |
|---|---|---|
| Automatic recording of events over the lifetime | Both registers, gate-enforced, no purge | 1, 4 |
| Recording of the period of each use | `claimed_at` / `closed_at`, `occurred_at` | 1, 4 |
| Identification of the natural persons involved in verification | The HITL confirmation is recorded as the effect's `approval_kind` / `approval_ref` | 1 |
| The reference database or input data used | Consultations name the capability and its domain | 4 |
| Integrity of the records themselves | Per-account hash chain, user- and admin-verifiable | 5 |
| The input data of the request | Pointed at, never copied: `request_message_id` / `response_message_id`, `SET NULL` so a deleted conversation leaves a tombstone | 6 |
| The parameters of the inference | Read from what was SENT (`invocation_params`), normalised to one vocabulary — four spellings of the output cap, four shapes of reasoning, Ollama's native client publishing its own (`ChatOllamaTraced`, ADR-267) — plus a digest of everything else allowlisted | 7 |
| Situations presenting a risk, and their handling | Refusals and failures were already recorded (lots 1, 4, 6); the four remaining gaps are `stop_reason` and `agent_integrity_events` | 8 |
| A single machine-readable extraction | `/admin/effects/export/article12` for an operator, `/effects/export/article12` for the account holder — five records, one file, one `lia_record` per line | 9 |

---

## 6 bis. Reading an extraction, and reading a chart

**No extraction is capped** (ADR-273). Every one of the five returns every row
its filters match, for the account holder and for the operator alike.

There used to be a ceiling, and it was measured rather than guessed: production
runs on a Raspberry Pi 5, where a five-record, 5000-row extraction peaked at
33,9 MB and took 939 ms to serialise, against 6,6 MB and 201 ms at 1000. The
constraint was real — the whole document was assembled in memory — but it was
applied to the wrong variable. **What was scarce was memory; what was bounded
was the truth.** A person exercising a portability right received a sample of
their own record, and it said so, which repairs nothing.

The rows are now streamed through a server-side cursor, so what a download
holds is one partition (`EFFECT_EXPORT_BATCH_ROWS`, default 1000) rather than a
register — and the download is compressed on the way out when the client can
decompress, which is what makes a complete file usable over a domestic uplink.
Three properties make the result readable:

- the **count is exact**, counted by an aggregate over the same statement the
  body streams. It is published before the first row, because a streamed file
  cannot revise its own first line;
- the **period is closed** at the instant the file is generated when the caller
  named no upper bound, so the count and the body describe the same set — and
  that bound is named in the header rather than applied in silence;
- **completeness is claimed**, per source, in the header and in
  `X-Register-Truncated`. Dropping those keys would have been tidier and worse:
  a reader would then tell a complete file from a partial one by the ABSENCE of
  a warning.

The ordering lesson outlived the ceiling that taught it. It was missing once,
and PostgreSQL returned the oldest rows: an export read on 2026-09-05 covered
January to March and named models the instance no longer configured. Nothing
was fabricated and nothing was checkable. A register is read forward, in one
place (`infrastructure/database/export_stream.py`, one helper for all five).

**A model change stays visible.** Every LLM row stores the model actually used,
so the record keeps what was current at the time. Nothing resolves a model name
at read time — that would silently rewrite the past on every reconfiguration.

**The unified extraction is the account holder's too.** The operator's route
names accounts; the reader's declares **no account parameter at all**, so its
scope is the session rather than a default a query string could override — the
same shape as `/effects/statistics` and `/effects/export`. Both call one
composition and one set of reads (`technical_reads.py`, extracted from the
admin router the day the second surface appeared): a sixth record joins both
files at once, and neither audience can end up seeing a record the other does
not.

It is also the same CONTRACT, not a reader's variant — same columns, same
exclusions, same pseudonymisation, the caller's own identifier included. That
is what makes the file safe to attach to a portability request or a complaint
without editing it first, and it takes no new privacy decision: a second
contract for the same rows would be a second place for a column to slip from
« forbidden » to « exported ».

**The charts are the same records, aggregated server-side.** Nothing is counted
in the browser: a client that downloaded rows to count them would fetch the
content the registers exist to keep in one place, and would disagree with the
export. Each series carries the **exact total** of the whole filtered set beside
its bars, including whatever the top-N folded into `other`, so a reader can check
that they add up. Labels come from bounded vocabularies — a consultation reads as
its domain, and a graph step collapses `sub-agent: <title>` and
`MCP Iterative: <server>` to one word, because those two carry user-authored text
and third-party server names.

**The model reads them too** (ADR-318). Asked « what did you do for me this
week », LIA used to answer from nothing it could check. `get_my_activity_tool`
reads the two registers — effects and consultations — in one session and four
statements (`effects/activity.py`): the newest actions under
`EFFECT_ACTIVITY_MAX_ACTIONS`, their EXACT total, the exact count per outcome, and
the exact count of consultations per domain, under the tabs' own authorship
filter so the tool and the screen cannot disagree. An action is worded in the
person's language from the label the register recorded, never re-derived. The
other three records are not read, and neither is the proactive timeline of
`domains/activity`.

---

## 7. Operating it

The subsystem is **off by default** (`LEDGER_CHAIN_ENABLED=false`), like every
ADR-260/261/262 addition: the registers are complete and readable without it,
and an instance must be able to run the transparency it already has without also
running a notary.

```bash
LEDGER_CHAIN_ENABLED=true
LEDGER_CHAIN_INTERVAL_SECONDS=60      # also the width of the unsealed window
LEDGER_CHAIN_ACCOUNTS_PER_PASS=50
LEDGER_CHAIN_ROWS_PER_ACCOUNT=500     # measured: 500 rows seal in 41 ms
LEDGER_CHAIN_VERIFY_PAGE=1000
```

Turning it on seals retroactively: every existing register row is pending, so the
first passes chain the whole history. That is honest but weaker than it looks — a
retroactively sealed row attests to its state at chain opening, not at creation.
The genesis entry of every chain therefore records how many rows predated it, so
a reader can tell the two apart rather than assume.

**What to watch**: `lia_ledger_chain_breaks_total` (any value above zero is a
security event — runbook `LedgerChainBroken`) and `lia_ledger_chain_lag_seconds`
(the window — runbook `LedgerNotaryStalled`). Dashboard 28, section *Scellement
des journaux*.

---

## 8. Where the code is

| Concern | Module |
|---|---|
| Canonical encoding and digest (frozen test vectors) | `domains/agents/effects/chain_digest.py` |
| What each stage covers, column by column | `domains/agents/effects/chain_spec.py` |
| The link, and the walk that decides a chain holds (pure) | `domains/agents/effects/chain_link.py` |
| Pending sets, appends, markers | `domains/agents/effects/chain_repository.py` |
| One notary pass | `domains/agents/effects/notary.py` |
| Verification against the database | `domains/agents/effects/chain_verify.py` |
| The two endpoints | `domains/agents/effects/chain_router.py` |
| The reader's own export, three formats | `domains/agents/effects/export_router.py` |
| The turn's live record and its verdict | `domains/agents/effects/decisions.py` |
| Writing one row per turn, exactly once | `domains/agents/effects/decision_recorder.py` |
| The upsert that merges a resumed turn | `domains/agents/effects/decision_repository.py` |
| The scheduled pass | `infrastructure/startup/scheduler_ledger.py` |
| The whole register, streamed, shared by five reads | `infrastructure/database/export_stream.py` |
| Serving a document too large to hold in memory | `core/streaming_download.py` |
| The parameters actually sent to a model | `infrastructure/llm/inference_params.py` |
| Gaps in the record itself | `domains/agents/effects/integrity.py` |
| The five records as one file | `domains/agents/effects/article12_export.py` |
| Reading the five registers, shared by both surfaces | `domains/agents/effects/technical_reads.py` |
| The series, aggregated in SQL | `domains/agents/effects/statistics.py` |
| The period as the model asks for it (ADR-318) | `domains/agents/effects/activity.py` |
| A rehearsal's written calls and voice connections | `domains/training/decision.py` |
| The user's card | `apps/web/src/components/effects/ChainSealCard.tsx` |
| The administrator's sweep | `apps/web/src/components/settings/AdminChainVerification.tsx` |
| The charts, one component for both audiences | `apps/web/src/components/effects/RegisterCharts.tsx` |
