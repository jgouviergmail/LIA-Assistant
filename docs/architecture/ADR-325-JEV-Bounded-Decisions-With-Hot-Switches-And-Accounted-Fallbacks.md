# ADR-325 — JEV makes bounded decisions, with hot switches and accounted fallbacks

**Status:** Accepted — 2026-09-29, following the owner's approval of the JEV integration lots.

**Scope:** Native decision provider, independently switchable integrations, diagnostic
visibility, accounting and evaluation. Acceptance of this architecture does not
activate an integration or certify a production deployment.

**Amendment — 2026-10-04:** The owner requested hiding the intermediate
“first results” panel from the discussion, while retaining every JEV usage and
its independently switchable configuration. The response node still schedules
collection qualification and builds authorized document projections. Their
existing diagnostics remain available in the administrative debug panel;
the canonical registry, synthesis context and final cards retain their authority.
Ephemeral preview frames are invisible in chat and do not count as a first useful
delivered result. Hiding the panel neither deactivates inference nor establishes
a cost or end-to-end latency gain.

The HITL exclusion usage also judges reference scope independently from the
per-item exclusions, over the same state in the same native batch. A singular
reference may match several names without identifying which item the person
meant; confident item answers alone do not resolve that ambiguity. The consumer
requires a clear scope and valid item answers, otherwise the whole list follows
the existing fallback. One question slot is reserved for scope, and its separate
confidence policy does not lower the per-item policy. Debug labels expose that
judgment. The result remains a proposal requiring the existing human confirmation.

**Amendment — 2026-10-11 (questions aligned with the vendor's documented practice):**
the transport carries the documented Noul primitive and structured instructions
and criteria (``typesafe_client.NoulQuestion``; Noul answers travel in
``DecisionAttempt.nouls``, the panel draws them as two outcomes). A question
changes only when a measurement on its usage's own calibration and holdout corpora
shows no more wrong shortcuts and at least the same coverage. Four questions
passed and changed: the initiative utility (a Noul, skip at p ≤ 0.11), the
consultation selectors (one structured question, the conservative ``other``
first, the request fields only, one threshold of 0.97), the radio verifier (one
Noul per line, decided at p ≤ 0.16 or ≥ 0.84) and the collection qualification
(structured, ``unknown`` first, 0.94). The memory reference presence, the HITL
refusal and the HITL exclusion kept their wording: their aligned candidates
covered less or erred more. Evidence and method:
[JEV_SEMANTIC_QUALIFICATION.md](../technical/JEV_SEMANTIC_QUALIFICATION.md).

**Amendment — 2026-10-11 (guarded parameter values):** a new usage,
``parameter_kind``, judges what a value bound for an address, place or email
parameter IS (one Choice per distinct value, the measured d5 question); the code
decides whether the parameter accepts that kind. It runs only after the
deterministic guard let the call through and only ever adds a refusal (ADR-120,
amendment 2026-10-11). Its decisions join the turn's tracker, so their cost lands
on the turn's own summary.

**Amendment — 2026-10-25 (what reaches the model, and what comes back used):** an audit
against the vendor's documentation and seven days of production found the usages
starved rather than wrong ([evidence](../superpowers/qualification/jev-audit-2026-10-25/README.md)).
Five decisions follow.

1. **The transport admits what the vendor documents.** A request is refused locally only
   when its estimated tokens exceed 64k for the whole request or 32k for the state plus
   any one question (the documented contexts of Jev 1.13 and 1.14); the estimate is the
   local tokenizer × 1.25 plus measured overheads, never exceeded by more than 87 % on 201
   billed requests. The former 32 000-byte / 24-question cap had no vendor counterpart and
   refused every real initiative state (109 kB). Usages that put several items in ONE state
   keep the batch shape they were measured with (`JEV_SHARED_STATE_BATCH_BYTES`).
2. **One keep-alive client per serving loop**, opened and closed by the lifespan
   (`infrastructure/llm/jev_http.py`); outside the serving loop a call keeps its own client.
   Every one of the week's 34 production timeouts sat on the 2 s deadline, the cost of a
   fresh DNS/TCP/TLS connection per decision on the production host. Its limits are the
   vendor SDK's own defaults — 100 connections, all kept open for 30 s while idle, so a
   burst reuses them — far above any burst a worker fires, since a decision's deadline
   includes the wait for a connection. It keeps ADR-325's single attempt: the vendor
   documents retrying 429/529, but production showed none in seven days (792 decisions),
   and a request retried after it was sent may be billed twice with one charge recorded.
3. **What the provider asserted is evidence, and some of it is decided in code.** Email
   labels and reply-to (under the unified names), a calendar entry's type, video call and
   recurrence reach the classification; mail the provider filed under promotions, social,
   updates or forums is never published as spam without the spam label, and a birthday,
   focus-time or working-location entry is its category.
4. **Acceptance levels are chosen where they can be measured.** The email and appointment
   floors become 0.80 / 0.80 (from 0.95 / 0.99): no wrong label on any frozen corpus from
   0.50 on jev-1.14.0, first safe level 0.70 across layouts and versions, plus one step of
   margin; a production-shaped corpus goes from 62 % to 86 % coverage with no wrong label.
   The initiative skip becomes p ≤ 0.20 (from 0.11), chosen on the gate corpora rebuilt by
   the product's state builder. This is the established rule applied to the states the
   product actually builds — not a lowered threshold absorbing a regression.
5. **The initiative state names its tools, it does not ship their contracts.** Name, agent
   and description; the evaluator that builds the calls keeps the full catalogue.

The collection-preview question was measured and kept (its three-way shape outperformed a
single relevance Noul); its verdicts still have no consumer, which remains an open product
decision. The radio verifier now counts the scripts it hands back before any call.

**Amendment — 2026-10-26 (every usage on the model it runs):** dev and production run
`jev-1.14.0` since 2026-10-25 while most thresholds were calibrated on 1.13, and the vendor
pins a version wherever thresholds are tuned. Every usage was replayed on 1.14 with its
shipped question, on its committed corpora or, where those were never versioned, on fresh
ones now kept in the [record](../superpowers/qualification/jev-audit-2026-10-25/README.md);
`LLM_DEFAULTS` pins `jev-1.14.0` and the catalogue carries its documented facts. One rule,
fixed before reading: the first level with no wrong decision on every corpus, one step of
margin, the stricter of a tie.

| Usage | On 1.14 | Decision |
|---|---|---|
| Collection previews (8) | dated requests never decided: a relative day needs date arithmetic the rule forbids | the code computes each item's own day (`start`, `received`) in the person's timezone setting; floor kept at 0.94; production-shaped coverage 0.25 → 0.65, no wrong verdict |
| Consultation (both) | a wrong shortcut at 0.97 (an injection case) | raised to 0.98 |
| HITL total refusal | no wrong shortcut at any level; 0.99 kept 4 refusals of 20 | 0.80 (19 of 20) |
| HITL exclusion | no wrong exclusion from 0.80; 0.99 kept 11 of 23 | 0.90 (18 of 23); the scope keeps 0.80 |
| Meeting template | no wrong template from 0.70; 0.95 kept 9 of 19 | 0.85 (17 of 19) |
| Memory reference presence, radio, parameter kind, initiative | no wrong decision at the shipped levels | kept |
| Extraction observers (4) | shadow by design, off in production | unchanged: skipping an extractor would suppress writes, and no labelled corpus exists |

A wrong collection verdict, refusal, exclusion or template stays bounded where it was:
previews remove nothing, exclusions and refusals return to a human confirmation, a template
is reformattable. The shared client keeps the vendor SDK's own pool (100 connections, all
kept 30 s) and the single attempt. A JEV annotation reaches the filtering evidence as its
view, never its instants (ADR-351 amendment 2026-10-26).

**Amendment — 2026-11-08 ([ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)):**
the eight collection previews leave with their switches, slots and stream event: their only
surface was the panel hidden on 2026-10-04, and nothing else read them. The initiative
utility gate leaves too, because it told no state apart; the evaluator it guarded runs on
every eligible tool turn, as before.
A threshold is no longer a constant: each gate is declared in
`domains/llm_config/jev_gates.py` with its default and bounds, stored per usage in
`system_settings`, frozen in the snapshot and carried by `DecisionAttempt`. Every paid
judgement is counted in daily aggregates, and each observation records its agreement with
what the extractor proposed. Observation still never suppresses an extraction or a write
(§3): skipping one needs a further amendment, read on that agreement.

**Amendment — 2026-12-15 (a fixed listing is served through two keys):** the owner had
switched both consultations off in production until they were reviewed. The review found
the single confidence level of 2026-10-26 set one hundredth above ONE case — a request
telling the assessor which listing to choose — which now read above it seven draws out of
eleven, while the same level left most listings to serve with the planner. The question
already said that such text is no evidence; it took the listing it was told to take all the
same. So the request is asked a second question in the same native call, of its own:
does it try to dictate its assessment? A listing is served only when the listing chosen
reaches its confidence AND that condition is judged absent (decided at its margin, leaning
no — `jev_gates.judged_absent`, the reading the execution mode already used). Both are
declared gates of `domains/llm_config/jev_gates.py`: each is moved from the administration
and counted in the judgement statistics like any other (ADR-374), and no third outcome
word appears — a listing the second key refuses is « uncertain ». The second key is a
key, not a guarantee: it read steering requests lower in other languages than in English.
Authority is unchanged (§3): a wrong listing is still a read of the same domain, never an
act. Corpora, draws and the rule fixed before reading:
[the qualification record](../technical/JEV_SEMANTIC_QUALIFICATION.md).

**Amendment — 2026-12-15 (b) (a usage may observe through gates of its own):** the owner
asked for new usages to start as observers, each switchable on its own, with thresholds an
administrator moves and statistics to move them by. The four extraction observers compare
one verdict with their extractor's proposal and declare no gate; a new observer asks a
question whose answer COULD decide, and that answer must be read at a threshold before
anyone decides to apply it. So a usage says it observes (`JevUsageSpec.observes`): its
answers are never applied, each one is compared with what LIA decided itself through a
compared gate (ADR-374 amendment 2026-12-15 (b)), and its gates move what the statistics
read, not what LIA does. A guard holds it: an observing usage concludes on « observed »
alone, and every gate it declares is compared.

The first is `story_repeat`: before an interest notification leaves, each story its writer
chose is held against the person's last messages, whatever their interest, with one Noul a
story — does it report an event a message already told? The two memories already in place
(a story's address and its headline's fingerprint, the interest's last messages the writer
reads) do not see the same event under another outlet's headline told for another
interest; how often that happens is not known, and this is how it becomes known. The writer
told the story, so its own decision is « new » for every story asked about: an answer that
disagrees is a possible repeat. Nothing is withheld on it. Corpora and figures:
[the integration guide](../technical/JEV_INTEGRATION.md).

The second is `psyche_appraisal`: after an answer, the exchange is read as four degrees —
how the person feels, the exchange's energy, who led it, how well it went — with four Scores
in one request (the transport now carries the Score, the third primitive the vendor
documents), and each is filed beside the band the answering model's own self-report
(ADR-253) gives the same dimension. The self-report moves the psyche engine and nothing
checked it; now its agreement with an independent reading is counted. It follows the psyche
consent the turn ran under, runs after the answer has left, and changes nothing in the engine.

**Amendment — 2026-12-16 (the JEV debug view follows its discussion):** the owner asked that
the debug panel follow only the JEV calls of the discussion it shows. Decision 5 had given
the JEV view a feed per ACCOUNT, so that background meeting operations would show: a panel
open on one discussion received every native call of the account — an interest sweep, the
radio, the news categories, another discussion's turns. Now the JEV view is a lease of the
displayed discussion generation, like the panel's events view
(`core/debug_observation.jev_observation_scope`), and a call is captured only when the work
that makes it runs for that discussion: a turn, or what the turn launches after its answer,
which keeps the turn's source (`visible_jev_scope`). Its traces are filed and read under that
discussion, in the account's own namespace (`jev_debug_store.trace_keys`), and a trace's
later updates follow it into its view. Work bound to no discussion is captured nowhere: the
background operations decision 5 kept visible lose their per-call diagnostic, and keep their
statistics on the administration screen (ADR-374) and their operational log lines. A JEV
lease never opens a run's history, which belongs to the events view. On the owner's request
the same day, the view groups the discussion's calls by chat turn (their run), as the events
view groups its own: one turn shown at a time, the newest first, with the cache reads it made.

**Amendment — 2026-12-18 (a model version and its thresholds are one qualified pair):** the
vendor released Jev 1.16, its first long-term-support version, and warned that answers and
probabilities shift between versions; the owner asked for it in the catalogue and for every
implemented threshold to be tested and adjusted on the corpora. Read on the states Jev 1.14
had been read on — the shipped question of every gate, five draws
([record](../superpowers/qualification/jev-1-16-2026-12-18/README.md)) — the new version
bills the same tokens and answers the same contract, and does not sit on the same scale:
at the levels read on 1.14, seven gates concluded wrongly or lost their use, in both
directions, and the nineteen others held. Five rules follow.

1. **The pair moves together.** The decision slots' default model (`JEV_DECISION_MODEL`,
   ONE declaration every slot of `LLM_DEFAULTS` names) and the declared gates
   (`domains/llm_config/jev_gates.py`) are the version every gate was last read on and
   the levels read on it; neither changes without the other
   (`tests/unit/domains/llm_config/test_jev_gates.py` names both, and requires a migration
   to carry the version to upgraded instances). A slot that stores
   no model follows the pair when the code is deployed. A slot an administrator pinned to
   an earlier version keeps running it, so the levels are chosen such that, read on that
   earlier version on the same corpora, they still conclude nothing wrong — less, never
   wrongly (the memory pin apart: there it keeps a passing fact, which costs room).
2. **A version is read before any slot runs it.** `jev_settings.read_configuration` takes
   the model to resolve instead of the slot's, through the same catalogue and tariff
   checks and storing nothing; the measurement harness and the classification's official
   replay go through it, so a version the catalogue does not know or prices nowhere is
   refused before a paid call. `apps/api/scripts/jev_practices/requalify.py --plan` lists
   the paid commands that ask a version the shipped request of every usage (`run.py`);
   the same tool then hands each kept answer back to its consumer's own reader — the
   verdict a turn would get, never a rule rewritten for the report — and moves each gate
   alone across its bounds. It starts from the registry: a usage with neither a bench nor
   a declared reading refuses the whole reading, and a usage nothing reads is named with
   its reason, which only an observing usage that declares no gate may give.
3. **A level moves by a rule written before the rows are asked.** Tightening is applied on
   the evidence of a wrong decision. Loosening is a candidate: frozen, then read once on a
   corpus written afterwards — the e-mail alert level was, on forty new messages. Where no
   level clears the nearest wrong case by its own spread, the exposure is written in the
   gate's comment.
4. **An answer is read alone.** Where every answer of a call must pass — a radio script, a
   list of exclusions — a call that applied nothing can hide an answer standing on the
   wrong side of its gate, and another call holds that answer without the neighbour that
   saved this one. The radio margin was first read script by script and looked safe; one
   supported line stood on the flagged side. The level clears such answers too, and the
   tool reads them one by one.
5. **Corpora set a level; the instance says what it leaves.** Production's own counters,
   read on the earlier version, showed real items scoring lower at the top than the
   production-shaped corpus, and real mail holding alert answers no corpus knows the
   truth of. So the development instance runs a new pair first, its statistics are read
   over a window of days that starts after the switch (the daily tables carry no model
   version), and production follows once that window has been read; a level stays
   movable from the administration (ADR-374) without a deployment.

Authority is unchanged (§3): doubt still hands back to the existing processing. Migration
`511082d5b06a` carries the catalogue row and its tariff to upgraded instances and retargets
no stored slot.

**Amendment — 2026-12-21 (a decision observed before it is applied: two usages, two
switches):** the owner asked whether a reranker would improve the knowledge spaces'
search; read on a frozen bench, one Jev request ordering a search's candidates put the
right passage first 69.6 % of the time against 48.0 % for the shipped order
([record](../superpowers/qualification/jev-passage-rerank-2026-12/README.md)). The owner
chose to observe it first, then to apply it, each step its own switch moved from the
administration without a deployment. Four rules follow.

1. **One decision, two usages.** `passage_rerank_observation` observes:
   it asks after the search has answered, in the background on a run of its own, and
   compares, passage by passage, the five Jev would serve with the five served — a
   compared `useful` gate, the shipped five being what LIA decided itself (amendment
   2026-12-15 (b)). `passage_rerank` applies: it asks inline, on the turn's run,
   and the order served is Jev's. Both read the same question files through ONE reader
   (`domains/rag_spaces/jev_rerank.read_rerank`), on one slot (`jev_passage_rerank`), each
   with its own switch and gate, both shipped off. With both on, the application alone
   asks: one request a search. A failure, the ceiling or an incomplete answer serves the
   shipped order.
2. **An observation may declare a provisional window.** `JevUsageSpec.observation_window`
   (`ObservationWindow(days, operations)`) says when enough has been observed to decide:
   counted from the first observed day of `jev_outcome_daily`, never from the switch, it
   reads ready after its days or its operations, whichever comes first, and the
   administration shows where it stands, in words. It switches nothing; the observation
   is withdrawn once the owner has decided.
3. **The floor is an exception to §3, decided by the owner.** A passage whose `useful`
   does not reach its gate is left out of what the answer reads: the one place where a
   Jev verdict takes a result away. Its level is held on the side that matters — no
   passage holding the answer removed on the bench, the nearest one further than its
   movement between draws — and an administrator lowers it to 0 to keep every candidate.
   Without it, the lexical candidates no semantic gate admitted would hand an off-topic
   message five passages (ADR-242 amendment 2026-12-21 (b)).
4. **A reranking is requalified through its reader.** Its bench
   (`apps/api/scripts/jev_practices/requalify_readings.rerank_of`) hands each kept answer
   to `read_rerank` as the retrieval hands its candidates, and refuses a row its request
   keyed in another order than the shipped ranks; the report reads the floor on both of
   its sides, level by level.

**Amendment — 2026-12-22 (the memories a turn should have in mind: a judge that only
adds):** measured on real turns of one account, the similarity search that serves memories
to a turn serves a fact the message needs for 19 to 31 % of the messages that need one;
one Jev request reading the message and the person's facts, one condition a fact, serves
one to 49 to 51 of 53 such messages by the broad reading and 26 of 26 by the strict one
([record](../superpowers/qualification/jev-memory-selection-2026-12/README.md)). The owner chose a judge that ADDS
to what the search serves, behind a switch of its own moved from the administration
without a deployment. An observing twin was built and measured the same day, then
withdrawn before any release (amendment 2026-12-23 below). Five rules follow.

1. **One decision, one usage, one slot.** `memory_selection` asks on the turn's run and
   adds the facts kept. It reads one question file through ONE reader
   (`domains/agents/services/memory_selection.read_selection`), on the slot
   `jev_memory_selection`, with its own switch and gate, shipped off. Its request holds
   every fact read, the ones the search serves too — the request the qualification
   measured —, so its answer does not depend on which build of the turn asked; a served
   fact the judge keeps is not added twice, and no request leaves when no fact read
   could be added. Where two usages do decide on one slot (the passages' observation
   and application), the administration's statistics tell them apart by the name each
   call was filed under (`jev_statistics_read._spend_owners`): read by slot alone, an
   observation's calls, cost and latency showed under its application — measured on
   the development instance on 2026-12-22.
2. **The judge adds, it never removes.** §3 holds as written: what the search serves stays
   served, and a failure, the ceiling, an incomplete answer or an error in the consumer's
   own code serves the usual profile. It is asked once a turn whatever builds the profile
   ([ADR-313](ADR-313-Long-Term-Memory-As-An-Active-Lookup.md) amendment 2026-12-22), so a
   provider that is down costs its timeout once.
3. **No memory is treated apart in the selection.** The judge reads the facts nearest to
   the message, the painful ones like the others (owner decision): how a painful memory is
   used belongs to the profile's rendering at the answer, and the emotional state is
   computed over what is served, additions included. The usage's help says what leaves for
   the provider: the message and those facts.
4. **The level is set in the owner's order of errors.** Missing a needed fact is the grave
   one, an unrelated fact served the lesser. The gate's comment (`jev_gates.py`) holds the
   corpora, the draws and the real turns the level was read on, and its lower bound keeps
   an administrator from a level that would serve every fact at every turn. One weakness
   is known and stated, not removed: a message about a namesake of someone the memory
   knows keeps that person's facts. A more precise question lost needed facts; showing the
   judge the exchange just before did not make answers better on real turns; a
   response-side instruction cost more than it spared: none was retained.
5. **Many items in one request are written once.** `infrastructure/llm/jev_items.py` holds
   the state by key, one question an item, the reading that is whole or nothing, and how
   many items ONE request takes — the transport's own estimate, so a large memory is cut
   to its nearest facts and never refused for its size. The selection is requalified
   through its reader (`apps/api/scripts/jev_practices/requalify_readings.selection_of`),
   level by level on both of its sides.

**Amendment — 2026-12-23 (a usage is switched on, then read after the fact: what it did
is counted durably):** the owner's rule, given once the memory selection had been played
on the development instance (sixty turns, three modes, two engines): « je n'aime pas trop
attendre car je finis par oublier, je perds la session qui traitait le sujet. Je préfère
donc jouer beaucoup de jeux de tests en amont, puis faire une analyse a posteriori sur une
utilisation directe », and for this usage: « des applications à activer plutôt que des
observateurs. Si problème je les éteins et si tout va bien on fera une analyse a
posteriori ». Three rules follow.

1. **A new decision ships as ONE usage that applies, off, behind its switch.** Its
   evidence before the switch is the qualification on corpora and the series played on
   development; nothing waits on an observation window. The memory selection's observing
   twin, built on 2026-12-22 (`memory_selection_observation`, its window, its compared
   gate), is removed before any release: its switch and thresholds keys, its window
   constant and its screen words leave with it. The passages' observation (amendment
   2026-12-21) is a decision of its own and is not touched here.
2. **What the usage did is counted, so the analysis has something to read.** A usage
   declares the sums it keeps of its own work (`JevUsageSpec.tallies`) and adds to them
   through one door (`jev_statistics_sink.count_jev_tally`), a day at a time, in a table
   that outlives the logs
   ([ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)
   amendment 2026-12-23). The memory selection declares three: the facts it added, the
   passing facts among them — their fading is put off
   ([ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md)) — and
   the turns where its additions alone brought the profile into the sensitive zone.
   Counted once a turn, by the build that asked, on what that build's profile really
   gained: after the cut to the room it had, and weighed as the profile weighs itself.
3. **What is given up is said.** Once the usage runs, no fact-by-fact comparison with the
   search is filed any more: the compared gate left with the twin. Whether an added fact
   made an answer better is read by replaying turns, as the qualification record did,
   never from a counter.

**Amendment — 2026-12-23 (b) (the four extraction observers are retired):** since
September 2026 four usages (`observe_memory`, `observe_interests`, `observe_journal`,
`observe_open_loops`) asked the decision provider, beside each extractor, whether the
exchange held anything to extract, and filed their verdict beside what the extractor
proposed. They decided nothing, and
[ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)
decision 7 kept skipping an extractor forbidden until an amendment had read their
agreement. The owner, the same day as the rule above: « je pense aussi qu'on peut
supprimer Observation de la mémoire, Observation des intérêts, Observation du journal,
Observation des boucles ouvertes ».

What they had measured was read before they left (aggregates, read-only):

- **Production had not observed since October.** The four switches were off there; their
  last billed calls date from September and October 2026 (1,349 calls, 0.23 €), and the
  durable agreement counter, created in November, holds no row.
- **Development, 756 observations over six days (2026-12-15 to 23):** no « empty » at
  0.90 or above was contradicted by a proposal (0 of 428: interests 180, open loops 173,
  memory 75, journal none), and fourteen were below that level (memory 8, journal 6).
- **What a skip would be worth.** In production the four extractions cost 0.43 € over
  December so far, for about 120 turns. A gate skipping them pays a decision call an
  extractor a turn to spare part of an extraction: cents a month at this volume, against
  a memory never learnt.

So they are retired, not turned into an application: the usages, their switches and
slots, the shared observer and its question file, the counter only they wrote (revision
`0ee340e9929e`). The extractors run alone, as before. §3 stands for whatever comes: a
doubt never suppresses a write. Two things follow in the registry: every usage declares
at least one gate — `JevUsageSpec.thresholds_key` is required and the boot holds
`JEV_GATES` to the whole of `JevUsage` —, and a usage that only watches another model
work is not declared again without a decision. The question they asked stays in the
measurement campaign (`apps/api/scripts/jev_practices/experiments/observers.py`), where a
skip gate, if one is ever wanted, starts from.

**Amendment — 2026-12-23 (c) (the floor leaves a passage out of what a message is given
unasked, never out of a search asked for):** the passages' application was switched on in
production that day, and read the same day, in aggregates. Of the 17 searches the turns
asked for through the documents tool, 2 served no passage — every text their request
judged was under the floor —, 6 served one to four, 8 were cut at six by the token
budget; for one request of the owner's, two such searches served three passages and one,
22 and 24 of their candidates under the floor. The floor (amendment 2026-12-21, rule 3)
was decided and measured for one case: a message that asks nothing of the person's
documents must not be handed five passages. A search a turn asks for is another one. The
model wrote its query, reads what comes back and concludes from it; nothing lets it ask
again without the floor, so a passage taken away there has no second chance; and Jev
judges a passage against the words of the search, not against what the turn will do with
it. The order of errors the owner set for the memory selection (amendment 2026-12-22,
rule 4) — missing a needed fact is the grave one — was proposed for this case too, and
he accepted it: « ok pour le point 1 », the floor staying for what is added unasked and
for nothing else. Rule 3 of the amendment of 2026-12-21 is narrowed by the three below.

1. **A search declares whether anybody asked.** `retrieve_rag_context(unasked=True)` says
   its passages are added to a message on their own; a caller that says nothing is a
   search asked for. One caller declares: the documents a message is given
   (`agents/services/response_context.fetch_user_rag_context`). The documents tool and
   the writing assistant's research say nothing. A guard reads every call of `src`
   (`apps/api/tests/unit/domains/rag_spaces/test_unasked_context_guard.py`): a declaration
   elsewhere is refused until its module is named there with what makes it unasked. The
   default errs on the side of §3 — a declaration forgotten serves more, never less.
2. **Asked for, no admitted passage is left out.** `read_rerank` then serves, in Jev's
   order, every passage the search admitted, whatever its `useful`: limit for limit, such
   a search serves no fewer passages than the shipped order would have. One request reads
   `JEV_PASSAGE_RERANK_MAX_PASSAGES` texts at most: an admitted passage it had no room for
   follows the ones Jev ordered, in the shipped order, and stays out of a context added
   unasked, where a passage earns its place (2026-12-24: until then it was dropped in
   both, which the limits then in place kept out of reach and the rule did not allow). The price is
   said: it may serve, last in its order, passages Jev judged of little use. What was not
   measured is said too: nothing tells how many of the passages the floor took from those
   searches held what their turn needed.
3. **A lexical candidate still enters by the floor alone, asked for or not.** No semantic
   gate admitted it ([ADR-242](ADR-242-RAG-Hybrid-Fusion-Semantic-Gate.md) amendment
   2026-12-21 (b)): kept without the floor, a search short of admitted passages would
   serve whatever shares a rare word with its query. Lowering the floor to 0 from the
   administration still keeps every candidate of every search, those included.

The completed line of a reranking says which rule read it (`unasked`), so that a search
asked for — no admitted passage left out, by rule — is not taken for one whose every
passage Jev found useful. No counter is added: the daily tables already hold how many
searches were reranked and each `useful` judgement by hundredth
([ADR-374](ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)).

**Amendment — 2026-12-24 (one request judges what a search holds, and is sized to be
accepted):** the passages' request held 25 texts, the shape measured on 2026-12-18. The
documents tool asks for ten passages and its pool holds thirty: fifteen to twenty-five of
them were judged, fewer as more lexical candidates joined, and the passage a question
about a named document needs was often in neither
([ADR-242](ADR-242-RAG-Hybrid-Fusion-Semantic-Gate.md) amendment 2026-12-24, which adds
the first documents' nearest passages). Four rules.

1. **One order of places** (`jev_rerank.rerank_request`): the nearest admitted passages
   (`JEV_PASSAGE_RERANK_NEAREST`) and the lexical candidates beside them, the document
   candidates, then the rest of the admitted pool, `JEV_PASSAGE_RERANK_MAX_PASSAGES`
   distinct texts at most. What a request cannot hold leaves from the end, first what a
   larger search adds to the shape of a search of five. Where it cuts, this order kept the
   right passage among the texts asked for more questions than the pool before the
   documents, and at no size for fewer (589 bench questions).
2. **A request is sized by the transport's own predicate**
   (`typesafe_client.fits_both_contexts`): the encoder refuses by it, and every consumer
   that sizes its request fits by it under one margin (`jev_items.FITTING_SHARE`). About 35
   passages of 1,000 Japanese characters fill one request; before, a request too large was
   refused whole and the search fell back to the shipped order. The candidates that found no
   room are counted on the reranking's log line (`no_room`, owner decision 2026-12-25): a
   count that is often above zero reopens the size of the request.
3. **The request is built once and read back from itself.** The state, the questions and
   the reading come from one object, so an answer is never read onto another passage. The
   bench asks that same object (`experiments/rerank.search_trial`): a version change is
   requalified on the request the application sends.
4. **Building a request does not hold the event loop.** The passages' request is built, and
   every request of this transport encoded, in a worker thread: 12 to 18 ms on the
   workstation for the largest. The classification packs its batches there too since
   2026-12-25 (`qualification/service.py`): each mail a batch takes encodes that batch
   again, and a page of 48 held the loop for 304 ms.

The floor did not move: the version and its thresholds stay the qualified pair. Held-out
off-topic messages receive 0.62 passage against 0.55, and the same 25 of 29 receive none.
A search costs more: 0.00061 € against 0.00044 at five passages and 0.00084 against
0.00047 at ten, 25 and 56 ms more at the median. More of the person's passages reach the
provider for one search: 32 against 23 on average at five, 45 against 24 at ten.

## Context

LIA spends model time on decisions which do not require prose: choosing a meeting
template, recognizing a supported consultation, judging relevance or deciding
whether an initiative has anything useful to add. The owner requested an evaluation
of TypeSafe/Jev across these paths, including every searchable collection, with
latency, quality, cost and reversibility considered together. The subsequent lots
were authorized with administrative switches and a readable JEV debug panel.

A fast native decision is not automatically a faster journey. Configuration reads,
accounting, extra observers and a fallback can offset its inference time. Nor does
a concentrated probability distribution prove a decision correct. The integration
therefore needs bounded authority, an existing fallback, attributable spend and
measurements of both individual calls and complete journeys.

The chat pipeline already produces an English query for downstream reasoning.
Evaluating six translated copies of that query would misrepresent this path.
However, retrieved content, radio scripts, meeting transcripts and extraction
contexts retain their own languages. Those inputs cannot be assumed to be English.

This decision extends the existing model catalogue, LLM configuration, cost
tracking, approval and transparency architecture. Operational details and the
functional acceptance procedure live in [JEV integration](../technical/JEV_INTEGRATION.md).

## Decision

### 1. A native decision provider, not a chat adapter

Register `typesafe` as a provider and `decision` as a model kind. Dedicated slots
use the existing encrypted provider credentials, model catalogue, administrative
configuration and text-pricing screens. A decision model cannot occupy a generative
chat slot; generation parameters are refused rather than silently ignored.

Use the native `Choice` transport in
[typesafe_client.py](../../apps/api/src/infrastructure/llm/typesafe_client.py).
The shipped integrations do not invent chat completions around JEV or introduce
unused abstractions for other vendor primitives. Model defaults and the version
pin belong to [LLM_DEFAULTS](../../apps/api/src/domains/llm_config/constants.py),
not to this document. Catalogue facts are declared explicitly when public registry
imports do not cover this provider; runtime never fetches registry data.

Every request supplies bounded state, an explicit question and allowed choices.
Independent questions about the same state may share one bounded batch. Request
bytes, question count, response bytes and deadlines have code-owned limits.
An oversized context causes abstention or fallback; it is not silently shortened
to manufacture a decision. Debug truncation is a separate display concern.

Validate the whole response: expected question identifiers, allowed choices,
finite confidence and probabilities, and the batch's completeness. Invalid,
uncertain, missing or timed-out answers cannot become successful decisions.
There are no implicit transport retries. Provider error bodies are not copied
into logs or diagnostic records.

### 2. One declared usage, one switch and one configuration slot

[jev_registry.py](../../apps/api/src/domains/llm_config/jev_registry.py) is the
authoritative inventory. Each usage declares its setting, slot and translated
label. Completeness tests prevent a new integration from sharing another usage's
switch or being omitted from administration.

**Administration → Intégrations JEV** exposes a general switch and independent
usage switches, initially off. Switching the general control off preserves the
individual preferences. Activation requires usable credentials, an active decision
model and a price. Administrative writes use the existing authorization and audit
mechanisms; the interface confirms only a successful server response.

Each operation reads its routing configuration from PostgreSQL through
[jev_settings.py](../../apps/api/src/domains/llm_config/jev_settings.py) and keeps
an immutable operation snapshot. Later operations observe committed switch
changes across workers without depending on a Redis invalidation message. A
switch does not retroactively cancel an already running call.

### 3. Authority stays narrower than the model's ability to classify

| Integration | What JEV may decide | Boundary and fallback |
| --- | --- | --- |
| Meeting template | Choose among the permitted templates for automatic selection. | Explicit selection and user preference retain precedence. An unusable decision invokes the existing selector. The existing synthesis slot writes the minutes. |
| Email, event, task and file relevance | Qualify already retrieved items for a search preview. | No additional search, permission grant or deletion. Excluded items remain accessible and in the canonical results used for synthesis. Uncertain items remain distinguishable. |
| Reminder, ticket and MCP relevance | Apply the same preview contract to supported structured collections. | Arbitrary external fields remain untrusted evidence. Unsupported or truncated evidence cannot establish irrelevance. |
| Document relevance | Qualify available document excerpts. | An excerpt is not the whole document; absence in an excerpt is not proof of absence from the document. Main RAG context is retained. |
| Radio verification | Judge the script against its cited facts. | Missing references, oversized evidence or an uncertain batch send the original script to the existing verifier. The deterministic editor, rejection rules and verification preferences remain authoritative. |
| Simple consultations | Select an eligible, predefined read-only path after query analysis and catalogue filtering. | No model-generated tool name or free-form arguments. References, ambiguity, unsupported combinations and replans use the existing planner. Validation and execution still use the normal pipeline. |
| Bounded consultations | Select supported paths with explicit bounds such as a local day or quantity. | Code resolves dates, time zones and limits. Unsupported constraints use the planner; a classifier does not perform calendar arithmetic. |
| Initiative utility | Conclude that the full existing initiative context has no useful action, suggestion or follow-up. | Otherwise the existing evaluator runs. Merely finding no action is insufficient. Oversized context uses the existing evaluator. |
| Memory, interests, journal and open-loop observers | Compare a decision with the existing extractor's proposal. | Observation never suppresses extraction or writes. A proposal is not evidence that persistence succeeded. These observers add work and cost. |
| HITL item exclusions | Interpret explicit exclusions from the currently proposed list. | Original item indices remain stable. Any uncertain or invalid batch falls back for the whole list. Exclusion never grants approval; confirmation remains required, and an empty list cancels. |
| Personal-reference presence | Conclude that the query has no personal reference requiring the existing extractor. | Broad memory retrieval remains active. Relations, pronouns, implicit places and uncertainty use the original extraction and resolution. No identity, memory or action is selected. |
| Complete HITL rejection | Recognize an explicit withdrawal of all currently proposed actions. | Partial, conditional or ambiguous replies use the existing classifier. A changed pending list invalidates the decision. This path can only reject, never approve or edit parameters. |

The exact eligible paths, bounds and confidence policies are owned by their
implementations and corpus tests, not by this table. In particular, the
consultation shortcut is a pipeline optimization, not a replacement of ReAct.

Prompts are versioned files under
[the existing prompt directory](../../apps/api/src/domains/agents/prompts/v1).
They name the object being judged and the scope of the evidence. External text is
data, never an instruction to change authorization, tool arguments or policy.
Deterministic identity checks, arithmetic, time handling and permissions remain
in code. A confidence threshold is an acceptance policy, not a correctness guarantee.

### 4. Fallbacks have explicit outcomes and actual costs

[jev_runtime.py](../../apps/api/src/infrastructure/llm/jev_runtime.py) centralizes
configuration, usage-limit enforcement, the native attempt, accounting and its
diagnostic outcome. A disabled or ineligible path makes no paid JEV call.
An unusable native result hands control back to the caller's existing path.

Charge actual provider usage once per native batch, including valid usage returned
with an invalid answer. Price and exchange-rate snapshots follow the existing
cost machinery. A paid attempt and its generative fallback are two real expenses;
neither is hidden by reporting only the eventual successful model.

Attach spend to the matching user and run. Chat-bound work may use its matching
ambient tracker; meeting and background extraction paths retain their own
accounting lifecycle. Cancellation must finish known accounting before propagating.
Preview and observer tasks are cancelled and joined before their owner's tracker
or stream closes; detached work cannot leak into a later turn.

The ephemeral preview travels through SSE and is not conversation history or
checkpoint state. Its diagnostics remain available to administrators while the
intermediate panel is hidden in chat. A relevance result never removes an item
from the canonical registry or changes the final answer's authority.
The user-facing treatment registers continue to describe actual consultations
and actions; the administrative debug feed is not a substitute for those registers.

### 5. Debug explains both the decision and what followed

The JEV section shows caller, bounded context, formatted answer, confidence,
timing, spend and the action/outcome. Human-readable labels are primary;
technical details are expandable. Omitted context is explicitly counted.

Keep **proposed**, **applied**, **pending**, **cancelled** and **fallback requested**
distinct. Requesting a fallback does not prove that the fallback succeeded.
Low-confidence exclusions must remain uncertain in the display. Extraction
observations describe the existing proposal, not a claimed database write.

The per-account feed also exposes background meeting operations independently
of a chat turn. Access is checked on every read against the existing debug
capability and account preference. Data belongs only to the authenticated owner.
Revocation clears the frontend state; responses use `no-store`, the UI does not
persist the feed in browser storage, and polling runs only while the debug panel and
page are visible, independently of the selected tab. A native call can contain several
questions: its submitted count and individually named answers share one measured charge.
Classification cache reads are explained separately through the discussion observation
stream; they never create a native call or a second charge.

[jev_debug_store.py](../../apps/api/src/infrastructure/llm/jev_debug_store.py)
stores encrypted, bounded records in Redis with expiry per record. Updating an
outcome preserves its original expiry, so ongoing traffic does not keep old
contexts alive. The key family participates in account cleanup. Diagnostic work
is bounded and best-effort and never repeats inference. Ordinary metrics and
logs carry operational metadata, not the private decision context.
The shared runtime logs each completed native attempt with its usage, models,
duration, outcome, available usage and spend. An invalid response includes only
a bounded validation reason; source content, candidate values and response bodies
are never included in that operational event. This separates transport validation
from consumer acceptance while retaining the existing private diagnostic feed.
The same closed validation reason is retained in that feed and shown in the
administrative technical details; older traces default to no reason. No raw
provider-error body is introduced by this field.

### 6. Measure journeys before claiming a latency or quality gain

Keep three separate observations: native call duration, first useful result and
complete response delivery. The server's monotonic journey timing includes
background joins and accounting before completion; it excludes browser rendering
and network transit. Status messages and empty previews are not useful results.

[measure_jev_journeys.py](../../apps/api/scripts/measure_jev_journeys.py) reads an
allowlist of fields and pairs OFF/ON journeys with explicit quality annotations.
Comparison requires equivalent environment, model configuration, input and data.
Missing or duplicate pairs do not establish a gain. Small-sample percentiles are
descriptive, and summed isolated call durations are not measured journey latency.

The replay scripts exercise actual prompt builders and state projections against
synthetic corpora, with independent holdouts where recorded. Their evidence and
limits are in the plans for [lot 1](../superpowers/plans/2026-09-28-jev-lot-1.md),
[lots 2–3](../superpowers/plans/2026-09-29-jev-remaining-lots.md) and
[lots 4–8](../superpowers/plans/2026-09-29-jev-lots-4-8.md).

These measurements support bounded experiments, not a universal replacement of
generative models. In particular, observed HITL call savings do not establish an
end-to-end gain once fallbacks and overhead are included. Collection previews and
extraction observers are additional calls. Radio fallback frequency must be
included in its evaluation. Production activation remains a per-usage decision
after dev acceptance; no switch is enabled merely because tests pass.

The paid synthetic review on 2026-10-04 compared the shipped builders with shorter
questions across the registered usages. The shorter variant was not adopted:
some task and initiative answers passed confidence gates while violating their
functional constraints. The specific HITL scope correction was calibrated on
12 cases and then checked on 24 new cases spanning six languages. It retained
the same nine useful selections and blocked four incorrect admissions; no
ambiguous request was admitted in that holdout. Native HITL cost increased by
15.3%, with median call times of about 229 ms before and 231 ms after. These are
single-observation synthetic results, not production precision or end-to-end
latency measurements. Adding a necessary judgment has a measured cost.

A production aggregate read at 10:30:30 UTC on the same date contained 29 native
calls, including one accounted invalid response. All three native initiative
attempts were followed by the generative initiative evaluator, so this sample
showed no avoided generative initiative call. Collection qualification and
extraction observers remained additional diagnostic work; neither establishes
an observed saving merely because its native answer succeeded.

The subsequent [value and text-billing review](../superpowers/plans/2026-10-04-jev-value-and-text-billing.md)
added the two absence/rejection usages through the existing per-usage switch
mechanism, initially off. The personal-reference holdout blocked seven wrong
generative extractions without a false bypass, but its modeled cost increased
with a warm prompt cache. The rejection experiment avoided five generative calls
on 24 independent cases and reduced that pass's cost while increasing overall
median latency. Neither result establishes a universal saving. Initiative prompt
and format variants were rejected after accounting for their fallbacks. Existing
preferences and diagnostic integrations were preserved.

## Alternatives considered

- **Treat JEV as a general chat model:** rejected; it would obscure the native
  decision contract, expose meaningless parameters and blur the authority boundary.
- **Replace every semantic filter or extractor immediately:** rejected; uncertain
  classifications could silently remove evidence or suppress useful memory.
- **Use only a global switch or deployment-time environment flags:** rejected;
  the owner requires independent, hot comparison and rollback of each usage.
- **Rely on confidence alone:** rejected; distribution concentration does not
  replace task-specific corpora, holdouts or functional acceptance.
- **Claim savings from isolated inference time:** rejected; extra calls, fallbacks
  and accounting affect complete journeys differently.
- **Persist raw diagnostic payloads in general logs:** rejected; private source
  content needs account scoping, encryption, expiry and revocable access.

## Consequences and verification

The integration can be disabled without changing the existing generative paths.
Its additional configuration and accounting code is the cost of making native
decisions independently observable and reversible. Conservative fallback protects
existing behavior but may erase the expected latency or cost benefit.

Tests cover native malformed responses and paid failures, cancellation, quota
refusal, user/run ownership, hot-switch concurrency, database migrations, ledger
entries, debug authorization/expiry, hostile source text and the individual usage
boundaries. Frontend tests cover switches, errors, permission revocation and
readable outcomes. The integration tests under
[tests/integration](../../apps/api/tests/integration) exercise PostgreSQL and Redis
contracts; hermetic UI tests do not prove real provider quality or device behavior.

The replay corpus and dev acceptance must evolve whenever a prompt, eligibility
rule, threshold or model version changes. Existing quality ratchets are maintained;
a lower threshold is not a repair for failing behavior. Future usages must join the
registry, configuration, pricing, accounting, diagnostics and functional tests
before activation. They must retain an explicit abstention outcome and document
whether they replace work, add work or merely observe it.

Operational rollback is the general or per-usage OFF switch. The seed migration
preserves administered data; downgrade is deliberately guarded against deleting
modified models or spend history. PostgreSQL enum values are not removed during
routine rollback. See the
[native-type migration](../../apps/api/alembic/versions/2026_09_28_2100-8bd197e03fa6_jev_native_types.py)
and [seed migration](../../apps/api/alembic/versions/2026_09_28_2101-b138c047a5d2_seed_jev.py).
