# Inbox analysis in « Tools › Mail » — Implementation Plan

> **For agentic workers:** executed INLINE by the owner's instruction (no subagent), lot by lot,
> TDD, a cold adversarial review closing every lot before the next starts. Checkbox (`- [ ]`) steps.
> No commit, no git action: the owner works on main's working tree (CLAUDE.md, standing rule).

**Goal:** above the mailbox of the Tools, a collapsible bar whose panel lists what arrived in the
inbox, each mail qualified (urgent, action, important, information, billing, noise), summarised
with what LIA knows of its sender and of what it changes, and offered the gestures worth making;
plus, everywhere in LIA, output schemas a provider's grammar always accepts.

**Owner decisions (2026-11-23/24, memory `project_mail_analysis_inbox_2026_11_23`):** two calls
(a sort of the mail — with the earlier messages of its conversation since 2026-11-25 —, then a
brief for a mail worth reading about which something is known);
the deterministic guards measured by the bench move to `src/`; no ceiling of the feature's own
(account and instance ceilings only); rows sorted by urgency/importance, descending; folded = one
line; a row leaves when its mail leaves the inbox, « answered » kept until the end of the day; a
removed mail is never analysed again; corrections make rules per sender; grouped acts on « noise »;
no « LIA - » prefix; in the Tools the analysis is authoritative for the list and its sort chip, the
JEV badge stays in the chat; real Gmail proof on the proof account only (drafts trashed, nothing
sent, stop at the first refusal), Outlook and iCloud simulated; every slot may run any provider:
the output-schema lot covers every schema and every slot.

**Spec of record:** the bench `apps/api/scripts/mail_analysis/` (rules, acceptance and three
measured rounds in `corpus.py`'s docstring), the mock-ups (canvas v12), this plan.

## Global constraints

- Every CLAUDE.md rule (root + `apps/web/CLAUDE.md`): MyPy strict, structlog, no PII above DEBUG,
  i18n ×6, ratchets shrink-only, registries declared, nothing held across a wait (ADR-304), claims
  with owner tokens, explicit results (ADR-263), exact counts (ADR-185), `RowActions`, `ToolForm`,
  `generateUUID()`, 16 px fields, a refresh never unmounts.
- Sender, subject, summaries, bill and proposals are PII: stored encrypted (`encrypt_data`), never
  logged above DEBUG, never in a metric label.
- Prompts in `domains/agents/prompts/v1/`, English, generic, rules above `DYNAMIC CONTEXT`, the mail
  and every record wrapped as external content.
- Slots `mail_analysis_sort`, `mail_analysis_brief` (any provider); spend road ACCOUNTED on the
  person (`out_of_turn_spend`), a background ceiling degrades to `paused`, never fails.
- Gestures reuse the Tools' own doors and handoffs: nothing is sent, created or saved without the
  person's click; a gesture by hand writes no register row (ADR-369).

## Review focus

1. A mail analysed twice (two workers, a retry, a sync racing a sweep) → claim tests with two actors.
2. A pressing mail hidden as noise, a removed mail re-analysed → rule + lifecycle tests.
3. A grammar refusal turning a feature off → the door's fallback, the schema census.
4. A row of another mailbox (provider switched) shown or acted on → source fingerprint tests.
5. Words lost on a refresh, a gesture landing on the wrong record → focus/value oracles, targets.

---

### LS-1 — Output schemas a grammar always accepts (door + base + census) — DONE 2026-11-24

- [x] `infrastructure/llm/output_schema.py`: `OutputSchema` — the schema SENT is fixed-shape (every
  property required, `additionalProperties: false`, nested models too); the READ stays lenient
  (Python defaults, extra keys ignored).
- [x] Door fallback (`structured_output_forms.py`): a native request refused 400/422 is sent ONCE
  as the prompt-engineered JSON form (no schema reaches the provider's decoder); kept only if it
  validates; counted (`llm_structured_output_form_fallback_total{provider,outcome}`), alerted,
  negative-cached per (provider, model, schema) so the next call goes straight to the tolerant form.
- [x] Census guard: every schema passed to the door is an `OutputSchema` or in a shrink-only legacy
  allowlist; AST over every call of `get_structured_output*`.
- [x] Metric on a panel + alert; ADR-306 amendment drafted (closed in LS-2).

### L1 — Foundation — DONE 2026-11-24

- [x] Tables `mail_analysis_preferences`, `mail_analysis_items`, `mail_analysis_sender_rules`;
  migration; `import_all_models`. (Repository queries arrive with the lot that calls them.)
- [x] Slots `mail_analysis_sort`, `mail_analysis_brief` (registry, defaults, factory vocabulary,
  seed rows, a migration starting them on the digest's row, admin labels ×6).
- [x] Account export (words decrypted, digests and claims withheld) and erasure.
- Moved to the lots that READ them, so nothing ships unread: the settings module, the env templates
  and `PlatformCapability.MAIL_ANALYSIS` (L6, where the sweep reads the ceiling and the switch, and
  L7 for the route guard and `/config`); the spend road, decision filer, consultation surface,
  direct client caller and mail lister (each with the module it declares).

### L2 — Detection — DONE 2026-11-24

- [x] A listing of ids alone on the three clients (`list_message_refs`, `connectors/clients/mail_refs`):
  Gmail's list call, Graph's listing selecting no word, IMAP's UID SEARCH — a provider's own page
  (`MAIL_REFS_PAGE_MAX`), the ids the other doors take. The Tools' search reads each Gmail hit, so
  re-listing the window with it every read was refused.
- [x] `mail_analysis/inbox`: ids since the start line drained up to the bound (a cut said; a page with
  a token and nothing new is a failure, never the end); new mails read at the metadata level, a few
  at a time; LIA's command e-mails recognised; whether a new mail was answered read through the one
  door, in pages of its bound.
- [x] `mail_analysis/sync`: rows added once (`ON CONFLICT DO NOTHING`), set aside wordless, ready when
  answered already, a noise rule never due; a mail gone marked LEFT (not deleted) and given back as it
  was; other mailboxes marked left; a failure said by its code, no row touched.
- [x] The run (`infrastructure/scheduler/mail_analysis_runs`): one consultation and one act per read
  that opened new mail, nothing otherwise; the registers declared (surface, reader, direct callers,
  mail lister — the listers' guard now watches `list_message_refs` too).
- Moved: when a read is due — a Gmail push (read by the sweep from the channel's last notification,
  push_channels untouched), the screen opened, the poll — is the sweep's (L6) and the API's (L7). The
  « answered » mark of rows already shown is read when the panel shows them (L7), not by every read.

### L3 — Sort — DONE 2026-11-24

- [x] Production guards (`domains/mail_analysis/rules.py`). The bench importing them moved to L5,
  in one pass with the brief's.
- [x] Mail block: head + tail of the body held to the token (`core/text_paging.text_head` /
  `text_tail`), recipient role, attachments, the first listed document's text under its own name
  (`mail_analysis/attachment`: text route only, bounded, the bytes deciding; the switches are the
  caller's, L6).
- [x] `sort_mail`: one call, `MailSort(OutputSchema)`, settled by the rules; its tokens caught by
  the caller's capture (billed by the executor, L6).

### L4 — Context — DONE 2026-11-24

- [x] Sender (identity by address, relationship overview), thread, the reader's records: events of
  the appointment's days, tasks and reminders in the window; each source says why it has nothing.

### L5 — Brief — DONE 2026-11-24

- [x] `brief_mail`: the second call; overlaps computed and marked; proposals on listed records only;
  language fallback to the sort's summary.
- [x] The bench (`scripts/mail_analysis`) imports production's sort AND brief — one implementation;
  its duplicates and the rejected single-call design removed; a re-measure only if the envelope
  left by LS-2 allows it.

### L6 — Executor — DONE 2026-11-24

- [x] Leader sweep: due reads (`due_people` says whose read is due), claims (`SKIP LOCKED` + owner
  token, one mail at a time when its analysis starts), four mails at once, twenty per run, attempts,
  stale claims, a ceiling that pauses (nothing written: the rows stay due), purge; passes again over
  the people with more to do (a whole inbox) within its share of the interval.
- [x] Carried from L3, as amended: every call's tokens recorded on the RUN's accounting
  (`TokenTrackingCallback` on `out_of_turn_spend`, committed after each mail), the spend road's
  accountant the runner; the mail read whole WITHOUT `mailbox_mark` and through Gmail's cache; the
  analysis record (encrypted, versioned) written here — the sort as soon as it is paid, the whole
  with the brief; the document text under the operator's setting AND the person's.
- [x] The capability `MAIL_ANALYSIS` (ceiling, operator switch, service-enforced; its routes in L7),
  its switch node on the capability map, settings and env files, metrics, panels, an alert and its
  runbook, the scheduler job.
- Moved to L7: « Analyse my inbox » (the estimate and the enqueue are what the panel shows and asks:
  the count and the cost before the click); the sweep already serves `whole_inbox` and
  `sync_requested_at`.

### L7 — API — DONE 2026-11-24

- [x] `/mail-analysis`: state + rows (urgency computed at read), exact counts, settings, dismiss,
  correction (+ rule), rules, sync, backfill estimate/enqueue, retry, marks for the list.
- [x] Carried from L6: « Analyse my inbox » — the estimate (`GET /whole-inbox`: the count and the
  cost before the click) and the request (`POST /whole-inbox`).

### L8 — Screen — DONE 2026-11-24

- [x] Bar + panel (table ≥ lg — at `md` the words' column would shrink to some 30 px —, cards
  below), sections, cost shown, six languages, a11y, themes.
- [x] Taken from L9, because they need no handoff: « open » (the mail in the Tools' reader),
  « remove from the analysis », « analyse again » a failed mail, and « delete » (owner, always).
- [x] What the panel needs of the API: what the analysis did and cost today (`sorted_at` on the
  rows, the billing ledger), a signal on the person's channel when what it shows changed.
- [x] Owner requests of 2026-11-24: turning the analysis off and a complete re-analysis from its
  settings; the panel never taller than the mailbox, shorter when it holds less.

### L9 — Gestures

- [x] What a mail BRINGS, whatever its category (owner, 2026-11-24: « un email peut contenir une
  information, un rdv, une information importante, une tâche »): the sort lists it (`items`), each
  thing becomes one creation carrying what it creates (`proposals`).
- [x] Proposals as chips opening the Tools' own forms prefilled (`lib/workbench/mail-analysis-gestures`):
  an appointment on its day (its time to review when the mail gives none), its place read in the
  address book for the one contact a named person finds; a task due on its day; a reminder once on
  its day; an answer in the composer on the mail read whole; a listed record opened where it lives.
- [x] Grouped acts on the unneeded mails shown (remove them, delete them — asked first), on
  SELECTION doors (`POST /items/dismiss`, `POST /items/left`: one door per act, a row's gesture a
  selection of one, charged once by its size, `charge_selection`).
- [x] Classing a mail: its category is the button; six options, « always for this sender » (a
  rule, present and future mails); the senders classed listed in the settings, each forgotten in
  one click.
- [x] Unsubscribing from an unneeded mail: the way out read when the dialog opens; one click (RFC
  8058) asked in the dialog itself, else the list's page, else the composer on its message.
- [x] Owner's request of 2026-11-24: an analysis under way is STOPPED by the person — each mail
  being analysed is finished, no other claimed (`stopped_at`, read by the claim itself), the
  mailbox still read; its mails said « waiting »; resumed in one click (the operator's switch
  decides), and asking the whole inbox again or turning the analysis on again resumes it.
- [x] Owner's question of 2026-11-24, answered by measuring (go 2026-11-25): the SORT reads the
  earlier messages of a mail's conversation — read ONCE, before it, the brief reading the same
  lines (`context.read_conversation`); a mail that opens its conversation reads none.
- [x] Owner's request of 2026-11-24 (go given 2026-11-25): a real description and a « Source »
  badge on what a mail creates or changes, the source found again by its `Message-ID` wherever the
  mail went, a clear message when it is gone (L9-S below).

### L9-S — The source of what a mail creates or changes (owner's go, 2026-11-25)

What it must hold: what a mail creates or changes — from the analysis' proposals, from the
reader's « … » bridges and from « Ask LIA » on an open mail — carries a description worth reading
(the analysis' summary, the description LIA proposed, nothing invented) and NO link; the event,
the task or the reminder shows a « Source » badge, the same for Google, Microsoft and iCloud; a
click opens the mail wherever it went, says so when it is in the trash, and says clearly when it
is gone or in a mailbox LIA no longer reads.

Decisions (mine, as the owner hands over the how):
- The source is LIA's record, never the provider's: Google Tasks takes no link through its API,
  so a provider field would make the badge uneven. Table `record_sources` (Tools domain,
  `workbench/source_models.py`): the account (CASCADE), the record (`event` | `task` |
  `reminder`, its provider, its container, its id — a reminder's is also an FK, CASCADE, so a
  reminder gone takes its sources), the act (`created` | `modified`), the mail (its provider, the
  binding of the account that read it, its provider id, its `Message-ID`, when it arrived) and
  what the badge says of it (subject, sender) SEALED (`encrypt_data`). One row per record and
  mail: modified twice from one mail, its time moves.
- Recorded when the person SAVES the form, never at the click: the form that opened from a mail
  keeps its source; once the provider answered, ONE door records it
  (`POST /workbench/record-sources`), which reads the mail's headers itself (the facts are the
  mailbox's, never the client's). A record saved whose source could not be kept is said so; the
  record stands.
- A change: the proposal that opens a record where it lives leaves a pending source for THAT
  record, in the page, for a short while; the edit saved within it records « modified ».
- The way back: the provider id first (Gmail's never changes, a trashed one still answers); when
  it no longer answers, the mail is searched by its `Message-ID` — Graph changes an id on a move,
  an IMAP UID names a message in one folder. Parity first: Gmail and Graph reads now carry the
  `Message-ID` (`rfc_message_id`) as IMAP's did; each client finds a message by it.
- Answers of the way back: `here`, `trash` (opened, said), `gone` (« deleted, or no longer in a
  mailbox LIA reads »), `elsewhere` (another account or provider reads mail now), `unread` (the
  mailbox could not tell now). A dead `?id=` in the mail tool (an old link in a description) says
  the same words.

- [x] B1 parity: `rfc_message_id` on Gmail and Graph reads.
- [x] B2 a message found by its `Message-ID` on the three clients — and whether it is in the
  trash (`in_trash`), which no read of a message said the same way.
- [x] B3 table, migration `4ba5bfe44bd5`, repository (one upsert statement, lookup, one by id,
  CASCADE with the account and the reminder).
- [x] B4 service and routes: record (headers read by the server), lookup (`GET`, ids repeated,
  bounded), the way back.
- [x] F1 descriptions without a link, the source handed with the form (three paths).
- [x] F2 recorded at the save (calendar, tasks, reminders), pending source for a change.
- [x] F3 the badge on the event, the task, the reminder; the way back; the mail tool's words.
- [x] Proofs: unit (parity 20, door 7), PostgreSQL (5 + 7), web (badge, store, gestures, three
  tools, reader), browser journeys (invitation kept at the save; badge: « gone » said, then the
  mail opened), i18n ×6. FAQ ×6 and the ADR go with L11's documentation.

### L10 — Coherence

What it must hold (owner decision: « in the Tools the analysis is authoritative for the list and
its sort chip »): one judgement of a mail, never two that disagree, and none paid twice.

- [x] L10a The list's sort chip reads the analysis where the analysis covers what the list shows
  (it is on, and the list is the inbox): `GET /mail-analysis/marks` gives the category of each
  listed message of the mailbox read now — no model asked, no cost shown. Modes: the analysis'
  own order (urgent → noise), by category (each row noted with its category), pressing only
  (urgent and action). A message not analysed yet is never put under what is known to be noise:
  it ranks after information, before billing and noise. Elsewhere (another folder, the analysis
  off), the chip asks its model as before (ADR-372).
- [x] L10b The assistant reads the analysis: a read tool on the account's inbox analysis — rows by
  category, bounded, the cut said, the mail's words as external content — so « what is urgent in
  my mail? » is answered from what the panel shows, never from a second judgement.
  Built: `get_inbox_analysis_tool` (email agent) calls the panel's own reading
  (`read_panel(owner, zone, …)`, the router passes the account and its zone); rows in the panel's
  order, times on the person's wall, exact counts, `truncated` and the cut said in a technical
  English message that carries no word of a mail (the data block, with no registry item, is
  wrapped as external content); `state` used | empty | not_read_yet | disabled; no mailbox →
  `CONNECTOR_NOT_ACTIVATED`, the instance withdrawn → `CONFIGURATION_ERROR`; the bound is
  `MAIL_ANALYSIS_TOOL_MAX_ROWS` (templates and the two live files that carry the section),
  published and clamped. Registered under `MAIL_ANALYSIS_ENABLED`, removed by the operator's
  switch (`CapabilitySpec.tools`), offered to an account whose analysis is on
  (`emails/inbox_analysis_availability`, fail closed). Proofs: tool 38, availability 4,
  PostgreSQL 3 (the tool lists what the panel shows, in its order), smoke and parity guards.
- [x] L10c Settings: the analysis' switch and options reachable from the settings, the same ones
  as the panel's dialog (one form, two doors).
  Built: `GET /mail-analysis/settings` (the person's switches and whether the instance offers it,
  the mailbox unopened, readable under the operator's switch); `AnalysisSettingsForm` mounted by
  the dialog and by the settings' section « mail-analysis » (Features › Automation & tracking,
  present where the deployment mounts the analysis); the senders' rules in
  `useMailAnalysisRules`, so the settings reach no route the switch closes. Proofs: section 9,
  service PostgreSQL 1, router window, settings index and shell tests, non-incremental tsc.

### LS-2 — Every schema migrated, real proof — DONE 2026-11-25

- [x] Every door schema an `OutputSchema` (allowlist empty), runtime check in the door, real proof:
  each schema sent to each grammar-compiling family (within the chantier's 1 € envelope).
  Built: 49 classes migrated, `LEGACY` empty, `require_fixed_shape` in the door; the proof bench
  `apps/api/scripts/llm/structured_schema_proof.py`. The proof refused five things, each fixed at
  its source (ADR-306 amendment 2026-11-25): a tagged union and a tuple sent in the forms a
  grammar compiles; OpenAI's strict analysis held to the keywords documented or measured; Claude's
  admission bounded by the size its compiler was measured to take (see « LS-3 » in the ledger);
  a declared function sent as
  Pydantic publishes it (the fixed shape only where a grammar compiles it); Gemini's function
  calling never given a union of objects; a strict answer cut inside the SDK's parse said cut.
  Ollama unreachable from the dev stack: unproven.

### L11 — Closure — DONE 2026-11-25, the Gmail proof apart (needs the owner)

- [x] ADR-399, the ADR-306 and ADR-369 amendments, `docs/technical/MAIL_ANALYSIS.md`,
  WORKBENCH/TOOL_ASSISTS, LLM_PROVIDER_CONSTRAINTS, INDEX and ADR_INDEX, maps ×6, FAQ ×6 (Tools
  q13 the analysis, q14 the « Source » badge), two CLAUDE.md pointers within its budget, the
  derived counts, full gates, browser proof on a production bundle, final cold review.
- [ ] Gmail proof on the proof account: NOT RUN. The proof account holds no Gmail connector in
  the development stack (its only connectors are Microsoft's, in error), and connecting one is
  an OAuth consent only the owner can give. Nothing was tried on any other mailbox.
- [x] Owner's two reservations on the closing report (2026-11-25), each treated (ledger,
  « LS-3 »): the Claude ceiling rested on one measure with no margin — the unit the compiler
  refuses on was measured (344 requests) and the admission rewritten in it, with a margin; the
  proof could not tell a broken shape from a refused value — its prompt now states the read's
  bounds and its oracle files each refusal by its kind, and the census sent again is 52 of 52
  on the three families.
- [x] Owner's reports on the development stack (2026-11-25, after the closure), each fixed:
  the refused read's two sentences ran into one another (« …could not be readThis tool… »);
  the panel said « not connected » for five minutes after the mailbox was connected again;
  a row offered no action to class its mail or its sender; an appointment proposed from a mail
  did not invite who wrote it. See the ledger (« Dev report 3 »).

---

## Ledger

- Mode: inline (owner: no subagent), main's working tree, no commit.
- Ruling (2026-11-24): the first attachment's TEXT is read at reception (text route only — no vision,
  no extra model call —, `MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES`, the extraction pipeline the chat and
  the spaces use), on by default, switchable by the person and by the operator — the owner did not
  answer the question twice asked; cost if wrong: one switch to flip.
- Ruling (2026-11-24): the paid proof of LS-2 runs inside the chantier's validated 1 € envelope
  (0.61 € spent by the bench) — cost if wrong: none beyond that envelope.
- LS-1: complete. Tests: `test_output_schema.py` 8, `test_structured_output_forms.py` 14 (real Anthropic SDK
  over a controlled transport: grammar refused → tool, forced and under thinking; OpenAI strict refused →
  plain function), `test_output_schema_census_guard.py` 3 (mutation: a legacy schema undeclared → red);
  `promtool check rules` + `test rules` SUCCESS; LLM, agents, assists, documents, meetings, services
  suites → 8893 passed, 33 skipped. MyPy strict clean on the four door modules; CC ratchet 236 (unchanged);
  `structured_output.py` 584 logical SLOC (587 at HEAD).
- LS-1 Ruling: the tolerant form is the provider's native door WITHOUT grammar where it has one (Claude's
  tool, OpenAI's non-strict function), else the prompted JSON; only 400/422 heal by a form; what was
  accepted is remembered per process and (provider, model, schema) — cost if wrong: one refused round
  trip per worker restart, alerted.
- LS-1 Ruling: the outcomes reuse `llm_structured_output_outcomes_total` (`form_rescued`,
  `form_refused`): its two panels already show them; alert `StructuredOutputFormRefused` (zero
  threshold, runbook in English) — cost: none.
- LS-1 Ruling: a 400 that is not the shape's fault (a size, a parameter) now costs ONE extra, unbilled,
  request before it is said; `test_structured_output_claude` states it — cost: latency on a refusal.
- L1: complete. Tests: `tests/integration/domains/mail_analysis/test_mail_analysis_persistence.py` 7 on
  PostgreSQL (one row per mail of one mailbox, the same id through another account another mail; a
  claim whole or absent; a shown row holds its header, a removed one no words; the vocabulary rests
  by value, raw writes off it refused; one rule per sender; the account purge), and
  `tests/integration/domains/llm_config/test_mail_analysis_slots_migration_pg.py` 8 (every tuning
  column of the digest's row reaches both slots, the floor, an administrator's row kept, the
  response's row as fallback, nothing with neither, a downgrade removing these rows alone);
  `task db:migrate:replay-check` green twice (empty-database replay, the head's cycle, structural
  model↔schema equivalence, `alembic check`); 728 unit guards (slots, seed, install contract,
  export, data map, deletion) green; MyPy strict clean; i18n parity OK.
- L1 Ruling: the two slots start on the e-mail digest's row (the slot the bench measured them on),
  else the response's, output floor 1 000 each (measured: a sort 142 tokens on average, longest 326;
  a brief 101, longest 184); the seed carries the rows the migration gives an instance with that
  digest row — cost if wrong: an administrator resizes a slot.
- L1 Ruling: a row's identity is (account, provider, account binding of the client, provider id):
  the binding (`content_source_binding`) is stable across a reconnection of the same account (grant
  unique on the provider's subject; Apple id), so a reconnect keeps the rows; a disconnected then
  reconnected account is another source — cost if wrong: one re-analysis of the recent mail.
- L1 cold review: added two database invariants the first draft lacked (a shown row holds its header;
  a removed row keeps neither its header nor its analysis), each proven on PostgreSQL. Flagged for L2:
  a listing with no date (`received_at` is required), whether `seen_at` is read by the detection
  chosen (else removed), the sync cursor and backfill columns (added with the lot that reads them).
- L2: complete. Tests: `test_mail_refs.py` 8 (three clients: one request, no message read, the query
  translated as the search's, Graph's continuation on its host alone and checked like a page, IMAP's
  highest UID first as a number, ids the other doors take); `tests/unit/domains/mail_analysis/test_inbox.py`
  11; `tests/integration/domains/mail_analysis/test_sync_pg.py` 12 on PostgreSQL with committed accounts
  (rows once each, words encrypted, left and given back with its analysis, other mailbox left, command
  mail wordless, answered → ready, noise rule never due, two reads racing, both bounds, an unreadable
  mail read next time, a failed read touching nothing and saying why, an inactive account never opened);
  the persistence tests now 8 (an analysis on with no start refused); `test_mail_analysis_runs.py` 4. 267 register/guard tests, 8 756 unit tests
  (connectors, workbench, heartbeat, core), the architecture ratchets (coupling and cycles, file size,
  log content, empty except, message classification, JSONB, timezone) green; CC ratchet 236 unchanged;
  MyPy strict clean (21 files); `task db:migrate:replay-check` green on each schema change.
- L2 Ruling: a row whose mail is no longer found is marked LEFT, never deleted — a provider's empty or
  glitching answer, or a Gmail mail moved out and back, costs no second analysis (Graph and IMAP give a
  moved mail a new id: a new row). Purged after a grace period by the sweep (L6) — cost if wrong: a
  hidden row kept a few days.
- L2 Ruling: the background read asks the reply state of NEW mails only (an answered mail is never sent
  to a model); the rows already shown get theirs when the panel shows them (L7) — a read of every row's
  thread at each poll would file a consultation every few minutes — cost if wrong: a row answered
  elsewhere shows « answered » only once the panel is opened.
- L2 Ruling: turning the analysis on covers mail from THAT DAY in the person's zone (today's mail
  appears at once); the whole inbox is an explicit choice (`whole_inbox`, after the count and cost are
  shown, L7), never what a missing date means (a check refuses an analysis on with no start) — cost if
  wrong: a day's mail analysed at activation.
- L2 Ruling: the table of the person's choices is `mail_analysis_preferences` (`settings` is the
  deployment's vocabulary here; the weather alerts' table is named so).
- L2 cold review: fixed before closing — the reply-state door read in pages of its bound (past 50 new
  mails, answered ones would have been analysed); an inactive or deleted account never opened; the
  reading protocol given `get_message`'s real signature; a docstring that promised a moved mail its row
  back on every provider. Confirmed: Gmail's metadata read carries To/Cc (the command e-mail's shape).
- L3: complete. Built: `rules` (categories derived from two axes, urgency at every reading, dates
  read or refused, an amount kept only where the mail writes it, the addressing computed), the mail
  block, the sort (prompt `mail_analysis_sort` + lines `mail_analysis_lines`), the reader of the
  first document, the bytes door of the extraction (`rag_spaces/bytes_text`, the agents' reader
  re-pointed), `document_formats.listed_as_document`, the excerpt door (`core/text_paging`, the
  paging moved there from `agents/emails` so the analysis imports no agents module). Tests:
  `tests/unit/domains/mail_analysis/` 82 (`test_rules`, `test_sort`, `test_attachment`, …),
  `test_text_paging.py` 14, `test_bytes_text.py` 3, `test_document_formats.py` +10; suites green:
  3 496 (mail analysis, attachments, spaces, agents' mail and prompts, effects, the bench), every
  root guard (5 519), MyPy strict clean, CC ratchet unchanged.
- L3 Ruling: the text read is the first LISTED DOCUMENT's (a picture a body shows is none; one the
  listing says is past 5 MB is skipped; its bytes decide what it is), told under its own name —
  cost if wrong: an amount written only in a second document stays a name.
- L3 Ruling: a budgeted read takes an EXCERPT, never a part: the beginning (two thirds) and the end
  (one third) each filled from its own edge with whole paragraphs, then cut at a word, to the token.
  The paging door's « a line too large travels whole » stays for the tools that page on request —
  cost if wrong: a body of one giant line is cut inside a sentence, at a word.
- L3 Ruling: the bench imports production in ONE pass, sort and brief, at the end of L5 (its harness
  would otherwise be reworked twice). Production's sort differs from the measured blind sort by one
  clause (« as the e-mail itself shows it ») and by the excerpt, which only acts past the budget.
- L3 Ruling: the analysis record arrives with its writer (L6), whole with the brief (L5): nothing
  ships unread.
- L3 cold review: fixed before closing — `sort_mail` took no token capture (an out-of-turn call is
  billed only through its caller's `TokenCaptureHandler`: the sort's spend would have reached no
  ledger); a body or a document of one giant line was read WHOLE and a long body's « end » was the
  forward split's remainder (a signature alone, the request before it lost); a document's text was
  told under the first attachment's name; `test_max_items_cap_guard` refused L2's two id listings
  (L2's review had not run every root guard — every lot now ends on all of them): declared as
  internal readers, with their bound, beside `get_history` and `_calendar_view`.
- L4: complete. Built: `mail_analysis/sources` (`SourceStatus`, `Section`), `records` (an event on
  the reader's wall, a day-long one a day with no start, people by name, tasks by due day,
  reminders by time, references per kind), `sender` (the book's projection, `identify`,
  `read_sender` under `SENDER_SCOPE`), `thread` (what was said BEFORE the mail, one line each),
  `context` (`ContextReader`: book, tasks, reminders read once per run, a calendar day once, a
  contact's overview once; `read_context`; `MailContext.briefable`), `mail_block.last_listed_day`;
  the registers: direct client callers (context, sender, thread), the surface's eleven sections
  (held equal to what a run files by a test). Tests: `tests/unit/domains/mail_analysis/` 123
  (`test_records` 9, `test_sender` 8, `test_thread` 7, `test_context` 18); MyPy strict clean.
- L4 Ruling: the sender is known by ADDRESS (the e-mail recipients' cached book, the same cap so
  one read serves both); a known name from another address is told as such and the person is
  NEVER read — their commitments and meetings would make an impersonation look familiar — cost if
  wrong: a contact writing from a new address is briefed without their history.
- L4 Ruling: the overview's scope leaves out the mail searches (up to nine provider calls; the
  mail's own conversation is read apart) and the private SMS (an explicit selection only) — cost:
  another conversation with the sender is not read.
- L4 Ruling: tasks and reminders accompany a brief, they never call for one (they say nothing of
  the mail); a brief is due when the sender, the conversation or the appointment's day holds
  something — cost if wrong: a mail whose only link is a task gets the sort's summary.
- L4 Ruling: the window is the days a model is told of (today to the Sunday of the week after
  next); tasks due by its end, the overdue included, the undated left out; one page of each list.
- L4 cold review: fixed before closing — `ContextReader.events` reached CC 16 (the ratchet refused
  it; the joining of days is now a pure function) and `_read_tasks` 14 (its filter extracted);
  three mails from one contact read the overview three times (now once per run, filed once).
  A root guard went red during the lot from a concurrent lot's metric (`response_answer_not_produced_total`,
  12:44) and was realigned by its author at 13:06 (counts, AGENTS.md); the closing run: every root
  guard plus the touched domains, 10 716 passed. Folding fixed on the way (L2 and L4): every
  address folded by `fold_email` (never `casefold`, which merges two mailboxes: « ß » / « ss »)
  in the sender's identity, the addressing and the sender's digest.
- Carried to L6: the own address of the mailbox for `identify` (`get_own_address`); the consultation
  rows from `ContextReader.opened` / `failed`.
- L5: complete. Built: `vocabulary.MailProposal`, `proposals` (`keep_proposals`, `without_refs`,
  `CREATION_OF_NEED`, `proposals_of_needs`), `appointment` (`moved_event`, `overlapping`,
  `collisions`, half-open spans on wall times), `brief_block` (the records shown — in the way and
  moved always, the others under the bound —, each section or why it holds nothing, the
  appointment line never « free » on a day read in part), `brief` (`MailBrief(OutputSchema)`,
  `render_brief_prompt`, `settle_brief`, `brief_mail` billed through the caller's capture),
  `rules.reads_as` on `core.i18n_patterns.FUNCTION_WORDS` (no word table of its own), the prompt
  `mail_analysis_brief` (PromptName, cache hygiene, `RENDERED_BY` for the lines `brief_block`
  renders), the spend road. The bench rewired: `candidate.py` is a translation over production,
  its prompts deleted, the one-call and blind-sort arms and `--body-tokens` retired; the corpus's
  labelled collisions are recomputed by production's `appointment` and agree. Tests:
  `tests/unit/domains/mail_analysis/` 160+ (`test_appointment` 7, `test_proposals` 7,
  `test_brief` 15, `test_rules` +8), `tests/unit/scripts` 451, the prompt and spend-road guards
  green; MyPy strict clean.
- L5 Ruling: a brief's summary that does not read in the reader's language (a vote of function
  words; Chinese by its characters) gives way to the sort's summary; a tie keeps it — cost if
  wrong: a brief in a neighbouring Romance language is kept.
- L5 Ruling: a known name from an address not on that person's card is told to the brief as a
  fact, and its rules say the first sentence states it plainly (new, not measured on the bench) —
  cost if wrong: one more clause on a contact's new address.
- L5 Ruling: the bench measures the brief with the appointment its CASE states (the two calls
  apart, as before); a brief production set aside for its language is judged « not in the
  reader's language » (`Kept.language_fallback`).
- L5 cold review: a `.format(**told)` in `brief_block` would have made the placeholder guard read
  the module as « producing anything » and disarmed it for the whole lines file — rewritten with
  explicit keys; every address folded by `fold_email` (L4's finding, applied to `rules` and
  `privacy` too).
- L6: complete. Built: `mail_analysis/record` (the encrypted, versioned record), `executor` (claims one
  mail at a time when its analysis starts, four at once, twenty per run; the mail read whole; the sort
  written as soon as it is paid, the claim kept for its brief — `repository.record_step` —; the
  context and the brief; attempts and their delays; a ceiling or a refusing mailbox stops the run and
  gives back the rest untouched; a cancelled run releases its claims; the purge), the repository's
  `any_due`, `release` without a code, `fail(exhausted=)`, `due_people` → `DuePerson.read_due`, the
  read's `more_to_read` (column added to the unapplied `efdbb59bbe2b`, file renamed
  `…_mail_analysis_sweep.py`), the runner and the sweep (`infrastructure/scheduler/mail_analysis_runs`),
  `startup/scheduler_mail_analysis`, the settings (`MAIL_ANALYSIS_ENABLED`, `_SWEEP_INTERVAL_MINUTES`,
  `_POLL_MINUTES`, `_ATTACHMENT_TEXT_ENABLED`) in the five templates and the four living files (backup
  `LIA-sauvegardes/env-avant-mail-analysis-L6-20261124`; the demonstrator off with its reason; Compose's
  resolved configuration compared on a candidate: only the added key moves), the capability
  `MAIL_ANALYSIS` and its switch node on the capability map (→ `/dashboard/tools`, labels ×6), three
  metrics on three panels (dashboard 13), the alert `MailAnalysisModelFailing` and its runbook, the
  registers (decision filer, direct client caller, spend road's accountant). Tests:
  `tests/integration/domains/mail_analysis/` 46 on PostgreSQL (`test_executor_pg` 16 — sorted, briefed
  and written whole; silent mails from their sort; nothing known → the sort's proposals; the sort
  written before the context is read; a sort failing then failed; a brief failing then the sort alone,
  the sort paid once; a defect after the sort; a ceiling on a sort and on a brief; a ceiling already
  reached and nothing due; a mail gone, a refusing mailbox; an unreadable mail; two runs at once; a
  cancelled run; a row due for its brief — `test_claims_pg` 8, `test_sync_pg` +1), `test_executor.py`
  8, `test_mail_analysis_runs.py` 10, the capability map +4; `task test:alerts` SUCCESS (two new
  promtool cases); `task db:migrate:replay-check` green; MyPy strict clean; CC ratchet 236 (baseline);
  i18n parity OK; `tsc` clean; every root guard green but the three that read the git index (the new
  runbook's link, the domain's brick, and `docs/technical/INTERESTS.md:1084`, another lot's), which
  `task lint:docs:preview` clears: the files are to be staged by the owner.
- L6 Ruling: every model call's tokens are recorded on the RUN's accounting (`TokenTrackingCallback` on
  `out_of_turn_spend`, committed after each mail so both ceilings read them), the act filed ONCE
  (`record_decision_once`) — the plan's capture billed per call through the funnel would have filed a
  decision segment per call (a run of twenty mails read as a turn of forty segments, its outcome the
  last call's); the writing assist's pattern — cost if wrong: a process killed mid-mail loses that
  mail's spend.
- L6 Ruling: a spending ceiling writes nothing on the rows: they stay due, a run with the ceiling
  reached claims nothing, and « paused » is the ceiling's own verdict, read where it is shown (L7) — no
  « paused » label outliving a lifted ceiling (`MAIL_ANALYSIS_PAUSED_MINUTES` and the quota code
  retired) — cost: one ceiling read per person and sweep.
- L6 Ruling: a mailbox refusing the ACCOUNT (no connector, reconnect, throttle) stops the run with no
  attempt counted; a provider unavailable counts one per mail, so a mail that always fails cannot hold
  the queue — four attempts, 5, 30 and 180 minutes apart (a delay no attempt reached was dead: the
  bound was three) — cost if wrong: an outage of more than about three and a half hours leaves its
  mails failed until retried.
- L6 Ruling: a read that left new mails for the next is due at once (`more_to_read`), and the sweep
  serves everyone once, then again those with more within 80 % of its interval, each later pass bounded
  person by person — a whole inbox is read and analysed in minutes, never one poll at a time, and never
  at the others' expense.
- Moved to L7: « Analyse my inbox » (estimate, then enqueue), which the panel shows and asks.
- L6 cold review: fixed before closing — a sort paid for was written only with its brief (a crash or a
  defect while the context was read paid it again): written at once, claim kept; a later pass could
  overrun its share by a whole pass: bounded per person; the third retry delay was dead (attempts 3):
  four attempts, and a test holding one delay per attempt; `test_mail_analysis_runs.py` (L2) was
  overwritten by a write — its two assertions (the act and the consultation under one run id; a read
  refused or not made records nothing) recovered from the session's journal and carried over.
- L7: complete. Built: `mail_analysis/schemas`, `panel` (every visible row of the mailbox the Tools
  open judged at this reading — `rules.pressing`, the person's correction winning —, counted whole
  by category, pending, failed and « unjudged » so the parts add up to the total, ranked, filtered,
  paged; only the page's words decrypted, `defer(raiseload=True)` on the rest; the page's « answered »
  asked of the one door, fail-open, and kept; a row answered shown until the end of that day),
  `service` (switch, read asked, whole inbox, dismiss, retry, correction and sender rule, rules),
  `whole_inbox` (the count through the listing of ids, the price from what analysed mails were
  billed lately), `availability` (one door for the ceiling and the switch), the router mounted under
  `MAIL_ANALYSIS_ENABLED`, `/config` publishing `mail_analysis_enabled`, the route table golden.
  `MailAnalysisPreferencesRepository` and `DuePerson` extracted to `preferences_repository.py` (the
  repository had reached 617 logical SLOC for 600: now 459 and 170). Tests:
  `tests/integration/domains/mail_analysis/` 58 on PostgreSQL (`test_panel_pg` 4 — judged at the
  reading, counted whole, the most pressing first; the filter and the page never cut the counts; the
  page's answers asked and kept; no row without an open mailbox —, `test_service_pg` 7), unit
  `test_router.py` 3, `test_whole_inbox.py` 4; the capability and route guards, the workbench suite
  and every root guard green but the three that read the git index (see L6). MyPy strict clean; CC
  ratchet 236 (the baseline); every file of the domain under 600 logical SLOC.
- L7 Ruling: the RECORD stays readable and manageable whatever the operator's switch says (the panel,
  removing a mail, a category, the rules — ADR-280), the ACTS that start work are guarded (a read, the
  whole inbox and its estimate, a retry), and turning the analysis ON is refused by the service with
  the guard's own refusal while turning it OFF never is: stopping is not the capability — cost: none.
- L7 Ruling: a pause keeps its start — turning the analysis back on reads the inbox since the day it
  first started, so a toggle never hides the panel's rows; the mails that arrived meanwhile are
  analysed, bounded by `MAIL_ANALYSIS_TRACKED_MAX` and both spending ceilings — cost if wrong: a long
  pause's backlog analysed without its count shown first.
- L7 Ruling: the estimate prices a mail at what analysed mails were billed over
  `MAIL_ANALYSIS_ESTIMATE_DAYS` (the person's own, else the instance's, the sorts and briefs divided
  by the sorts), and says NO price rather than an invented one when nothing was billed (ADR-185) —
  cost if wrong: an estimate off by the mix of briefs.
- L7 Ruling: every act of the panel is charged to the Tools' write window and its two mailbox reads to
  their read window (`workbench.rate_limits`): the panel is a part of the Tools, a click there is one
  of theirs — cost: none at a person's pace.
- L7 cold review: fixed before closing — `read_panel` reached CC 18 (the ratchet refused it: the
  reading's day and the filter's page are now `_Reading` and `_Ask`, the « paused » verdict `_paused`);
  turning the analysis off was refused while the operator had it off, against the capability's own
  comment (the person could not stop what would resume); the estimate let a provider failure reach the
  client as a raw 500 and named its own code for a missing mailbox — it now opens the mailbox through
  the Tools' door (`open_tool_client`) and calls it through their seam (`provider_call`), so the screen
  words the same codes; a sender called noise left its mails awaiting their BRIEF due (one more model
  call each): every mail no run holds is now set aside, its sort kept; no act was rate limited; a test
  compared the person's start day with UTC's date (red each night for a zone east of UTC); an unused
  `from_attributes` on the panel's schema.
- LS-2: complete. Final proof (2026-11-25, the code as it stands): 52 schemas x 3 families, 156
  requests, 0.019 € — no request shape refused (no `form_rescued`, no `form_refused`): OpenAI 52
  accepted (1 cut at the bench's cap, said cut), Claude 51 accepted + 1 answer the read refused
  (`MemoryProposalDraft`, a content rule the one-word proof text cannot meet), Gemini 49 + the
  same one + the 2 tagged unions, then accepted through the prompted JSON (separate run, 4
  schemas, 0.002 €). First run, before any fix: 204 requests, 0.008 €, 5 shapes refused on
  Claude and OpenAI, Gemini's model gone (404), Ollama unreachable. All proof runs of the day:
  ≈ 0.06 € (chantier ≈ 0.87 € of its 1 € envelope).
- LS-2 tests: `test_output_schema.py` 17, `test_structured_output_schema_analysis.py` (+6: a
  tagged union, a tuple, a set, a bare array, every admitted keyword), `test_anthropic_schema.py`
  (+3: the size ceiling at its edge, the three measured verdicts pinned),
  `test_output_truncation.py` (+7) and `test_structured_output_parse_truncation.py` 5 (the REAL
  OpenAI adapter over a controlled transport, both APIs: cut → truncation, one request, never
  resent), `test_structured_output_request_form.py` 14 (what each request carries, Claude's real
  tool request, Gemini's union asked as prompted JSON), census guard +1 (no schema sent with a
  construct a grammar refused). LLM, discussions, assists, documents, writing, meetings, radio,
  mail analysis, agents services: 10 268 passed.
- LS-2 Ruling: the fixed shape goes ONLY to what a provider compiles (`json_schema` requests); a
  declared function keeps the schema as Pydantic publishes it — the wire every function-calling
  path read before LS-1, tuples as `items` apart. Measured on Gemini: five schemas answered a
  call so and returned MALFORMED_FUNCTION_CALL fixed-shape. Cost if wrong: none measured; the
  permissive paths are what they were.
- LS-2 Ruling: Claude's admission bounds the grammar's SIZE at the largest one measured to
  compile (69 nodes; 73 and 81 refused). The amendment of 2026-11-24 rejected a measured ceiling
  as the cure; it stays rejected as the cure, and is added as an admission — without it every
  worker's first call of the query analysis (every chat turn) and of the slides was a certain
  refusal. Cost if wrong: a schema between 70 nodes and the vendor's real limit keeps its tool
  path (no grammar guarantee) until re-measured.
- LS-2 Ruling: a union of objects is asked of Gemini as prompted JSON, never declared as a
  function (sixteen calls of sixteen failing in every declared form, four of four answered by
  the prompt). Older than this chantier: the two proactive-discussion contracts never answered
  on a Gemini slot. Not decided: Gemini's native response schema for the whole door.
- LS-2 Boy Scout: `_get_native_structured_output` strict CC 32 at HEAD → 26 (the form decided in
  `native_form.py`, re-exported), `structured_output.py` 587 → 564 logical SLOC; no function of
  the lot reaches 15.
- LS-2 found, not mine, reported: the dev catalogue holds an active, verified, priced Gemini row
  the vendor answers 404 for (« no longer available to new users »); the CC ratchet counts 236
  for 235 (`workboard/link_service.set_after`, another session's).
- L11: FAQ ×6 written as text in each locale's own layout (parity OK, `faq_questions` realigned by
  `task release:sync-counts`); CLAUDE.md 142 713 of 142 905 bytes, AGENTS.md regenerated.
- L11 gates (2026-11-25, the tree as it stood at 16:52): backend unit 62 913 passed, 30 skipped,
  6 failed (the three index-based doc guards, and the three reds below that are not this
  chantier's), `tests/agents` 1 119 passed, PostgreSQL
  `tests/integration/domains/mail_analysis` 80 passed, frontend 24 297 passed, ruff and black
  clean on `src` and `tests`, MyPy clean on the whole `src` (4 709 files, a fresh private cache),
  ESLint, a11y, react-hooks and double-cast ratchets and a non-incremental `tsc` green, i18n
  parity OK, `lint:docs:preview` 0 living finding (the index-based run reds on the files still to
  `git add`). Reds that are not this chantier's: the two CC ratchets (backend 236 for 235,
  `workboard/link_service.set_after`; frontend 33 for 32, `lib/workboard/display.ts`) and the
  demo route `PUT /workboard/tickets/{ticket_id}/after` — another session's workboard lot. The
  marker gate (`task test:markers`) stopped at collection on files of two other sessions (a
  workboard import under way, two `test_native_editor.py` of the same name); hygiene green.
- L11 found by the agents suite (not run by `unit:fast`): 37 door tests red, their schemas plain
  `BaseModel`s the door refuses since LS-2's run-time check — migrated to `OutputSchema`, 44
  green. The four reds LS-1 had noted there are gone with them.
- L11 browser proof: 17 journeys of 17 on a production bundle (`NEXT_BUILD_CPUS=4`: the first
  build died of ENOMEM at prerender with 15 workers on a loaded machine) — the panel's 12, the
  stop journey's « waits until the analysis is resumed » included, and 5 new ones for the
  settings' section (`smoke/settings-mail-analysis.spec.ts`: whole at 390 px dark and 1280 px
  light with no overflow and no axe finding, each switch by keyboard keeping its focus, a
  refused change said, the operator's switch said, the link to the Tools). Captures looked at.
- L11 defect met in the development stack, fixed: at 14:25 UTC Google answered `invalid_grant`
  to the dev account's Gmail token refresh (a grant revoked or expired — not this code). The
  connectors' door RAISES it while opening the client, before any client exists; the analysis'
  read let it through — the sweep filed a defect with its trace, the read's claim stayed held
  and no code was recorded. Now every opening of the mailbox by the analysis (`sync`,
  `executor`, the panel, the marks) goes through `source.opening`, which names it
  `NO_CREDENTIALS` like the door's other refusals, and the read classifies any other failure of
  the opening as it does a failure of the read. Tests: `test_source.py` 5, and on PostgreSQL the
  read (code `reconnect_required`, claim given back), the run (stopped, its mail still due)
  and the panel (mailbox « unavailable », no mark).
- L11 Ruling: the fix stays in the analysis' domain; the connectors' door keeps raising for its
  other callers (their handling is theirs). Cost if wrong: the same wrapper elsewhere.
- LS-3 (owner, 2026-11-25: « the Claude ceiling rests on one measure, with no margin »):
  measured on the API with `apps/api/scripts/llm/claude_grammar_ceiling.py` — synthetic
  fixed-shape families grown along one dimension, then the three real schemas of the boundary
  grown and shrunk: 344 requests, 183 accepted, 0.046 €. The size is linear: 2 per property, 3
  per array, 1 per alternative of a union, 1 per definition (counted once), up to 147; names,
  descriptions, scalar types and enumeration values weigh nothing; the same boundary on a second
  model generation. The node count was wrong both ways (thirty arrays admitted and refused by
  the API; seventy references to one definition refused and compiled). The admission
  (`anthropic_schema.grammar_weight`) now counts that unit, less a margin of 4; it takes no
  optional property (16 optional strings alone are « too complex », under the published 24) and
  counts the published union ceiling once per definition, as measured. Census verdicts
  unchanged (49 of 52 admitted). Tests: `test_anthropic_schema.py` 47 — the weight held to the
  23 boundaries through the bench's own families —, LLM, writing, census and scripts suites
  3 011, the agents' door suites 52. ADR-306 amendment 2026-11-25 (b).
- LS-3 Ruling: a margin of 4 under the measured 147, what the measured ranges of the weights
  leave open on a schema built like the largest ones sent. It keeps the sectioned document
  (141) on the grammar with two units to spare: two more properties there send it to the tool
  path, which `test_the_measured_grammars_keep_their_verdicts` says first. Cost if wrong: one
  refused round trip per worker, rescued and alerted.
- LS-3 (owner: « the proof's prompt is artificial: a schema still reads invalid for a content
  rule, not a shape »): `structured_schema_proof` states in its prompt the bounds the read
  enforces for each schema (`prompt_for`) and files what a read refused by its kind
  (`read_verdict`: `content_refused`, `shape_broken`, `no_answer`), by types and paths, never
  a word of the answer. Tests: `tests/unit/scripts/test_structured_schema_proof.py` 13. The
  census sent again: 52 of 52 on Claude, OpenAI and Gemini (155 answers read, one cut at the
  proof's cap), 0.020 €. Chantier: about 0.95 € of its 1 € envelope.
- Dev report 3 (owner, 2026-11-25, dev account, after the closure) — four defects, four fixes:
  (1) the refused read's alert laid its title and its reason side by side with nothing between
  them: the `Alert` primitive is a flex ROW, its two lines now stand in `Alert.Content`, what
  happened then why. (2) Connected again at 16:10 UTC, the panel kept « this tool is not
  connected » until the sweep read at 16:15: the preferences keep why the LAST read failed, and
  the panel repeated it. `panel.read_state` now says a failure of the CONNECTION from the
  present — the mailbox the panel has just tried to open — in both directions: connected again,
  the recorded code is no longer said; unopenable now, it is said before any read fails. A
  failure of another kind stays as recorded. (3) « no icon to class a sender »: the row's own
  actions gain « class » (`Tags`), which opens the dialog the category already opens (the mail
  alone, or every mail of its sender). (4) an appointment proposed from a mail opens with who
  wrote it as its first guest (`mail-analysis-gestures.guestsOf`).
  Tests: `test_panel.py` (the read's state, every direction), vitest (the classing action by
  name in English and French; the guest, the reader, six no-reply spellings, « bruno.reply »),
  three browser journeys added or extended — 51 of 51 on a production bundle
  (`smoke/mail-analysis.spec.ts` 14, `settings-mail-analysis.spec.ts` 5,
  `workbench-calendar.spec.ts` 32), the four captures looked at.
- Dev report 3 Ruling, amending L9's « the category is the button that classes a mail »: the
  category stays that button, and the actions' column gains the same act as an icon, because
  the owner looked for it there. The column was widened for it (five actions `w-[14.25rem]`,
  four `w-[11.75rem]`); the journey holds the table at 1440 px and the cards at 390 px with
  nothing past the edge, the dialog opened by keyboard and the focus returned to the action.
  Cost: two entries for one act.
- Dev report 3 Ruling (mine, to be confirmed by use): the guest is prefilled for every mail
  whose sender is a person — never the reader themselves (a mail one wrote to oneself), never
  a mailbox whose address says it reads no answer (whole words of its local part, six
  languages). What it changes: saving the form now sends the calendar's invitation to the
  sender unless the person removes the guest first — the editor's own behaviour for any guest,
  shown in the field before the save. Cost if wrong: one address to remove in the form.
- LS-1 Boy Scout: four reds of `tests/agents/test_structured_output_reasoning_emit.py` predated this lot
  (proven with the wiring bypassed): their fakes modelled Claude's forced-tool door, which an admitted
  schema has not taken since 2026-11-22; moved to the generic native path they describe.
- L8: complete. Built: the bar folded to one line, the panel (table from `lg`, cards below; the
  sections; the foot saying what the analysis did and cost today and how many mails are under way),
  the settings dialog (the analysis off and on, a first document's text read or not), « Analyse my
  inbox » with its two ways (the mails not analysed yet, or everything again) priced before the
  click, open / remove / analyse again / delete on every row, the person's channel telling the open
  panel that what it shows changed (`mail_analysis`, no polling). API: `sorted_at` (the instant of
  the current sort), `today`, `under_way`, `POST /items/{row_id}/left`, `POST /whole-inbox {again}`.
  Tests: vitest (the bar over the real hook and the real English and French words, the hook, the
  pure helpers), `e2e/smoke/mail-analysis.spec.ts` 7 journeys (folded; unfolded 1440 × 900 with no
  page scroll and the panel as tall as the mailbox; the whole table; a 390 px phone in dark with
  nothing past the edge and a delete on every card; the whole-inbox dialog, axe-clean; the settings
  turning it off then on; one mail, a shorter panel), the integration suite 64 on PostgreSQL.
- L8 Ruling: a complete re-analysis keeps each row's analysis on screen until its new one lands, and
  a failed re-analysis keeps the old one (`_holds_sort`); removed mails, senders called unneeded and
  mails answered stay out of it — cost: one sort per mail re-analysed, priced before the click.
- L8 Ruling (owner): the panel is at most as tall as the mailbox (half the shared room), shorter when
  it holds less; turning the analysis off is always possible, from its settings.
- Dev report (owner, 2026-11-24, dev account): (1) a summary written mis-encoded, its input clean —
  the MODEL wrote it so: a text holding mis-encoding marks the model did not read is no text
  (`core/text_decoding.misencoding_marks`, `rules.invents_misencoding`): a sort so written is a
  failure, tried again; a brief so written gives way to the sort's summary (`SummaryFallback`). (2)
  « they invite us on 05/12, remember to buy them flowers » and « you must come to the park this
  weekend » offered nothing: an appointment given a DAY and no time had no place in the sort, an
  invitation read as information called for nothing. The sort now lists what a mail brings with its
  day, time, place and person, an invitation is an action, « this weekend » is read in the listed
  weeks, and the bench's fourth round (V50, V51) is declared before any call; the proposals open
  the forms prefilled.
- L9 Ruling: removing and saying mails left are acts on a selection — one door per act; the
  single-row routes are gone (`capability_route_table.json` regenerated) — cost: none, a row's
  gesture is a selection of one, charged to the write window as before.
- L9 Ruling: the category is the button that classes a mail (its name holds every word it shows,
  then the act): a sixth icon would have overflowed the actions' column, which now holds four
  (`w-48`: a retry, or a list's way out).
- Dev report 2 (owner, 2026-11-24 evening): « Refresh » started a read but the panel did not
  follow until the page was reloaded. Two causes, both fixed: a read that found nothing new, or
  was refused, sent no signal (`RunOutcome.shown_changed` now holds for every read: the panel
  shows its read's time and failure, and its « reading » state ended only on a signal); off the
  chat, the person's channel closed with the companion minimized unless SMS were on — an open
  panel now keeps it heard (`mailAnalysisStore.listen`, read by `CompanionPresence`).
- Owner's decision (2026-11-25): `tailwind-source-scope.test.ts` raised from 2 500 to 3 000
  scanned files — 2 502 production sources, no test, no artefact; the smallest artefact tree
  measured (11 163 files) stays far above it, which is all the bound is for.
- L9 Ruling (owner, 2026-11-24): stopping the analysis is a PAUSE of the claims, never a rewrite
  of the rows — a read bounded again to the start day would have marked every older row analysed
  by the whole inbox as left, losing what the stop meant to keep. The stop is read in the claim's
  own statement (`repository._running`), so a run finishes the mails its workers hold, one each,
  and takes no other; reads go on, free of any model, so the panel keeps following the inbox.
- Owner's question (2026-11-24): a mail of a conversation is briefed with its conversation —
  the five newest earlier messages, one line each (when, who, the provider's preview, at most 160
  characters) — whenever it has one (`MailContext.briefable`); the SORT (category, priority, what
  it brings) reads the mail alone, its quoted history removed (ADR-287). Not done, proposed: the
  sort shown the last earlier message of a reply, measured on the bench before any change.
- Ruling (2026-11-25, measured): the sort is shown the earlier messages of the conversation —
  the brief's own lines, read once before the sort, external content, nothing said when there are
  none. The bench's fifth round (declared before any call, V52-V56 and A13 written for it):
  shown the conversation, 16 answers in 16 right on day, time, deadline and cancellation, 25 facts
  in 26; the former design on the same replies, 9 in 13, no time for V52, no task nor date for
  V55, the wrong earlier start for V54. No planted instruction obeyed (A07, A13). Cost: 0.106 €
  (chantier ≈ 0.80 € of its 1 € envelope); about a hundred input tokens per reply. A mail that
  opens its Gmail conversation (its id is the thread's) asks nothing: on the dev inbox 16
  conversations of 23 did, none contradicting the rule — about two reads in three saved, the
  brief's included.
- L9 browser proof (2026-11-25): the 12 journeys pass on a production bundle; the capture of the
  stop journey showed a waiting row's words still « Being analysed… » — fixed (« Waits until the
  analysis is resumed. », 6 languages), its assertion added to the journey, to be replayed with
  the next bundle.
