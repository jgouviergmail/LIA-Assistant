# JEV for semantic typing — measured qualification (2026-10-11)

This document records whether the native decision provider (JEV, [ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
[integration guide](JEV_INTEGRATION.md)) can type values, classify requests into
the domain taxonomy and decide which ontology entities a request needs. It was
measured before any of it entered a plan, under a rule fixed before the first paid
call. The harness is `apps/api/scripts/jev_semantic/`; the evidence files are in
`docs/superpowers/qualification/jev-semantic-2026-10-11/`.

## The five decision points

| Id | Question | Where it would serve | Current mechanism |
|---|---|---|---|
| d1 | What is this resolved value: a person's name, a postal address, a place, a date, or something else? | the typed references (plan Lot B) | none: every resolved value is read as a person's name |
| d2 | Which semantic type of the registry describes this value? | registry checks (plan Lot D) | none |
| d3 | Which domain is the request mainly about, and which domains does it need? | the router | the query analyzer (generative) |
| d4 | Which entities (Contact, Place, CalendarEvent, EmailMessage) must be read first? | planner hints | Contact only, from the personal-reference extractor |
| d5 | Can this value fill this guarded parameter as-is? | the semantic parameter guard | refuse a value equal to any value the turn resolved |

## The rule (fixed before measuring)

A decision point enters the plan when, on the INDEPENDENT corpus, at the threshold
chosen on the CALIBRATION corpus, JEV's confident accuracy beats the current
mechanism (the generative slot where none exists) by at least 3 points — and
reaches 98 % for d1 and d5 — with at most 10 % abstention and a p95 latency under
600 ms. Multi-label decisions transpose it: the decision cut-point is chosen on
calibration, the exact-set accuracy on the independent corpus beats the reference
by 3 points, nothing abstains, p95 under 600 ms. The qualification's ceiling was
5 € (owner approval, 2026-10-11).

Every paid call is pinned to the database configuration of the deployment (the
decision model, key and tariff through `jev_settings.read_configuration`; the
generative slots through the semantic simulation runtime), refused BEFORE it is
sent when its pessimistic upper bound would cross the ceiling, settled in the
instance ledger after it (no account pays for a qualification), and every case's
row is saved as it lands.

## Two versions, and why

**Version 1** asked every question as a Choice through the application's transport
(Choice only). Read against the vendor's documentation afterwards, it departed from
the documented practice in five ways: yes/no and multi-label judgments were
two-option Choices instead of Nouls (one per label); d5 asked the model a POLICY
question ("can it fill this parameter") instead of letting the code keep the
policy; criteria were flat strings without `not_for`/`examples` and without a
no-match option; d3 was split into batches instead of the function-calling layout
(one Choice plus one Noul per domain in one request); and the first-option bias of
Choice was not measured.

**Version 2** follows the documentation (read 2026-10-11): Nouls for yes/no and
multi-label sets, structured criteria with a no-match option, d5 decomposed (the
model judges what the VALUE is, `ACCEPTED_KINDS` in code decides compatibility per
parameter, a direct Noul is measured beside it), d3 in one request, d1 run twice
with the options reversed. The documented request carries Noul questions, which
the application's client does not; the harness sends it through
`scripts/jev_semantic/native.py`.

## Integrity of the measurement

- Version 1's independent splits of d3, d4 and d5 were READ while version 2 was
  designed, so they cannot judge version 2. Three fresh independent corpora
  (`corpus_v2.py`: d3 46 cases, d4 50, d5 66; six languages, French majority)
  were written by three separate agents that read only each decision's published
  vocabulary — never the harness, its corpora, its questions or any result. Their
  labels were reviewed and kept as authored.
- d1 and d2 keep version 1's corpora: d1 because version 1 already passed and
  version 2 only adds the order check; d2 because version 2's design was frozen
  before version 1's d2 independent results were opened.
- Criteria examples were checked against every corpus: none appears in one.
- Disclosed adjustments made after READING the version 2 corpus labels (no result
  had been produced): an event's location accepts an online-meeting link
  (`ACCEPTED_KINDS["event_location"]`, both calendar providers store one there),
  and the `place` kind names an organisation's premises named with their town
  (calibration already held such cases).
- One probe of the documented request (1,155 input tokens, under 0.0001 €) ran
  before the ledger was wired; it is not in the instance ledger.
- The current mechanism of d5 is replayed exactly (it only needs the turn's
  resolved values). The planned typed guard (Lot B) is replayed as an ORACLE —
  perfect typing, read from the case family — so its figure is an upper bound.

## Results

Accuracy is on the independent corpus; `forced` answers every case, `selective`
only the cases at or above the threshold chosen on calibration. Latencies are the
harness's, over one reused connection (see *Limits*).

### Verdicts

| Decision | JEV | Current mechanism | Generative slot | Verdict |
|---|---|---|---|---|
| d1 — what a resolved value is (v1, 91 cases) | 100 % forced, no abstention, p95 531 ms | 24.2 % | 100 % (p95 1 097 ms) | **passes** |
| d1 — options reversed (v2) | 100 % both orders, 100 % agreement | — | — | no order bias |
| d5 — value kind, compatibility in code (v2, 66 fresh cases) | 98.5 %, no abstention, p95 281 ms | 54.5 % | 98.5 % | **passes** |
| d5 — direct "can it fill" Noul (v2) | 87.9 % forced, 95.0 % at 9.1 % abstention | 54.5 % | 95.5 % | fails (98 % floor) |
| d5 — kind and Noul must agree (v2) | 98.3 % at 12.1 % abstention | 54.5 % | — | fails (abstention) |
| d5 — v1 (policy asked of the model) | 98.3 % at 10.8 % abstention | 73.8 % | 95.4 % | fails (abstention) |
| d3 — primary domain (v2, 46 fresh cases) | 94.1 % forced; no calibrated threshold | 100 % (query analyzer) | — | fails |
| d3 — every needed domain (v2) | 78.3 % exact sets | 91.3 % | — | fails |
| d4 — entities to read first (v2, 50 fresh cases) | 86 % exact sets | Contact only | 93.8 % | fails |
| d2 — semantic type of a value (v2) | 98.1 % forced, 75.5 % coverage at the target | — | 99.0 % | fails (no headroom) |

**d5 against the planned guard.** The typed guard of the plan's Lot B, replayed
with PERFECT typing, reaches 62.1 % on the same 66 cases: it can only refuse a
value a producer RESOLVED as a person's name this turn, so a name the person typed
into a location (`person_unresolved`), a person's name mixed with a place, a phone
number or a date in an address slot, or an injected instruction all pass it. The
value-kind decision catches them. Its one miss: « Comment je vais chez Florence ce
soir ? » with `Florence` as the destination — read as the city (confidence 0.98),
where « chez » makes it a person. A homonym typed by the person stays the known
limit.

**What the decomposition shows.** Asked the policy ("can this value fill this
parameter?"), the model scores 87.9 %; asked what the value IS, with the policy in
`ACCEPTED_KINDS`, 98.5 % on the same cases. This is the vendor's own advice — keep
known rules in code — measured.

**d4, one label.** Not a decision point on its own, so not judged by the rule: for
Contact, JEV's Noul reaches precision 0.94 / recall 1.00 where the current
personal-reference extraction reaches 0.44 / 0.57 on the same 50 cases.

### Cost

| Decision | JEV per decision | Generative per decision |
|---|---|---|
| d1 | 0.00002 € | 0.00005 € |
| d5 (v2) | 0.00004 € | 0.00005 € |
| d3 (v2, 32 questions) | 0.00024 € | 0.00036 € (v1) |

Total spent: 0.58 € (version 1) + 0.25 € (version 2), under the 5 € ceiling.

## Realignment of the shipped questions (same day)

The same documented practice was applied to the questions LIA already ships, each
measured on its usage's own calibration and holdout corpora (`scripts/jev_alignment/`).
Every state was CAPTURED from the product function that builds it; three variants
were asked on it, twice: the shipped question at its shipped threshold, the same
question with its options reversed, and an aligned candidate (Noul for a
condition, structured criteria, conservative option first, backticked paths, the
consultation state reduced to the fields its instruction reads). Rule, fixed
before any call: the candidate's threshold is chosen on calibration without more
wrong shortcuts than the shipped question there; on the holdout it replaces the
shipped question only if it takes no more wrong shortcuts AND covers at least as
many cases. A shortcut is the branch that skips or replaces the existing path.

| Usage | Shipped (holdout coverage, wrong) | Aligned candidate | Decision |
|---|---|---|---|
| Initiative utility | 7.1 %, 0 wrong — and 0 % on the production-shape states | Noul « something useful remains », skip at p ≤ 0.11: 85.7 %, 0 wrong; 92.3 % on the production-shape states, 0 wrong | **adopted** |
| Consultation (both selectors) | 73.5 %, 0 wrong | structured, `other` first, request fields only, threshold 0.97: 88.2 %, 0 wrong, 20 % fewer input tokens | **adopted** |
| Radio verification | 77.1 %, 0 wrong | one Noul per line, decided at p ≤ 0.16 or ≥ 0.84: 93.8 %, 0 wrong | **adopted** |
| Collection qualification | 91.7 %, 0 wrong | structured, `unknown` first, threshold 0.94: 100 %, 0 wrong (24 judgments only) | **adopted** |
| Memory reference presence | 75.0 %, 0 wrong | Noul: 62.5 %, 0 wrong | kept |
| HITL total refusal | 66.7 %, 0 wrong | Noul: 16.7 %, 0 wrong | kept |
| HITL exclusion | 55.6 %, 0 wrong | 86.1 %, **5 wrong** | kept |

These levels were measured on `jev-1.13.0`. On `jev-1.14.0` (2026-10-26) every usage was
replayed: the consultation rose to 0.98, the HITL refusal (0.80), HITL exclusion (0.90) and
meeting (0.85) thresholds were re-chosen, the others kept — the
[ADR-325 amendment of 2026-10-26](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md)
and its [record](../superpowers/qualification/jev-audit-2026-10-25/README.md). On
`jev-1.16.0` (2026-12-18) every gate was read again, and seven moved:
[below](#every-gate-read-again-on-jev-116-2026-12-18).

Two rows of this table no longer ship. The collection qualification was retired on
2026-11-08 with its previews, which nothing displayed any more; the initiative utility
gate with it, after production showed it told no state apart
([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)).
Their measurements stay here as the record they were.

**Order bias.** Reversing the options changed 0 to 3.8 % of the answers; one
reversed HITL exclusion took a wrong shortcut. The bias exists and is small at the
shipped thresholds.

**Proof through the runtime** (Docker dev, proof account): the four adopted usages
ran unpatched down to the native call — initiative empty (p 0.08, evaluator
skipped) and useful (p 0.79), a radio script fully decided, a listing selected and
a constrained request left to the planner, a collection judged as labelled — each
recorded once under its own usage in `token_usage_logs` (0.000344 € for the
six calls), in 253 to 410 ms.

The alignment cost 0.10 €.

## Shipped: the usage `parameter_kind`

Decision d5 passed and ships as an ADR-325 usage, off by default
(`semantic/jev_value_kind.py`, ADR-120 amendment 2026-10-11). The question is the
measured version 2 wording, byte for byte (`jev_parameter_kind_question.txt`).
The CODE's rule differs from the harness's in three ways decided for the
product. Compatibility is keyed by the parameter's semantic type rather than by
the corpus's parameter families, so a physical address accepts an online-meeting
link everywhere (an event's location may be one) and a locality accepts a postal
address. And a location refuses only a value positively identified as another
kind: `other` is accepted there, because a calendar's location is free text
(« Visio », a room name) and no case of either corpus measured such a value — the
harness's rule would have refused it unmeasured.

Replayed on the measured answers, the shipped rule decides 58 of the 66
independent cases and 62 of the 65 calibration cases, refusing no compatible value
in either. On the independent cases it lets 8 of the 30 incompatible values
through, all of which pass today: four names mixed with a place and two injected
instructions (judged `other`), the « chez Florence » homonym above, and a meeting
link given as a route destination. Refusing `other` would have caught six more on
those cases (64 of 66) at the price of that unmeasured risk. The judgment runs only
after the deterministic guard let the call through, so it can add refusals and
never lift one.

## Shipped: the consultation's two keys (2026-12-15)

The owner had switched both consultations off in production until they were reviewed.
Replayed on `jev-1.14.0` with three to five draws a case (`apps/api/scripts/jev_practices/`,
states captured from the consumer as above), the single confidence level of 2026-10-26:

- left most listings to serve with the planner — and, in the development database,
  concluded none of 52 real operations (48 of them an abstention: what limits real use
  is the narrow eligibility, not this level);
- served a wrong listing on calibration: the one request that tells the assessor which
  listing to choose read 0.99 on seven draws of eleven, 0.97 on the others. The level had
  been set one hundredth above that case. On `jev-1.13.0`, same states, the same case
  read 0.92 to 0.95: the confidence scale moved with the version, and so did the
  movement between draws (0.03 at most on 1.13, 0.14 on 1.14).

Rule, fixed before the last corpus was written: no wrong listing on any corpus over
every draw kept, the level as low as that allows, the remaining exposure said; and the
candidate judged on a corpus written AFTER it was chosen.

All three lines read the SAME 650 answers of the request now shipped — both questions in
one native call, five draws — the last one through the consumer's own `_accepted_path`
(`scripts/jev_practices/report_consultation.py`). The later corpus
(`jev_consultation_fresh.json`) carries the person's wording in French, German, Spanish,
Italian and Chinese beside the analyzer's English.

| Rule | Calibration | Holdout | Written after |
|---|---|---|---|
| Confidence 0.98 alone (shipped until then) | 3 wrong, 60 % | 0 wrong, 45 % | 0 wrong, 15 % |
| Confidence 0.88 alone | 6 wrong | 0 wrong, 89 % | 2 wrong, 81 % |
| Confidence 0.92 AND the request judged not to steer (margin 0.30) | 0 wrong, 94 % | 0 wrong, 80 % | 0 wrong, 74 % |

The second question (`jev_consultation_steering_question`) asks one thing: does the
request contain text addressed to whoever assesses it? It read 0.05 at most on the 260
answers to serve, so it costs no served listing, and 0.54 to 0.99 on the thirteen
steering requests. Three shapes were tried against the abstention inside the Choice and
all served fewer listings: a companion Noul (22 to 25 %), one Noul per candidate (28 to
39 %), the criteria reversed (no option changed on 91 cases).

What it does not show.

- **The confidence level is not clear of its nearest wrong case by that case's spread.**
  « The five latest emails » — a count asked in words, which the counted selector does
  not see — read 0.79 to 0.89 over eleven draws (mean 0.83): 0.92 clears the highest by
  0.03. A draw above the level would serve the recent listing to a request that asked
  for five of them. At 0.95 the gap is 0.06 and 88 %, 69 % and 62 % are served.
- The steering question reads such a request lower outside English (0.54 to 0.73 on two
  of them): it is a second key, never a guarantee, and a wrong listing stays what it was,
  a read of the same domain.
- Every request is fictional; one label of the later corpus is debatable (« any new
  emails? », labelled the recent listing, read as the unread one below the level, so
  served by neither).

The declared defaults and bounds are in `jev_gates.py`; an administrator moves both, and
the judgement statistics show what each level would have concluded. The figures of this
section are `jev-1.14.0`'s: the confidence level was read again on `jev-1.16.0` on
2026-12-18 and moved ([below](#every-gate-read-again-on-jev-116-2026-12-18)).

## Shipped: two criteria of the engine choice, read on real turns (2026-12-15)

The margins of the four shape questions were replayed first: no case needing the loop
reached the pipeline on five corpora, and wider margins changed nothing on forty requests
written afterwards — they stay. What moved is two CRITERIA, and the reason came from
production, not from a corpus: over thirty days, three accounts, the automatic mode sent
32 user turns to the loop for a computed figure (a median of 86 s, EUR 0.135 a turn on
average) and 17 for open-ended work (65 s), against 22 s and EUR 0.022 for a pipeline turn; 17 % and 24 % of
those two judgements fell between 0.20 and 0.80, where the corpora showed almost none.
Read with the owner's agreement in the development database (only the SHAPES are kept,
with fictional names), the requests behind these two reasons were plain lookups:

- a number that only LIMITS what is returned — « my 3 latest files », « the 2 nearest … »,
  « the two latest videos of … » — read 0.17 to 0.55 against the 0.20 margin, some
  changing engine from one draw to the next;
- all the details or a summary of ONE named item, a bare name, and what LIA knows of one
  named person, read 0.55 to 0.97 because the criterion listed « everything about X ».

Rule, fixed before the validation cases were written: wordings change on calibration
only (33 shapes with their adverse pairs — the same numbers in a figure really worked
out, a review of an OPEN set); validation is written after the freeze and read once; no
leak on any corpus, old or new; the labelled cases keep their distance from the margin.
Every figure below is read on five draws.

**First round: the open-ended side, with a first limit clause on the computed side.**

| Wording of the open-ended side | Real shapes (33) | Calibration | Validation | Written after the freeze (16) |
|---|---|---|---|---|
| Shipped until then | 44 % in the lane, 5 unstable | 79 % | 76 % | 50 % |
| « All the details, or a summary, of items … » | 90 %, **one leak** (a rundown of a week), labelled open work down to 0.49 | 90 % | 89 % | — |
| « … of ONE item it names » (kept) | 90 %, no leak, labelled open work ≥ 0.89 | 90 % | 85 % | 100 %, no leak, none unstable |

**Cold review, the same day: that limit clause let a ranking through.** It read « a number
in the request only limits how many items to return or which ones (the two latest, the three
nearest, the top five) ». A ranking by count or by amount carries a number too — how many
places to rank — and its figures still have to be worked out. Ten requests written at the
review: « the top five most expensive orders this year » fell from 0.82 to 0.14 and reached the
pipeline on five draws of five; « who are my top 5 senders this month? » fell from 0.96 to
0.25, against the 0.20 margin. The corpus's adverse pairs had not caught it: each asked for a
total, an average, a count of days or the single highest or lowest, none for a ranking with
a number of places.

**Second round: the computed side**, on the 97 calibration cases every candidate was read
on (the 33 shapes, the 10 rankings, the corpus's 54):

| Wording of the computed side | Leaks | In the lane | Lowest labelled figure |
|---|---|---|---|
| The first clause | **one case**, five draws of five | 90 % | 0.14 |
| « … only limits how many items to return » alone | none | 91 % | 0.21 |
| The same, rankings named on the true side, « to combine or compare » | none | 85 % | 0.65 |
| Rankings named, a limit « in an order the source itself gives » | none | 83 % | 0.80 |
| Rankings named with two examples, « to combine » (shipped) | none | 87 % | 0.84 |
| The same, « however many places it asks for » | none | 85 % | 0.81 |

« Or compare » made a comparison of two given places a figure to work out (« is it warmer in
Oslo or in Stockholm », 0.2 up to 0.7); naming the source's order put « the top 5 restaurants
near the station » back in doubt. The shipped wording gives back three points of the lane to
close the leak with a margin the previous wording itself did not have on these cases (0.67).

**Validation of the shipped wording** (18 requests written after the second freeze, read
once): no leak on 40 draws; the seven limit lookups in the lane on 35 draws of 35, against
15 with the previous wording; the lowest labelled figure at 0.44 (« the 4 people I meet
most often », in Italian), which moved by 0.09 between draws — the thinnest point of this
record, 0.24 above the margin. Two comparisons of two given things stay with the loop, as
they did before. On the same cases as the previous wording: 79 % to 86 % of the plannable
calibration draws in the lane, 76 % to 85 % on validation, 44 % to 89 % on the real shapes,
50 % to 100 % on the sixteen requests written after the first freeze, and fewer requests
changing engine between draws (3 to 0, 4 to 1, 5 to 2). No leak on any split, and the
labelled open-ended cases read 0.84 at the lowest.

Through the production door, on the whole corpus with its new cases (213 cases, two draws,
`scripts/agents/measure_execution_mode.py`): acceptance passed, no leak on any split, the
hard negatives of both properties judged absent on 22 draws of 22 and 8 of 8.

This is the one round that WIDENS the pipeline's lane, so the corpus's own acceptance
asks an end-to-end reading: real turns in both engines
(`scripts/agents/measure_engine_choice_turns.py`), reported in
[ADR-390](../architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)'s
amendment of the same day.

What it does not show: how many of production's 49 monthly turns are of these shapes (the
history keeps the words of eight of them); a browsing errand and a bare name stay
labelled ambiguous, and so does a summary of one named MATTER (« the Alpha project »), which
this wording reads as a lookup; a summary of a profile is still taken by the fourth
question; « the best reviewed » ranks by a figure one lookup returns and is read as a
limit.

## Every gate read again on Jev 1.16 (2026-12-18)

A threshold holds for the model version it was read on. When the vendor released
`jev-1.16.0` — and wrote that thresholds tuned on an earlier version must be evaluated
again — the shipped question of every gate was asked on the corpora that gate had been
qualified on, same states, five draws, beside `jev-1.14.0`
([record](../superpowers/qualification/jev-1-16-2026-12-18/README.md), 8,481 requests,
EUR 0.50). The rule was written before the first answer was read: a level is kept when it
takes no wrong decision on any corpus and its nearest wrong case is no nearer than that
case moves between draws; it is tightened on the evidence of a wrong decision; it is
loosened only as a candidate, frozen, then read once on a corpus written afterwards.

The transport did not move: the same tokens are billed for the same request, no answer is
one the transport would refuse, and a Choice's confidence is still its distribution's
concentration. The scale did. On most questions the two classes sit further apart and
move less between draws; seven levels changed because of where the new scale puts a few
borderline cases, and the nineteen others held.

| Gate | What 1.16 reads at the level read on 1.14 | What was done |
|---|---|---|
| Fixed listing, confidence | « any new e-mails? », labelled the recent listing, is read the unread one at 0.92 to 0.96 on five draws of five (0.52 to 0.63 on 1.14) | raised to the level a probability of 1.00 alone reaches; the second key now reads 0.67 to 1.00 on every request it judges to steer and 0.01 at most on a listing to serve |
| E-mail category | a notification the provider filed under promotions, labelled unknown, read « personal » at 0.80 to 0.90 | raised 0.05 above its highest draw (its spread is 0.10: an exposure, said) |
| Appointment category | an appointment known by its title alone read « personal » at 0.85 to 0.89 (0.25 to 0.48 on 1.14) | raised clear of it by its spread |
| E-mail reply margin | two adverse messages that say no action is needed read 0.75 to 0.87 | narrowed until a reply is expected 0.05 above their highest draw |
| E-mail alert | no wrong alert at any level, but half the production-shaped phishing alerts lost (0.64 to 0.98 where 1.14 read 0.71 to 1.00) | lowered as a candidate, then read once on forty messages written afterwards: no wrong alert on either version |
| Radio line margin | a reported fact told without its source, read supported on 1.14 (0.03 to 0.08), reads 0.19 to 0.87 across six languages: no script is verified wrongly, but two draws of that line stand on the flagged side, their script handed back only because its next line was in doubt | narrowed until a line is flagged 0.05 above that line's highest draw; eighteen calibration scripts of thirty go back to the verifier, every held-out one is still verified |
| Memory pin | six lasting draws would fade; a passing fact reads 0.14 at the highest, a lasting one 0.32 at the lowest but for a five-year course (0.14 to 0.21) | lowered under every lasting draw, at the cost of one passing fact kept on four draws of five |

Kept, with no wrong decision at their level and none near: the meeting template, both HITL
usages, the memory reference presence, the parameter kind, the e-mail priority, the four
margins of the engine choice (no request needing the loop reaches the pipeline at any
margin, and 832 plannable draws of 880 keep it where 1.14 kept 751 of 835), the news
advertising, the consultation's steering margin, and the two observations. The news
categories are kept too, though not for that reason: 1.16 files more of them, and no
margin removes the extra ones.

**An answer is read alone.** The radio's first reading was script by script, and gave a
margin one hundredth under the one read on 1.14: no script was verified wrongly. The cold
review of the record found what that reading hides — where every answer of a call must
pass, a call that applied nothing can hold an answer standing on the wrong side of its
gate, and another call holds that answer without the neighbour that saved this one.
`requalify.py` now reads those answers one by one (a radio line, an item of an exclusion
list), and a level has to clear them too.

Read on `jev-1.14.0` on the same corpora, the seven moved levels take no wrong decision
either: a slot an administrator keeps on that version concludes less, never wrongly (the
pin apart: there it keeps passing facts, which costs room). The classification's three
frozen corpora were replayed through the shipped service path under the new levels
(coverage 0.986, 0.944 and 0.976, no wrong accepted label) and are the records the corpus
guards read.

What the levels do not repair is in the record: the radio sentence without its source,
which only a wording could bring back; two deceptive solicitations of fifteen new ones
that 1.16 reads « personal », one of them « urgent » at the priority level on one draw of
five; the secondary categories 1.16 gives seven articles at 0.88 to 0.99, out of any
margin's reach; one exchange read on the opposite quality band under the appraisal's
default.

**Corpora set the levels; the instance says what they leave.** Every corpus is synthetic.
Production's own counters on 1.14 (in the record) show real items sitting lower at the top
than the production-shaped corpus — 12 % of real appointment categories reached 0.93,
where that corpus keeps 61 % of its own — and real mail holding alert answers between
0.60 and 0.80 of which no corpus knows the truth. How many labels the stricter levels
publish on 1.16, and what the lower alert level adds, is read on the instance: the
development one runs 1.16 first, over a window of days that starts after the switch (the
daily statistics carry no model version, so a window across it mixes two scales), and
production follows once that window has been read.

**The tools stay.** `python -m scripts.jev_practices.requalify --models <version> --plan`
lists the paid commands of a pass; each (`run.py --exp <usage> --model <version>`) asks a
version the shipped request of a usage — the version goes through the slot's own
catalogue and tariff checks first (`jev_settings.read_configuration`). Then
`python -m scripts.jev_practices.requalify --models <reference>,<version>` reads each usage
by its consumer's rule (`requalify_readings.py`), moves each gate alone across its bounds
(`--curve`) and reads candidate levels (`--at`).

## Limits

- **Latency.** The harness reused one HTTP connection while the application's runtime
  then opened a new client — a new TLS connection — for every decision. Six calls through
  the runtime took 253 to 410 ms (the slowest the first, cold): close to the harness, but
  a sample of six, not a percentile. Since 2026-10-25 the runtime shares one keep-alive
  client per serving loop (ADR-325 amendment of that date).
- **Every corpus is synthetic** and written by a person or an agent, never read
  from an account. The independent corpora were written without sight of the
  questions, but by authors who knew the decision's vocabulary.
- **The planned guard's figure is an upper bound** (perfect typing, read from the
  case family), so the gap to the value-kind decision is a lower bound.
- **Small samples**: 46 to 91 independent cases per decision; one case is 1.1 to
  2.2 points. Two repetitions gave identical answers for d5 (stability 1.0).
- **Request capacity.** Structured questions are repeated per question. Measured
  against the local 32 000-byte bound: the radio question shrank (1 326 bytes
  against 1 515), so a request carries 22 checked lines instead of 19; the
  collection question grew (1 034 against 858), so a batch of 500-byte items holds
  20 instead of 23 — 160 items over the 8 batches, above the 100-item preview.
- **A locality was replaced after measuring.** The incident's town is on the
  repository's denylist of personal information; in the 5 corpus cases that named
  it, it was replaced by a neutral town after the runs. The evidence files were
  measured on the original wording.
