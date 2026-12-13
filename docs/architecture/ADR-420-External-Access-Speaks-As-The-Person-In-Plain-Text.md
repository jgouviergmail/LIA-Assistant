# ADR-420: External access speaks as the person, in plain text

**Status:** Accepted, 2026-12-11. Owner decisions D1 to D9 of the design (2026-11-29, refined
2026-12-11) and its arbitrations A1 to A7, with one narrowing of D4 by the owner on 2026-12-11:
« n'entraîne aucune régression sur l'existant, on ne fait qu'ouvrir un canal simple texte/texte ».

Amends [ADR-418](ADR-418-The-Person-Dispenses-LIA-From-Asking-Act-By-Act-And-Target-By-Target.md):
a third source answers a draft before its card, a Complete key, for the turns that key starts.
Relates to [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (the registers),
[ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) (ceilings),
[ADR-280](ADR-280-Complete-Capability-Control.md) (one switch per
capability), [ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md) (a request
handed to LIA is the person's turn), [ADR-303](ADR-303-Tool-Failure-Restitution.md) (a
failure is said) and [ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md) (Main and annexes).

Design: `docs/superpowers/specs/2026-11-29-external-access-design.md` (v4); analysis and plan beside
it in `docs/superpowers/plans/`. Technical document: [EXTERNAL_ACCESS.md](../technical/EXTERNAL_ACCESS.md).

## Context

The person wants their own devices to talk to their assistant from outside the app: an iPhone
Shortcut started by Siri, an Android automation app, an ESP32 with a button and a screen, the server
side of a website. Each needs one HTTP call, text in and text out; speech, if any, is the device's.

Measured on production on 2026-12-11, read-only, over 30 days of aggregates:
- a pipeline turn takes 22.6 s at the median, a ReAct turn 37.2 s, and 42.4 % of ReAct turns
  exceed 45 s: a device cannot always wait for its answer in one call;
- a chat turn costs 0.023 € at the median and 0.071 € on average;
- the busiest account is busy 1.75 % of the time: one turn at a time per account is no bottleneck;
- 53 of 628 executions closed without a declared end: a status must be derived from the records,
  never assumed.

## Decision

**1. One kind of key, the person speaking** (D1, A1). A personal key (`lak_…`) is made in Settings ›
External access, behind a re-authentication, and shown once; only its SHA-256 digest is stored
(`domains/external_access/keys.py`). It has a level: `read` (no acting tool is offered:
`services/turn_catalogue`), `standard` (acts; every confirmation is given in the app, the default)
or `full` (§8). Rotation gives a new secret on the same key; revocation stops it at once. Nothing
else creates a key (D5). The person's switch (D7) and the operator's capability
(`PlatformCapability.EXTERNAL_ACCESS`, ADR-280) both gate the door; a switch removes the ability,
never the keys.

**2. Plain text both ways** (D9). The request body is the message; the response body is plain text
in the person's language, never markdown, HTML, JSON or audio. The status, the request's handle and
a failure's code travel in headers (`X-LIA-Status`, `X-LIA-Request`, `X-LIA-Error`, A5), and the
body is readable alone: an iPhone Shortcut reads the body of an answer and nothing else (measured
against its documentation on 2026-12-11), so a device that cannot read headers asks for the rest
with `GET /assistant/requests/latest`, the latest request its own key started.

**3. A request is the person's own message** (D3, ADR-301). It runs as their chat turn
(`infrastructure/scheduler/external_turn_run.py`): their settings, memory, personality and
ceilings, archived in the discussion it names (Main, an annex by id or exact name, or a new one with
`create=1`, D2), stamped with the key that sent it (`run_origin.with_origin_stamp`). There is no
automation mode. A clarification is answered by the device's next message; a confirmation is given
in the app (A3).

**4. Waiting is bounded, the request outlives it** (A4, A7). A request waits up to its `wait`
(default and maximum are settings); past it the device reads `running` and a handle sealed for its
key (`domains/external_access/handles.py`), and asks again with it or with `latest`. A handle opens
for its key alone. An `Idempotency-Key` makes a retry observe the first request. `DELETE` stops a
request as the app's Stop does.

**5. Every status is derived from the records, in a closed vocabulary** (ADR-303). Where a request
stands is read from the execution and the archive (`observation.derive_turn_status`), never from a
copy. A failure reaches the device as `interrupted`, `not_started`, a ceiling's code or `failed`,
never an engine's exception name (`observation._door_failure_code`); a ceiling's refusal always
carries `usage_limit_exceeded` or `instance_budget_exhausted` (`errors.ceiling_code`), whether the
door or the run met it. The integration guide names every code the door answers, and a unit test
holds the six guides to the code (`test_integration_guide.py`).

**6. The answer's surface** (D4, D9). An answer that reaches a device carries one context section,
`AnswerSurface` (`prompts/v1/response_context_sections.txt`): plain sentences, every fact asked for
stated in them, nothing referred to on a screen. Its value is the surface's line
(`prompts/v1/answer_surface_lines.txt`), and a key's « concise answers » option asks for the shortest
answer that keeps every fact. **D4 is narrowed**: the section is emitted for a device alone; Telegram
and the chat are unchanged, by the owner's rule of 2026-12-11 (no regression, only a new channel).

**7. Admission fails closed.** Per-key rate windows in Redis (a store that cannot answer refuses
with 503 and `Retry-After`), then the account's and the instance's ceilings (ADR-272) for a request
that spends (`domains/external_access/admission.py`). A refused key is counted, never logged with
its value; `ExternalAccessAuthRefusalsHigh` watches the refusals, with its evidence recipe
(ADR-266) and runbook.

**8. A Complete key answers in the person's place — the ADR-418 amendment.** A turn a `full` key
started is answered, before its card, by a third source: `standing._key_approval`, read before the
person's grants and with no database read. It answers only when:
- the operator's switch for grants is on (`ACT_AUTHORIZATIONS_ENABLED`); off, Complete asks as
  Standard does, and the settings screen says so;
- the act registry declares the draft dispensable (`act_reach`), so every deletion, a site's form,
  a host command, a connected (MCP) tool, a script's network access and the browser still ask in
  the app;
- `authority/external_keys.py` names the act as one a key dispenses. Every member of `Act` is
  classified there, dispensed or kept asking with its reason, and the import refuses a gap: an act
  the registry gains is a decision, never a default a key inherits.

The register files the act under its own kind, `external_key_authorization`, bound like the others
to the draft and its content (`effects/draft_approval.py`); which key answered is read from the
turn's archive stamp. A key never writes a grant. And a device's words never waive a card
(`draft_standing._persons_own_words`): a Standard key confirms every act in the app, whatever its
message names. Choosing Complete, or raising a key to it, passes a second step that lists what the
server says LIA will no longer ask (`ExternalAccessView.full_dispenses`).

**9. Provider calls** (ADR-414). A request costs the chat turn it starts; an observation, the
settings screen and the key lifecycle call no provider.

## Consequences

- The person's own devices reach their assistant with one HTTP call; the six integration guides
  (Settings › External access › guide) give the Siri, Android, ESP32 and server recipes.
- The ADR-418 rule « only the card and Settings › Permissions grant » holds: a key grants nothing,
  it dispenses for its own turns, under its own kind.
- Part 2 (an MCP server, OAuth 2.1) and the notification of a late answer are not built.

## Measurements

- Real HTTP proof on dev, 2026-12-11, with the proof account: JSON refused 415, a bad key 401 with
  its challenge, an unknown parameter 422 naming it; a message answered 200 in 5.6 s; the 202
  `running` path then an observation answered in 4.0 s; the archived rows stamped; a revoked key
  refused at once.
- S5 (plan, Lot 9), dev, 65 real turns: every surface variant states 22 facts out of 22; the
  section's placement changes nothing beyond noise, so it stays after `user_query`; « concise
  answers » halves the text (about −48 % characters, −16 % response tokens) and drops no fact. The
  table and the corpus's limit are in [EXTERNAL_ACCESS.md](../technical/EXTERNAL_ACCESS.md).

## Amendment 2026-12-11 (b) — « concise answers » reach the acts

The owner, after real use through Siri: the confirmations and the results of acts were not written to
be read aloud on a small device, and the option did not reach them, for the card is the renderer's,
never the response model's. With the option on:

- **A confirmation waiting in the app is said in one line**: the acts to confirm, each by its draft's
  one-line summary (`agents/drafts/summary_renderer`), named up to
  `EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED`, counted beyond (`external_access/concise.py`). The drafts
  are read through `core/hitl_question.drafts_asked`: a lot confirmed whole, the sequence its first
  card opens, or the one draft. No card, no body and no link in the text; the view keeps
  `confirm_url`. The question archived for the app keeps its whole card: a card that asks is read
  where it is confirmed.
- **An act's result is one line where the card is the answer** (the response's path that calls no
  model): what became of it and its summary (« Fait : Email à … »), drawn on `CardSurface.CONCISE`,
  which `card_surface()` decides from `access_scope.concise_answers`; a lot is its headline. The
  discussion archives that line; the model reads the whole account through the message's model view
  (`draft_results_summary.card_answer_message`), so the act keeps its rows in the conversation's
  memory.
- A clarification is said whole, as before; a key without the option, Telegram and the chat are
  unchanged.

Known limit: an act confirmed in the app is answered in the app's form, and a device that asks for
the rest afterwards reads that card flattened. The owner keeps it as it is, to be seen in use.

## Amendment 2026-12-11 (c) — a Complete key signs in with the vault

The owner's decision: `Act.SIGN_IN`, kept asking « pending the owner's decision » until now, is
dispensed by a Complete key like the other acts of §8 (`authority/external_keys.py`; no act is kept
any longer). The sign-in reaches the dispatch node of the device's attended turn, where the key
answers it before any grant is read
([ADR-419](ADR-419-The-Persons-Vault.md) amendment (c)). The settings' second step lists it, the
integration guides and the FAQ name it in six languages.
