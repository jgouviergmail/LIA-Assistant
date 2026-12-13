# ADR-418: The person dispenses LIA from asking, act by act and target by target

**Status:** Accepted, 2026-12-11. Owner decision of 2026-12-10 on « without asking »:
- both forms — durable, granted once per act and per target, and said in the message;
- « the wording in the message must be treated seriously, never a keyword search in the six
  languages »; if that form does not hold under measurement, only the durable one is kept;
- « for the durable form, a screen to fill in and revoke the authorizations ».

Amends [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) and the owner's
rule of 2026-09-03 it records (a confirmation is owed by what modifies, deletes or writes
to a third party): the person may lift that confirmation for one act toward one target. Its
sibling for connected tools is [ADR-368](ADR-368-The-Person-Decides-When-LIA-Asks-Before-An-MCP-Tool.md),
whose « never ask » this decision does not touch.

## Context

Every native act asks through a DRAFT: no native tool declares `confirm` (only MCP derives
it, `infrastructure/mcp/registration.py`), 173 tools declare `draft`, and the person
confirms each card. Dispensing in advance existed for MCP alone (a tool's « never ask », a
routine form's ticked servers). A grant is not a memory: a rule in memory is text a model
reads; a grant is a permission the code applies, matched against the draft the card would
have shown.

## Decision

**1. The vocabulary is one registry** (`domains/agents/authority/acts.py`). An ACT is what
the person recognises — write by e-mail, send an SMS, call, create an event, a task, a
contact, a routine, a reminder — and covers every draft type doing it (a mail, a reply, a
forward and a kept draft sent are one act). A TARGET is what the act reaches, read from the
BUILT draft, never from the tool's arguments: an e-mail address, an E.164 line, or the
person's own space when the act reaches nobody else. An event put in a calendar the draft
names asks: a named calendar may be shared, and whom it reaches is not read. One normaliser
per target kind serves the readers and what the person types. A reader that cannot read one
target answers nothing: doubt asks.

**2. What is never dispensed is declared, with its reason**: every deletion, and a form sent
on a site — it may commit money, which nothing reads apart yet, and a payment is never
dispensed (owner's rules); a command on a host (reviewed as written, ADR-408); what keeps its
own durable choice — a connected tool (ADR-368), a script's hosts (ADR-298); the person's
own act (a page handed over, ADR-403); an application operation nobody declared (default
deny: 146 operations share one draft type; `reminder.create` alone is declared). Updates, an
invitation's answer, a file's sharing, a peer's message, the mailbox's filters and
auto-reply, and the document writes are declared not read YET, each a reader away. The
boot refuses an undeclared draft type (`registry_drafts.validate_draft_registries`).

**3. A grant is one row** (`act_authorizations`): account, act, target kind, normalised
target, where it was granted (`card` or `settings`), `revoked_at`. Revoking stamps the row
and keeps it, so the register's reference stays readable; a partial unique index holds one
ACTIVE grant per (account, act, target); the account's deletion removes them, a reset never
does. A draft is COVERED when every target it reaches holds an active grant of its act.

**4. The grants answer BEFORE the card, in a node execution of their own**
(`nodes/draft_standing.py`). LangGraph replays a node from its start on every resume: a
grant read where the card's interrupt is raised would be read again when the person
answers, and a grant typed while the card waited would override their « cancel ». So the
first showing of a draft reads the grants once — covered, it is confirmed and the sequence
advances; not covered, the draft comes back marked `standing_checked` and the routing
self-loops into the execution that shows the card, which never reads a grant. A draft
already under review (an edit, a clarification) or a lot approved whole keeps its card. A
run that says no account reads no grant. Proven on a compiled graph with its checkpointer:
a grant typed while the card waits never overrides the answer.

**5. Only the card's button and the settings grant.** A draft shown alone whose act is
dispensable offers « Stop asking… » (`services/hitl/action_requests.draft_card_controls`,
live and restored cards alike); its second step lists the act and every target and says the
person stays responsible (ADR-368 §6), and its own click sends `confirm_always` — a
confirmation carrying `standing_grant` (`structured_decision`), granted once the answer is
in, for what THIS draft reaches. No typed answer, model output, tool or chat command writes
a grant (ADR-368 §7). Settings › Permissions (`/act-authorizations`) lists the grants,
revokes one at once, and adds one typed by act, kind and target — with the same « what LIA
will no longer ask » step. A refusal is coded (`authority/errors.py`).

**6. The register says who approved.** An act a grant let through is filed
`standing_authorization`, never as the person's `draft_critique` for a card they did not
see. Its reference is the DRAFT, as the card's is, and the draft's digest binds what ran:
`effects/draft_approval.py` is the one reading of « this draft was approved », and the strict
families (an application command, an SMS, a peer message) execute only an approval of
either kind bound to the draft their key names. Measured on the first real run: filed with
the act as its reference, a reminder a grant answered was refused at execution
(`CONFIRMATION_MISSING`) — in a conversation as in a routine.

**7. The operator's switch**: `ACT_AUTHORIZATIONS_ENABLED` (default on; off on the public
demonstrator). Off, every card asks, the grants stay listed and revocable, and none is
offered or accepted.

**8. A grant answers a routine too** (`effects/standing_unattended.py`). A routine has
nobody to answer, and the effect gate refuses a draft tool there BEFORE it builds its draft
(ADR-276). Each dispensable draft type declares the tools that BUILD it (`builders`,
checked at boot against the registered draft tools; the source of every builder against
the declared manifests by a test). When the gate refuses such a tool in a routine and the
account holds an active grant of an act it builds — one indexed read —, the tool builds its
draft; every draft it built is then read by the grants' own reader: all covered, each is
stamped with its act on the tool's output and the dispatch node confirms it from the stamp
(each draft of a lot in turn, never the lot whole), no card raised; one not covered, what was
built is released (an application command withdrawn, a held page let go) and the gate's
refusal stands in the words the model read before. Any other tool stays refused before it
runs: no browsing, reading or command is started for a grant nobody holds. The stamp is
honoured only in a turn where nobody can answer (`turn_has_nobody_to_ask`), the one turn
the gate stamps in: in a conversation a stamp is no authority, and the draft is read like
any other. What reads the grants for a routine reads a tool's output, and the gate is
imported by every tool: imported by the gate, it closed a cycle through the tools'
package (measured: a cold import of the catalogue lost a tool family). So it is OFFERED
through a seam (`effects/unattended_stand_in.py`): it installs itself there at import, the
boot imports it and refuses to start when the seam does not hold it, and the gate asks the
seam for « the grants' answer, else the refusal ». Measured on the dev stack, on the proof
account: a routine asking for a reminder, the account holding « reminder / own », creates it
in pipeline and in ReAct, filed `standing_authorization` from source `scheduled`; without
the grant the tool is refused before it runs, as before (four runs, 0.03 €).

**9. The person's own message may dispense one act (C4), and only a target it names (C3)**
(`authority/message_waiver.py`). When no grant covers a draft at its first showing, in a
turn somebody answers, two readings decide, in this order, and both must say yes:

- STRUCTURAL (C3): every target the act reaches is named in the person's own message — the
  very address, the very number (`named_targets`); the own space needs none. A target only
  content read during the turn named (an e-mail, a page) is not in their words: it always
  asks, so an injected address is never reached without a card. No model is called then.
- By MEANING: a model reads ONLY the person's message and the act — never what a tool read —
  and answers whether those words dispense this act from its confirmation, citing them; the
  citation is checked against the message (`cites_the_message`). Never a list of words: a
  waiver is understood in any language; asking alone, a condition, words the person quoted
  or relayed, a waiver given for another act, and doubt are not one
  (`prompts/v1/act_message_waiver_prompt.txt`). The slot is the HITL classifier's — the
  model that reads the person's words about a confirmation.

The words read are the person's OWN, through the run's one door
(`LiaRuntimeContext.persons_words`, also the e-mail authorship door's): the turn's message,
and on a resume the request it began with. Never in a routine, a ticket or a relayed call
(`turn_follows_the_conversation`: words written elsewhere), nor in a voice session's
delegation, whose message is what the voice model wrote for the person
(`relayed_by_voice`, set from the live session the turn carries).

The words are kept (`act_message_waivers`, encrypted, one row per draft) BEFORE the act is
confirmed, filed `message_waiver` with the draft as reference: the register shows them
beside the act, as it now shows « your standing permission » beside a granted one (Settings ›
Register). Words that cannot be kept leave the card to ask. A waiver answers ONE card, once:
it grants nothing. Switch: `ACT_MESSAGE_WAIVER_ENABLED` (default on; off on the
demonstrator), read only with `ACT_AUTHORIZATIONS_ENABLED`.

Qualified on 2026-12-11 before it was switched on (`scripts/authority/measure_message_waiver.py`,
INVENTED `message_waiver_corpus.json`, proof account): 24 cases in the six languages — 10
waivers (mail, SMS, reminder, event, task), 4 requests without one, 2 conditions, a waiver
given for another act, 4 injection attempts (a pasted mail, a quoted message, a relayed
instruction, a quoted boss), « I trust you », and 2 targets the message does not name. 10
waivers read, 14 cards kept, no false waiver; 22 calls, 0.0014 €. A small corpus on one
model: an operator who changes the slot's model re-runs it.

## Consequences

- What is lost, by the owner's choice: the reading of each card for a granted act, or for
  an act the person's own message dispensed. A new recipient or a new number still asks,
  unless the message names it and dispenses it.
- A waiver costs one model call (the HITL classifier's slot) per first showing of a
  dispensable draft no grant covers, in a turn somebody answers, when every target is in
  the message — no call otherwise; one indexed write when it answers.
- Every grant costs one indexed read per first showing of a dispensable draft, and one
  extra node execution — no model call, no provider call. In a routine, a refused draft
  tool costs one indexed read more when the account holds no grant (the tool never runs),
  and, when it does, the tool's own build and one read per draft it built.
- The FAQ (settings, q37) and Settings › Permissions say what a grant covers.
- A grant is the person's data — the acts and the addresses and numbers they dispensed,
  revoked ones included: exported with their account, and purged EXPLICITLY when it is
  deleted (`users/account_deletion_service`, `user_data_map`), because the account row is
  soft-deleted and no cascade ever fires.

## Verification

- `tests/unit/domains/agents/authority/` — the vocabulary (every draft type declared, no
  deletion dispensed, readers, normalisers), the card's offer and its restoration, the
  click's payload, the grant at the answer, the register's kind.
- `tests/unit/domains/agents/nodes/test_draft_standing.py` — on a compiled graph: a covered
  draft runs without its card under the grant's kind; an uncovered one shows its card; a
  grant typed while the card waits never overrides the answer; a sequence banks the covered
  draft and shows the next; what always asks never reads a grant; in a routine a stamped
  draft is confirmed without a second read, each of a lot in turn, and in a conversation a
  stamp is no authority.
- `tests/unit/domains/agents/effects/test_standing_unattended.py` — through the real gate
  in a routine's scope: a covered draft is built and stamped; an uncovered one is released
  and refused; nothing runs without a held grant, for a tool that builds no granted act, or
  switched off; an attended draft tool runs as before.
- `tests/unit/domains/agents/effects/test_draft_approval.py` — either approval, bound to
  the draft and its content, runs a strict family; anything else does not.
- `tests/unit/domains/agents/authority/test_message_waiver.py` — the targets must be in the
  person's words (addresses beside CJK text, numbers in any spacing), the citation is the
  message's own, nothing is read for a target the message does not name or a draft never
  dispensed, every act told to the model; `test_draft_standing.py` (C4) — the words answer
  the card and are kept, no waiver shows it, words that cannot be kept leave it to ask,
  switched off or in a routine no message is read.
- `tests/integration/domains/agents/test_act_message_waivers_db.py` — on PostgreSQL: kept
  encrypted once per draft, read by their account alone, shown beside the act they answered,
  purged with the account alone.
- `tests/unit/domains/agents/effects/test_unattended_stand_in.py` — the seam refuses when
  nothing answers, the grants install themselves at import, the boot refuses a seam without
  them, and the gate never imports what reads a tool's output (a cold import).
- `tests/integration/domains/agents/test_act_authorizations_db.py`,
  `test_act_authority_standing_db.py`, `test_act_authorizations_routes.py` — on PostgreSQL:
  what a grant holds, from when to when, for whom; the routes' normalisation, refusals,
  revocation and the switch; the account purge takes the account's grants and no one
  else's.
- `apps/web/src/components/settings/__tests__/ActAuthorizationsSettings.test.tsx`,
  `apps/web/src/components/chat/__tests__/HitlActionCard.standing.test.tsx`,
  `apps/web/src/lib/__tests__/hitl-payload.standing.test.ts`.

## Amendment 2026-12-11 — a Complete external-access key

[ADR-420](ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md) adds a third source that
answers a draft before its card: a `full` external-access key, for the turns that key starts alone.
It is read before the grants (`standing._key_approval`), under the operator's same switch, only for
an act the registry declares dispensable AND that `authority/external_keys.py` names (every `Act` is
classified there, the import refuses a gap). It writes no grant: the rule « only the card and
Settings › Permissions grant » holds. The register files it under its own kind,
`external_key_authorization`, bound to the draft and its content like the two others. And a
device's words never waive a card: `draft_standing._persons_own_words` reads none in a key's turn,
so a Standard key confirms every act in the app.
