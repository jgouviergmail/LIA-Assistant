# ADR-263 — Execution authority chain and effect register

**Date**: 2026-09-04
**Status**: Accepted
**Context**: LIA could already decide well and act well. What it could not do
was let anyone check, afterwards, *what it actually did* — without taking the
executor's word for it. Three measurements made that concrete on 2026-09-03:
thirteen native tools that modify, delete or communicate ran with **no
confirmation gate in either execution mode**, and nothing said whether that was
a decision or an omission; a confirmed draft could be **executed twice** (the
response node executed at one point and cleaned up at another, and the router
never purged the key); and the sub-agent, documented read-only, was enforced by
a **hand-written list of 17 names** that four mutating tools were not on. Each
of those is a different symptom of the same absence: nothing in the system
stated *what a capability owes the user before it acts*, and nothing recorded
*what it then did*.

## Decision

### 1. A capability DECLARES what it owes the user

`mutation_policy` on every native tool manifest, six values:
`read | draft | confirm | reversible | artefact | sandboxed`. The last three
carry a written reason. `assert_mutation_policy_completeness` refuses the boot
on an omission (ADR-085 idiom).

Two rules, both paid for by a measurement:

- **Only the `search` category is exempt** from declaring. `readonly` is the
  *fallback* of `infer_tool_category`, and that is where the dangerous tools
  sit — `claude_server_act_tool` (`claude_server_task_tool` until ADR-408), `run_python_tool`,
  `delegate_to_sub_agent_tool` are all declared read-only deliberately. Exempting
  "read-only" would have exempted exactly them.
- **`permissions.hitl_required` answers a different question.** It says whether
  ReAct pauses, which a tool may earn for its COST rather than its EFFECT
  (`delegate_to_sub_agent_tool` opens a read-only research loop and changes
  nothing). Deriving the policy from that flag would have made it unusable.

A third-party MCP tool never declares: its policy is **derived** from the
server's own annotations and is never looser than they are.

### 2. An effect is CLAIMED before it happens and CLOSED from its result

`agent_effects`: one row per effect, `(thread_id, idempotency_key)` unique. The
claim commits in **its own transaction** — an email is not transactional, and a
claim rolled back after the mail left is the dual-write hole this exists to
close. A terminal status is written only from an **explicit** result; absence of
an exception is not proof of delivery. The tool result is kept **encrypted** so
a resume can be served instead of re-executed, and the label is stored as
`{i18n_key, values}` so the register reads in the reader's language rather than
the writer's.

### 3. The gate is installed on the CAPABILITY, not asked of its callers

`gated()` wraps the coroutine at REGISTRATION; `gated_executor()` wraps each
draft executor. A gate a caller must remember to invoke is a gate that will be
forgotten: three call sites reach a tool today through two different APIs.
`assert_effect_gate_completeness` checks the property at boot, and earned its
keep the day it was written by finding a second registration path through which
114 of 122 tools entered the registry ungated.

The MCP adapters gate **themselves**, inside `_arun`: their `coroutine` is a
read-only property (assigning to it broke every registration), and they are
reached through three doors — `.coroutine(...)`, `ainvoke` → `_arun`, and
`_MCPReActWrapper._inner._arun(...)`. A gate on one door is not a gate.

### 4. An unconfirmed effect ASKS instead of failing

The pipeline confirms nothing before execution, so a `confirm` tool refused
there would be a capability lost, not safety gained. The gate hands the call
back as a **draft** (`DraftType.TOOL_CALL`) — the one shape both execution
modes already confirm — so the card, the queueing, the batch handling and the
resume all come for free. An **unattended** run (a scheduled action) is refused
instead: a draft nobody can confirm is a promise nobody keeps.

### 5. What the register does NOT cover

The register records what a **capability** did in a turn: a tool call, or a
confirmed draft executing. It is not a log of every database write. Measured
2026-09-04, the only writes to the outside world outside that scope are the
push relay and the security e-mails of `auth` — infrastructure, not actions
taken on the user's behalf. Saying so here is part of the contract: a register
that over-promises is worse than one with stated limits.

### 6. The proof is READ, never inferred

Everything downstream reads the register rather than reconstructing it: the
"Actions performed" block under a bubble, the debug panel section, the user's
action journal, the account export, the admin surfaces. One reader
(`readable_label`) shapes a row for all of them, so they cannot describe the
same effect differently. Nothing writes: correcting a row is a reviewed
database operation, because an executor able to edit its own record defeats the
point of keeping one.

**Amendment 2026-11-16 — capture the debug snapshot before closing its scopes.**
The decision, consultation and verdict collectors are read while they are active
(`capture_registers_debug`), after the answer has been archived. Their detached
snapshot is passed explicitly to `deferred_debug_chunks` after accounting closes;
the delayed emission never re-reads an expired context. `settled: false` says the
snapshot does not prove persistence of this segment. A resumed HITL turn may
already have a stored earlier segment, which cannot describe the current work.
Capture remains best-effort and limited to readers allowed to see the panel.
Proof: `test_register_debug_delivery.py` (real stream lifecycle, disabled access,
capture failure and early closure) and `test_debug_registers.py` (snapshot isolation).

### 7. Two registers, two audiences

- **Readable** — the user's own record. Leaves with the account export,
  rendered in the reader's language, and dies with the account (CASCADE).
  Across accounts an administrator sees it **masked**; every unmasking writes
  an `AdminAuditLog` entry.
- **Technical** — pseudonymised BY CONSTRUCTION for analysis: an explicit
  column ALLOWLIST (a column added tomorrow is absent until someone decides
  otherwise), identifiers replaced by HMAC handles keyed by the instance
  secret, and the two content columns never exported at all. A guard fails the
  build if any model column is neither exported nor explicitly forbidden.

### 8. Two registers, because they count different things (lot 4)

The register above answers *what did the assistant DO*. The question a person
actually asks first is *what did it LOOK AT* — and the gate already saw every
one of those calls, since a read is exactly what it lets pass through.

Owner arbitration, 2026-09-04: **two distinct lists, never one list with a
filter**. `agent_effects` takes one row per ACTION, `agent_treatments` one row
per CONSULTATION; a busy turn consults dozens of capabilities and acts on none,
so merging them would drown the four lines that matter under four hundred that
do not, and would let a reader add two totals that count different things.

Four properties make the second register affordable and honest:

- **Observing stays free.** An action is CLAIMED before it happens, in its own
  committed transaction, because an effect not recorded beforehand can never be
  proven afterwards. A consultation is merely OBSERVED: the turn's parent
  publishes a **live list**, the gate appends to it, and ONE batch is written at
  the end. The measured property that makes the gate acceptable on the hot path
  — 0.64 µs and zero database session on a read — survives intact.
- **The collector is a LIST, not a `ContextVar.set()`.** A `set` made inside a
  child task does not propagate to its parent, so a collector built that way
  would work in ReAct (sequential awaits) and silently lose the pipeline
  (`asyncio.gather`) — a register that lies by omission, on one execution mode
  only. Proven on a real compiled `StateGraph`, with a fan-out node and a
  sequential node, plus a failing turn and a cancelled one.
- **A turn that stops mid-flight closes its books.** The recorder is an
  `async with` beside the token tracker, so `__aexit__` runs on the normal path,
  on an exception and on a cancellation. The flush is shielded, for a narrower
  reason than the obvious one: measured, a SINGLE cancellation still writes;
  a cancellation **re-delivered during cleanup** (a container stopping — the
  ordinary case on a Raspberry Pi) loses the write without a shield.
- **A consultation records the capability, never the call.** No label, no
  arguments, no result — « searched Marie's emails » would reveal a search
  nobody asked to have recorded, where « sent an email to Marie » records an act
  the user requested. Which is also why an administrator's readable extraction
  masks the ACTION register and does not mask this one: there is nothing to
  mask, and pretending otherwise would cost an operator information for no
  privacy gained.

**The wording is the DOMAIN, not the tool.** Measured before deciding: the ⚙
trace's `execution.steps` covers 81 of the 119 registered tools, in a progress
style (« Activating Hue scene... »), leaving 38 showing a raw technical name and
costing six new strings for every tool ever added. `DOMAIN_REGISTRY` is already
the single source of truth for the vocabulary — 31 nouns cover everything,
forever, and the tool name is shown beside them, so the technical half is
present without being the half a person reads first. A boot guard
(`assert_treatment_domain_completeness`) refuses to start on a capability no
reader could name.

**Retention is measured, not guessed.** Owner arbitration: keep everything, delete
it with the account (CASCADE, as for the actions), and build a purge only if a
measurement asks for one. So no purge job ships; the growth is instrumented
instead — `lia_ledger_rows` (an ESTIMATE from `pg_class.reltuples`, because a
`COUNT(*)` every sync would scan the largest table in the schema) and
`lia_ledger_bytes` (`pg_total_relation_size`, indexes included), two panels, one
threshold alert per table and a runbook that says explicitly that the purge is
not built and how to decide to build it. Roughly 250 bytes a row: ~9 MB a year
at a hundred calls a day, ~45 MB at five hundred.

### 9. Four extractions, one engine (lot 4)

The registers exist to be taken out of the application, so the four extractions
the programme owes are served by ONE renderer per format, driven by a
`RegisterSpec` — two implementations would drift, and a register whose exports
disagree with each other is evidence of nothing.

| Who | What | Where |
|---|---|---|
| a user | their own register, readable | `GET /effects/export?register=…&format=markdown\|csv` |
| a user | both registers, in the account archive | `account_export` (one markdown file each) |
| an administrator | one, several or ALL accounts over a period, readable | `GET /admin/effects/export/readable` (masked; unmasking is audited) |
| an administrator | the same scope, technical | `GET /admin/effects/export` (JSON Lines, pseudonymised) |

Three properties the documents must have, each one a way an export could have
been quietly wrong: the **reader's clock** (an action stamped 23:40 UTC happened
the next day in Auckland, so day headers are cut in the reader's own display
timezone), the **reader's language** (resolved at export time from the stored
key), and a **published cap** (`X-Register-Truncated`, so a register cut at the
ceiling says so instead of looking complete). A CSV cell that would be read as a
formula is neutralised with a leading apostrophe rather than dropped: an export
carries what was recorded, not a cleaned-up version of it.

### 10. What using it found (lot 4, second pass)

The register went into the owner's hands and answered a question nobody had
asked it: *"I asked for my three latest emails and it shows five email
consultations."* It was right — measured on the dev instance, one ReAct turn
made five model calls, each followed by one `get_emails_tool` call, over eight
seconds, with five different durations. **That is the register working**: a
loop's real cost had been invisible until something recorded it.

Five defects came out of that first contact, and each is a rule rather than a
patch:

- **A gauge that contradicts itself is a false statement.** `lia_ledger_rows`
  read 0 while `lia_ledger_bytes` read 73 728, because `pg_class.reltuples` is
  `-1` until the first `ANALYZE`. An estimate is acceptable; an estimate that
  reads ZERO on a table holding rows is not an approximation. A non-positive
  estimate is now replaced by an exact `COUNT(*)` — self-balancing, since a
  table large enough for the scan to cost anything has long since been
  analysed.
- **The register had no counter at all.** Dashboard 28 could say what the two
  tables cost on disk and nothing about what the assistant looks at.
  `lia_treatments_total{domain, outcome, execution_mode}` is counted from what
  was **persisted**, never from what was collected — a failed flush leaves it
  untouched and raises `lia_effect_ledger_failures_total{operation=
  "treatments_flush"}` instead. Four panels, including consultations by
  execution mode, which is where the "five for three" question is answered.
- **The technical export served one register out of two.** It is now
  spec-driven: one renderer, two column contracts, and the PII guard applied to
  BOTH — a guard covering only the original would have left the newcomer's
  columns unclassified.
- **The technical export's header named the accounts in clear.** A file whose
  whole promise is "pseudonymised by construction" listed, on its first line,
  exactly the accounts it covered. Identifiers among the stated filters are now
  pseudonymised with the same key as the rows. The same header also described
  the ACTION columns whatever the file held; it describes its own register now.
- **A filter a register cannot honour is REPORTED, never dropped.** The
  consultation register has no status, policy or approval; a request naming one
  comes back in `filters.ignored_filters`, so an unfiltered file never reads as
  a filtered one.

Two UI decisions came from the same contact. Consecutive identical
consultations FOLD into one line carrying `×N` and the summed duration — five
identical rows is a log, one row saying five is a register — and the fold never
crosses a day, an outcome or a capability, so nothing hides inside it while the
exact server-side total above the list stays untouched. And both journals cut
their rows into **day sections** with real headings, so the outline is
navigable rather than an undifferentiated run.

Finally, the administrator's extraction — readable and technical, one account,
several or all, over a period — got the screen it never had
(`AdminRegistersSection`). It existed as an API from the first day and nothing
in the interface reached it, which is the same as absent for everyone but a
curl user.

### 11. Two neighbours the register's scrutiny uncovered

Neither belongs to the ledger; both were found while answering "did lot 4
regress the calendar?" — verified factually: it did not (`git status` clean on
those files, last change v1.31.1, and this lot's only calendar edits are
additive `mutation_policy` declarations). Recorded here because they were fixed
in the same pass.

**`find_availability_tool` read the wrong calendar.** Both its paths asked for
`primary` unconditionally — the freeBusy fast path by omitting `calendar_ids`,
the projection fallback by passing `calendar_id="primary"` literally. A user
whose agenda lives in a named calendar was therefore reported FREE while
booked: the 2026-07-30 defect `owner_defaults.py` documents, closed there for a
PEER's calendar and never wired for the account's own. It now resolves the
owner's default, degrading to `primary` — deliberately unlike the WRITE paths,
because creating an event in the wrong calendar is a mistake in the world while
reading availability from `primary` is a fallback the resolver already states.

Every other calendar reader already resolved it (`get_events_tool`,
`search_events_tool`, `get_event_details_tool`, the briefing fetcher), and the
whole TASKS family does too (`_resolve_default_task_list` on every tool that
touches a list). This was the last reader that did not.

**Four `*DirectTool` classes were dead, and passively dangerous.**
`CreateEventDirectTool`, `CreateTaskDirectTool`, `UpdateTaskDirectTool` and
`DeleteTaskDirectTool` (206 lines) each called their client WITHOUT a calendar
or task-list id — so anyone wiring one back would have reintroduced the very
defect above. Their comments claimed "for HITL callback" and "for draft
execution", which the code contradicts: those callbacks are `execute_*_draft`,
which resolve the owner's default and never touched these classes.

Deleted after five independent proofs, not after reading the code twice:

| Proof | Result |
|---|---|
| instantiations in the whole source (`ClassName()`) | 0 |
| references outside their own definition and `__all__`, repo-wide | 0 |
| test references | 0 |
| what the registry collector registers | `isinstance(attr, BaseTool)` — INSTANCES, never classes |
| tools registered by the running instance, before and after | **128 → 128** |

The last row is the one that settles it: removing them changed nothing at
runtime, which is what "dead" means. Ruff then found two imports only they
used, and the size ratchet lowered two caps (1202→1152, 1045→941 SLOC) — a
deletion that shrinks a frozen file is exactly what the ratchet is for.

### 12. A register nobody can verify is a register you must believe (lot 5)

The two registers are complete and readable. Neither property survives the
question a regulator, an auditor or a suspicious user eventually asks: *how do I
know these rows were not edited afterwards?* Until lot 5, the honest answer was
"you don't" — the application could rewrite any row, and nothing would say so.

**Each account gets its own hash chain.** `ledger_chain` holds one row per
notarised stage: the digest of an explicit column allowlist, bound to the
previous entry's hash. Altering a register row breaks its entry's digest;
altering the entry breaks every entry after it; deleting either leaves a gap the
sequence exposes.

Four decisions, each paid for by a measurement rather than a preference.

**Per ACCOUNT, not per instance.** This is the decision the whole design turns
on. A global chain and the right to erasure are incompatible: deleting an
account would punch a permanent, unfixable hole in a chain everyone else's proof
depends on. Per account, deleting an account removes a COMPLETE chain (FK
`ON DELETE CASCADE`) and leaves nobody else's proof weaker. Inalterability and
erasure stop being a trade-off.

**Asynchronous, and the window is published.** Sealing inside the write path
costs 6,0 ms per row against 0,21 ms for the write itself — ×28 on the user's
critical path, for a property nobody reads in that moment. A background notary
pays the same cost out of band. The price is a window: a row created at T is
sealed at T+δ, and a rewrite inside δ leaves no trace. That is stated rather
than hidden — δ is a setting, it is measured
(`lia_ledger_chain_lag_seconds`), it is alerted (`LedgerNotaryStalled`), and
every surface names how many rows are not sealed yet instead of letting
"verified" imply "all of it".

**Two stages for an action, one for a consultation.** A ledger row is MUTATED:
`claim` inserts it and `close` updates it. One digest taken at claim time would
turn every legitimate close into a tampering alarm. `EFFECT_CLAIMED` covers only
columns that never change; `EFFECT_SETTLED` covers the outcome. A consultation
is written once, so one stage covers all of it. An integration test pins that a
normal lifecycle verifies clean — without it, the whole mechanism would be a
false-positive generator, and an audit device whose alarms are routinely
dismissed is worse than none.

**Found by the pending set, not by a join.** Measured on 50 000 rows: joining
against the chain costs 9,93 ms per tick and grows with the register;
`WHERE notarised_at IS NULL` on a partial index costs 0,64 ms and grows with the
PENDING set alone. And unlike a timestamp watermark, a NULL marker has no
late-commit blind spot — simulated: a row whose transaction committed after the
notary passed was picked up on the next tick, with nothing left behind. A false
negative is exactly the failure an audit device must not have.

**What it does NOT prove, said plainly.** The chain proves that rows have not
changed since they were sealed. It does not prove they were TRUE when written —
nothing can — and it does not cover the window. An operator with database
credentials who rewrites a row *and* its entry *and* every entry after it
produces a chain that verifies; the defence against that is the head fingerprint
the user is shown and invited to note down, which no rewrite can reproduce.
Saying this in the ADR rather than only in the code is the point: a proof
oversold is a proof that fails in front of the person it was built for.

**Nothing repairs a chain.** There is deliberately no endpoint, task or script
that re-notarises a broken chain — such a tool would serve an attacker exactly
as well as an operator. A break stays visible to every later walk, and the
notary keeps sealing new activity rather than refusing to protect what comes
next.

### 13. The turn itself, pointed at rather than copied (lot 6)

Both registers file their rows under a ``run_id``, and until lot 6 that
identifier pointed at nothing. `agent_decisions` is what it means: one row per
TURN — who asked, through which route, in which mode, ending how, with a
pointer to the message that asked and the message that answered.

**It points; it never copies.** ``conversation_messages`` is already the user's
own data, purged with the account. Copying a request into the register would be
a second copy of the very words the register exists to make accountable, and a
second place to leak them. Both references are ``ON DELETE SET NULL``, so
deleting a conversation leaves a dated TOMBSTONE — the turn happened, its text
is gone — never a resurrection and never a cascade that would erase the fact
along with the words (the ADR-201 doctrine, applied again).

**A HITL resumption is the SAME turn.** ``run_id`` is reused across an
interrupt, so the write is an upsert that MERGES: the earliest start, the latest
end, an ACCUMULATED duration — twenty minutes of a human deciding is not twenty
minutes of a turn running — and a ``segments`` counter. Overwriting in silence
would make an interrupted turn indistinguishable from a straight one, which is
precisely the fact an audit wants. The arithmetic is server-side
(``GREATEST``/``LEAST``/``+``), never SELECT-then-write: a lost update here
would silently understate a turn.

**The verdict is DERIVED, never asked for.** The outcome starts at
``interrupted`` and only an explicit success writes ``answered``; the context
manager reads the exception to decide between ``failed`` and ``interrupted``,
and an explicit success is never downgraded by a stream that broke during
teardown after the answer was delivered. Asking callers to declare it is how
that property rots — there is always one more exit path someone forgets.

**Three registers, and they still never add up.** One row per ACTION, one per
CONSULTATION, one per TURN. The decision register gets no user-facing tab, on
purpose: it carries no content, and a person already reads their turns as a
conversation. Where it is genuinely useful — a technical reader, an Article-12
extraction — it is offered, and the administrator's screen shows it only under
the technical format rather than everywhere with two dead renderings.

### 14. The parameters of the inference, read from what was SENT (lot 7)

Article 12 asks with what settings an answer was produced. LIA held three
different answers, and the analysis that opened this lot was mostly about
finding out which one is true:

1. ``llm_config_overrides`` — the CONFIGURATION. Mutable and unversioned:
   reading it tomorrow does not say what ran yesterday.
2. the ``LLMAgentConfig`` resolved in ``get_llm()`` — what LIA DECIDED. ADR-245
   may coerce a reasoning level afterwards, so it is not always what was sent.
3. ``invocation_params``, which LangChain hands every callback — what was
   actually SENT.

**Only the third is the parameters of the inference**, and it needed no new
plumbing: the tracking callback already receives it beside the metadata it
reads for ``llm_type``. No new table either — ``token_usage_logs`` was already
the per-call record, keyed by the same ``run_id`` as the registers, already
carrying the model, the slot, the latency and the outcome. A fourth register
would have duplicated it.

Two rules came from probing the real adapters rather than the documentation.
**The output cap has three spellings** (``max_completion_tokens``,
``max_tokens``, ``max_output_tokens``) and reasoning has three shapes; storing
the provider's own would give one concept three names and compare with nothing,
so the columns speak ONE vocabulary and reasoning speaks ADR-245's. And
**capture is an allowlist, never a dump**: no adapter leaks a credential in its
invocation parameters today, nothing guarantees the next one will not, and a
register is the last place a key should end up. A ``params_digest`` over every
allowlisted parameter keeps « was anything else set? » answerable when the
readable columns cannot say.

One honesty note the contract cannot express: unlike the three registers,
``token_usage_logs`` is ``BILLING_RETAINED`` and therefore OUTLIVES the account
it describes. It holds no content and no name — but it is not purged with the
rest, and the traceability document says so rather than letting a reader assume.

### 15. Situations that mean the record is incomplete (lot 8)

Inventory first: of everything Article 12 calls a « situation presenting a
risk », only FOUR left no durable trace. Refusals, orphaned claims, failed LLM
calls and failed turns were already recorded by lots 1, 4, 6 and ADR-244.

The four gaps split into two natures, and merging them would have been the same
mistake as one register for actions and consultations:

- **The turn stopped before it finished** is a fact OF THE TURN. It became a
  ``stop_reason`` column on ``agent_decisions``, read from ``react_exit_reason``
  — the one predicate that decides the stop (ADR-248 invariant 2) — never
  recomputed. The outcome stays ``interrupted``; this says why. Two columns,
  two facts, and the user's own archive reads it in their language.
- **The record itself is incomplete** cannot be written into the register that
  is failing. ``agent_integrity_events`` holds four bounded kinds: an effect
  performed with no ledger row, a turn whose consultations nobody collected, a
  chain break, a notary pass rolled back.

Each of those four already had a metric and an alert. **A counter cannot say
WHICH accounts and WHICH turns are affected**, and that is precisely the
question a user and a regulator ask — which is what earns the table rather than
a fifth counter. Every row is written at the point that already increments the
metric: one detection, two destinations, never a second detector (pinned by a
guard that reads the source). And observing never breaks the observed: every
write swallows its own failure, because an integrity note able to fail a turn
would be a worse defect than the one it records.

### 16. The reader gets the machine-readable form too (owner ask, 2026-09-05)

The account holder had two formats of their own register — markdown to read,
CSV to count. They now have a third, JSON Lines, and it is the **same contract
the administrator's export obeys**: an allowlist of columns, no content,
identifiers pseudonymised.

Reusing it rather than inventing a user variant is the decision. It makes the
file safe to **hand on** — the readable export already carries the reader's own
wording, so what this adds is a record of the same events that reveals nothing
when attached to a bug report, a complaint or a portability request — and it
takes no new privacy decision, where a second contract for the same rows would
be a second place for a column to slip from « forbidden » to « exported ».

Two properties the shape enforces. The route has **no account parameter at
all**, so there is no way to ask for someone else's register by mistake: a
filter one could forget is a filter someone eventually forgets. And the format
is an **entry in a table**, not a branch — the module said so before this lot
existed, and a guard now pins that every offered format has a renderer.

What the file holds decides whether it is safe to send, and one word cannot say
that, so each format carries a description associated **programmatically**
(`aria-describedby`), not only as a tooltip a screen reader and a finger both
miss.

### 17. One extraction, five records that never add up (lot 9)

A composition, not new machinery: the specs, the pseudonymisation, the row
builder and the JSONL renderer all existed. The file is JSON Lines with a
``lia_record`` discriminator per line over the five records — turns, effects,
consultations, LLM calls, gaps.

The discriminator is namespaced because the plain one was **silently
overwritten** on the first render against real rows: the integrity register has
a business column called ``kind``. A key belonging to the FILE must be immune to
every source column name, including a sixth record's, and a guard now pins it.

The ceiling applies **per source and is stated per source**: a file complete in
four records of five is not a complete file, and a reader must answer « is this
the whole period? » from the header alone. The sources are read from the
registry rather than listed, so a sixth record joins the extraction without
anyone remembering it.

### 18. A cap without an order is a lie about the period (owner report, 2026-09-05)

The owner read a technical export from the dev instance and reported that the
models named in it were not the ones the instance runs. Their diagnosis — « you
must have taken the code defaults » — was wrong, and the truth was worse: the
figures were real, they simply came from the **wrong end of the register**.

The five reads carried a `LIMIT` and no `ORDER BY`. PostgreSQL then returns
whatever it reaches first, which for an append-only table is the OLDEST rows.
So a 5000-row cap on a register holding more than that produced a file covering
2026-01-31 → 2026-03-05 and naming eight models the instance had long since
stopped configuring, while the header truthfully said « capped ». Nothing was
fabricated and nothing was verifiable: a reader checking their recent activity
found none of it.

The rule this left: **a capped read states which end it kept.** All five reads
went through one helper, which ordered newest-first, took the cap, and reversed
— so the file read chronologically while holding the most recent window.
Verified against the dev register: 2026-07-22 → 2026-09-04, with the four
models `llm_config_overrides` actually names.

**Superseded by ADR-273**: the ceiling is gone rather than merely honest, and
the helper is now `infrastructure/database/export_stream.py`, which streams the
whole register through a server-side cursor. The ordering rule survives its
cause and lives in that one place; what a download bounds is the memory it
holds.

It sits in `infrastructure/database/` rather than beside the registers because
the chat domain reads it too, and putting it in `domains/agents/` closed an
import cycle between two domains — a local import would have hidden the edge
rather than removed it.

The corollary the owner stated themselves and the design already honoured: a
model change must remain **visible**. Every LLM row stores the model it actually
used, so the history keeps what was current at the time; nothing resolves a
model name at read time, which would rewrite the past every time a slot is
reconfigured.

### 19. The same records, seen as figures (owner ask, 2026-09-05)

The registers answer « what exactly happened »; a shape answers « what has been
happening ». Both are needed and neither replaces the other, so the charts are a
**third tab** beside the two journals rather than decoration bolted onto them.

Four decisions carry the ADR's doctrine into the drawing:

- **One component, two audiences.** A reader looking at their own records and an
  operator looking at one, several or every account see the same cards from the
  same computation. Two renderings would be two places for a figure to be right
  on one screen and wrong on the other.
- **Nothing is counted on the client.** Every series arrives aggregated. A
  client that downloaded rows to count them would fetch the very content the
  registers exist to keep in one place, and would disagree with the export.
- **The exact total sits beside the bars** (ADR-185). The server folds a long
  tail into `other`; without the total a reader could not check that the bars
  add up, and a chart nobody can check is decoration.
- **Labels come from bounded vocabularies.** A consultation shows its DOMAIN
  (31 nouns), a graph step collapses `sub-agent: <title>` and
  `MCP Iterative: <server>` to one word — those two carry user-authored text and
  third-party server names, which must never reach a chart legend, a metric
  label or an operator's screen.

An empty series says it is empty; the integrity card gets its own sentence,
because there empty is the good news.

### 20. What a cold adversarial review found, after green gates (2026-09-05)

Every gate was green when this review started. Four defects survived them, and
each says something about what a gate cannot see.

**A confirmed draft could report a success nobody had.** When the claim was
lost to a row that kept no result — a first attempt that FAILED, or a winner
still in flight — the executor gate returned an empty dict. The caller reports
`success=True` for ANY dict that comes back, so the user was told their email
had left. The tool wrapper answered the same situation honestly because its
return value is read by a MODEL; the executor's is read by the CALLER, and the
two contracts had drifted apart. It now raises `EffectAlreadyClaimed`, wordless
so the caller resolves the sentence from the locale, and the ticket carries the
row's STATUS so « already performed » and « a previous attempt failed » are two
different answers rather than one.

**The widest read in the application had no authorisation.**
`/admin/effects/export/article12` — five records, every account — carried a
docstring saying « must be a superuser » and never checked. Its three
neighbours did check, which is exactly why nobody noticed: the guard lives in
the body, so nothing structural refuses a handler that forgets it.

**Two admin routes were dead, and their guard was fictitious.**
`require_superuser` is an imperative helper `(current_user, action=…)`. Wired as
`Depends`, FastAPI reads `current_user` as a required QUERY parameter: the route
answers 422 to every well-formed request and authorises nothing. The
administrator's charts and the cross-account chain verification had never
worked. The owner reported the symptom (« Les figures n'ont pas pu être
calculées ») from the dev instance.

**A register write abandoned under cancellation had no strong reference.**
`asyncio` holds tasks weakly, and the abandonment path returns while the write
is still running; the module's own background registry now holds it, which is
what `safe_fire_and_forget` exists for two hundred lines above.

Three guards close the class rather than the instances: no admin route without
a real check (an AST search for a CALL, because the route that shipped
unguarded contained the guard's NAME in its docstring), no use of the imperative
helper as a dependency, and no required query parameter an endpoint never
declared — the general shape of any helper-as-dependency mistake.

The last one is the lesson: **a guard that matches a name validates a name.**
The property test written earlier in the same review passed on both dead routes,
because it found `require_superuser` in their dependency list without asking
whether that dependency could work.

### 21. A figure says what it is, or it says nothing (2026-09-05)

Two of the ten series do not draw plain counts, and each wore a badge that
could not be checked against its bars. The tokens chart STACKS prompt and
completion on one bar while its total counted prompt tokens only — shorter than
the bars beside it. The latency chart draws MEANS, and its badge summed them:
a sum of averages is not a quantity, and the folded « other » bar was taller
than any value it stood for.

A series now declares its KIND — `count`, `stacked`, `average` — and the badge
is derived from it rather than passed by the caller, so a chart added tomorrow
cannot label it wrongly. The averages are computed from a SUM and its
OBSERVATIONS rather than from `avg()` per group, because that is the only shape
that can be folded and totalled: the overall figure and the folded bar are both
weighted.

The same pass closed a leak: `consultation_latency_by_tool` grouped on the raw
`tool_name`, so a third-party MCP server's own tool names reached the axis —
and, on the administrator's cross-account screen, listed the servers one account
had installed. It collapses to one word now, the rule `treatment_domain` has
lived by since ADR-255.

### 22. The extraction is the account holder's too (owner ask, 2026-09-05)

Lot 9 built the unified extraction for an operator. The person the records are
ABOUT had only the per-register exports, so assembling their own Article-12
file meant downloading five documents and correlating them by hand — the very
work the extraction exists to remove.

`GET /effects/export/article12` narrows it to one account **by construction**:
the route declares no account parameter, so the scope is the session and there
is nothing to tamper with. That is the shape every reader surface already has
(`/effects/statistics`, `/effects/export`), and it is stronger than a default,
because a default can be overridden by a parameter somebody adds later.

Nothing was rewritten. The composition, the header and the row builder were
already shared; what was NOT shared were the five reads, which lived as private
helpers inside the admin router. They moved to `technical_reads.py` — a reader's
router importing an admin router is the wrong direction and the kind of
dependency that turns into an accidental privilege path, while two copies would
drift the day a sixth record joins. A test pins that neither route grows its own
dispatch branch, and that the two signatures differ **only** by the scope.

The file obeys the same contract as the operator's: same columns, same
exclusions, same pseudonymisation — the caller's own identifier included. Their
own file names them by handle, which is what makes it safe to hand to a lawyer,
a data protection authority or a bug report without editing it first.

### 23. The run is read where ADR-231 writes it, and a ReAct turn's acts are stated as its own (2026-09-23)

**Measured.** ADR-231 (2026-08-29) took run-scoped values off `configurable`: the
orchestration service writes the run id in `metadata` and nowhere else.
`scope_from_config` and `step_effect_key` kept reading `configurable`, found
nothing, and fell back to the THREAD id — so every direct effect of a chat turn
was filed under the conversation rather than the turn (Docker dev: 54 of the 64
ReAct effects since then; production: 72 ReAct and 13 pipeline rows). Only the
draft executor, which receives the run id as an argument (§10), was keyed right.
Two consequences, both invisible to the gates:

- `performed_effects(run_id)` — the turn summary — found nothing for a direct
  action: the card under the bubble never appeared for a reminder, an image or a
  document;
- the pipeline step key `{run}:step:{step_id}` became `{thread}:step:step_1` for
  every turn of the conversation, and the unique `(thread_id, idempotency_key)`
  made the second one LOSE: production, 2026-09-22 19:29, `create_reminder_tool`
  as `step_1` lost its claim and was served an earlier turn's recorded result
  (`effect_already_performed`, `served=record`). The reminder was never created
  and the tool answered as if it had been.

The unit tests stayed green throughout: they built `configurable.run_id`, a shape
no writer produces.

**Decision.** A graph config's run id has ONE reader, `core/run_config.run_id_of`
(metadata only; in `core` so the nodes, the register and the tracing read it the
same way). Eleven readers moved to it — every plan id used to be
`smart_unknown` — and `test_run_id_single_reader_guard.py` refuses a run id read
from `configurable` or an ad-hoc read of `config.metadata`. A step key built
without a run is logged (`effect_step_key_without_run`), never silent. Nothing is
migrated: the poisoned keys are `<thread>:step:*`, the new ones `<run>:step:*`,
so they cannot collide, and the register keeps its old rows as written. A HITL
resume reuses its run id, so a replay stays served, not re-performed
(`test_step_key_per_turn_db.py`, real PostgreSQL).

**A ReAct turn's acts are stated as its own.** The response model reformulates
the loop's answer and never sees a tool result, so that prose was its only
evidence that anything happened. Measured on the failing turn's own checkpoint
(an image generated in 48 s, the loop answering « Voilà : un chat tigré … »),
with the real response model: **6 answers out of 6** told the person LIA cannot
generate images.

A first repair wrote the register's sentence as a DATA line before the loop's
answer. It removed the dominant failure — on a later turn's captured prompt, a
caption-only answer drew **14 denials out of 15** without the line and 0 with
it — yet the person saw the denial again the same day, on a turn that carried
the line. That prompt, captured (5 759 tokens against the real call's 5 812)
and replayed 100 times, never denied but invented a SECOND image 3 times
(« Deux images ont été générées »): « Image générée : … » beside a loop answer
that repeats it reads as two acts, and nothing in it says whose act it is —
while the base prompt's role contract tells the model its role dispatches no
tool.

So the acts left the data block. `response_directive_performed_actions.txt` is
a system block of its own, between the rejection/cancel directive and the
data, built by `services/performed_actions_directive.py` — the sibling of the
failures directive's module — and emitted only when the register holds a
SUCCEEDED effect for the run, read under the TRUE run id (`run_id_of`, never
the node's `"unknown"` logging placeholder, under which the register itself
may file rows): it
lists the acts (`succeeded_effect_sentences`, in the person's language), says
the model performed them with its own tools, and that an image or a document
among them is already displayed. Measured with the real chain
(`_build_response_chain`) on the same prompt: **0 denials and 0 invented images
out of 100** with the loop's answer, and **0 and 0 out of 100** with a
caption-only answer — the shape that drew 14 denials out of 15. The acts are
read from the loop's result in the STATE, so a turn that acted without
answering (a budget exit) still states them. An act on LIA's OWN conversation
context is not stated — a skill activated, an item chosen as the reference,
both declared `REASON_INTERNAL_CONTEXT` by their manifest: the directive tells
the model to say its acts are done, and the skill activation alone is the
second most frequent effect on Docker dev (24 rows), so every skill turn would
have narrated its plumbing. A name no manifest carries (a draft executor) is
stated rather than hidden. The pipeline is unchanged: its
summary already carries each tool's own confirmation (« Image generated
successfully and will be displayed automatically »), which is exactly what the
ReAct response model lacked. A failed effect is not stated here — the honesty
directive states it, once (ADR-303).

**A card that ends on « posture cr » reads as broken.** An effect label value
is bounded and was cut mid-word with no mark. It is now cut on a word boundary
with the ellipsis counted inside the bound, by the one implementation the
relationship debrief already needed privately (`core/text_clip.clip_on_word`).
The label is built when an effect is CLAIMED, so rows written before keep their
old cut.

**A card that shows the first words of a reminder shows nothing** (amended
2026-09-24, reported by the owner). The bound was a 120-character constant, so
« Actions performed » cut a reminder, an objective or an instruction after a few
words — a claim about the world the reader could not read. It is now the
operator's setting `EFFECT_LABEL_VALUE_MAX_CHARS` (1 000 by default: a paragraph
fits, a pasted document does not reach the ledger), read at claim time; every
surface that draws a label wraps it rather than clipping it.

## Consequences

**What changes for a user (lot 5).** Above the two tabs, a card states how much
of their journals is sealed and up to when — and offers a verification they
trigger themselves, because a claim of integrity made before anyone checked is
the thing this mechanism replaces. A clean verdict shows the head fingerprint,
which is the one check a person can perform alone, later, against a copy they
kept. Their account archive carries the same attestation.

**What changes for a user.** A confirmation card can now appear in pipeline
mode for a third-party MCP tool whose server asks for one. Under the answer,
what the turn actually did is stated — including a failure. `/dashboard/actions`
carries the two registers as two tabs — *Actions* and *Consultations* — each
with its own filter and its own export, in three formats (readable, CSV,
technical). A third tab, *Vue d'ensemble*, draws the same five records as
figures (`GET /effects/statistics`); the tile that leads there is named
*Registres*, because the surface stopped being a journal of actions alone.

**What changes for an operator (lot 5).** Dashboard 28 gains a *Scellement des
journaux* section; two alerts (`LedgerChainBroken`, `LedgerNotaryStalled`) and
their runbooks; and `/admin/effects/chain/verify` verifies one, several or every
account, broken chains first. The subsystem is OFF by default
(`LEDGER_CHAIN_ENABLED=false`) — the registers are complete without it.

**What changes for an operator.** Dashboard 28 answers "is the gate healthy?",
with two core alerts (stale `CLAIMED` rows; the ledger failing to record) and
their runbooks. Six counters and one DB-backed gauge, all with bounded labels —
never `tool_name`, whose value set belongs to third-party servers. The
administrator's registers section carries the same figures over one, several or
every account (`GET /admin/effects/statistics`) — the same component and the
same computation as the reader's, so the two screens cannot disagree.

**What the register costs.** Measured: **0.64 µs** and **zero database
sessions** on a read — the path most calls take short-circuits before any
bookkeeping. A mutation pays two short transactions.

**What was deliberately NOT done.**

- No plan-level approval was built on: `approval_gate_node` is a pass-through
  and tool-level HITL supersedes it.
- The `tool_confirmation` HITL interaction was NOT removed. It looked dead from
  the pipeline (nothing sets `pending_tool_confirmation`), but `react_nodes`
  raises an `interrupt()` carrying that very type for every mutation — it is
  ReAct's confirmation card. Only the two pipeline state keys are unreachable,
  and a test already pins that the new `tool_call` draft does not go there.
- The technical export is capped and synchronous rather than a background job:
  the cap travels in the file's header and the period filter makes chunking
  exact, which a second job subsystem would not improve.

## Guards this decision leaves behind

| Guard | Refuses |
|---|---|
| `assert_mutation_policy_completeness` | a manifest that declares no policy, or contradicts itself |
| `assert_effect_gate_completeness` | a registered capability, or a draft executor, that bypasses the gate |
| `assert_effect_label_completeness` | a capability that can act but cannot say what it did |
| `test_registered_tool_declaration_guard` | a registered tool with no manifest and no written exemption |
| `test_effect_metric_label_bounds` | an unbounded Prometheus label on an effect metric |
| `test_technical_export` | a model column neither exported nor explicitly forbidden |
| `test_metric_coverage_ratchet_guard` | an effect metric no dashboard, rule or alert reads |
| `assert_treatment_domain_completeness` | a capability the consultation register could only show as a tool name |
| `test_treatment_collection_graph` | a collector that loses a turn's consultations on a real compiled graph |
| `test_treatment_end_to_end` | a register that stays EMPTY after a turn driven from the real entry point |
| `test_chain_spec` | a column of a covered model that is neither digested nor excluded on purpose |
| `test_chain_digest` | an encoding change that would silently invalidate every past chain (frozen vectors) |
| `test_chain_notary_db` | a rewritten row, a deleted row, a rewritten entry or a deleted entry going undetected |
| `test_scheduler_jitter` | a notary pass registered without jitter (ADR-254) |
| `test_chain_claim_immutability` | an `UPDATE` on a column the CLAIM digest covers — it would break every chain on rows nobody touched |
| `assert_decision_wording_completeness` | a turn outcome an archive could only print as a stored code |
| `test_decision_recording` | a turn that died reading as one that answered |
| `test_decision_notes_are_inside_the_turn` | a `note_*` called after the row is written — every turn would read `interrupted` |
| `test_inference_params` | a credential kept, or one concept stored under three provider spellings |
| `test_integrity_events` | a metric that fires without recording which account it concerns |
| `test_article12_export` | a source column shadowing the file's own discriminator |
| `TestEverySpecIsREACHABLE` | an export contract the route refuses, or a route value nothing describes |
| `test_user_technical_export` | a reader's own technical file carrying content, or a route that could read someone else's register |
| `test_run_id_single_reader_guard` | a run id read from `configurable` (no writer writes it there since ADR-231), or a second reader of `config.metadata` |
| `test_step_key_per_turn_db` | two turns of one conversation sharing a pipeline step key — the second action served instead of performed |
| `test_performed_actions_directive`, `TestTheActsHaveTheirOwnBlock` | a ReAct turn's acts written back into the data block, a directive emitted for a turn that did nothing, or the register read under a placeholder run id |

Three of those refuse the BOOT. That is deliberate: `init_agent_registry` used
to catch its own guards' `RuntimeError` and merely log it, so three ADR-085
guards left the instance running with an empty catalogue. Completeness failures
now raise `StartupCompletenessError` and are re-raised by the step. And the
draft executors are registered **before** the asserts run: they register lazily,
so at assert time the registry held zero entries and the executor half of two
guards passed on anything — an assert that cannot fail is a promise nobody
checks.

## Amendment 2026-09-27 — every accounted run names who files it; a click that acts is an action

**Amends:** lot 6 (the decision register), ADR-272 (see its amendment of the same day),
ADR-316 and ADR-321 (the two clicks that act), ADR-324 (decision 31, the radio).

The owner asked whether the radio's acts, the image share and the e-mail share reach
the transparency registers with the right classification — and wanted every act with
a model in it to. Joining the ledger (`token_usage_logs`) to the decision register by
`run_id` on dev, over twelve days, answered for the whole codebase rather than for the
three surfaces named.

### What was measured

- **Runs nobody filed.** 47 radio sessions, 5 article translations and 84 journal
  consolidations spent under runs that had no row in `agent_decisions`: the overview's
  turns and its day-by-day activity never saw them. The consolidation billed its model
  call under one run and every embedding its actions wrote under another (82 `embed_*`
  runs), so even the ledger split one act in two.
- **A reflection billed twice.** An interest's `llm_reflection` content source billed its
  tokens under a run of its own while BOTH callers — the interest sweep and the
  heartbeat's enrichment — add the content's tokens to what they hand the runner: a
  1 992-token reflection inside the 4 143-token row of the sweep that used it, charged a
  second time on its own row (49 in twelve days). The person's quota paid it twice.
- **A decision filed apart from what it read.** The heartbeat's decision to say nothing
  was billed and filed under a fresh run, while the sweep's reads and embeddings were
  collected under the runner's: the reads pointed at a run that decided nothing, the
  decision at one that read nothing.
- **Spend lost on failure.** The runner billed a sweep after a SUCCESSFUL dispatch only:
  a notification that reached nobody, or a heartbeat message that failed after the
  decision and the enrichment were paid for, spent money no ledger saw.
- **Two clicks that act, recorded nowhere.** Sharing a generated image with a connection
  (ADR-316) and sending a file or an answer by e-mail (ADR-321) call no tool, so the gate
  that fills `agent_effects` never saw them: « Actions » said nothing of a message that
  left for someone else.
- Not defects, verified: the chat's turns without a row were a measurement harness's
  (no summary row, no message); the proactive sweeps that concluded without a model call
  file no turn, by the register's own rule — no model spend, no turn — and their reads are
  in the consultation register.

### Decision

1. **Every module that opens an accounting of its own names who files its run**
   (`effects/decision_filers.py`). `DECISION_FILERS` maps each module calling
   `TrackingContext(` or `out_of_turn_spend(` to the modules that file the row of the run it
   bills; `NOT_A_TURN` gives the written reason a run is no turn (a profile geocoding, a
   text read aloud, an indexing batch no act encloses, a routine's condition check).
   `test_decision_filers_guard` walks the AST of `src/`: an undeclared accounting fails,
   a declaration for a module that opens none fails, and every named filer must call a
   decision door. The list is the guard — the ADR-263 lot-4 shape, applied to turns.
2. **An act that cannot be resumed is filed once.** `record_decision_once` writes the
   row with `ON CONFLICT DO NOTHING`: an out-of-turn act has no HITL resumption, so a
   second filing of its run is two closers racing (the radio's loop and the service),
   never a second segment. The turn's merge stays the chat's.
3. **A consolidation is one act of LIA's own**: one run for its model call and every
   embedding it writes, one row (route `journal_consolidation`, source `proactive`),
   filed once the model answered — `failed` when it broke after; a call that never
   answered files nothing.
4. **A sweep bills what it spent whatever happened next, under its own run.** The runner
   bills a failed generation that reports tokens and a notification that reached nobody,
   filed `failed` (`track_proactive_tokens(failed=True)`); the heartbeat's message failure
   hands back the decision's and the enrichment's tokens; the heartbeat's skip is billed
   under the sweep's run (`ambient_run_id`, the accounting the runner publishes), a run of
   its own only outside a sweep; the reflection bills nothing itself (spend road `caller`,
   accountant the runner).
5. **A click that acts is an action** (`shared/action_sink.py`). The two services cannot
   import the register — `agents` imports `peers` — so the seam is OFFERED like the
   consultation sink: the register installs `USER_ACTION_RECORDER` at import, the boot
   refuses a mute seam (`_install_action_recorder`), and a unit test starts with it mute.
   `recorded_action` claims AFTER every refusal and every quota, settles from the
   explicit success (the commit of the share, the send) and never raises: source `user`,
   policy `confirm` — the click in the dialog is the confirmation —, execution `direct`,
   one fresh run per click, the label in the six languages on both sides
   (`effects.labels.peer_image_share`, `effects.labels.email_share` with its recipient
   count). No model decides anything, so no decision row: an action, not a turn.

### Guards this amendment leaves behind

| Guard | Refuses |
|---|---|
| `test_decision_filers_guard` | an accounting nobody said who files, a stale declaration, a named filer that files nothing |
| `TestARunThatCannotResume` (PostgreSQL) | a second filing of a one-shot act read as a second segment |
| `test_every_clicked_act_is_worded_in_all_six_languages_on_both_sides` | a clicked act the register could only print as a code |
| `test_action_sink`, `TestTheShareIsAnAction`, `TestTheSendIsAnAction` | a seam that imports anything, an act a refused claim stops, a claim made before a refusal, the wrong authorship or policy |
| `test_llm_spend_road_completeness` | the reflection back on the `accounted` road without billing |

## Amendment 2026-09-27 (b) — an effect cancelled in flight closes ABANDONED

**Amends:** lot 3 (the claim and its close) and the `EffectLedgerClaimedOrphans` runbook.

Measured on production on 2026-09-25: a routine started from « run now » reached its
attempt bound (`scheduled_actions_execution_timeout_seconds`, 300 s) while
`browser_task_tool` was in flight. `asyncio.wait_for` cancelled the attempt, and
`_perform_and_close` closed its row on `Exception` — which `asyncio.CancelledError` is not.
The row stayed CLAIMED for good; `EffectLedgerClaimedOrphans` fired from that morning on and
the warning route re-notified it every two hours, which read as a flapping alert. The
runbook listed the case as a cause, and its prevention (« keep the compute timeout below the
node timeout, or the close never runs ») put the burden on every tool.

1. **The claim's owner closes its row when it is cancelled before the result came back**:
   ABANDONED, `error_code = 'cancelled'` (`EffectLedgerRepository.close_abandoned`, fenced on
   the claim token like every close), counted as `lia_effect_outcomes_total{status="abandoned"}`
   (dashboard 28, « abandonnés »). « We cannot tell » is ABANDONED — the runbook's own
   closing state — never SUCCEEDED; FAILED would say the tool reported a failure, and it
   reported nothing.
2. **Every ending survives a stop** (`_settle`, on `write_through_cancellation`, the
   registers' one implementation and bound): the abandonment, and just as much the close
   after a result or a raise — a stop landing while the row is being written used to cut
   that write too, leaving CLAIMED a row whose tool had answered. A cancellation
   re-delivered meanwhile — a shutdown insisting — does not cut it either, and the turn
   stays cancelled.
3. **Both gates share it**: `_perform_and_close` closes the tool gate's rows and the draft
   executors'.
4. **A replay of the same key says what the row knows.** A lost claim on an ABANDONED row
   answers `effect_abandoned` — interrupted, outcome unknown, the person asked to check
   before any new attempt — where it used to share « did not succeed » with FAILED: that
   sentence invites a retry of an e-mail that may have left. (Before this change the
   cancelled row stayed CLAIMED, and a replay was told the action « was already
   performed ».) A draft executor already said « on record with no known result ».
5. What still leaves an orphan is a process killed mid-effect. The runbook keeps its
   reviewed SQL for that case, and for the rows claimed before this change.

Guards: `TestACancelledEffect` (an attempt bound, a stop, a re-delivered cancellation, a
stop while the ending is written), `TestAKeyAlreadyHeldWithoutAResult` (the three answers),
and on PostgreSQL
`test_a_cancelled_owner_closes_its_row_abandoned` and `TestACancelledEffectClosesItsBooks`
— the second replays the incident end to end.

## Amendment 2026-10-13 — one predicate says whether anybody can answer

**Amends:** the unattended rule of the gate (ADR-276's refusal of `draft` and `confirm` where
nobody can answer).

Measured in production from 2026-09-25 to 2026-10-06: thirteen routine runs, all in ReAct,
stopped on a question nobody could see, and twenty of the twenty-four `skipped_hitl` runs fell
in the hour after one. The gate refused what reached it. The ReAct loop raised its own two
questions before any call did: the pre-execution confirmation of a `hitl_required` tool, and
the sandbox's network permission.

1. **One predicate**: `nobody_can_answer(source, carrier)` in `effects/gate.py` — the turn's
   source is `scheduled` and its origin cannot carry a draft. `decide_effect` reads it, and so
   does `turn_has_nobody_to_ask()`, which resolves the running turn's source through
   `current_turn_source()` (`effects/scope.py`) and its origin.
2. **The loop's confirmation asks nothing in such a turn**
   (`nodes/react_call_execution._approve`). The call is answered as never run, in the gate's
   own words (`UNATTENDED_REFUSAL_MESSAGE`). It is counted through `note_refusal`
   (`effects/runtime.py`), the one door the gate's refusals take. No `refused` row is
   written: at that point no claim request exists, since the gate builds one from the
   policy and the arguments.
3. The network question follows the
   [ADR-298 amendment 2026-10-13](ADR-298-Sandbox-Egress-Toolbox.md); the question a
   pipeline path still raises is taken back by the routine executor
   ([ADR-276 amendment 2026-10-13](ADR-276-Workboard.md)).

Guards: `TestOnePredicateForEveryQuestion`, `test_a_confirmation_nobody_can_give_is_never_asked`
and its ticket control.

## Amendment 2026-10-23 — a notification is delivered when the person can still find it

**Amends:** the settle of a notification (« SETTLED from an EXPLICIT result ») and every
consumer that files a delivery from a dispatch. Audit V13/V14 AC-003; owner decision
2026-10-22: an SSE event alone reaches an open tab or nobody, so it is not a delivery.

Measured before the change:

- `NotificationDispatcher.dispatch` absorbs every channel failure and RETURNS its verdict.
  Five consumers filed « delivered » without reading it: the telephony reaper, the
  call-return synthesis, the owner-call relay, the peer message delivery and the
  diagnostics incident alert. The three readers that did read it read `success`, which an
  SSE event alone made true: this register's settle in the proactive runner and in the
  notification sink, and the « delivered » a shared image answers its sender.
- `archived` was recorded before the archive's commit: a commit that failed still read
  as archived.
- On PostgreSQL, an archive whose statement fails aborts its caller's transaction: every
  later statement fails (25P02) and a COMMIT rolls back in silence. A failure path that
  wrote on that session never counted its attempt, so the row was retried for ever and
  the rest of the batch died behind it.

Decision:

1. **One delivery verdict**: `NotificationResult.durably_delivered` — archived, pushed, or
   sent on an external channel. `success` and `error` are gone, so no reader can pick the
   wider one again, and `archived` is recorded once its commit succeeded.
2. **A consumer that files « delivered » requires it**: `dispatch(..., require_durable=True)`
   raises `NotificationNotDelivered` unless the verdict holds, and the consumer's existing
   failure path does the rest — the reaper counts an attempt, a call return or a relay
   stays PENDING, a peer message is a retryable `dispatch_error`, an admin is not counted
   and `notified_at` follows the count.
3. **A failure is counted on a session of its own** (the reaper, the peer delivery), each
   admin is notified on a session of its own, and a durable state is committed BEFORE the
   best-effort notice that follows it: the webhook's opened incident (as the self-check
   already did) and a peer message's cancel — left pending, a notice whose archive failed
   aborted it, and the cancelled message was claimed again ten minutes later.
4. **This register settles a notification from `durably_delivered`** (the runner, the
   notification sink), and a sweep's target hook — the heartbeat's audit record, the
   interests' deduplication — runs only after a durable delivery: an undelivered
   notification spends no cooldown.

Left as it is, in writing: the dispatcher still archives on its caller's session, so a
database error in the archive aborts that caller's transaction at every dispatch site.
The sites whose failure path writes are handled above. Moving the archive to a session of
its own would change the dispatcher's transaction contract — a voice session closing wants
the archive inside its own transaction — and that is the owner's decision.

Guards: `test_durable_delivery_guard.py` (every discarded dispatch requires durability or is
a declared best-effort notice with its reason; a dispatcher is recognised by what built it,
not by a word in its name), `test_notification_durable.py` (the verdict,
the failed commit), the consumers' tests over the REAL dispatcher on scripted channels
(`tests/helpers/notifications.py`), and on PostgreSQL
`test_notification_reaper_durability.py` (retried up to the cap, an archive failing in SQL
still counted) and `test_admin_notification_isolation_pg.py`.

## Amendment 2026-10-30 — a label names the item an id designates ([ADR-367](ADR-367-Shown-Item-Designated-By-What-It-Is-Resolved-By-Code-Asked-When-Several-Fit.md))

**Amends:** the labels built at claim time (`effects/labels.py`). A call naming its target by a
provider id produced a label naming nothing (« a reply draft was saved ») or the id itself.
Whoever runs the tools now publishes the turn's registry for the length of the call
(`effects/label_targets.py`), and a builder names the item by the words it was shown with —
still at claim time, so the chain seals the label as built. A reply draft reads
`create_mailbox_reply_draft_tool_named`; a task completed by its id is named by its title. Proof:
`tests/unit/domains/agents/effects/test_effect_label_targets.py`.

## Amendment 2026-10-30 (b) — one confirmation rule for every MCP tool, in every mode

**Amends:** how the gate reads an MCP tool's policy, the key of a call inside an
iterative sub-loop, what a confirmation born in that sub-loop becomes, and how a
Pipeline plan resumes after the person answered. Spec:
`docs/superpowers/specs/2026-10-29-mcp-confirmation-homogeneity-design.md`.

The manifests already carried the right rule — `derive_mcp_mutation_policy` derives
`confirm` from the server's confirmation setting or a destructive declaration — and
three readers ignored it. Probed on 2026-10-29 through the real gate: a personal
`confirm` tool reached its server unasked in Pipeline and left no row; an
administrator's iterative individuals had no manifest at all; two acts inside one
iterative task shared one idempotency key, so the second lost its claim and never
ran; a confirmation raised inside that task came back to the model as French text
addressed to the person; ReAct asked a destructive tool of a standard personal server
only when the server's confirmation was on.

1. **The gate reads the turn's OFFERED manifest** when the global registry has none
   (`effects/runtime.resolve_policy` → `_offered_policy`, exact name only, never
   memoised): a personal server's setting changes between turns, and an 8-hex name
   prefix is not an account boundary.
2. **Every MCP callable is gated** — the personal task copy included, before its identity
   guard — and an iterative server's individuals carry the manifest a standard tool would:
   the person's on the request, the administrator's in a process store
   (`registry/reactive_manifests.py`), each admitted only while the turn offers its task.
3. **A call inside an iterative sub-loop has a key of its own**
   (`{parent}:sub:{tool_call_id}`, `effects/scope.sub_call_scope`).
4. **The sub-loop hands its confirmations up**: the task's output carries every
   draft it queued (`metadata.pending_drafts`, read by `orchestration/step_results.drafts_of`,
   the one reader of both modes) and a record the CODE writes — performed, awaiting
   approval — introduced as authoritative over the model's narrative, naming calls by
   the sub-loop's sanitised aliases, never a name a third-party server chose.
5. **A Pipeline step that needs a pending act waits** (`orchestration/held_steps`): one
   that READS the act's result, and one the planner explicitly ORDERED after it
   (`depends_on`) — measured on Docker dev, « supprime la note n2, puis montre-moi la liste
   à jour » re-read the notes BEFORE the act and, after « oui », answered with the card
   alone. A held step is excluded from the waves, never run on a placeholder, never
   reported failed. Once the sequence settles, the graph returns to the orchestrator
   (`resume_due`, the same predicate for the router and the node), which executes the
   decision through the response's own door (`nodes/draft_decision`), gives each approved
   act's REAL result to its step, and runs what waited (`nodes/plan_resume`). A step
   reading an act that was refused, failed or still waits is left unrun and said
   (`response_directive_held_not_run`); a step held by order alone runs whatever the
   answer was. Work that ran BESIDE the acts (`held_steps.told_after_the_answer`: neither
   what an act reads nor what it follows) brings the decision back the same way —
   answered by its card alone, a refused deletion read « OK, c'est annulé » over an
   archive that had happened. The response then writes the answer from the acts' plain
   accounts and the reported steps' results, and executes nothing twice.
6. **ReAct asks on the gate's own predicate** (`registry/confirmation_rule.requires_confirmation`
   = the server's setting or `confirm`), and an administrator's iterative server is
   expanded like a personal one, each individual asked on its OWN manifest; an MCP App
   server keeps its task. A run with nobody to ask is refused in the LOOP, before the
   gate, so the loop files that refusal as the gate files its own
   (`effects/runtime.record_loop_refusal`, under the call's scope): measured on Docker
   dev, a ReAct routine's refusal had left no row where the Pipeline's had one.
7. **A routine may pre-approve servers** ([ADR-322 amendment 2026-10-30](ADR-322-One-Clock-Per-Routine.md)):
   the gate turns a `confirm` call of a ticked server into an approved scope filed as
   `routine_preapproval`, the routine as its reference — at one point
   (`effects/preapproval.preapproved_scope`), never as the person's confirmation.

Guards: `test_every_mcp_callable_is_gated.py`, `test_gate_reads_offered_mcp_manifest.py`,
`test_reactive_individuals.py`, `test_mcp_sub_loop_pending_drafts.py` (an injected server
name cannot write into the record), `test_held_steps.py`, `test_plan_resume.py` (the
executor raising, the FOR_EACH aggregate rebuilt, two rounds), `test_react_confirmation_rule.py`,
`test_routine_preapproval_gate.py`, and on PostgreSQL `test_sub_loop_call_keys_db.py` and
`test_plan_resume_db.py` (a resume replayed twice leaves one row per act).

## Amendment 2026-10-31 — the person's choice for one tool, and a dedicated agent asked before its task ([ADR-368](ADR-368-The-Person-Decides-When-LIA-Asks-Before-An-MCP-Tool.md))

1. **A declaration may be loosened by the PERSON, for one tool, bound to that declaration.**
   A server's annotations still only tighten (2026-10-30 (b)); the person's explicit « never
   ask » for one tool sets `approved_in_advance` on its manifest, so
   `requires_confirmation` answers false and the gate files the approval as
   `standing_choice`, its reference the server — at the same single point as a routine's
   pre-approval (`effects/preapproval.preapproved_scope`, the standing choice first). It is
   bound to the tool's declaration fingerprint: when the server changes what the tool
   declares or accepts, the choice is suspended and the levels below decide again.
2. **A dedicated agent's task is asked before it starts whenever one of its tools would ask**
   (`registry/confirmation_rule.task_requires_confirmation`, the person's servers and the
   administrator's alike): its approved scope covers every inner call
   (`effects/scope.sub_call_scope` keeps the parent's authority), so the task runs to
   completion. §4 of 2026-10-30 (b) — confirmations kept for the end of the task — can no
   longer be reached through registration and stays as the safety net of a task run
   unapproved. Unattended, the gate refuses the whole task unless the routine pre-approved
   the server.

Guards: `test_standing_choice_gate.py`, `test_confirmation_readers_guard.py`,
`test_reactive_individuals.py`, `test_confirmation_strategy_wiring.py`,
`test_mcp_sub_loop_pending_drafts.py` (the gated task now asks first; the net still hands its
confirmations up).

## Amendment 2026-11-09 — direct peer messages, without fabricated approval

A native `direct` policy represents an explicitly requested communication that
requires no second confirmation. It needs a written reason, an identified run
and call, and a durable effect claim. Missing identity or unavailable accounting
refuses the call. No `approved=True` is manufactured. Proactive calls are refused;
unattended calls keep the existing carrier/pre-approval boundary. MCP annotation
resolution never produces this native exception. The peer send is excluded from
initiative selection.

`send_peer_message_tool` now resolves a unique accepted peer and calls the shared
`peers/message_command.py` admission command. It returns **pending**, not delivered.
The command takes the canonical account fences before the connection lock, verifies
membership, activity and blocks, then checks both quotas and inserts atomically.
The effect register's existing run/step or tool-call identity prevents automatic
re-enqueue, including an unknown result after commit. Two separately requested
messages with identical words remain two acts.

Historical `PEER_MESSAGE` cards retain their executor. The executor gate requires
the exact approved digest, reference and durable claim; execution uses the same
current admission command. This exception does not remove another tool's or a
FOR_EACH batch's confirmation.

Delivery has a separate durable key: the unique peer-message row. Its owner token,
monotonic generation and renewable lease fence every transition. The archive and
`delivered` transition commit together before optional push/channel notifications.
An archive retry reuses the encrypted prepared rendition; an unknown model outcome
is terminal, never a fresh generation. See the [retention amendment](ADR-186-Relayed-Message-Retention.md).

Evidence: `test_direct_authority.py`, the strict-draft family matrix, peer manifest
and MCP policy guards, and `tests/integration/test_peer_message_command.py` (real
PostgreSQL, concurrent actors, cancellation, crash boundaries and migration cycle).

## Amendment 2026-11-25 — a voice connection nobody bills is still a run; only what was opened is a read

An audit of the five features that call a model outside the graph (the Focus
coach, the Theatre, the Language Quarter, the writing assist, the inbox
analysis) read every model call, every source and every register door of each.
The written paths were filed as declared; five defects were found, none of them
visible to a guard, because each lived between two declarations that were both
true.

**A private voice connection filed no decision.** `decision_filers` lists the
modules that open an ACCOUNTING, and a Theatre rehearsal or a Language session
held by voice opens none: it runs on the person's own Live key, which the
platform never bills. So the list was complete and the run was absent — while
an ordinary Live session on that same key files its own
(`voice_session_closing`), each written call of the same rehearsal files one,
and the selected ticket's consultation was already collected under the
connection's run, pointing at a decision that did not exist. The connection is
now filed once, when the person closes it (`training/decision.file_live_decision`,
called by the close route after its transaction committed): under the
reservation's run, a route of its own (`theatre_live`, `language_live` — never a
platform slot's name, which would say a platform model answered), the person's
authorship, dated from the observation row an issued credential leaves. The row
states what the connection MEASURED, never what the wall clock suggests: the
workspace keeps a connection whose transport was lost until the person joins it,
so a close may come days late — its end is the opening plus the connected time
the close finalized (bounded by the time since the opening), and it reads
`answered` only when some was measured, a credential the browser never connected
with keeping the register's `interrupted`. A run filed after it ended states its
end (`TurnDecision.ended_at`; the filing instant otherwise, which is the end of
every run filed as it stops). A
connection whose credential was never issued leaves no such row and files
nothing; a close replayed after a lost response files nothing more; the filing
never raises, the connection being closed already. « No model spend, no turn »
stays the rule for a SWEEP that concluded without a model; it was never meant
for a model the person pays for themselves.

**Four reads were filed for what was not opened, or not filed for what was.**

- A discussion LIA opened that read the person's week of Focus or of Theatre
  filed nothing. The gateway files a native source's read when the source marks
  it opened (`core/read_budget.mark_read_opened`); every native source did,
  except the private workspaces' (`proactive/private_session_discussion`). The
  surface declared `discussion:focus` and `discussion:theatre`, and no row was
  ever written — on the one surface that is LIA's own initiative. The source now
  marks its read once its workspace's reader ran; a workspace switched off
  opened nothing and still files nothing.
- The writing assist filed `writing:knowledge` for every request of an account
  with no knowledge space: the retrieval answers `None` there, which the
  research read as « searched, found nothing ». A search that did not run is no
  read (`writing/research._knowledge` now says whether a space was searched).
- The inbox analysis filed `mail_analysis:address_book` when the contacts
  directory came from its cache. A cache hit is not a consultation; the e-mail
  recipients' suggestions already held this same book to that rule
  (`ContactDirectory.from_cache`).
- A selected ticket that could no longer be read was meant to be filed as a
  failed consultation by the Focus coach and the Theatre (`failed=["ticket"]`),
  but with nothing in `opened` the seam files nothing: `failed` only marks a
  section that was opened. The ticket is now filed as opened and failed.

**The cold review of that lot (2026-11-26) found three more of the same kind.**

- The writing assist filed a FAILED web read, under a section `web`, for a
  search refused before any provider was asked: none connected, or a query no
  provider takes. Only the provider the Tools' door was reading is a read
  (`AssistRun.read_sections`); `web` left the surface's vocabulary, nothing
  filing it any more.
- The heartbeat sweep and the radio's day file what they PLANNED, and a
  capability the operator switched off is asked by the reader itself, at call
  time (ADR-280): the Focus and Theatre readers answered « switched off » as
  « nothing to tell », and both surfaces filed a read of a week nobody opened —
  the sweep's under LIA's own initiative. A reader that finds its own gate closed
  now says so (`shared/consultation_surfaces.SourceNotOpened`), and its surface
  files neither a read nor a failure for it. The briefing and the phone call
  already told the two apart. Only the two private workspaces were audited: any
  other planned source whose reader asks an operator's switch has the same seam
  to use.

**What made the class a guard's business.** Two openers were invisible to every
declaration, and each has one now, read from the AST and proven on a fixture:

- a voice connection on the person's own key opens no accounting, so
  `DECISION_FILERS` cannot see it; its opener is the door minting the provider's
  credential (`LiveService._mint`), and every module calling it names who files
  its run (`VOICE_CONNECTION_FILERS`, same guard);
- a native discussion source must mark its read opened; every registered
  source's module calls a marking door or declares why its client claims the
  read for it (`test_discussion_source_read_mark_guard.py`) — a floor, the
  behavioural test of each source remaining the proof.

**Limits, stated.** A browser-held voice connection is filed at its explicit
end, like an ordinary Live session: one the person never closes is filed when
they do, and the workspace asks for that close before any new voice connection.
The close carries the person's disposition (pause, stop), not why the browser
ended: the outcome reads the measure, so a connection that ran and whose final
observation was refused reads `interrupted`, never the reverse.

Two conventions of the inbox analysis were read and LEFT, because they are
written decisions and changing them would cost more than it gives: a read of the
mailbox that listed no new mail files nothing, and neither does one the mailbox
refused. A read that failed leaves `synced_at` as it was
(`preferences_repository.record_sync_failed`), so it stays due
(`due_people`) and is asked again sweep after sweep: a failed row each time
would bury the register under a fact the panel already states.

Evidence: `tests/integration/domains/training/test_live_decision.py` (real
PostgreSQL, the HTTP close itself, a replayed close, a close three days late, a
connection that measured nothing, an impossible measure, an opening that failed,
another account), `tests/unit/domains/training/test_training_register.py`,
`tests/unit/domains/focus/test_coach_register.py`,
`tests/unit/domains/writing/test_assist_register.py` and `test_research.py`,
`tests/unit/domains/mail_analysis/test_context.py`,
`tests/unit/infrastructure/proactive/test_private_session_discussion.py` (the
real gateway and the real source),
`tests/unit/domains/heartbeat/test_heartbeat_consultations.py` (the real sweep),
`tests/unit/domains/radio/test_day_source.py` and
`test_private_sessions_reader.py`, and the two guards. The Focus coach, the
writing assist, the private workspaces' discussion source and the radio's two
readers had no test of what they file; they have one now, each proven red by
removing the line it guards.

## Amendment 2026-11-27 — a two-way act says which way it went, and the boot's guards are proven with every gate open

**What was measured.** The development instance refused every start:
`update_watchlist_tool` (Media, a `reversible` tool) had no effect label, and
`assert_effect_label_completeness` stopped the boot, as it must. Every
completeness test was green. They build the catalogue under the default
settings, and a family mounted behind a flag that is off by default (Media,
Peers, Telephony, Diagnostics) is in none of them: 19 manifests of the 361 a
deployment can mount, four of them acting, that no guard had ever read outside
a boot. The boot's guards also stop at the first refusal, so the guards after
the label one had never run on those families either.

**A label says the way its call carries.** `update_watchlist_tool(tmdb_id, keep)`
keeps a film or takes it out; a line reading « watch list updated » would
withhold a fact the register holds. The label door (`effects/labels.py`) gains
a second kind of variant beside `_named` (amendment 2026-10-30):
`_WAY_VARIANTS` names, for a two-way act, the boolean argument that says the way
and the two suffixes of its wording (`…_kept`, `…_removed`, then `…_kept_named`
when the turn showed the film). Only a real boolean says the way: a value
nobody validated is never read as one. The neutral key stays, for a call that
does not say the way and for every row written before this amendment, which
still reads. The mark-as-read act, which carried its way since ADR-369, says it
by the same door (`…_read`, `…_unread`). The routine switch keeps one wording
for both ways, and rightly: its call inverts the state it observes and does not
know the way.

A film's call carries TMDB's NUMBER. Matched against every id field of every
published item, a bare number could name an item of another kind, so
`item_title(identifier, field=…)` looks it up under its own field alone, and a
flag is never an id (`True == 1`). The number is read on each published item and
on what the item holds inside: a broadcast carries the film it airs, so a film
kept from the TV guide is named by its own title, never the programme's. A
string id is still read on the item alone.

**The boot step is run with every gate open.**
`tests/unit/infrastructure/startup/test_boot_step_every_gate_open.py` asks a
fresh interpreter to run `init_agent_registry` itself, never a copy of its
sequence, with every gate of the catalogue open. Two nets keep it from going
blind in its turn:

- the gates are READ from the code that mounts the catalogue (any `*_enabled`
  setting named by a module that registers a manifest, by the tool registry or
  by the boot step): a hand-written list missed `diagnostics_enabled` the day
  it was written, read through another accessor than the one searched;
- every `ToolManifest` alive once the modules that build one are imported must
  be in the catalogue the guards read, or be declared `NOT_MOUNTED` with its
  reason: a gate of another shape cannot hide a manifest in silence.

**Limits, stated.** The test proves the guards of the boot STEP, not the boot:
the lifespan's other steps, the database and the network are a running
container's to prove. A manifest built inside a function and kept nowhere is
invisible to the census. Opening every `*_enabled` setting of the model at once
is not possible (`PUSH_RELAY_ENABLED` refuses to load without its keys), which
is why the gates are the catalogue's.

Evidence: `test_effect_label_two_way.py` (each way, a film shown or not, a call
that does not say the way, the six languages), `test_effect_label_targets.py`
(a number under its own field, a flag that is no id), the existing
`test_effect_label_parity_guard.py` (the web's keys and placeholders are the
backend's), and the boot-step test: red on the missing label with the
boot's own words, red again with `media_enabled` left shut (seven manifests
named). The development container then started to `application_ready`.

## Amendment 2026-12-03 — a notification is filed under its run's authorship, and its line names its kind in words

**What was measured.** Auditing News and Media against the three registers (owner
request, 2026-12-03): the proactive seam claimed every notification as
`proactive`, a rule written when only sweeps notified. Four surfaces now tell a
person what THEY asked to be told through the same seam: the airing alert of a
kept film, the weather alerts, a followed ticket's run, and the sweeps. On the
development instance, fourteen ticket runs filed their decision and readings
`scheduled` and their notifications `proactive`: one run in « mine » and in
« Initiatives » at once. An airing alert's notification would have done the same
(none had been sent there yet). And each notification line read « Notification
envoyée (media_airing) »: a task type in a register, which shows no technical
name.

**The call site says who set the notification in motion.** The seam
(`send_proactive_notification`, its adapter, `proactive_notification_effect`)
takes `source` (`NotificationAuthorship`: `proactive` | `scheduled`), required,
as `track_proactive_tokens` does: a sweep is `proactive`; an airing alert, a
weather sweep and a followed ticket's run (following is off by default) are
`scheduled`, beside their run's decision and readings; an assignment notice, which
no flag gates, is told unasked and stays `proactive`. The seam imports nothing, so
a test holds its vocabulary to `EffectSource`.

**A notification is named by its title.** `core/i18n_effects.readable_label_key`,
read by `readable_label` (the journal, a turn's summary, the activity tool, the
radio) and by `render_effect_label` (every export), reads the stored neutral key
as `…proactive_notification_<kind>`, worded in six languages on both sides by the
title the person received (the French lines name « À la télé », « Alerte météo »).
It applies at READING, so the rows written before read the same; a
kind nobody worded keeps the neutral line. A guard reads every task type a
notification can be claimed under (literals, module constants, each
`ProactiveTask.task_type`) and refuses one without its wording.

**Given up.** The rows already written keep the authorship they were filed under:
a register is not rewritten.

Evidence: `test_out_of_turn_effects.py` (the declared authorship reaches the
claim, none is refused, every kind worded on both sides, a kind nobody worded),
`test_proactive_sink.py` (the seam and its adapter carry it; its vocabulary is
the register's), and one test per caller (`test_airing_alerts.py`,
`test_weather_alerts_runs.py`, `test_workboard_runner.py`, `test_service.py`,
`test_runner.py`), each red before the change.

## Amendment 2026-12-03 (b) — every act names itself in the reader's words, and every claim names its line

**What was reported.** The owner read, in the actions register of the production
instance: « Action « draft:application_action » exécutée », and asked which act it
was. It was an SMS settings change. `sms_ui_commands.py` claimed its row with no
label, so the reader fell back to the generic wording and put the row's raw tool
name in it. The audit that followed found the same class one level up: every
confirmed application operation (145 acting operations, 34 settings sections) read
« Action dans l'application : {target} », the target being the tool's name with its
underscores turned into spaces, so a French reader saw « create lia sms ingestion
token ».

**Each acting application operation has its own wording.** `_application_label`
names the operation by `effects.labels.app.<tool>` (`application_label_key`), a
static sentence in six languages on both sides (« Jeton SMS créé », « Created the
SMS token »), with the operation id as its only value: nothing from the title,
intent or before/after enters it. `assert_effect_label_completeness` now refuses
an acting operation whose wording a language lacks, so the boot stops on one.

**Every claim names its line.** An AST guard reads every `ClaimRequest(...)` under
`src` and refuses one that passes no `label` (or `None`), proven red on the SMS
settings before they passed one.

**The reader never shows a registered name.** `readable_label` reads a row written
under the former named wording through the operation it recorded; a row with no
label reads « Action sur tes SMS depuis les réglages » when its approval reference
says the SMS settings wrote it (`ui:sms:`), « Confirmation d'une action dans
l'application » for any other application row, and the generic wording with the
humanised tool name otherwise, never `draft:…` or a snake_case name.

**Checked beside it.** The consultations register names a consultation by its
domain: the 370 tools of the full catalogue fall into 42 domains, all translated
in the six locales, none unknown. The 251 action wordings exist in the six API
tables and the six web locales, and the 72 native builders render no technical
token. The notification kinds were already held by their guard (above).

**Given up.** A row the SMS settings wrote before this keeps the area, not the
operation: the operation was never recorded on it, and a register is not
rewritten.

Evidence: `test_application_effect_labels.py` (every acting operation reads as a
sentence in every language, the boot assert names a missing wording, legacy and
unlabelled rows), `test_every_claim_names_its_line.py` (red on
`sms_ui_commands.py:136` before the fix), `test_sms_ui_commands.py` (a settings
action reads « Jeton SMS créé », the secret absent), `test_application_named_effect.py`.

## Amendment 2026-12-04 — « nothing of the kind » is an answer, and a run outside the graph says its surface

**What was measured.** Production's decision register, 45 days, read-only: 13 tool
assists filed `failed`, each after a model call that succeeded. Their output sizes told
what they were: the seven « event from this mail » runs had written 122 to 146 tokens —
an empty form, `found: false` — against 486 to 592 for the six that filled one; the
« task from this mail » and « task from these words » failures, 132 and 83 tokens against
179 to 767. The assists had answered « there is nothing of the kind here », as designed
(ADR-372), and the door filed every refusal after a model call as a failure: its
`capture_spend_on_failure` reads any exception as « spent and did not deliver ».

**A refusal that IS the answer is filed `answered`.** `workbench/errors.py` declares
`REFUSALS_THAT_ANSWER` — today `ASSIST_NOT_FOUND` alone — and the assists' door bills a
run ending on one as an answer, then lets the refusal reach the person unchanged. Any
other refusal after a model call (`ASSIST_FAILED`, a provider's) stays a failure. A new
member is a decision about what an answer is, held by a test that names the set.

**A run outside the graph is counted under its surface.** `lia_decisions_total` said that
a background run failed, never which feature broke. `_write` now also counts each filing
of a `direct` run in `lia_out_of_turn_runs_total{surface, outcome}`, the surface being the
row's route (`unrouted` when its filer names none), exported at zero by the surface's first
filing; the label is bounded by the code that names routes (37 values in production), never
by a person's words. ADR-119's `OutOfTurnRunsFailing` reads it (amendment 2026-12-04 (b)).

Evidence: `test_door.py` (« nothing of the kind » billed `failed=False` — red against a
door whose declaration is emptied —, `ASSIST_FAILED` after a call billed `failed=True`, the
declaration pinned), `test_decision_recording.py` (a surface's first filing exports its
three outcomes, an unrouted run is counted as such, a graph turn is not counted by surface),
`test_effect_metric_label_bounds.py` (`surface` declared with its bound).

## Amendment 2026-12-22 — the effort a Claude structured call was sent with

**Measured.** The register read no reasoning level on 165 of the 166 calls of one Claude
model in ten days, and on none of the nine of another whose slot states one. A native JSON
request binds `output_config={"format": …}` at the call. Claude's client SENDS it merged
with the model's own `output_config`, which holds the effort, and LangChain publishes the
call's alone to the callbacks (langchain-anthropic 1.5.6, read on the installed client: the
request carries `effort` and `format`, the published parameters `format`). So the
parameters « actually sent » of every such call lacked the depth it ran at.

**Decision.** `capture_inference_params` also takes the parameters the model was BUILT
with, which LangChain hands the same callback (`serialized["kwargs"]`), and puts back
together what the client merges at the request (`inference_params._MERGED_AT_REQUEST`:
`output_config`, the model's first and the call's over it). Nothing else is read from
them: any other parameter of a call replaces the model's, and what is published is what
is sent. They pass the same allowlist, so a credential among them is never kept.

Evidence: `test_inference_params.py` (the level, the call's precedence, the digest, a
credential), `test_inference_params_capture.py` (the real client, asked nothing: its
request carries the effort, its published parameters do not, the record keeps the level).
