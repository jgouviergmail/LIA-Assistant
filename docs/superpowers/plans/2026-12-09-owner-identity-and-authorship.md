# Owner identity and authorship Implementation Plan

> **For agentic workers:** executed INLINE by the owner's request (no subagent), lot by lot,
> TDD, an exhaustive cold adversarial review at the end of every lot. No commit, no `git add`
> (owner rule).

**Goal:** every model call about the person knows who the person is, and every mail and
event says which side the person is on, whatever the provider.

**Architecture:** one identity door (`infrastructure/owner_identity.py`) read from the
database, one renderer, a guarded declaration per model-calling module; authorship marked at
the client boundary where a folder says it, annotated by one door from the identity, told by
the annotation projection; proactive discussions re-version and re-interpret what they must.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2 async, LangGraph 1.x, pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-owner-identity-and-authorship-design.md`

## Global Constraints

- No PII above DEBUG; the identity is never logged (ADR-317, `test_log_content_guard.py`).
- No session held across a model or provider call (ADR-304).
- Prompt text in `prompts/v1/` only, English, generic, examples in English (ADR-284).
- No new provider request inside a bounded read (`core/read_budget.py`).
- Every new registry has a completeness guard proved on a failing fixture.
- File size < 600 logical SLOC; complexity < 15; MyPy strict; no new cycle (F009).

## Review Focus

1. An account with no name, no connector, or an unreadable phone: the block says only what is
   known, never « none ». → Lot 1 tests.
2. A `From` header with a display name, case differences, several addresses, an empty or
   malformed header. → Lot 1 `owns_address` tests.
3. A mail sent to oneself (SENT + INBOX) and a draft: sent vs draft annotations; drafts never
   discussion evidence. → Lot 2 tests.
4. A received discussion fact keeps its version; an owner fact changes it once. → Lot 2 tests.
5. A checkpoint restored from before this change (no `owner_identity` key). → Lot 3 tests.

---

### Lot 1 — The identity door

**Files:** Create `apps/api/src/infrastructure/owner_identity.py`,
`apps/api/src/domains/agents/prompts/v1/owner_identity_lines.txt`,
`apps/api/tests/unit/infrastructure/test_owner_identity.py`,
`apps/api/tests/integration/infrastructure/test_owner_identity_read.py`.

**Produces:**
- `OwnerIdentity(full_name: str | None, display_name: str | None, addresses: tuple[str, ...],
  phone_number: str | None, phone_verified: bool)` (frozen); `OwnerIdentity.empty()`,
  `.is_empty`, `.owns_address(header: str | None) -> bool`, `.owns_number(number: str | None)
  -> bool`, `.fingerprint() -> str`, `.to_state() -> dict[str, object]`,
  `OwnerIdentity.from_state(value: object) -> OwnerIdentity`.
- `async read_owner_identity(db: AsyncSession, user_id: UUID) -> OwnerIdentity`;
  `async load_owner_identity(user_id: UUID) -> OwnerIdentity`.
- `owner_identity_block(identity: OwnerIdentity) -> str` ("" when empty).

Steps: failing unit tests (value semantics, parsing, rendering, state round trip, no log of
values) → implement → integration test on real PostgreSQL (user + active Google connector with
grant + inactive connector + Apple connector) → green.

### Lot 2 — Mail authorship everywhere a model reads mail

**Files:** `core/mail_vocabulary.py` (docstring + `is_draft`), `core/mail_authorship.py`
(key, `MailAuthorship`, view, text, `mail_authorship(message, owns_address)`),
`core/annotation_projection.py` (register), `domains/connectors/mail_authorship.py`
(`attach_mail_authorship(messages, identity) -> None`), Graph and IMAP clients (routed Sent
search, IMAP `\Sent` reads), `connectors/mail_listers.py` (+ `authorship` standing) and its
guard, `connectors/discussion_projections.py` + `discussion_sources.py` (authorship in the
excerpt only when the owner's, drafts dropped), `discussion_evidence_lines.txt` (nuances),
the chat mail tool, heartbeat mail context, briefing, relations fallback, mail analysis,
tool assists.

Tests: provider contract tests (Graph routed `in:sent`, IMAP Sent folder read), authorship
door (sent, draft, self-sent, received, display-name forms), annotation text, discussion
version stability (received unchanged, owner changed), lister guard on a failing fixture.

### Lot 3 — The identity in every model call

**Files:** `infrastructure/llm/identity_roads.py` + guard
`tests/unit/infrastructure/llm/test_owner_identity_roads.py`; state (`agents/models.py`,
`turn_preparation.py`, `api/service.py`, orchestration), `LiaRuntimeContext`; the builders of
every `STATED` module (response sections, ReAct context, planner, analyzer, initiative,
memories, open loops, journals, heartbeat, interests, discussions, psyche, meetings,
telephony synthesis, tool assists, reminders, peer delivery, briefing, relation debrief,
radio, mail analysis) and the `OUTWARD` writers' name source.

Tests: guard (complete, `via` calls the renderer, mutation proof), each builder renders the
block (one focused test per builder family), legacy checkpoint without the key.

### Lot 4 — Events

**Files:** CalDAV normalizer (`self` from the Apple ID), `discussion_projections.CalendarRecord`
(organizer kept), evidence nuance for `self`.

### Lot 5 — Proactive discussions repair

**Files:** `context_store/checkpoints.interpretation_signature` (identity fingerprint,
`interpretation-v2`), callers; tests on signature change.

### Lot 6 — Documentation and proof

ADR-412, `PROACTIVE_DISCUSSIONS.md`, `MAIL_REPLY_STATE.md`, CLAUDE.md (≤ 4 lines) +
`task docs:sync-agents`, living maps (6 languages) + `task docs:maps`, FAQ (6 languages),
`task lint`, fast unit suite, focused integration, Docker runtime restart, a free replay of
the incident's shapes through the real builders (fake model capturing prompts); a paid replay
only after the owner validates its budget.

### Review after delivery (2026-12-09, afternoon)

- The paid replay ran (budget validated): before, the incident's misreading; after, the mail
  read as the person's own. 0.0028 USD on a fictional dev account.
- The discussions' integration suite found `read_owner_identity` touching an instance the
  caller's session held with columns expired (`MissingGreenlet`): it selects its columns now.
- Lot 1 put the identity in `MessagesState`, and the ReAct setup stored its block in
  `react_system_blocks`: both are checkpoints, written in clear, while the phone number is
  encrypted at rest. The identity is now read for each run into `LiaRuntimeContext` alone
  (`with_owner_identity`), the ReAct loop places its block at each model call
  (`with_owner_identity_block`), and the roads guard refuses the identity in a graph state.
- The discussions' mail evidence marked authorship through the door that degrades to « nobody »
  while the interpretation was signed with the real fingerprint: it reads through
  `require_owner_identity` now, so a failed read closes the source (`unavailable`).
- Lot 4 read the person's invitation from an attendee marked `self` only: Graph marks none and
  states `myResponse`. The nuance reads `calendar_answers.own_answer` now, and the evidence keeps
  `myResponse`. Found beside it, older than this plan: the discussions' `EventMoment` refused
  Graph's wall times (no offset, zone apart), so one Outlook event closed the whole calendar page
  as malformed; the projection reads them through the providers' one door
  (`parse_provider_datetime`, ADR-380). A test now runs the real ReAct setup and model call in a
  compiled graph that checkpoints, and finds no byte of the identity in what the saver keeps.
- The reply writer (`OUTWARD`) framed every answered e-mail as received; a follow-up to the
  person's own sent e-mail (a reply to it goes to its recipients) would have answered and
  thanked the person. The chat's reply tool now marks the original, and the writer tells an
  e-mail the person wrote as theirs, with its recipients (`mailbox_reply_draft_prompt`).

