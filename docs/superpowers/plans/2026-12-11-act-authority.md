# Act authority: dispensing LIA from asking (chantier VII, 2026-12-11)

Owner decision (programme DEC-022, 2026-12-10): both forms. The durable form is granted per
act and per target, from a card or typed in a settings screen that lists and revokes; the
form said in a message is understood by MEANING, never by a word list in six languages, and
is withdrawn if it does not hold under measurement. A target that only external content
named always asks.

## What the code says today (verified 2026-12-11)

- Every native act asks through a DRAFT: no native tool declares `confirm`; MCP alone derives
  it (`infrastructure/mcp/registration.py:565`). 173 declarations `mutation_policy="draft"`.
- One decision on a draft: `nodes/draft_preapproval.decide_draft`, called once per node
  execution by `nodes/hitl_dispatch_node.py`.
- One door for a card's buttons, live and restored: `services/hitl/action_requests.draft_available_actions`;
  a click maps to its resume payload without a classifier (`services/orchestration/structured_decision.py`),
  precedent of a confirm variant carrying a field: `confirm_without_data`.
- Unattended, the effect gate refuses `draft` and `confirm` unless the scope is approved
  (`effects/gate.py`); a routine has nobody to answer (`nobody_can_answer`).
- The draft executor files every confirmed draft as `draft_critique` (`services/draft_executor.py`).
- MCP keeps its own durable choice (ADR-368) and the routine form its server pre-approval.

## Design

### The record (C1)

`act_authorizations` (package `domains/agents/authority/`, not a domain of its own: the
vocabulary reads `DraftType`, and `agents` reads the record — a separate domain would be a
cycle). One row per (account, act, target); `revoked_at` keeps a revoked grant readable for
the register's reference. A partial unique index holds one ACTIVE grant per triple.

- **Act**: a family the person recognises (« write by e-mail », « send an SMS », « create a
  task »…), covering the draft types that do it (an e-mail, a reply and a forward to the
  same person are one act). Declared in ONE registry, with its target kind.
- **Target**: what the act reaches — an e-mail address, a phone number, a site, a document,
  or the person's own space (`own`) when it reaches nobody else. Read from the BUILT draft,
  never from the tool's arguments, by one reader per draft type.
- **Never dispensed**, with a written reason: every deletion (owner), a host command
  (ADR-408 reviews it as written), what has its own durable choice (MCP tools, ADR-368; a
  script's hosts, ADR-298), the person's own act (a page handed over, ADR-403), any draft
  type or application operation not declared dispensable (default deny).
- A draft is COVERED when its act is dispensable and EVERY target it reaches holds an
  active grant for that act.

### Where it answers

- Attended chat: `decide_draft` answers « confirm » without the card when the draft is
  covered; the decision carries `approval_kind="standing_authorization"` and the grant id,
  and the executor files THAT instead of `draft_critique`.
- The card: a dispensable draft offers « Confirm and stop asking »; a second step in the
  card lists what LIA will no longer ask about and says the person stays responsible
  (ADR-368 §6). Only the button grants — no typed answer, no tool, no chat command
  (ADR-368 §7: from the chat, LIA asks more, never less).
- Settings › Authorizations: lists the active grants (act, target, since, from where),
  revokes one, and adds one (act + target typed, validated by its kind), with the same
  « what LIA will no longer ask » confirmation.
- Unattended (routine): the gate lets a draft tool build its draft when the account holds a
  grant for an act that tool produces; `decide_draft` then confirms a covered draft and
  REFUSES an uncovered one without raising an interrupt (nobody would answer it), with the
  gate's own unattended wording — never « cancelled ».

### The person's words (C4) and external targets (C3)

- C4: a judge (model call) reads ONLY the person's own message of the turn and the act
  (family, targets, key fields), never what a tool read; it answers whether those words ask
  for THIS act toward THESE targets now, citing the passage; the server checks the passage
  is in the message. Any doubt shows the card. Behind its own setting, OFF until its
  qualification corpus (with injection attempts) holds — measurement paid, asked first.
- C3: a target present in external content read during the turn and absent from the
  person's words (their message, their grants) always shows the card, whatever C4 says.
  Under C1 an authorized target is the person's own word by construction.

## Lots

1. C1-a record + vocabulary + decision in the chat + card + register kind (backend).
2. C1-b settings API + screen + card's two-step confirmation (frontend, six languages, FAQ).
3. C1-c unattended routines.
4. C3 guard.
5. C4 judge, switch off, qualification harness; paid run on the owner's agreement.
6. ADR, maps, CLAUDE.md, knowledge.

## Status (2026-12-11 03:25)

Lots 1, 2, 3 and 6 done (ADR-418 records what was built). Where the build differs from the
design above:

- The grants are read in a node execution of their own (`nodes/draft_standing.py`), never in
  `decide_draft`, whose execution a resume replays; the decision carries the KIND only, and
  the register's reference is the draft, as for the card (`effects/draft_approval.py`): with
  the act as the reference, the strict families refused a granted act at execution.
- Routines: the gate reads the grants when the builder runs (`effects/standing_unattended.py`);
  an uncovered draft is released and refused there, so no undecidable draft ever reaches the
  dispatch, which confirms the covered ones from the gate's stamp.
- No grant for a form sent on a site (a payment is never dispensed).

Lots 4 (C3) and 5 (C4) remain.
