# ADR-221 : le réglage que l'exploitant voit est le réglage que le système applique

**Statut**: ✅ IMPLEMENTED (2026-08-16)
**Date**: 2026-08-16
**Origine**: contre-audit « Tokens fantômes » (F2)

## Contexte

Le champ `timeout_seconds` existait de bout en bout — dialogue
d'administration (libellé, infobulle, badge « modifié »), validation API
(`gt=0`), colonne `llm_config_overrides.timeout_seconds`, résolution
`LLMAgentConfig`, valeur déclarée pour les 57 emplacements — puis la chaîne
s'arrêtait : ni la factory ni l'adaptateur ne le lisaient, aucun client ne
recevait de timeout. Pendant ce temps, un second mécanisme fonctionnait sans
être visible : une quarantaine de sites enveloppent leur appel dans
`asyncio.wait_for` avec des durées lues dans les settings d'environnement.
Miroir exact de la doctrine ADR-184 : une valeur que le producteur peut
écrire mais que le système n'applique pas est un piège. S'y ajoutait
`router_llm_timeout_seconds`, défini depuis des années et lu nulle part — le
nœud routeur ne fait aucun appel LLM direct.

## Décision

### 1. Deux couches, deux rôles — et les deux sont vraies

Le `timeout_seconds` par emplacement devient la **borne transport par
tentative**, transmise au client de chaque provider (l'alias `timeout` est
accepté par les quatre SDK installés — vérifié : openai/deepseek
`request_timeout`, anthropic `default_request_timeout`, gemini `timeout` ;
le chemin Responses API le reçoit par paramètre explicite). Les barrières
`asyncio.wait_for` existantes restent la **borne d'expérience utilisateur**
au niveau des nœuds du graphe, inchangées — elles peuvent être plus serrées
(la barrière chat `response` reste à 60 s pendant que le client du même
emplacement, à 120 s, protège ses appelants SANS barrière : notification de
rappel, jobs de fond). Un `timeout` explicite dans le JSON `provider_config`
garde la priorité (échappatoire documentée).

### 2. Aucun défaut appliqué sans mesure préalable

Appliquer un timeout là où il n'y en avait pas peut couper des appels lents
qui aboutissaient. Plutôt qu'un déploiement en deux temps, les défauts ont
été confrontés à 30 jours de latences de production (p99 par nœud +
comptage des appels au-delà de 60 s) AVANT application. Six relèvements,
chacun commenté avec sa mesure dans `LLM_DEFAULTS` : `response` 60→120
(p99 47,4 s), `planner` 60→90 (44,7 s), `heartbeat_decision` 60→120
(59,7 s + 2 dépassements observés), `interest_content` 60→120 (~60 s + 1
dépassement), `open_loop_extraction` 45→90 (35,1 s),
`memory_reference_extraction` 30→45 (15,3 s). Les autres défauts dominent
leur p99 mesuré avec au moins ~2× de marge. Le test
`TestDefaultsHoldAgainstProduction` épingle chaque relèvement AVEC sa mesure.

### 3. Le réglage mort disparaît

`router_llm_timeout_seconds` et sa constante sont supprimés. Le champ visible
dans l'UI d'administration cesse d'être décoratif sans qu'une ligne de l'UI
ne change : c'est la couche d'application qui manquait.

## Conséquences

- L'administrateur qui règle un timeout règle réellement un timeout ; la
  clé de cache d'instances LLM intègre déjà `timeout_seconds` (model_dump),
  donc un changement d'override produit un client neuf.
- Les retries SDK (2 par défaut) peuvent porter l'attente cumulée d'une
  tentative au-delà du timeout unitaire — c'est le rôle assumé de la
  barrière externe, qui coupe l'expérience utilisateur comme avant.
- Tout futur emplacement déclare son timeout (test : aucun
  `timeout_seconds=None` dans `LLM_DEFAULTS`).

## Amendment 2026-10-28 — the per-attempt timeout no longer multiplies: a generation whose outcome is unknown is never relaunched

Measured (spec 2026-10-21 §0ter E2, local server): the clients LIA builds sent THREE requests after a
read timeout on the OpenAI wire and on Anthropic — the slot's timeout multiplied by three, and a
generation that may have run and been billed bought again twice — and Gemini six after a 500 or a
429. One declared policy now holds every family (`infrastructure/llm/providers/retry_policy.py`,
owner decision Q3 (a)): never after a timeout, nor after any transport failure once the request may
have been sent; at most `LLM_TRANSIENT_RETRY_MAX` relaunches after a 429, a 5xx or a connection that
never reached the provider; never a stream once its first byte arrived. The slot's timeout is
therefore the bound of the ONE attempt that may have run. Each family receives the policy through
its SDK's own seam (adopted clients on the OpenAI wire and Anthropic; on Gemini the attempts count
AND the httpx transport, whose failure after the send its predicate never retries — the aiohttp
branch re-sent once after a lost connection whatever the options said; Ollama has no loop),
measured per `ProviderType` by `test_retry_policy.py` against a real local server, asynchronous and
synchronous, timeout and lost connection. The billed generations LIA calls outside the chat factory
(an image, an OpenAI spoken answer) are adopted through `adopt_relaunch_policy`.

Retry happens at ONE layer: a caller's own loop — the structured-output door, the compaction —
asks `client_retries.caller_may_relaunch`, which leaves every call to a client owning its retries
(zero included: `LLM_TRANSIENT_RETRY_MAX=0` means no relaunch at all, never the door's three) and
sends again only a call that never reached the provider, on a client without a loop (Ollama),
within the same budget. The agents' model-retry middleware cannot see the model, so it relaunches
only a call that never left (`never_reached_the_server`) — it buys nothing twice. **Nor does a
caller answer a failed call with another request** — the planner's and the ReAct loop's buffered
call after a failed stream, the structured output's next door after the auto-tool door: each is a
second generation unless the first generated nothing, so `client_retries.may_send_in_another_form`
allows it only for a deterministic refusal, a failure off the wire (a capture defect), or a call
`caller_may_relaunch` allows (fresh review 2026-10-29: after a read timeout the SDK sent nothing
again, and these callers then sent the whole generation again). The operator's failover chain
(`FALLBACK_MODELS`) is entered only for a failure whose outcome is known — an error status, or a
request that never left — and never after a timeout or a connection lost once sent
(`fallback_policy.KnownOutcomeFallbackMiddleware`, `request_outcome.outcome_unknown`); it starts at
the first fallback, never at the primary again, whose client already spent its budget. **The chain
is not mounted today**: `create_agent_middleware_stack` adds it only when its caller passes the
agent's `primary_model`, and its one caller (`base_agent_builder`) never did, before or after this
amendment — whether to wire it or remove it is an owner decision, still open.

**Extended on 2026-12-22.** Three callers still answered a lost call with a second generation:

- the reading of the person's reply to a confirmation (`hitl_classifier`) sent the whole request
  again, raw, after any failure of the structured door;
- the plan validator sent its own again, whatever had failed;
- the planner received a failed plan as a VALUE, and its panic mode then asked for a whole new plan
  with the wider catalogue.

One rule now says whether the SAME structured request may go again, `client_retries.may_be_asked_again`:
yes after an answer the model finished and nobody could use; no after one its provider cut or
declined, nor after a request it refused; `caller_may_relaunch` when no answer came back. The panic
mode is ANOTHER request: it follows any known end (a plan cut, declined, empty or in prose, a
refused request), never a call that may have run, nor a 429 or a 5xx whose budget is spent
(`planner/plan_answer.failed_planning`). Following a cut is deliberate: on 2026-12-06 a plan ran to
its 100 000 tokens in 372 s for 0.0471 EUR, and the panic plan answered in 2.4 s for 0.0009 EUR.

`test_answer_text_door_guard.py` reads the syntax tree of `src/` and refuses a failed model call
that is asked again without one of these rules; the places that ask another request are declared
with their reason. On the code of the day before it names the first two. The third is its stated
blind spot: a failure handed over as a value.

**The same evening**, the stack that could mount the failover chain left with the compiled
agents ([ADR-107](ADR-107-Dead-Code-Remediation-S7.md), amendments 2026-12-22 (b) and (d)). The
chain's policy and the function that builds it stay, in `infrastructure/llm/fallback_policy.py`,
mounted on no call; the boot still announces the chain and the catalogue preflight still protects
its models. Where the calls that run should enter it is the decision that remains open.

## Amendment 2026-10-29 — a connector request follows the same rule, and a create carries the provider's own idempotency

Measured on 2026-10-28 (spec §0ter E4) with the real `GoogleCalendarClient.create_event` against a
server that creates the event and then answers after the read timeout: the request loop of
`BaseOAuthClient` sent the POST three times and made **three events**, then reported a failure.
Microsoft's creates go through the same loop, and Apple's retry loop resent any failure, where caldav
mints a new uid on every save. Whether a request may have left is now decided once, for the model
clients and the connectors alike (`infrastructure/utils/request_outcome.py`, moved out of
`client_retries`); the Microsoft paging loop and Google's raw downloads ask the same policy (GET only
today, so nothing changes there).

- **A transport failure is retried only when the request cannot repeat an act**
  (`connectors/clients/retry_policy.may_resend`): its method is replay-safe (PATCH included — both
  providers apply it as a merge of the fields it names), its caller declares it replay-safe
  (`_make_request(..., idempotent=True)`: Google's `freeBusy`, Gmail's trash, untrash and label
  changes), or it never left. Every other POST is sent once after it may have been received — the
  mail sends already were (ADR-344). A read keeps its resends.
- **A create that must survive a lost answer carries the provider's own idempotency**, derived from
  the effect register's key (ADR-263, `provider_idempotency_id`): a Graph `transactionId` (Graph keeps
  one event, so the create may be resent), a CalDAV `uid` fixed before Apple's retry loop (the object
  URL derives from it, so a resend writes the same object; an Apple contact's uid is drawn once per
  call before its loop, not derived from the key — its resends write one contact), and a
  Google event `id`: the create is declared replay-safe and resent like the other two, because Google
  refuses an id it already holds, live or deleted, with a 409 — and the client then **reads the event
  back by `GET`**, as it does after any failure but a 4xx other than 409 — every attempt carried the
  act's own id, and resends spent on a 5xx or a 429 after a kept first attempt fail with no cause
  (third fresh review). Found, the create happened;
  « cancelled » is final (the act was undone); « not found » is read again, `CREATE_SETTLE_READS`
  times `backoff_seconds` apart, before the failure stands. A call outside any effect scope mints its
  own key, so its own resends stay safe.
- **Measured on a real Google calendar (2026-10-29, owner-authorised, probe event far in the future,
  no attendee, deleted after):** the derived id is accepted (one POST); the same act sent again gets a
  409 and is read back (no second event); a deleted act sent again gets a 409, reads « cancelled » and
  fails. A create whose answer was lost (read budget forced to 50 ms) first exposed a defect: the
  immediate read answered 404 while Google was still writing — the act was reported failed and the
  event was there three seconds later. With the create resent and the bounded read, the same scenario
  ends with three POSTs carrying one id, one event and a success. Graph and iCloud were not measured
  (no active account on dev).
- The confirmed draft hands the client its key (`calendar_draft_execution`, `current_scope()`); the
  same scenario now ends with one event and a success on the three providers
  (`test_calendar_create_idempotency.py`). The complexity of `_make_request` did not grow (29).

Not measured: a live Graph or CalDAV call (no active account on dev). Those two contracts are their
documented ones: Graph `transactionId`, CalDAV objects addressed by uid. Google's was measured (above).

## Amendment 2026-11-05 — the administrator's timeout is the call's, and nothing around the call is stricter

This ADR made the client apply the slot's timeout and left the `wait_for` barriers in place, free to
be tighter. Read on production's rows, that left the screen wrong again: `compaction` at 300 s cut at
35, `document_generation` at 300 s cut at 120 in ReAct, `journal_consolidation` at 600 s cut at 300,
`world_message_translator` at 10 s clamped to 8, `image_generation` at 240 s never reaching its
client, which waited the step's ceiling. Owner rule, 2026-11-05: the timeouts of every model
configured in admin-llm-config take priority.

- **One door.** `llm_call_timeout_seconds(slot)` (`core/llm_config_helper.py`) is how long one call
  may last: the row first, its code default when the row leaves it empty. Every wall clock around a
  call reads it. `QUERY_ANALYZER_LLM_TIMEOUT_SECONDS`, `RESPONSE_LLM_TIMEOUT_SECONDS`,
  `SEMANTIC_VALIDATION_TIMEOUT_SECONDS`, `COMPACTION_PER_CHUNK_TIMEOUT_SECONDS` and the constants of
  the initiative, the memory-reference extraction and the world translator are gone, with two
  settings nothing read (`PLANNER_TIMEOUT_SECONDS`, `MEMORY_REFERENCE_RESOLUTION_TIMEOUT_MS`).
- **A bound around work yields.** `run_bound_seconds(configured, *slots)` keeps the environment's
  value until the slots need longer: the listed calls one after the other, plus
  `LLM_RUN_BOUND_MARGIN_SECONDS`. It holds a step (`TOOL_LLM_SLOTS` declares what a tool calls, floor
  and ceiling follow), the compaction's whole budget, a consolidation and its hold, a discussion's
  deadlines and lease, a push wake and its enrichment, a world translation's fence, and the ReAct
  compute budget. A slot lifts a bound, it never shortens one. A loop lists its slot once: it is
  guaranteed one whole call, and the environment's value stays its budget.
- **A code default is what the call really got.** `image_generation` moves to 300 s, what its client
  waited: left at 120 s, the door would have cut the 138.3 s render ADR-160 measured. The other
  defaults stand and take effect: where a barrier was tighter (`response` 60 → 120 s, `initiative`
  30 → 60 s, `semantic_validator` 20 → 30 s, `compaction` 35 → 180 s, `query_analyzer` 30 → 60 s,
  `memory_reference_extraction` 30 → 45 s), a slot whose row leaves the timeout empty now gets the
  value the screen displays.
- **A turn nobody waits for yields too** (owner decision, 2026-11-05). Production, 30 days: 337
  routine runs, 9 failures, every one of them cut by this budget. 7 had already acted, so nothing
  relaunched them; 2 were relaunched and cut again; 2 more succeeded only on relaunch. The sum of
  15 to 27 calls cut them, not one long call. `unattended_turn_seconds`
  (`scheduler/out_of_turn_run.py`) lists what one turn calls in each mode, and takes the longer: a
  recovery cannot know a run's mode. `SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS` and
  `WORKBOARD_RUN_TIMEOUT_SECONDS` stay what the environment asks for. With production's rows (600 +
  120 + 30, the margin on top) an attempt goes from 300 and 600 s to 780 s. The attempt and what
  frees a stranded claim read the same door, so neither outlives the other.
  - The gain comes from those rows: `react_agent` and `planner` both lowered to 120 s bring a
    routine back to 300 s; one of them alone changes nothing, the longer mode decides.
  - A crash now holds a claim longer, the delay being the bound times the attempts: a routine from
    10.5 to 26.5 min, a ticket from 31 to 40.
  - A tick waits for its batch (`max_instances=1`), so a routine planned behind a long one fires
    late: at worst 26.5 min against 10.5. Measured over the same 30 days, 3 routines were planned
    during the 12 runs of 290 s or more, and 7 within the 480 s after a cut run ended: about the
    most this change could have delayed.
  - A slot lowered while a run is live shortens the recovery under it. A tick and a sweep hold
    their own run, so it takes a manual run or a failover; the stale settle is still refused,
    and the run may be spent twice.
- **What stays the environment's, stated.** A voice turn's budget:
  `VOICE_DELEGATION_RUN_TIMEOUT_SECONDS`, because a person is on the line, and
  `TELEPHONY_RELAY_TIMEOUT_SECONDS`; no cut of either has been measured, so neither moved. The
  plan's soft budget (`TASK_ORCHESTRATOR_EXECUTION_TIMEOUT_SECONDS`), checked between waves,
  interrupts no call. What a voice waits before it speaks
  (`TELEPHONY_LIVE_TOOL_TIMEOUT_SECONDS`, `VOICE_PARALLEL_TIMEOUT_SECONDS`,
  `LIVE_DELEGATION_TIMEOUT_SECONDS`) is a conversation's pace, not a model's time.
- **Guard.** `test_llm_wall_clock_guard.py` refuses a wall clock around a model call that reads no
  slot (proven on the nine the code held), and a tool module reaching a model with no tool declared
  in `TOOL_LLM_SLOTS` (a net at module level: a new tool beside a declared one is its author's to
  add).

## Amendment 2026-12-23 — a silent stream lasts as long as its slot allows

**Found.** One clock was left that no slot set. LangChain's chat classes that watch an async
stream cut it after `stream_chunk_timeout` seconds without a chunk, a bound of their own whose
default LIA never touched: a slot granted more than that default lost a silent stream at the
default, and a model may legitimately stay silent that long before its first token. It applied to
the OpenAI wire already (OpenAI, DeepSeek, Qwen); the versions pinned on 2026-12-23 extend it to
the opening of the stream, and to Claude.

**Decision.** The silence bound is the timeout the client applies.
`providers/adapter._under_slot_policies` gives every model `create_llm` builds, whose class
declares the field, its slot's timeout as `stream_chunk_timeout`. A bound written in
`provider_config` stands; a class that watches nothing is left as it is. The library's opening
budget covers the SDK's own relaunches, so on a stream a refusal whose retry wait is longer than
the slot's timeout reads as a timeout of the slot, which it is.

**Proof.** `tests/unit/infrastructure/llm/providers/test_stream_silence.py`: every family's bound
equals its slot's timeout, an explicit one stands, and a stream that stays silent ends at the
slot's time, not at the library's.

## Amendment 2026-12-23 (b) — a stream that closes before it said how it ended is no answer

**Found.** A provider, or anything between it and LIA, can close a stream cleanly in the middle
of an answer: no error, no end frame. Played that day on the client LIA builds for each family,
on a transport with no network: every one of them handed over what had arrived as a complete
message, and nothing downstream could tell. langchain-core 1.9.3 raises `IncompleteStreamError`
for it on a model that requires a finish signal, and no integration LIA installs requires one by
itself.

**Decision.** The owner asked for it on 2026-12-23. `providers/adapter._under_slot_policies`
requires the signal of every family whose streams name their end in a field LangChain reads
(`STREAMS_NAME_THEIR_END`, complete at import): OpenAI, Anthropic, DeepSeek, Perplexity, Qwen. A
dropped stream then fails as the provider's (`api_error` for the one reader), once its words
were shown where they are shown as they come, and it is never sent again: a stream is not
relaunched after its first byte.

Two families are declared apart, each on a measured fact kept as a test, so that a library that
closes the gap fails the test and the family can join the others:

- Ollama names its end in `done_reason` alone, which LangChain does not read as a finish signal:
  required there, the signal would refuse every stream it sends;
- a question Gemini blocks comes back with no candidate, hence no end at all: required there,
  the signal would turn that refusal into a provider failure.

On those two a dropped stream is still handed over as it was. What an operator writes for a
slot stands (`provider_config`: `require_finish_signal`, and `stream_chunk_timeout` above), so
a compatible server that names no end can be exempted. OpenAI's own builder takes a fixed list
of settings and dropped both: it passes them on since that day.

**Proof.** `tests/unit/infrastructure/llm/providers/test_stream_end_signal.py`: a finished
stream of each of the seven families is handed over whole; a dropped one raises for the five,
asked once; the two exemptions hold their fact. Ten mutations of the factory were run in memory
against it.
