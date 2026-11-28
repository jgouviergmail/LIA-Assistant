# SMS sending through the iPhone — Implementation Plan

> **For agentic workers:** executed INLINE by the owner's instruction (no subagent), task by task,
> TDD, with a cold adversarial review closing every task before the next starts. Steps use
> checkbox (`- [ ]`) syntax for tracking. No commit: the owner works on main's working tree.

**Goal:** Send and answer SMS from LIA through a self-addressed command e-mail the person's iPhone
obeys, with the archive turned into person-grouped conversations, the assistant and a « Suggest a
reply » assist at parity.

**Architecture:** Sent messages are `out` rows of `sms_messages` (one reader per surface, each
declaring its direction), with their hand-off lifecycle in `sms_outgoing`. One sending door claims a
submission, then hands each recipient's e-mail to the active mail connector. Threads group by person
at read time from the identities the display reader already resolves. One predicate keeps LIA's mail
readers away from its own command e-mails.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, Alembic, PostgreSQL, Pydantic v2, LangChain/LangGraph
tools, `phonenumberslite` (new), Next.js 16 / React 19, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-18-sms-sending-design.md`

## Global Constraints

- Command e-mail: To = `get_own_address` of the active mail connector; Subject = the code,
  `SMS_SEND_CODE_LENGTH = 32` characters of `[A-Za-z0-9]`; body `text/plain` UTF-8, line 1 the E.164
  recipient, then the text; one e-mail per recipient.
- Line rules from `telephony/phone_numbers.py` only: `mobile_line` (valid, `MOBILE` or
  `FIXED_LINE_OR_MOBILE`) for new messages and suggestions; `reply_line` (valid, not `PREMIUM_RATE`,
  not `SHARED_COST`) for answers; region from `TELEPHONY_DEFAULT_COUNTRY_CODE`.
- States: `queued`, `sending`, `emailed`, `failed`, `unknown` — no state says « sent »; `unknown` is
  never retried.
- Defaults: `SMS_SEND_MAX_BODY_CHARS = 1000`, `SMS_SEND_MAX_RECIPIENTS = 10`,
  `SMS_SEND_MAX_PER_DAY = 50`, `SMS_SEND_MAX_PER_MINUTE = 10`; capability `sms_sending`
  (`SMS_SENDING_ENABLED`, true, false in the demonstrator templates).
- The code never reaches a log line, an export, a notification or a model.
- No new LLM slot: the SMS writer and the assist use `agents/emails/reply_drafting.LLM_TYPE`.
- Every CLAUDE.md rule applies (MyPy strict, structlog, no PII above DEBUG, i18n ×6, ratchets
  shrink-only, `generateUUID()` for page keys, 16 px fields, `RowActions`, `Disclosure`).

## Review Focus

1. A command e-mail reaching a model prompt because one mail reader forgot the predicate → the
   listers guard (Task 5) and a rendered-prompt assertion on the heartbeat and briefing paths.
2. A second SMS from a double click, a replayed confirmation or a retried `unknown` → idempotency
   and retry tests (Task 4).
3. A thread regrouped between two pages (contact refresh) mixing two groupings → `STALE_CURSOR`
   test (Task 3).
4. A national number typed with no region configured, or a landline typed → an explicit refusal
   shown on the chip, never a silent drop (Tasks 1 and 6).
5. Typed text lost when the conversation re-reads after a send → a value/focus oracle (Task 7).

---

### Task 1: What a phone line is

**Files:**
- Modify: `apps/api/requirements.txt`, lockfiles (`task deps:lock`)
- Modify: `apps/api/src/domains/telephony/phone_numbers.py`
- Modify: `apps/api/tests/unit/test_lazy_heavy_imports_guard.py` (`LAZY_ONLY`)
- Test: `apps/api/tests/unit/domains/telephony/test_phone_lines.py`

**Interfaces — Produces:**
- `LineKind = Literal["mobile", "mobile_or_fixed", "fixed", "voip", "premium_rate", "shared_cost",
  "toll_free", "other", "invalid"]`
- `LineReading(e164: str | None, kind: LineKind)` (frozen dataclass)
- `read_line(raw: str) -> LineReading`; `mobile_line(raw: str) -> str | None`;
  `reply_line(raw: str) -> str | None`; `deployment_region() -> str | None`

- [ ] Step 1: table-driven test over the 25 spellings measured on 2026-11-18 (spec § 3): every
  French mobile spelling → `("+33612345678", "mobile")`; `01 42 68 53 00` → `fixed`; `09…` → `voip`;
  `08 99…` → `premium_rate`; `0800…` → `toll_free`; `36179`, `112`, `+33 6 12 34 56`, `Alice` →
  `invalid`; `+1 415 555 0100` → `mobile_or_fixed`; `+49 151…`, `+32 470…`, `+41 79…` → `mobile`;
  with no region configured, `06 12 34 56 78` → `invalid` and `+33 6 12…` still `mobile`.
  `mobile_line` accepts only `mobile`/`mobile_or_fixed`; `reply_line` refuses `premium_rate`,
  `shared_cost` and `invalid` only.
- [ ] Step 2: run it, expect ImportError.
- [ ] Step 3: add `phonenumberslite` (latest release past the ADR-331 cooldown), `task deps:lock`,
  install on the host venv and in `lia-api-dev`; implement with a module-local lazy import.
- [ ] Step 4: `pytest tests/unit/domains/telephony -q` and the lazy-import guard pass.

### Task 2: The archive holds both directions

**Files:**
- Create: `apps/api/alembic/versions/2026_11_18_2000-<rev>_sms_sending.py`
- Modify: `apps/api/src/domains/sms/models.py` (`direction`, nullable `receipt_id`, CHECKs, partial
  index); Create: `apps/api/src/domains/sms/sending_models.py` (`SmsOutgoing`, `SmsSendingSettings`)
- Modify: `apps/api/src/infrastructure/database/registry.py`, `users/user_data_map.py`,
  `users/account_deletion_service.py`, `account_export/builder.py`
- Modify: `apps/api/src/domains/sms/repository.py` (`message_query(..., direction=...)`) and every
  caller; Create: `apps/api/src/domains/sms/message_readers.py`
- Test: `tests/unit/domains/sms/test_message_readers_guard.py`,
  `tests/integration/test_sms_directions.py`

**Interfaces — Produces:**
- `SmsDirection = Literal["in", "out"]`; `ReadDirection = Literal["received", "conversation"]`
- `message_query(db, owner, query, cursor, *, direction: ReadDirection, sender_digest: str | None
  = None, thread_digests: Sequence[str] | None = None) -> Select[tuple[SmsMessage]]` — a
  `query.sender_id` needs `thread_digests` (`ValueError("THREAD_DIGESTS_REQUIRED")`).
- `SMS_MESSAGE_READERS: Mapping[str, SmsReader]` (module → `RECEIVED_ONLY | CONVERSATION`, reason).
- `SmsOutgoing` columns per spec § 5.3; `SmsSendingSettings(user_id PK, enabled, code_encrypted,
  code_rotated_at, destination_digest)`.

- [ ] Step 1: guard test: every module importing `SmsMessage` outside `sms/repository.py` and
  `sms/models.py` is declared, and no declaration is stale.
- [ ] Step 2: integration tests: an `in` row without receipt and an `out` row with one are refused;
  `received` readers never return an `out` row (home summary, proactive candidates, hub counts);
  `conversation` readers return both, ordered on `(received_at, id)`; erasure, export and purge
  cover `out` rows.
- [ ] Step 3: migration (`direction` default `'in'`, CHECKs, `receipt_id` nullable, recreate
  `ix_sms_unmentioned` with `direction = 'in'`, the two tables) + models + registrations; migrate
  dev at once (`lia-api-dev` reloads models before migrations).
- [ ] Step 4: thread `direction=` through every caller per the declaration table of spec § 5.3.
- [ ] Step 5: `task db:migrate:replay-check`, unit fast, the new integration file pass.

### Task 3: Threads are people

**Files:**
- Create: `apps/api/src/domains/sms/threads.py`
- Modify: `sms/display_identities.py` (overflow returns `None` on request), `sms/reads.py`
  (`senders`, `list` with `sender_id`), `sms/display_reads.py`, `sms/read_schemas.py`,
  `sms/cursors.py` (identities fingerprint), `sms/management_schemas.py`,
  `sms/management_commands.py`
- Test: `tests/unit/domains/sms/test_threads.py`, `tests/integration/test_sms_threads.py`

**Interfaces:**
- Consumes: `display_identities`, `read_line` (Task 1).
- Produces: `group_key(sender: str, digest: str, identity: SenderIdentity) -> str`;
  `ThreadMap(fingerprint: str, keys: Mapping[str, str])` with `members(digest) -> tuple[str, ...]`
  and `ordinals() -> ColumnElement[int]`; `async thread_map(db, owner, statement, revision, *,
  assistant: bool) -> ThreadMap | None` (`None` beyond the bound).
- `SmsSenderView`: `+ senders: list[str]`, `+ latest_direction: SmsDirection`, `+ grouped: bool`;
  `SmsEraseRequest`: `+ thread_digests: tuple[str, ...]` (server-filled, private scope).

- [ ] Step 1: unit: `person:` for a resolved identity, `line:` for `+33 6…`/`06…` without identity,
  `raw:` for `AMAZON`; two spellings of one contact share a key.
- [ ] Step 2: integration: `Alice` + `+33 6…` received + an `out` row to `+336…` → ONE sender row,
  `total = 3`, label `Alice`; a thread read by `sender_id` returns all three; the next page after
  a relation rename answers `STALE_CURSOR`; above the bound the view answers `grouped = false`;
  a thread erasure deletes the three rows, refuses with `STALE_STATE` if an SMS arrived after
  preparation, and keeps `queued`/`sending` rows.
- [ ] Step 3: implement; the erasure stores the digests at preparation and resolves nothing under
  the owner lock.
- [ ] Step 4: SMS unit and integration suites pass.

### Task 4: One sending door

**Files:**
- Modify: `core/config/ingestion.py`, `core/constants.py`, `.env*` templates and live files,
  `feature_switches/registry.py` (+ `system_settings` key)
- Create: `apps/api/src/domains/shared/sms_command_mail.py` (alphabet, length, `mint_code`,
  `command_body(line, text) -> str` body builder, `is_sms_command_message(message)`)
- Create: `apps/api/src/domains/sms/sending_schemas.py`, `sms/sending_settings.py` (activation,
  reveal, regenerate, destination digest), `sms/sending.py` (door), `sms/sending_transport.py`
- Create: `infrastructure/observability/metrics_sms_sending.py` + Grafana panel
- Test: `tests/unit/domains/shared/test_sms_command_mail.py`,
  `tests/integration/test_sms_sending.py`

**Interfaces — Produces:**
- `OutgoingState`, `SmsAuthor = Literal["person", "assistant"]`
- `SmsSendRequest(recipients: tuple[str, ...], body: str, in_reply_to: UUID | None,
  idempotency_key: UUID)`; `SmsRecipientOutcome(message_id, line, state, error_code)`;
  `SmsSendResult(submission_id, outcomes)`
- `async send_sms(owner: UUID, request: SmsSendRequest, *, author: SmsAuthor) -> SmsSendResult`;
  `async retry_sms(owner: UUID, message_id: UUID) -> SmsRecipientOutcome`
- `async hand_off(owner: UUID, line: str, text: str, code: str) -> HandOff` (transport seam)

- [ ] Step 1: unit: the body builder round-trips accents, emoji, RTL, blank lines, `From ` lines and
  `\r\n`; the subject is the code byte for byte; the predicate needs self-addressing AND a
  code-shaped subject.
- [ ] Step 2: integration with a transport double: one claim for a group (caps and budget exact for
  all recipients); `queued → sending` committed before the hand-off; `emailed` / `failed` /
  `unknown` from the three transport outcomes; a double click (same key) sends once; `retry_sms`
  re-claims `failed` and old `queued` only, refuses `unknown`; a crash between recipients leaves
  `queued` rows; deactivation, a changed destination and the capability switch refuse before any
  claim.
- [ ] Step 3: implement; the transport reuses `open_active_client`, `get_own_address`,
  `send_email(..., is_html=False, single_attempt=True)` and `workbench.errors.refusal_for(error,
  act=True)`.
- [ ] Step 4: suites pass; `test_env_template_parity_guard`, metric ratchet, capability guards pass.

### Task 5: LIA never reads its command e-mails

**Files:**
- Modify: `apps/api/src/domains/connectors/mail_listers.py` and its guard test, every listed module,
  `apps/api/src/domains/heartbeat/gmail_delta.py` path
- Test: guard + one test per lister dropping a command e-mail; a delta made only of command
  e-mails queues no wake.

- [ ] Step 1: extend the guard: each lister calls `is_sms_command_message`.
- [ ] Step 2: per-lister tests (page refilled or cut stated).
- [ ] Step 3: implement; run the connectors, heartbeat, briefing, radio and relations suites.

### Task 6: Session routes and mobile suggestions

**Files:**
- Create: `apps/api/src/domains/sms/sending_router.py` (mounted beside `sms/router.py`)
- Modify: `apps/api/src/domains/email_share/recipient_match.py` (mobile projection), a new
  `apps/api/src/domains/sms/recipients.py` reusing the e-mail share memo
- Test: `tests/integration/test_sms_sending_routes.py`, unit tests of the mobile projection

**Routes:** `GET /sms/sending`, `POST /sms/sending/activate|deactivate`, `GET /sms/sending/code`,
`POST /sms/sending/code/regenerate`, `POST /sms/sending/destination/confirm`,
`POST /sms/sending/test`, `POST /sms/send`, `POST /sms/{message_id}/retry`, `GET /sms/recipients`.

- [ ] Step 1: tests: suggestions hold only `mobile_line` numbers (a contact with only a landline
  absent, a landline labelled « mobile » absent, an unlabelled mobile present); a typed number
  answers its E.164 or its refusal; code reveal is `no-store`; every route needs the session and
  both capabilities.
- [ ] Step 2: implement; rate windows from `workbench/rate_limits`.

### Task 7: The web

**Files:** `apps/web/src/types/sms.ts`; hooks `useSmsSending.ts`, `useSmsSend.ts`,
`useSmsRecipientSuggestions.ts`; components `settings/SmsSendingSettings.tsx`,
`sms/SmsComposer.tsx`, `sms/SmsRecipientField.tsx`; modify `SmsMessageList.tsx`
(`SmsMessageCard` out variant), `SmsSenderThreads.tsx` (conversation order + answer field),
`SmsFocusedMessage.tsx`, `SmsWorkspace.tsx`, `SmsBlockedSenders` usage, `RelationSmsSection.tsx`,
`workbench/contacts`, `useSmsReceivedToast.ts`; six locales.

- [ ] Step 1: vitest: compose to two recipients with mixed outcomes; reply from a thread keeps
  the typed text through the post-send re-read (Review Focus 5); the chip shows a refusal for a
  landline; activation shows the code and the Shortcut steps; regeneration asks first.
- [ ] Step 2: implement; Playwright journey (hermetic): activate, send, reply, keyboard only.
- [ ] Step 3: `task lint:frontend`, `pnpm exec tsc --noEmit --incremental false`,
  `task test:frontend:coverage`, ratchets.

### Task 8: The assistant

**Files:** `agents/sms/writing.py` (`draft_sms_body`), `prompts/v1/sms_content_prompt.txt`,
`agents/tools/sms_send_tools.py`, `agents/sms/send_manifests.py`, the four draft registries,
`emails/authorship.WRITING_TOOLS`, `orchestration/step_timeouts.TOOL_LLM_SLOTS`,
`services/turn_catalogue.py`, a shared contact-lines resolver extracted from `telephony_tools`,
`agents/sms` projections (direction, state), the spoken projection, the application operation
`sms_sending.update`.

- [ ] Step 1: tests: drafts in both engines; names resolve to `mobile_line` numbers (one, none,
  several); dictated words kept; the writer prompt renders every placeholder; unattended refusal;
  absent from the catalogue when inactive; read tools carry `direction`.
- [ ] Step 2: implement; registries' boot asserts and the authorship guards pass.

### Task 9: « Suggest a reply »

**Files:** `tool_assists/catalogue.py` (`SMS_REPLY`, `SECTION_SMS`), `tool_assists/sms.py`,
`tool_assists/router.py` (`POST /tool-assists/sms/reply`), consultation surface declaration,
the composer button.

- [ ] Step 1: tests: ceilings asked first, spend billed, read filed, consent required, the same
  words as `reply_sms_tool` for the same input (shared writer).
- [ ] Step 2: implement.

### Task 10: Documentation and surfaces

ADR-394, ADR-357 amendment, `ADR_INDEX.md`, `INDEX.md`, `SMS_INGESTION.md`, `SMS_QUALIFICATION.md`,
the iPhone guide, FAQ ×6, maps ×6 (`task docs:maps`), one CLAUDE.md line (`task docs:budget`,
`task docs:sync-agents`), `task release:sync-counts`.

- [ ] `task lint:docs` passes.

### Task 11: Gates, runtime proof, final review

- [ ] `task lint`; `task test:backend:unit:fast`; the SMS, connectors, heartbeat and agents
  integration files; `task test:frontend:coverage`; `task ci:fast`.
- [ ] Runtime proof in `lia-api-dev`: migrate, activate, send to a transport double, read the
  conversation, assistant draft.
- [ ] Cold adversarial review of the whole change; memory updated.

---

## Ledger

- Mode: inline (owner: no subagent), main's working tree, no commit (CLAUDE.md; owner's standing rule).
- Ruling: the ledger lives here, not in `.superpowers/` — that directory is not git-ignored in this
  repository and would pollute the working tree — cost if wrong: none.
- Ruling: the final review is a self-review (the owner forbids subagents) — weaker than a fresh
  reviewer; said in the final message.
- Pre-flight: T1 → T3/T4/T6/T8 (`read_line`, `mobile_line`, `reply_line`), T2 → T3/T4/T5
  (`message_query(direction=…, thread_digests=…)`, `SmsOutgoing`, `SmsSendingSettings`), T4 →
  T5/T6/T8/T9 (`shared/sms_command_mail`, `send_sms`, `retry_sms`): names consistent.
- Task 1: complete (tests: `pytest tests/unit/domains/telephony/test_phone_lines.py test_phone_numbers.py test_lazy_heavy_imports_guard.py` → 99 passed; black/ruff/mypy clean).
- Task 1: Ruling: `phonenumbers==9.0.40` (full), not `phonenumberslite` — the sandbox already pins the full package and both install the same module, so they cannot coexist in the dev environment; one version everywhere — cost: ~47 MB on disk in the API image (geodata never loaded).
- Task 1: Ruling: 9.0.43 refused — younger than the 14-day cooldown (D4).
- Task 2: complete (tests: `tests/integration -k sms` → 210 passed incl. the migration round trip; targeted unit domains → 5796 passed; `task db:migrate:replay-check` → OK).
- Task 2: Ruling: the dev database was migrated through two other lots' pending migrations (`f2b8d4e6a1c9`, `a3c7e5f91b24`, both idempotent and written for upgraded instances) to reach `2e1c95ce6744`: `lia-api-dev` had already reloaded the new SMS model — cost: none, reversible by downgrade.
- Task 2: Ruling: the assistant's reads and `relation_reader` keep/acquire their final directions now (assistant `received` until Task 8; relations `conversation`, `LineText.direction` added) — no `out` row exists before Task 4, so no surface shows a sent SMS undistinguished in between.
- Task 2: Boy Scout: `reads.list` CC 16 → 10 (two cohesive helpers); two OTHER lots' validators that crossed CC 15 decomposed (`live/session_store.__post_init__`, `workbench/schemas/mail_compose._a_change_or_a_creation`); CC ratchet locked 239 → 238.
- Carry to Task 4: erasure scopes must leave `queued`/`sending` rows (spec § 5.7) once the sending door exists.
- Reds seen in the full unit run, owned by other uncommitted lots, FIXED in Task 3 (owner's rule « a defect identified is fixed »): peers block release, place-route accounting, users deactivation (focus lifecycle coroutine), env templates `DISCUSSION_*_PROMPT_VERSION`, demo-instance coherence, bootstrap install contract (fishaudio), locale normalization (`world/remarks.py`), swallowed shield cancellation (`focus/runner.py`); the card reference corpus passed serially (xdist-only).
- Task 3: complete (tests: `tests/integration -k "sms_thread or sms_erasure or sms_reads or sms_directions"` → green; `task test:backend:unit:fast` → 60251 passed, 4 red: 3 from Task 4 files written during the run — fixed in Task 4 — and `HTML_CARDS.md` links to three UNSTAGED files of another lot (`weather_scene.py`, `lia-weather-scene.css`, `chat-place-weather-cards.spec.ts`): the remedy is `git add`, a git action left to the owner).
- Task 3: Ruling: a thread erasure refuses a deleted message of the prepared thread (`STALE_STATE`) but keeps messages that arrived after the preparation (the established snapshot rule) — cost: none, it is the existing contract.
- Task 3: Ruling: `display_identities` prefers a RECEIVED row's spelling as a thread's representative (`DISTINCT ON` ordered by `direction = 'in'` first) — a sent row's E.164 line would otherwise name the thread — cost: none.
- Task 4: complete (tests: `tests/integration/test_sms_sending.py` → 27 passed; `tests/unit/domains/sms tests/unit/domains/shared tests/unit/domains/connectors tests/unit/domains/workbench tests/unit/domains/relations` + guards → green; five mutations of the door each caught; `mypy src` clean; CC ratchet within 238).
- Task 4: Ruling: the provider-failure classification moved from `workbench/errors.py` to `connectors/act_refusals.py` (`classify_provider_failure`); `workbench.errors.refusal_for` reads it after its own codes. The SMS door importing the workbench closed a `sms<->workbench` runtime cycle (ratchet), and every type it classifies lives in connectors — one classification, never a second — cost if wrong: none at runtime (83 workbench + new tests prove the identical verdicts).
- Task 4: Ruling: the mailbox is opened ONCE per submission (`sending_transport.open_mailbox`): the address the claim checks against the activation is the one every recipient's e-mail goes to — re-reading it per recipient could send to a mailbox the iPhone does not watch — cost: none.
- Task 4: Ruling: a text holding an access secret (ADR-357's filter) is refused with `sms_text_sensitive` — the archive keeps no access secret, received or sent; the person sends it from the phone — cost if wrong: a false positive (a door code, a Wi-Fi password) cannot be sent through LIA.
- Task 4: Ruling: an answer goes to the line that texted (`sms_reply_line_mismatch`); a sender that is a name is answered on a MOBILE line — `in_reply_to` can no longer widen « mobile lines only » — cost: none.
- Task 4: Ruling: a reused submission key with other recipients or another text is refused (`SMS_SUBMISSION_REUSED`), never half replayed — cost: none (a client defect).
- Task 4: Ruling: the recipients run as a task the request owns to its end (`finish_owned_task`): a dropped connection does not stop the ones left (spec § 5.4) — cost: a request held open up to the hand-off bound per recipient.
- Task 4: Ruling: one bound, `SMS_SEND_HAND_OFF_BOUND_SECONDS = 120` (SMTP's four 30-second socket operations): a `sending` row older reads `unknown`; a `queued` row older than the bound times `sms_send_max_recipients` reads « not handed over » and is retryable — cost: after a crash, an untried recipient waits up to 20 minutes before its retry is offered.
- Task 4: Ruling: a send drops the relationship debriefs that read the SMS section (`forget_sms_debriefs`), as an arrival does — cost: one rebuild on the next open.
- Task 4: Defect of Task 2 fixed: `PersonalSms` carried no direction, so the relations page and the debrief/`get_person_overview_tool` evidence would have read a SENT SMS as one received from its recipient. `PersonalSms.direction`; the evidence block says `direction` (`received` | `sent`), names `sender` or `recipient`, filters by the scope's directions like relayed messages, and publishes `sms_total` only unfiltered (ADR-185); `local_blocks` decomposed (CC 17 → 11) — cost: none.
- Task 4: cold review fixed: each recipient bounded to 64 characters; a row another attempt holds is read as it stands (`_standing`), never answered « sending » by guess; the fold's day counts read each hand-off through `displayed_state` (a crash's leftovers counted where they are shown); Raises sections completed.
- Task 4: `sms_sending` capability: route-enforced, so `test_capability_route_wiring[sms_sending]` stays red until Task 6 mounts the routes.
- Carry to Task 7: the relations page's SMS section must draw `direction` (web type of `PersonalSms`).
- Task 5: complete (tests: the eleven listers' suites + `test_mail_listers_guard.py` (33) → `tests/unit/domains/{agents/emails,agents/tools,briefing,heartbeat,connectors,radio,relations,tool_assists,workbench,proactive_discussions,shared,scheduled_actions} tests/unit/infrastructure/scheduler` → 13419 passed; `mypy src` clean).
- Task 5: Ruling: ONE helper `shared/sms_command_mail.without_sms_commands(messages) -> (kept, dropped)` beside the predicate; `MAIL_LISTERS` gains `command_mail` (`DROPPED` | `SHOWN` with a reason) and the guard refuses a lister whose AST calls disagree with it. Only the Tools mail screen is `SHOWN` (the person's own client, no model) — cost: none.
- Task 5: Ruling: the guard also holds three readers BY ID whose message reaches a model: the chat's `get_emails_tool` (ids and whole-conversation mode), the Tools' mail assists (`read_message` refuses `assist_empty`, a conversation drops them) and the push wake (`heartbeat/wake_context.fetch_mail_metadata`, where the delta's headers are read — not `gmail_delta.py`, which handles ids only; spec amended) — cost: none.
- Task 5: Ruling: a page that drops command e-mails STATES the cut where it has a channel (the chat tool folds them into `set_aside_on_page`, its docstring — the model's tool description — says so) or FILLS past them where it pages (the writing style, bounded by `WRITING_STYLE_SENT_PAGES_MAX = 10`); the briefing and the heartbeat keep the mailbox's exact unread figure beside a shorter list — cost if wrong: a briefing card shows fewer than its usual count of unread mail while command e-mails are unread.
- Task 5: Ruling: the mailbox's unread figures (briefing, heartbeat) keep counting unread command e-mails: they are the mailbox's own figure and the owner refused any automatic cleanup in v1 — cost: an inflated unread count until the person opens or deletes them.
- Task 5: the `test_authorship.py::test_reading_the_marks_stays_linear_on_hostile_input[open_quote]` timing test failed once under xdist load and passes alone (11/11): timing-sensitive, unrelated.
- Carry to Task 8: `CapabilitySpec.tools` for `sms_sending` once `send_sms_tool`/`reply_sms_tool` exist.

- Task 6: complete (tests: `tests/unit/domains/sms` + `test_capability_route_wiring` + `test_capability_route_table_guard` + the route walk → green; `tests/integration/test_sms_sending_routes.py` → 10 passed; the full fast run's five reds fixed: golden table refreshed (`UPDATE_GOLDEN=1`), `served_routes`/`capabilities_closing` used by the route walk, derived counts realigned (`task release:sync-counts`, `task docs:sync-agents`), `briefing/fetchers.py` back under 600 SLOC; `HTML_CARDS.md` still links three UNSTAGED files of another lot — `git add` is the owner's).
- Task 6: Ruling: the composer's suggestions record no consultation — the person's own screen is not an AI act (owner decision 2026-10-30, the workbench precedent); spec § 5.6 amended — cost: none.
- Task 6: Ruling: `email_share/recipients` generalised to `DirectoryMemo[E]` + `projected_directory(...)`, shared by the e-mail and SMS suggestion doors: one read of the address book per account and window, one read counter each (`sms_recipient_directory_reads_total`); log events renamed `contacts_directory_provider_unreadable` / `contacts_directory_read_failed` — cost: none.
- Task 6: Ruling: the SMS windows reuse the workbench (reads, writes) and `email_share` (suggestions) settings — no new knob — cost: one tuning moves both surfaces.
- Task 6: Ruling: `sms_sending` closes every route but the fold's read, `deactivate` and the code reveal (ADR-280: the record stays readable, the stop always works); the status publishes every bound the door enforces (`max_recipients`, `max_body_chars`, `recipient_query_min_chars`, ADR-184) — cost: none.
- Task 7: Ruling: one suggestion-list primitive (`ui/suggestion-list.tsx`: `useSuggestionNavigation` + `SuggestionList`) under both the e-mail and the SMS recipient fields, never a second combobox — cost: none (the e-mail field's 100 consumer tests pass unchanged).
- Task 7: CORRECTION — no defect of another lot: the 11 `AdminBroadcastSection` reds (and, later, 206 reds across `src/hooks/__tests__`) were the known lowercase-drive trap: runs launched after `cd /d/…` leave relative `vi.mock`s inert EVEN THOUGH vitest prints `RUN … D:/…`; the same files are green from `cd /D/…`. The test briefly changed on that misdiagnosis was restored to HEAD, untouched.
- Task 7: cold review of the sending fold fixed three honesty defects: a status that cannot be read is SAID (`sms.sending.unavailable`), never read as « not offered »; a mailbox nobody named is never given a name or Gmail's delay (`connector_ready_unnamed`, latency only for a known provider); the Shortcut's values and the test need a ready mailbox and are not offered without one.
- Task 7: dead code removed: the eleven per-route `Cache-Control` lines of `sending_router` — `PrivateApplicationInputRoute` sets `no-store` on every answer of the router; a mutation proved the lines invisible to every test.
- Amendment 2026-11-19 (owner, mid-lot): « l'utilisateur pourra modifier l'email à laquelle envoyer l'email de SMS » — an address the iPhone's Mail receives at once (Outlook pushes, Gmail is fetched).
- Amendment: Ruling: another address is PROVEN by a short code the person's own mailbox e-mails to it, typed back in Settings › SMS; the sending code and the SMS texts never reach an address the person did not prove (a typo would otherwise hand a stranger the code and the texts) — cost: one more step when choosing the address.
- Amendment: Ruling: `destination_digest` covers the SENDER and the DESTINATION (the Shortcut checks the sender and listens on the destination): either changing pauses sending until the person confirms; activations confirmed before read « changed » once (dev only, unreleased) — cost: one confirmation.
- Amendment: Ruling: a command e-mail is recognised by its SHAPE — whole subject code-shaped, one sender, one recipient, nobody copied — no longer « self-addressed »: which addresses are the person's cannot be read from a message, and a self-addressed rule would let the copy in « Sent » (and the received copy, should LIA move to the other mailbox) reach LIA's readers. It also stops reading « to me and Paul » or « Paul copied » as a command — cost if wrong: a third party's mail to the person alone whose WHOLE subject is exactly 32 ASCII letters/digits is set aside from LIA's readers (and stated where a channel exists).
- Amendment: Ruling: `SMS_DESTINATION_CODE_LENGTH` 6, `_CODE_TTL_SECONDS` 900, `_MAX_ATTEMPTS` 5, `_RESEND_SECONDS` 60 — settings like telephony's spoken code, in the templates and the live env files; a wrong code is counted under the owner lock and committed before the refusal, the last allowed one voids the change; the code is an owner-keyed HMAC bound to the address it proves, compared in constant time — cost: none.
- Amendment: Ruling: a code whose answer was lost keeps the change typable (it may have arrived); one certainly never handed over drops it at once so the person may ask again — cost: none.
- Amendment: Ruling: one additive migration (`b8f2d6c41e73`) rather than editing `2e1c95ce6744`: the dev database already ran it, and downgrading would drop the sent rows' `direction` — cost: two migrations for one feature.
- Amendment: tests: `tests/integration/test_sms_sending_destination.py` → 14 passed (incl. no address or code in any log line); `test_sms_sending.py` + `test_sms_sending_routes.py` → 37 passed; transport 14, router 19 (two route mutations: the wrong act KILLED, the no-store one SURVIVED → dead code above); predicate 23.
- New owner requests 2026-11-19 (mid-lot), scheduled after Task 11, each opened by a survey of what every channel can carry (web push, Android FCM, the contentless iOS relay of ADR-246, Telegram, ntfy): Task 12 — Open / Reply / Delete on a received SMS's notification; Task 13 — a notification for each received e-mail (sender, subject) with the same three actions.
- Task 7: defects of this lot found by its cold review and fixed, each by a test that failed first: (1) the thread rendered NEWEST first — `projectLocalDays` always sorted descending, so the thread's `reverse()` was dead and its comment false; the projection takes an order (`'newest'` default for every other timeline, `'oldest'` for a conversation), `SmsMessageList conversation`; (2) the composer's length was an `aria-live` region rewritten at each keystroke — now it only describes the field, and one status announces how many SMS the text takes when that number changes (`sms.send.segments_*`); (3) removing a chip by its button dropped the focus on the page — it goes back to the field.
- Task 7: Ruling: the five web fallbacks `user?.timezone || 'Europe/Paris'` (four in SMS surfaces, one in the timezone selector; pre-existing) restated the server's default zone; one helper `lib/account-timezone.accountTimezone(user)` — the account's zone, the device's own until the account answers — cost: a page drawn before the account answers shows device-zone times for that instant.
- Task 7: tests: web suites touched → 364 files / 4132 passed (from `/D/`); new suites `SmsSendingSettings` (22), `SmsComposer` (6), `SmsSentActionsAndReply` (12), `SmsSenderThreads` (3), `useSmsSendGuards` (2), `lib/sms/sending` (38), `account-timezone` (2); mutations: unknown-retried, reply-loses-its-sms, both ref guards → all KILLED.
- Task 7: e2e: new `smoke/sms-sending.spec.ts` (Settings: switch, code shown on demand, another address proven by its code, the Shortcut follows; SMS page: « New SMS » to a contact's mobile line; keyboard only, 390 and 1280 px, axe scan, no overflow) + the nine specs opening an SMS screen now serve the sending status (`e2e/fixtures/sms-sending.ts`; the catch-all answers 501 otherwise) + `alert-filters`' SMS typed with its direction → 58 passed (1.8 min) against a production standalone bundle served from the dev container on :3100 (README procedure); `tsconfig.json` restored byte for byte after `next build` appended its dist, proof dist removed.
- Task 7: frontend gates: the hooks ratchet caught `RecipientCombobox` reading `navigation` before its declaration (the pick reset the highlight): the primitive now resets it after a mouse pick as after Enter; the CC ratchet caught `SmsSendingSettings` (19) and `SmsRecipientField` (16): decomposed into `SendingFold`/`SendingSwitch`/`RouteChanged`/`WhileOn` and two pure helpers (`offersFrom`, `refusalKey`) — 33 hotspots, baseline held.
- Task 8 (in progress): DONE — (a) `agents/tools/contact_lines.py`: the contacts search and person reading shared with the call, `resolve_mobile_line` (mobile lines among ALL numbers, several ask, an annotation retried) — 8 tests; `telephony_tools` imports the shared pieces under its private names (its 994 tests unchanged, green); (b) the assistant reads the CONVERSATION (`read_service` `direction="conversation"`, declared `CONVERSATION`), descriptions say who wrote each item and what `emailed` means — integration test; (c) ONE writer `agents/sms/writing.draft_sms_body` on the mail slot (`reply_drafting.LLM_TYPE`), `prompts/v1/sms_content_prompt.txt` (`PromptName`), the conversation as external data under `sms_context_token_budget` with the cut stated, the voice through a new `sms|` header (`writing_style.sms_block`: the e-mails' voice, never their greeting, sign-off or length) — 5 tests, placeholder guards green. TODO — the two tools, `DraftType.SMS` and its registries, the executor (key from the content + a nonce), `WRITING_TOOLS`/`settle_words`, `TOOL_LLM_SLOTS`, the turn catalogue's per-tool gate, unattended refusal, spoken projection, `CapabilitySpec.tools`.
- Task 8: the two tools and their card DONE — `agents/tools/sms_send_tools.py` (`send_sms_tool`, `reply_sms_tool`, `execute_sms_draft`), `DraftType.SMS` + `SmsDraftInput` (recipients resolved, words settled, a nonce), its registries (`display`, `preview_sms` beside the renderer, `summary_renderer`, `i18n_drafts` ×6 tables, executor registry, effect label `draft:sms` + `i18n_effects` ×6 + web ×6, activity `communicating`), the refusals worded (`SMS_SENDING_NOT_READY`, `SMS_SEND_CAP`, `SMS_HAND_OFF_UNKNOWN`, `SMS_NOT_HANDED_OVER`; `PARTIAL_SEND` reused; `SMS_DRAFT_REFUSED` declared generic), manifests (`SMS_SEND_TOOL_MANIFESTS`, bounds from the settings), `WRITING_TOOLS` + both authorship suites, `TOOL_LLM_SLOTS` (`emails_agent`), spend road `TURN`, cacheable prompt guarded (bound moved after the marker), the turn gate per tool (`sms/availability`: reads and the answer need consent, sending needs both switches, the activation and an active mail connector; each condition read only when a tool it guards is on offer), the read tools and the spoken projection say who wrote each item, step labels ×6.
- Task 8: Ruling: no per-recipient effect row: the effect gate already claims ONE `draft:sms` effect around the executor and replays its served result; the executor returns each recipient's outcome and the card's code (all handed over → success naming them; some → `PARTIAL_SEND`; none → `SMS_NOT_HANDED_OVER`; else `SMS_HAND_OFF_UNKNOWN`) — cost: the register shows one act for a group SMS, its outcomes in its result.
- Task 8: Ruling: the submission key is `uuid5(namespace, lines + body + in_reply_to + nonce)`: the executor never receives the draft id; a replayed confirmation replays at the door, an edited card is a new submission (never `SMS_SUBMISSION_REUSED`) — cost: none.
- Task 8: Ruling: no `@with_user_preferences` on the SMS tools (copied from telephony first): it read the account's preferences in the database at each call for a language `resolve_language()` already holds (ADR-323) — cost: none.
- Task 8: Ruling: unattended runs need no SMS-specific refusal: a `draft` card raised in a routine is « confirmation impossible » by the general gate (`nobody_can_answer`) — cost: none.
- Task 8: defects caught by its own tests and fixed: `str(ToolErrorCode.X)` named the class (« ToolErrorCode.X ») in every refusal — the failure helper passes `.value`; the send tool's docstring cut the dictated-words sentence across two lines (contract test).
- Task 8: tests: `test_sms_send_tools.py` 33, `test_contact_lines.py` 8, `test_writing.py` 5, `test_availability.py` 8, authorship + writing-tools contract green, preview characterization (two SMS goldens, reviewed), summary/typography 285, effect labels/activity/cache hygiene green; integration `test_sms_assistant_send.py` (once as the assistant, replay sends nothing, an edited card sends) and `test_sms_assistant_reads.py` (conversation) green; unit sweep over agents/sms/shared/core/llm/telephony + root guards → only `HTML_CARDS.md`'s three unstaged files of another lot (owner's `git add`).
- Task 8: Ruling: no application operation `sms_sending.update` (named by the plan, not by the spec): the owner decided sending is turned on EXPLICITLY in Settings › SMS, beside the Shortcut's explanation, so the assistant never turns it on; turning it off through the assistant would be a new capability, to propose rather than build unasked. `CapabilitySpec.tools` of `sms_sending` names both sending tools, so the generic capability filter withdraws them with the switch too — cost: the person turns sending off in Settings, the assistant can only say where.
- Task 8: complete (tests: `task test:backend:agents` → 1115 passed, exit 0; the unit sweep above green).
- Task 9: Ruling: ONE answer context (`agents/sms/answer_context.read_answer_context` → `AnswerContext(answered, thread, addressee)`) read by `reply_sms_tool` AND the assist, so the one writer is handed the same facts for the same message (spec § 9: « the same words as `reply_sms_tool` »); the writer is told whom the answer addresses AS THE PERSON SEES THEM (`display_name`), no longer the contact the line was resolved to — cost if wrong: a greeting may use the archive's name (« Maman ») rather than the contact's full name.
- Task 9: the thread-order test written in Task 8 re-implemented the transformation it claimed to check (it never called the reader): deleted, the real reader proven in `test_answer_context.py`.
- Task 9: Ruling: « Suggest a reply » may be pressed with nothing typed: `draft_sms_body` takes `instruction: str | None` and the static prompt says what an empty instruction means (« commit the person to nothing they have not said ») — cost: none.
- Task 9: Ruling: the consent is asked BEFORE anything is opened (`require_read(assistant=True)` on its own short session), so a refusal reads and files nothing; the gate's `SMS_CONSENT_REQUIRED` (now a shared constant) becomes the assists' `assist_consent` (403, a new workbench code with its sentence ×6) — never the generic « LIA gave no usable answer »; any other refusal of the gate stays its own — cost: none.
- Task 9: Ruling: the page knows the consent before the click: the sending status publishes `assistant_reads` (read from the stored preference by the one decider, `SmsPreferences.from_stored`), so the line SAYS why and links to Settings › SMS instead of asking (`WritingLine.blocked`, a generic « cannot be asked now » line of the Tools' writing assist) — cost: a consent changed in another tab reads stale until the page re-reads its status; the click then gets the honest `assist_consent` sentence.
- Task 9: Ruling: the route is `POST /tool-assists/sms/reply` on the assists' router (TOOL_ASSISTS + its window) under the SMS capability, NOT the Tools' (`WORKBENCH`): it is served from the SMS page — the route table says `[sms, tool_assists]` — cost: none.
- Task 9: Ruling: outside the Tools the writing lines read the bounds the assists already publish app-wide (`GET /tool-assists/selection`, read once by the selection provider: the same two settings every assist route enforces) through `useWritingAssistBounds`; no new endpoint — cost: none.
- Task 9: Ruling (coherence across surfaces): the composer of a NEW SMS offers the same rewrite/translate lines and dictation as the answer field; only an answer offers « Suggest a reply » (there is no thread to read otherwise) — cost: none.
- Task 9: DEFECT of lots 6-7 found by the web callers' guard (`capability-callers.guard.test.ts`, never run in Task 7's targeted suites) and fixed: six modules reached routes the `sms`, `sms_sending` or `telephony` switch closes with no door on the way (the world's focused message and archive, the relationship's SMS list, the SMS page, the settings fold). One door `lib/sms/availability.smsSendingAvailable` (the SMS and the sending switches, both spelled so the guard's one-hop read sees them) read where each act is rendered: `SmsReply`, `SmsSentActions`, `SmsWorkspace` (no status read while sending is off), `SmsSendingSettings` (same) and its test number (`telephony` door before `/telephony/identity`); `SmsFocusedMessage` reads the SMS door before its read (its OPEN_CHAINS line deleted, ceiling 64 → 63).
- Task 9: DEFECT of lot 7 fixed with it: « Retry » / « Send again » under a sent SMS were offered while sending was switched off or turned off by the person — buttons whose only answer is a refusal; they now stand only while the page's status says offered and on, the message itself staying (ADR-280).
- Task 9: tests: API `tool_assists/test_sms.py` 13 (catalogue, surface, the writer handed the thread, no instruction, consent refused before any read and said as `assist_consent`, other gate refusals unchanged, gone/sent/empty/failed, a failed read filed failed, the same facts as `reply_sms_tool`), `test_answer_context.py` 3, writer +1, router +4 (incl. the SMS and assists switches, the Tools' not needed), web pairing 15, route table regenerated (`[sms, tool_assists]`); `tests/unit/domains/tool_assists` 413, register/surfaces/metrics/LLM guards 4740; integration (status consent, assistant send/reads) 32 on PostgreSQL. Web: `SmsComposerAssist` 9, `WritingAssist` +2 (a blocked line asks nothing), sent actions +4, focused message +1, workspace +1, settings +2 → the SMS, settings, assist, world, relations suites and the callers' guard: 224 files / 1599 passed; the five door tests written after their code each proven by a mutation (door removed → KILLED, restored).
- Task 9: complete (tests: see the Task 9 test line; `task lint:frontend` → exit 0 after one CC fix: the blocked line pushed `WritingAssist` to CC 17, its dialog extracted as `LineDialog` → 33 hotspots, baseline held; `tsc --noEmit --incremental false` clean; eslint on every touched file clean).
- Task 10: complete — ADR-394 (new, English), ADR-357 amendment, `ADR_INDEX.md`, `INDEX.md` (ADR-394 row, the SMS document lines), `SMS_INGESTION.md` § Sending, `SMS_QUALIFICATION.md` § Sending (software evidence + the physical checklist, not yet run), the iPhone guide (an existing French document, edited in French), FAQ `settings.q33`/`q34` ×6 (count 34), maps ×6 (history entry 394; brick `f.sms` now sends: role and goal re-translated, `--restamp`), the « why » guide ×6, README, one CLAUDE.md line (budget 140948/142905), `AGENTS.md` synced, counts realigned (392 files, ADR-394 latest), spec amended (§ 5.1 From/To, § 5.2 digest and activation, § 5.5 predicate, § 9). Gates: `task lint:docs:preview` exit 0; `doc_facts` 0 drifted; mirror in sync; `doc_language` 0 new French; budget OK; findings register OK; maps up to date in the staged view; `task lint:i18n` OK. `task lint:docs` on the INDEX reports 16 links to files that exist but are not staged (13 of this lot, 3 of `HTML_CARDS.md`'s other lot): the remedy is `git add`, the owner's.
- Task 10: Ruling: `INDEX.md`'s ADR table lacked the rows of ADR-392 and ADR-393 (other lots): added beside ADR-394 — cost: none.
- Task 10: Ruling: the FAQ and the guide quote the application's exact labels (« Envoyer des SMS », « Envoyer un test », « Renvoyer », « Accès de l'assistant »…), checked against the six locales after a first draft quoted three wrongly — cost: none.
- Task 11: runtime proof in `lia-api-dev` on the PROOF account (`d7db1a08…`), the provider client doubled (the real door, transport, settings and archive ran on the dev database; nothing left the machine): activated (32-character code, offered); a person's send `emailed` to the mailbox's own address, subject IS the code, line 1 the E.164 line, two text lines; the assistant's card handed over, its replay sending nothing new; the conversation read back both sent rows (`emailed`, authors assistant/person); `sent_today` 2; sending turned back off as it was. Two sent SMS rows remain on the proof account (deletable from its SMS page).
- Task 11: lint sub-gates: `lint:backend` red on five ruff findings (three import blocks of files this lot touched, two in another lot's `test_place_route_accounting.py` that Task 3 had repaired), Black on six files (four of this lot, two `users` tests of another lot) and one mypy finding (an integration test still calling `_hand_over` with a code where the destination amendment passes a `_Route`): all fixed (the test double typed `UsageBatch`, never `object`) → exit 0; `mypy-debt`, `observability`, `cycles`, `cc`, `hygiene`, `lockfiles`, `ci-parity`, `wake`, `deps` → exit 0; `lint:frontend` → exit 0 after the CC fix; `lint:docs` → only the 16 unstaged links (preview clean).
- Task 11: cold review (self-review, no subagent — the owner's rule) found and fixed three defects of Task 9, each RED → GREEN: (1) a consent withdrawn between the check and the read surfaced as a generic failure — both reads now say `assist_consent` (`_said`); (2) a proposal longer than an SMS's bound could be submitted, only to meet a vague refusal — the composer marks the field invalid and hands nothing over past the bound; (3) « Suggest a reply » stood where the answer had no line (a sender known by name, none chosen yet; a short code or paying number) — the web offers it once a line is chosen, the API refuses an unanswerable number before any model call (`reads_as_number` + `reply_line`, the one predicate pair the page and the door already use).
- Task 11: gates — `task test:backend:unit:fast` → 60556 passed, 9 failed: 4 authorship drivers still patching the removed `_answered` (fixed: they double `read_answer_context`, 75 passed), 1 test written mid-run (green since), 1 timing test known to flake under xdist (green alone, Task 5's note), 1 audit-script cwd test reading files I was editing (green alone), and the two index-bound doc guards (the new files must be staged — owner's `git add`); integration (SMS, mail, connectors, heartbeat, email share, tool assists; sequential) → 658 passed, 1 failed: the SMS migration round trip did not replay the destination migration (a defect of the amendment, fixed: `b8f2d6c41e73` undone first, redone last → green), 8 world-mailbox errors from the `-k mail` filter needing an explicit disposable `TEST_REDIS_URL` (environment, not this lot); `task test:markers` OK (68579 collected); `task db:migrate:replay-check` OK (replayable from empty, structural equivalence, alembic check clean).
- Task 12 (owner request 2026-11-19): survey — the SMS notice reaches the in-app stream, each FCM device (a browser's web push, the Android shell's native notifications, the iOS shell's contentless relay) and ntfy; no Telegram. A browser draws two buttons at most; Safari (an iPhone web app included) and the contentless relay draw none; the Android shell would need a native release.
- Task 12: Ruling: the notification's click is « Open »; « Reply » and « Delete » are its two buttons where drawn; « Delete » runs the page's own two-step erasure with the person's session, from the worker (the reminders' snooze precedent: words and address travel with the push, the address checked by the worker; anything but an erasure that landed opens the message) — no token in a notification, no new unconfirmed route (ADR-357 holds) — cost: none.
- Task 12: Ruling: ntfy offers « Reply » as a `view` action (the door gains `NtfyViewAction`, generic); never an `http` action: a topic is the only secret there, and an act on LIA's data carried by it would be a capability URL — cost: no Delete button on ntfy.
- Task 12: Ruling: the in-app notice offers Open (its action), Reply and Delete (two buttons under its text), through `lib/sms/erase.eraseOneSms`, now shared with the page's trash (one implementation of the two steps in the app; the worker spells them in its own file) — cost: none.
- Task 12: the web callers' guard forced three more doors, each closing a chain the baseline held open: the in-app notice reads the SMS door (a late signal while SMS is off shows and reads nothing), the home SMS card offers « block » only behind it; `OPEN_CHAINS` 64 → 61 lines (`SmsFocusedMessage`, `useSmsReceivedToast`, `useSmsManagement`). The composer was split (`Recipients`, `MessageField`, `SendOutcomes`) to keep the CC ratchet at 33.
- Task 12: complete (tests: API notifications + transport + ntfy door + language tables + scheduler → 998 passed; ruff/black/mypy clean; web: service worker 4 files / 46 (16 new), `eraseOneSms` 6 (two guards proven by mutation), notice 8, page delete flow 65, dashboard 485, SMS components 81, callers and flags guards 20; react-hooks, a11y, double-cast ratchets hold; CC held after the split; documented: ADR-394 § 10, SMS_INGESTION, FAQ q33 ×6).
- Task 13 (owner request 2026-11-19): survey — mail push exists for GMAIL alone (Pub/Sub watch, `push_channels`, behind `GMAIL_PUSH_ENABLED`); Outlook (Graph subscribes OneDrive only) and Apple (IMAP) have none. A Gmail push today invalidates caches and queues a heartbeat wake (a paid decision); no per-message notification exists. A per-e-mail notice would hook at the wake's delta (new INBOX ids since the history id, headers already read by `wake_context.fetch_mail_metadata`), set LIA's own command e-mails aside (`without_sms_commands`), and reach the same channels; Open/Reply/Delete would open the Tools' mail screen and trash through the workbench with the person's session. Decisions only the owner can take (scope beyond Gmail, the content on third-party push services, which mail notifies) are asked before building.
- Task 11: e2e against a production bundle (README procedure; `tsconfig.json` restored byte for byte, proof dist removed): the ten SMS-touching journeys → 40 passed (1.3 min). The sending journey's `/config` now carries the capability map as the server publishes it (`sms`, `sms_sending`): without the map, the new sending door reads « not offered », as it must for a server that predates sending.
- Task 11: DEFECT of Task 10 found by the full web suite and fixed: the sentence added to the six « why » guides pushed each past its shrink-only length budget (`guides-structure.test.ts`: +25/+29/+10/+2/+13/+38) — the rule says a feature changes a sentence and what does not fit belongs to the FAQ or `docs/`, which already carry sending: the sentence was removed (guides 100/100).
- Task 11: the first full coverage run hung silently after its first file (its process idle for 15 minutes, no worker CPU): stopped, the orphaned vitest process killed, rerun with the verbose reporter.
- Task 11: full web suite with coverage (`vitest run --coverage`, the task's command with the API URL blanked) → 1676 files / 23108 passed, thresholds held (all files 87.62 % statements, 82.21 % branches), exit 0.
- Task 11: `task test:backend:unit:coverage` (the CI's sequential suite) → 60572 passed, 2 failed: the two index-bound doc guards (`test_doc_audit_adr_link_guard`, `test_doc_maps_guard`) — the new files must be staged (owner's `git add`), the staged view is clean (`lint:docs:preview`, `doc_maps --include-unstaged`); `task test:deploy` → 182 passed.
- Task 11: complete, with that one condition (staging) — Final review: self-review (no subagent tool, by the owner's rule): weaker than a fresh reviewer.
- Task 12: complete (see above). Task 13: NOT built — waiting for the owner's decisions (scope beyond Gmail, content on third-party push services, which mail notifies).
- Owner requests 2026-11-19 (after Task 12): (1) « Envoyer des SMS depuis LIA » placed under « Push immédiate à chaque nouveau SMS »; (2) the statistics include the SMS sent from LIA.
- Request 1: Ruling: the switch leaves the fold and becomes a line of the page shaped like the push's (`SendingSwitch`), its refusal and a paused route said beside it; the setup stays folded below, opening by itself after a SUCCESSFUL activation and on an address that is not the default (a fold never hides a value the person chose) — cost: a person who reloads with sending on finds the setup folded.
- Request 2: Ruling: ONE count door `domains/sms/sent_counts.sent_outcomes` (an aggregate over the settled states, the rows on their way judged by `displayed_state`), read by the statistics over the whole archive AND by the fold's last day, so two screens never disagree (ADR-185); `SmsSettingsView.sent` carries total / handed over / not handed over / uncertain / on the way — cost: none.
- Request 2: Ruling: `sms.usage` (« N SMS enregistrés ») becomes `usage_one`/`usage_other` « N SMS reçus »: the figure always counted received SMS only (`received_only`), and beside the sent ones « saved » would have read as both; the quota line stays the whole archive's, sent SMS included — cost: none.
- Request 2: Ruling: the sent figures show where sending is offered, or where anything was sent (a switch removes the act, never the record, ADR-394 § 9); the breakdown only when something was sent; nothing at all from a server that counts no sending — cost: none.
- Requests 1-2: cold review found a dead `fold` variable left in a refusal test by the move (eslint red): replaced by an assertion that a refused activation leaves the setup folded, proven on the mutant that opens it unconditionally; and no test tied the count door's two state lists to `OutgoingState`: `tests/unit/domains/sms/test_sent_counts.py`, proven on the mutant that forgets `unknown`. `SmsSettingsView` gained its docstring and field descriptions (touched class).
- Requests 1-2: documented — ADR-394 § 2 (where the switch stands) and § 9 (the statistics keep the record, one count), SMS_INGESTION (the page's order and figures), FAQ `settings.q33` ×6 (turn on « Send SMS from LIA » under the push; the statistics sentence).
- Requests 1-2: complete (tests: web SMS settings 18 + sending settings 27 + preference hook → 48 passed; full web suite `task test:frontend` → 1676 files / 23117 passed, exit 0, the 39 FAQ and locale guard files rerun on the final FAQ → 1480 passed; `task lint:frontend` → exit 0 (eslint, a11y / react-hooks / CC / double-cast ratchets, non-incremental tsc); `task lint:i18n` OK; e2e typecheck OK; the twelve SMS-touching journeys against a production bundle → 51 passed (`tsconfig.json` restored byte for byte, proof dist removed); API: SMS unit 157 + the count guard 2, SMS integration (statistics, last day) 6 passed, ruff / black / mypy clean on the SMS domain; `task lint:docs:preview` exit 0).
- Owner request 2026-11-19 (3): a « by sender » thread read oldest first (the conversation order of spec § 5.7) while every other SMS list reads newest first: « always newest to oldest ».
- Request 3: Ruling: the thread reads newest first; the answer field moves ABOVE the newest (it answers the newest), « Older messages » below the list, « Latest messages » above the history; the `conversation` option of `SmsMessageList` and the `LocalDayOrder` parameter it needed are deleted (no other caller: dead code); the Alerts SMS section keeps its explicit, person-chosen « oldest » sort — cost: a person used to answering at the bottom finds the field at the top.
- Request 3: complete (tests: thread 3, RED on the old order; SMS, relations, timelines 427; focus and every web guard 1320; `task lint:frontend` exit 0; e2e 53/53 against a production bundle, including a new thread journey at 390 and 1280 px; ADR-394 § 6 and spec § 5.7 amended; `task lint:docs:preview` exit 0). Not deployed: production runs the 19/11 morning tree.
