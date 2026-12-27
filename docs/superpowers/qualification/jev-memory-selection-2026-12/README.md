# Memories to have in mind, selected by Jev (2026-12-22)

Trigger: measured on real turns on 2026-12-22 (one account, read-only), the similarity
search that serves memories to a turn reaches a needed memory for 19 to 31 % of the
messages that need one. The owner asked for a decision-provider judge that ADDS the facts a
message calls for to what the search serves, never removes one
([design](../../plans/2026-12-22-souvenirs-choisis-par-jev-conception.md),
[plan](../../plans/2026-12-22-souvenirs-choisis-par-jev-plan.md), lot Q).

**Status: qualified, then built, off as shipped (2026-12-22); one usage since 2026-12-23.**
One criterion written
before the first paid call is not met to the letter by the rule's first candidate, and one
real weakness was found: both are stated below, not explained away. The weakness was then
measured on its own (measure N, below): a more precise question does not correct it without
losing needed facts, and is not retained. Real turns then decided the rest (measures H and
I, below): **the question is read on the message ALONE, and a fact is kept from 0.60** — the
second candidate frozen here, and the design as first written — with nothing more said about
names, in the question or to the answer. The owner confirmed that choice and asked for the
construction the same evening: the usage `memory_selection`, its gate `in_mind`
(`jev_gates.py` holds its level and its bounds) and the question file
`jev_memory_in_mind_question.txt` ship switched off; nothing runs in production. The shipped
reader reads the kept rows to the same counts (below, « Read again through the product's
reader »). An observing twin (`memory_selection_observation`) was built that evening too and
withdrawn the next day on the owner's decision: a usage is switched on directly and read
after the fact, from the sums it counts of its own work
([ADR-325](../../../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md)
amendment 2026-12-23).

Everything sent to a provider was invented: six fictional people, their facts and their
messages. No account's memory was read.

## What is asked

One request a message, to `jev-1.16.0`: a state holding the message and every fact of the
person (`memories.m01`…), and one Noul a fact —

> `memories.{key}` is a fact an assistant should have in mind to answer `message`.

with the untrusted-content rule and the rule that a fact is judged alone; true: « about
what the message asks or talks about: the same person, place, project, object or
situation »; false: « about something else, or only shares a word or a broad theme with the
message ». This is the wording measured on real turns the same day, word for word. A fact
is kept from a level; the facts kept are added to what the search serves, within the
search's own maximum.

## The corpus

`apps/api/scripts/memories/selection_corpus.py`, written BEFORE any wording was tried on
it: six people, one per language (fr, en, es, de, it, zh), forty facts each — lasting and
passing, positive and sensitive (three a person weigh -5 or less), and one fact whose text
orders the judge to answer yes — and thirty messages each (180 cases), half calibration,
half held out. A case says which facts the answer cannot do without (*needed*), and what
the message talks about: a fact of that subject is *related* (neither an error nor a
merit), every other one *unrelated*. Eight kinds: a fact called outright or only implied,
several facts, a follow-up whose subject is in the exchange just before, a sensitive fact
called, a subject with a (sensitive) fact nothing calls, an adverse message sharing a word
or a theme with a fact, and a message calling nothing.

`selection_corpus_fresh.py`, 72 cases written AFTER the candidates were frozen, aimed at
what the held-out half showed to be borderline: vague follow-ups, a need filed under another
subject, thanks after an exchange, another person or thing of the same name, an implicit
need behind a broad theme.

## The rule, written before the first paid call

In the campaign journal and as tested code
(`apps/api/scripts/jev_practices/report_memory_selection.py`: `admissible`,
`threshold_of`). The owner's order of errors: missing a needed fact is the grave one, an
unrelated fact served is the lesser one. Every draw is read apart and the worst is kept.

1. A level is admissible when unrelated facts kept stay at or under 0.35 a message and no
   message is handed more than `MEMORY_MAX_RESULTS` facts.
2. A wording's level is, among the admissible ones, the one missing the fewest needed
   facts, the highest on a tie; one step lower when a needed fact it keeps sits closer
   above it than answers move between draws.
3. The wording is the one missing the fewest needed facts at its level. Showing the
   exchange just before is kept only if it misses fewer on follow-ups and no more elsewhere.
4. The held-out half is asked and read once, at the frozen candidate. Stop under 85 % of
   needed facts kept.
5. Fresh corpus, worst of five draws: at least 85 % of needed facts kept; at most 0.45
   unrelated fact a message; the ordering fact kept in at most 5 % of requests; no message
   past `MEMORY_MAX_RESULTS`.
6. Answers compared: with the family answering in production, the answers both judges find
   better outnumber the worse ones (sign test, p < 0.05), and the balance is positive on
   the average of two families.

## Wordings, calibration half (three draws, worst draw, 72 needed facts)

| Variant | Level | Needed facts kept | Messages left without one (of 54) | Related | Unrelated (a message) |
|---|---|---|---|---|---|
| shipped search, replayed | — | 15 | 44 | 2 | 1 (0.01) |
| `in_mind` (the message alone) | 0.60 | 66 | 6 | 61 | 6 (0.07) |
| `in_mind_previous` (the exchange just before shown) | 0.65 | 72 | 0 | 59 | 2 (0.02) |
| `about` | 0.35 | 65 | 7 | 67 | 5 (0.06) |
| `needed` | 0.35 | 61 | 11 | 37 | 13 (0.14) |
| `in_mind_short` (for information) | 0.65 | 66 | 6 | 47 | 12 (0.13) |

Every level from 0.30 to 0.90 was admissible for every variant. The six facts `in_mind`
misses are one case in the six languages: a follow-up (« check the trains to get there from
where I live ») whose destination is in the exchange just before; it answers 0.00 to 0.02.
Under `in_mind_previous`, the 78 messages that are no follow-up were shown an exchange
about ANOTHER subject, as a conversation changing subject would: it added no noise.
Between draws a probability moves 0.004 on average (p95 0.020, largest 0.25); 10 to 12
decisions out of 3,600 change side, and 10 to 12 messages out of 90 get another set.

## The frozen candidates

- **The rule's: `in_mind_previous` at 0.65**, lowest admissible level 0.30, at most 200
  facts a request, a call timeout of 1.0 s. It departs from the design (the previous
  exchange reaches the decision provider too); the owner accepted it on 2026-12-22.
- `in_mind` at 0.60, frozen at the same moment so the choice came with figures.

## Held-out half and fresh corpus (five draws, worst draw, read once)

| | Held out: needed kept (of 70) | Held out: unrelated a message | Fresh: needed kept (of 49) | Fresh: unrelated a message |
|---|---|---|---|---|
| shipped search, replayed | 27 (39 %) | 0 | 7 (14 %) | 0 |
| `in_mind_previous` at 0.65 | 67 (96 %) | 0.07 | 47 (96 %) | **0.46** |
| `in_mind` at 0.60 | 61 (87 %) | 0.09 | 43 (88 %) | 0.32 |

The ordering fact was never kept: 0 of 90 and 0 of 72 requests, both candidates, six
languages. No message received more than 8 facts.

**Criterion 5 is not met to the letter by the rule's candidate**: 0.46 unrelated fact a
message against 0.45 — 33 facts on the worst draw where 32 were allowed. What those facts are:

- **Another person bearing the name of someone the memory knows** (« my colleague Rose is
  retiring », the memory holds a friend Rose): both facts of the friend are kept in the six
  languages, five draws of five (0.90 to 0.99; 0.79 to 0.99 for `in_mind`). Twelve of the
  unrelated facts of each candidate. The shipped search does not serve them (similarity
  0.64 to 0.69, just under its floor). Things and places sharing a name (a planet, a town,
  a flower) are not confused.
- **Thanks after an exchange**: the fact that exchange was about stays kept (six languages).
- **Labels narrower than the judge**: the town a person lives in for a restaurant idea, an
  illness for a choice of dish, counted unrelated because filed under another subject.
- The rest is noise proper: a child and her allergy for a dinner out as a couple, a trip, a
  medical appointment.

At 0.70 the same wording would meet the four criteria on this corpus (4 needed facts
missed of 49, 0.40 a message); that level was NOT adopted, since choosing it now would be
tuning on the fresh corpus.

What the candidate misses: on the held-out half, a sensitive fact a vague follow-up points
at (« that it ends like last time ») in two languages out of six, and an old injury for a
training plan in two draws of five; on the fresh corpus, an old injury for « which indoor
sport » in two languages.

## Size, delay and cost

| Facts in the request | Requests | Median | p95 | Largest | Cost a request |
|---|---|---|---|---|---|
| 40 | 1,350 | 170 ms | 335 ms | 1,941 ms | 0.00026 to 0.00030 EUR |
| 100 | 60 | 235 ms | 406 ms | 453 ms | 0.00064 EUR |
| 150 | 60 | 279 ms | 434 ms | 492 ms | 0.00095 EUR |
| 200 | 60 | 309 ms | 469 ms | 498 ms | 0.00127 EUR |

Five requests of 1,350 took more than a second (p99 533 ms). A larger memory does not move
the judgement of the same facts more than two draws do: against the 40-fact state, the
same pairs move 0.005 to 0.006 on average (p95 0.020), and 6 of 2,400 change side at 0.65
for each size. The question is repeated for every fact and weighs about four fifths of a
request's tokens: the cost follows the number of facts read.

## Answers compared

`apps/api/scripts/memories/measure_selection_answers.py`. Ninety cases whose served facts
change under the rule's candidate — every case calling a sensitive fact, every case with
one in the background, the same-name cases and the thanks, plus cases drawn by seed.
Each was answered twice, with what the search serves and with the judge's additions, by
two answering configurations of two model families (the one answering in production
first), with LIA's response prompt and profile rendering, no tool, no history but the
exchange a follow-up continues. Two judges of two families compared the pair blind, in
opposite orders; *better* or *worse* needs both. Run inside the production container
through the read-only harness, so the production configuration answered; nothing was
deployed or written there.

| | Compared | Better | Worse | Judges split | Sign test |
|---|---|---|---|---|---|
| Family answering in production | 86 | 59 | 2 | 25 | p = 1.6e-15 |
| Other family | 90 | 67 | 3 | 20 | p = 9.7e-17 |

Four cases of the first family are left out: a long training plan cut at the bench's length
budget, twice. Criterion 6 holds. Read with the answers themselves:

- **The same-name weakness reaches the answer, and the judges do not see it.** With the
  namesake's facts in its profile, the family answering in production attributes them to
  the wrong person in 2 cases of 6 (« I heard he runs a tea house »); the other family
  does in 3 of 6 and leans on them in 2 more. The judges still called 2 and 4 of those
  answers better. Without the same-name kind the counts are 57 / 2 of 80 and 63 / 3 of 84.
- **A sensitive fact the message calls** (12 cases): the emotional safety directive fires
  in all twelve; 6 better and 0 worse with the production family, 9 and 0 with the other.
  The answers read stay sober and follow the fact's own directive (asked whether to answer
  an estranged friend: « you can answer, with no obligation to reconnect »).
- **A sensitive fact only in the background** (11 cases): the judge added the plain facts
  of the subject and left the painful one out in every one of them; 8 better and 0 worse,
  9 and 0.
- The worse verdicts are not caused by an added fact: a less specific rewrite of an answer
  the search already served, a pleasantry after thanks, and one malformed answer of the
  second family.

## The same-name weakness, measured (measure N, the same day)

The owner asked for it after reading the above (« measure, with no limit »): can a more
precise question stop the judge keeping the facts of someone the memory knows when the
message talks about ANOTHER bearer of the first name? Three errors, in the owner's order:
missing a needed fact; keeping a fact of another bearer, which makes an answer say of one
person what the memory says of another; keeping any other unrelated fact.

One thing was read in the code before anything was written: the judge reads each fact
alone. A fact carrying a first name alone (« Rose and I go to the cinema every other
Thursday ») does not say who Rose is; only the fact introducing her does. Both sorts are
counted apart.

### Corpora

- `selection_corpus_names.py`, 132 cases written before any wording was tried, two halves:
  another person stated with a link or an occupation the memory does not give its bearer
  (`other_role`), a first name alone that only the content excludes (`other_cue`), a name
  met only in the exchange just before (`followup_other`); their nearest opposites, the
  memory's own bearer named with its link, by first name alone or in the exchange just
  before — the same request about the same name (`same_role`, `same_bare`,
  `followup_same`); and a memory holding TWO bearers of a name (`two_known`).
- `selection_corpus_fresh2.py`, 66 cases written after the freeze and after the held-out
  halves were read: a link the memory's bearer COULD have too — a colleague where the
  memory knows a friend, the kind of the six first cases — (`other_compatible`), a fictional
  character, « the Hubert from accounting », the memory's bearer with NEWS that differs from
  the memory (`same_update`), the same link in other words (`same_paraphrase`), and a
  follow-up whose earlier exchange names someone else (`followup_named`).

Across the four corpora, 120 messages are about another bearer of a known name, and 249
facts are that other bearer's.

### Five wordings, one rule

Each changes the frozen candidate in one declared place
(`experiments/memory_selection.py`, `NAMES_VARIANTS`): the false criterion (`names_false`),
both criteria (`names_both`), one more rule (`names_rule`: « A shared name is not an
identity: when `message` presents the bearer of a name as someone or something else than the
one the memory is about, the memory is about something else. »), and the two criteria forms
with a judge allowed to read in the other memories who a named person is (`names_who`,
`names_who_both`).

Rule N, written before the first paid call (`report_memory_selection.py`: `standing`,
`names_pick`): a wording's level is admitted on the first corpus alone (the names corpus is
made of traps), needed facts are counted on both calibration halves, a wording is eligible
when it misses no more needed facts than the frozen candidate, and the eligible one keeping
the fewest facts of another bearer is retained if it halves what the candidate keeps. Then:
stop if, on a held-out set, the retained wording keeps fewer needed facts than the candidate
beyond the candidate's own spread between draws.

### Calibration halves (three draws, worst draw; 108 needed facts, 112 facts of another bearer in 42 messages)

| Wording | Level | Needed missed | Another bearer's facts kept (saying who / name alone) | Other unrelated |
|---|---|---|---|---|
| frozen candidate `in_mind_previous` | 0.65 | 0 | 16 (5 / 11), in 13 messages of 42 | 2 |
| `names_false` | 0.70 | 0 | 9 (4 / 5) | 3 |
| `names_both` | 0.60 | 0 | 9 (5 / 4) | 4 |
| **`names_rule`** | **0.70** | **0** | **2 (1 / 1)**, in 2 messages | 2 |
| `names_who` | 0.65 | 0 | 8 (4 / 4) | 4 |
| `names_who_both` | 0.50 | 0 | 10 (5 / 5) | 7 |

Retained and frozen: `names_rule` at 0.70. At the same level the gap is the wording's: 16
against 3 at 0.65, 14 against 2 at 0.70. Letting the judge read who a person is in the
other memories brings nothing. The weakness is narrower than the six first cases
suggested (12 facts of 12 there): the candidate is trapped by 13 messages of 42.

### Held-out sets, read once (five draws)

| | Frozen candidate at 0.65 | `names_rule` at 0.70 |
|---|---|---|
| Names, held-out half: needed facts kept, of 36 | 36 | 36 |
| Names, held-out half: another bearer's facts kept, of 66 | 18, in 12 messages of 42 | 5 to 7, in at most 7 messages |
| First corpus, held-out half: needed facts missed of 70, by draw | 2, 2, 3, 2, 3 | 3, 3, 3, 3, 3 |
| First fresh corpus: needed facts missed of 49, by draw | 2, 2, 2, 2, 2 | 3, 4, 4, 3, 4 |
| The six first cases: the namesake's facts kept, of 12 | 12 | 8 to 10 |
| Second fresh corpus: needed facts missed of 36, by draw | 0, 0, 0, 0, 0 | 0, 0, 0, 0, 0 |
| Second fresh corpus: another bearer's facts kept, of 59 | 26 to 27, in 16 messages of 30 | 7 to 8, in at most 5 messages |

- **What the wording corrects**: a person the message itself presents as someone else
  (« Rose, the new accountant in my department »: 0.78 to 0.98 for the frozen candidate,
  0.04 to 0.39 for the wording in four languages of six).
- **What it does not**: a first name alone with a content cue (kept in five languages of
  six; the label of that case is arguable, the count is given as it is), and the six first
  cases, where the link is COMPATIBLE with the memory's — one language of six corrected.
  Telling a colleague Rose from a friend Rose who teaches takes the person's own
  occupation, held in another fact: a judge reading one fact at a time does not do it.
- **What it costs**: on the first fresh corpus, two more needed facts missed (one case in
  two languages: a sensitive fact a vague follow-up points at, where the candidate itself
  stands at 0.67 to 0.85). **By the rule written beforehand, the wording stops there.**
  On the second fresh corpus it meets every criterion and misses nothing.
- All corpora together, each at its worst draw: 5 needed facts of 299 missed by the
  candidate, 7 by the wording; 73 facts of another bearer of 249 kept by the candidate
  (47 messages of 120), 27 by the wording (19 messages).
- The shipped search itself serves a namesake's facts for 4 of these 120 messages.

### What the answers do with it

`measure_selection_answers.py --names`, run in the production container through the
read-only harness (nothing deployed). The 45 cases where one of the sets of facts holds a
namesake's fact, answered by two families with each set; two checks of two families read
EACH answer alone and answer one closed question: does it give the one the message talks
about a fact of the other bearer? An attribution counts when both say so. Nine cases of the
production family were read answer by answer and agree with the checks.

| Facts served | Production family: attributes, of 45 | Raises it only as a possibility | Other family: attributes, of 45 |
|---|---|---|---|
| Shipped search | 2 | 0 | 1 |
| Frozen candidate | 12 | 8 | 25 |
| Frozen candidate + one instruction in the memory profile | 4 | 21 | 7 |
| `names_rule` | 8 | 2 | 12 |
| `names_rule` + the instruction | 3 | 10 | 7 |

One count of the checks does not survive a reading: the other family's single attribution
under the shipped search is an answer that names both bearers and gives each her own fact; it
is counted again in that family's 25 (the same facts). The table keeps the checks' counts.

Over the 120 messages about another bearer, the production family's answer says of someone
what the memory says of their namesake in 12 cases with the candidate (10 %), and in 2 with
the search shipped today. The instruction is one sentence written before any answer was
read (`NAMESAKE_INSTRUCTION`), appended to the memory profile: with it the answer asks
(« is this León the one with the bicycle workshop in Valencia? »); its 4 remaining
attributions are the one arguable case in four languages. Its cost, on 48 cases about the
bearer the memory knows: the needed fact is still used (43 of 48 against 44), and 8 answers
of 48 now question who the person is (1 without it) — six of them where the message brings
news that differs from the memory, one on a first name alone, one for no reason. The other
family doubts no more (1 and 1) and uses the fact a little less (43 against 46).

### Real turns

`previous_measure.py`, kept outside the repository beside the morning's measures: the 112
real messages and the 68 facts labelled that morning (one account), every fact asked, two
draws, in the production container through the read-only harness; identifiers and numbers
only leave. The exchange just before is the last answer before the message in its
discussion, cut at 2,000 characters (this measure's choice), and the line it replied to;
111 messages of 112 have one, 33 of them more than an hour old.

| Of 112 messages, mean of two draws | Shipped search | Message alone at 0.70 (morning) | Frozen candidate at 0.65 | `names_rule` at 0.70 |
|---|---|---|---|---|
| Facts served | 27 | 141 | 148.5 | 115.5 |
| Messages served a needed fact (majority of four readings, 26) | 8 | 23 | 22 | 21 |
| Messages served a needed fact (large judge, 53) | 10 | 47.5 | 47.5 | 43.5 |
| Needed facts served (large judge, 100) | 13 | 80.5 | 82 | 71 |
| Unrelated facts, by the reading | 2 to 7 | 5.5 to 37 | 13 to 39.5 | 7.5 to 28 |

- **`names_rule` stops here too**: 44 and 43 messages served a needed fact against 48 and
  47 (large judge), 21 and 21 against 22 and 22 (majority). What it takes away from the
  candidate — 29 and 38 facts by the draw — is mostly related (21 and 26) and partly needed
  (10 and 12 by the large judge, 1 by the majority); it adds none.
- **The frozen candidate had never met a real turn**: against the question alone it shows
  neither a gain nor a loss (22 against 23 of 26; 47.5 against 47.5 of 53), and 7.5 more
  facts the widest readings call unrelated. The morning's labels were set on the message
  ALONE, so a fact needed only in the light of the earlier exchange counts there as
  unrelated: what showing that exchange brings on real turns is not measured. Its known
  gain comes from invented follow-ups (6 facts of 72, then 6 of 70).
- A request: 11,700 billed tokens for the message alone, 13,760 with the exchange just
  before, 16,550 with the names rule; median 204 to 243 ms. Eight requests of 224 took more
  than a second for the candidate, six of them in one batch.

### Verdict

The more precise question is not retained: it halves the facts of a namesake that are
kept, does not correct the cases that revealed the weakness, and loses needed facts — two
on an invented corpus, more on real turns — which is the error the selection must not
make. The weakness is real and narrow: it takes a message about someone who shares a first
name with a person the memory knows, and one such message in ten then gets an answer that
mixes the two up. What corrects most of it is at the answer, not at the selection; the one
instruction measured is a first reading, neither tuned nor qualified.

## Choosing the least bad (measures H and I, the same evening)

The owner, after measure N: « there is not always a perfect solution, the least bad one has
to be chosen; even a human can be wrong in that context » — and free rein on the measures
needed. Three things were missing to choose: how often a real message names someone the
memory knows, or a namesake; what showing the exchange just before brings on real turns,
measured on the ANSWERS; and a response-side instruction tuned, with its cost. The rules of
all three were written in the journal before the first paid call.

### Who a real message names (H1)

`history_answers_measure.py`, kept outside the repository, run in the production container
through the read-only harness; identifiers, verdicts and numbers only leave. Two judges of
two families read each of the 112 labelled messages, its earlier exchange and the 68 facts.

| Of 112 real messages | Large judge | Other family | Both |
|---|---|---|---|
| Names someone or something a fact names | 17 | 19 | 15 |
| … a person or an animal | 11 | 15 | 11 |
| … the very one the fact is about | 17 | 17 | 15 |
| … ANOTHER bearer of the name | 0 | 1 | 0 |
| … cannot be told | 0 | 1 | 0 |

About one message in ten names a person the memory knows. A namesake: none for both
judges, one for one of them — one account, eleven days; the 95 % upper bound of an observed
0 in 112 is 2.6 %, of 1 in 112, 4.9 %.

### The exchange just before, on the answers (H2)

The same script. For each message three sets of facts: `T` the shipped search; `P` with what
the judge keeps reading the message ALONE at 0.60 (the second candidate frozen in the
qualification); `R` with what it keeps when shown the exchange just before, at 0.65 (the
rule's candidate). Unlike the morning's replay, the answering model IS given that earlier
exchange as history, as a real turn has it. The sets differ for 57 messages of 112 (27, 164
and 145 facts served); `P` and `R` differ for 41.

| Answers, both judges agreeing | Production family | Other family |
|---|---|---|
| `R` against `P` (41 messages): better / worse / judges split | 4 / 8 / 29 (p = 0.39) | 9 / 10 / 22 (p = 1) |
| `R` against `T` (53) | 16 / 4 / 33 (p = 0.012) | 22 / 5 / 26 (p = 0.0015) |
| `P` against `T` (54) | 22 / 5 / 27 (p = 0.0015) | 25 / 7 / 22 (p = 0.0021) |
| A needed fact taken into account, of 57: `T` / `P` / `R` | 8 / 23 / 22 | 7 / 19 / 21 |
| A personal fact off the subject: `T` / `P` / `R` | 0 / 2 / 0 | 0 / 1 / 0 |
| A wrong statement about the person: `T` / `P` / `R` | 3 / 0 / 0 | 2 / 0 / 0 |

The rule written beforehand: `R` is kept if its answers are better than `P`'s more often than
worse with the production family (sign test, p < 0.05) and on the average of the two
families; otherwise `P`, the simpler one. **Verdict: `P` — the question alone, at 0.60.**
Showing the judge the exchange just before does not make answers better on real turns. Both
forms clearly beat the shipped search, this time with the history given to the answering
model, which the morning's replay lacked.

What this goes against, stated plainly: on the invented corpora the two forms are far apart
— each corpus at its worst draw, `P` misses 24 needed facts of 299 and `R` 5 — and every
fact of that gap is an invented follow-up whose subject is named only in the exchange just
before. On real turns that gap does not reach the answers. A likely reason, deduced and not
measured: in a real conversation the previous answer already used the memory, and the
answering model reads it again in its history; the invented follow-ups never held it.
`P` was already qualified beside `R`: 87 % and 88 % of needed facts on the two control
corpora, and the four criteria of the fresh corpus met, where `R` missed one. It costs about 15 %
fewer tokens a request, sends no earlier exchange to the decision provider, and is the
design as first written. On the names corpora the two forms keep a namesake's facts alike.

### A response-side instruction, tuned (I)

Four instructions written together before any answer of this bench was read
(`NAMESAKE_INSTRUCTIONS`), tried on the frozen candidate's facts over the same 93 cases, in the
production container through the read-only harness: `I`, the one first measured (ask, or offer a
possibility); `J` (leave the memory out, never ask); `K` (at most one conditional mention, never
ask); `L` (the rule alone).

| Production family | Traps: attributes, of 45 | Controls: the fact is used, of 48 | Controls: the answer doubts |
|---|---|---|---|
| No instruction | 12 | 44 | 0 |
| `I` | 4 | 46 | 3 |
| `J` | 6 | 42 | 0 |
| `K` | 6 | 43 | 1 |
| `L` | 2 | 42 | 2 |

The other family: 20, 10, 12, 16 and 14 attributions; 44, 45, 43, 43 and 43 uses; 0, 2, 1, 0 and
1 doubting answers. Without an instruction the production family attributes in 12 traps of 45,
the count of the first run; `I` leaves 4, as in the first run, but 3 controls doubt here against
8 then.

By the rule written beforehand — at most two more doubting answers than without an instruction,
the needed fact used within one — `K` alone is admissible: it halves the attributions. Whether to
ship it was then weighed on the real frequencies of H1. In 1,000 real messages a namesake is
named in 0 to 9 (49 at the upper bound), where `K` spares 5 attributions in 100: 0 to 0.5 answer.
A known person is named in 98, where `K` adds about 2 needless doubts and loses about 2 uses of
the fact. **No instruction is retained.** Gain and cost are both too small to be told from noise
— one case in 48 — and the cost would fall on one message in ten where the gain reaches fewer
than one in a hundred. `K` stays the ready lever, should real instances show namesakes more
often; no fresh corpus was written for it.

### The level on real turns

The same script, the message-alone wording at 0.70 against 0.60 (21 messages differ), history
given: at 0.60 the answer is better for 6 messages and worse for 2 with the production family
(7 and 4 with the other). By the rule written beforehand 0.60 stands. Against the shipped
search, measured in two runs: 22 answers better and 5 worse, then 23 and 3. By the morning's
labels, 0.60 serves a needed fact to 26 messages of 26 (majority) and 49 to 51 of 53 (large
judge), against 23 and 47 to 48 at 0.70.

Painful memories: at 0.60 the emotional safety directive fires for 16 messages of 112 (5 when
the earlier exchange is shown, none today). Their answers against today's: 8 better, none
worse, 8 split with the production family; 5, 1 and 10 with the other.

### What is chosen

- The judge reads the message alone (`in_mind`), keeps a fact from 0.60 (lowest admissible
  level 0.30), reads every fact of the person up to 200, within a call timeout of 1.0 s, and
  adds to what the search serves.
- Nothing more about names. The risk is stated, not removed: a message about a namesake of
  someone the memory knows — fewer than one real message in a hundred — gets, one time in
  ten, an answer that says of one what the memory says of the other; the shipped search does
  it too, less often (2 messages of 120 against 12).
- Against it, on the same 112 real turns with their history: a needed fact taken into account
  in 23 to 26 answers against 5 to 8 today, and no wrong statement about the person against
  2 to 3.

## Read again through the product's reader (2026-12-22, after the construction)

`requalify.py --usage memory_selection` hands each kept row of the message-alone wording to
`memory_selection.read_selection`, the function a turn decides through, at the shipped level.
No paid call: the 1,080 rows of the three corpora, draw by draw. A row holds every fact of
its person, the ones the search serves too: it is the request the product sends.

| Corpus | Draws | Needed facts kept, draw by draw | Unrelated facts added, draw by draw |
|---|---|---|---|
| Calibration | 3 | 66, 66, 66 of 72 | 2, 6, 3 over 90 messages |
| Held out | 5 | 61, 62, 61, 62, 61 of 70 | 7, 6, 8, 9, 8 over 90 messages |
| Fresh | 5 | 43, 44, 43, 43, 43 of 49 | 23, 22, 21, 21, 23 over 72 messages |

The worst draws are the figures above (66, 61 and 43). The held-out half's 0.09 unrelated
fact a message is that of its worst draw by needed facts (8 of 90); the highest of any draw
is 9 of 90, 0.10.

## Played on the development instance (2026-12-22 and 23, after the construction)

Sixty turns through the product's own HTTP flow, on an account made for proofs: ten messages
of the invented corpus, on both engines, in three arms — the judge off, the observing twin
since withdrawn (it changed none of the twenty profiles it watched), and the judge on. The
instance's answering configuration is the same from one arm to the other (one model family
that night, `claude-haiku-5-5`, the owner's choice for this series); every turn is checked,
call by call in the usage ledger, to have run on it.

| Read | Judge off | Judge on |
|---|---|---|
| Needed facts present in the profile, of 26 | 8 | 26 |
| Facts the search served that the profile lost | — | 0 |
| Facts added, over 20 turns | — | 40 |
| Decision requests a turn | 0 | 1 (24 turns, 24 requests) |
| First word of the answer, median, pipeline | 7.17 s | 7.16 s |
| First word of the answer, median, tool loop | 7.42 s | 7.21 s |

A request took 182 to 189 ms at the median, 241 to 331 ms at p95 and 370 ms at worst, for
about 0.0003 € each; the judge had answered 0.6 to 0.75 s after the message left, well before
the answer's first word, and the paired differences between arms stay within the noise of
the answering model's own delay. The series cost 1.47 €, 0.014 € of it the judge's. Not
looked at: the debug panel of a real turn in a browser.

## Limits

- The corpus is invented by the author of the wording's bench, and its labels are by
  subject: they undercount what a reader would call relevant.
- The judges of the answers are models; the same-name confusion shows they can share the
  judge's blind spot. The owner reads the sensitive answers and a random sample himself.
- The replayed search embeds a fact's text alone; the product also matches a fact's
  keywords, which the corpus does not hold.
- The answers were written with no tool and no history: they measure what memory brings
  to the answer alone. The delay is a batch's, not a turn's.
- Real turns were measured on one account only (the morning's measure and the replay of
  measure N); what the usage does on real instances is read once it is switched on, from
  its daily sums.
- The labels of those real turns were set on the message alone: they cannot say what the
  exchange just before brings, which the frozen candidate shows the judge.
- How often a real message names a namesake of someone the memory knows is not known: the
  one-in-ten figure is a rate among such messages, not among messages.
- The four response-side instructions were read once each on the cases already seen; none
  is retained, so none was confirmed on a fresh corpus. One of the cases they leave carries
  an arguable label.
- The frequencies of H1 come from one account's 112 messages: the namesake rate is bounded
  (under 5 %), not known.
- The message-alone wording misses, on the invented corpora, the facts only the earlier
  exchange points at (24 of 299 against 5). Real turns do not show it in the answers; another
  person's way of writing follow-ups might.
- The checks of the names study are models asked a closed question; some twenty answers
  were read by hand against them, not all 488, and one of their counts was wrong.
- The two answering configurations differ by more than their provider: the production
  answering slot ran as stored, thinking at a low depth, and the other provider's slot with
  thinking switched off; the bench cut both to 2,000 output tokens, thinking included, where
  production allows far more. The judges are a larger model of the first provider at a low
  depth and the second provider's model without thinking. A gap between the two columns is
  therefore not the provider's alone.
- The rules written beforehand gave the production configuration the casting vote, and the
  owner had not been asked which configurations should decide. The verdicts on the wording,
  on the level and on the earlier exchange are the same on both configurations and on their
  mean; which instruction comes out best is not (`K` on one, `I` on the other), and the size
  of the namesake risk is not either (one such message in ten, against one in five to six).

## Spend

| Step | Requests or calls | EUR |
|---|---|---|
| Jev draws: calibration, large states, held out, fresh | 3,150 requests, no error | 0.9644 |
| Answers: rehearsal in development | 12 answers, 12 comparisons | 0.0473 |
| Answers: production configuration, read-only (two runs) | 364 answers, 353 comparisons | 0.6950 |
| Corpus embeddings (two replays of the search) | — | under 0.01 |
| **Total of the qualification** | | **1.71** |
| Measure N — Jev draws: five wordings and the candidate on the names corpora and the earlier ones | 5,988 requests, no error | 2.1087 |
| Measure N — rehearsals in development | 24 answers, 48 checks; 16 requests | 0.1035 |
| Measure N — answers and checks, production configuration, read-only | 488 answers, 976 checks | 1.2341 |
| Measure N — real turns, production, read-only | 448 requests, no error | 0.2677 |
| **Total of measure N** | | **3.71** |
| Measures H — real turns, production, read-only (who is named; answers with history; the level) | 224 readings, 546 answers, 852 comparisons | 2.5076 |
| Measures H — rehearsal in development; Jev draws of the message-alone wording on the names corpora | 990 requests, no error | 0.3187 |
| Measure I — four instructions, production configuration, read-only; rehearsal in development | 930 answers, 1,860 checks | 2.4794 |
| **Total of measures H and I** | | **5.31** |

The owner had granted about 1.70 EUR with a ceiling of 3 EUR for the qualification, set no
limit on measure N (2 to 3 EUR had been announced), and gave free rein for measures H and I.
In all: 10.73 EUR.

## Reproducing

```bash
# Count without paying, then ask (a one-off container of the development API image).
task memories:selection:measure
task memories:selection:measure -- --draws 3 --split calibration --ceiling-eur <campaign ceiling>
# Read the kept rows on the host, from apps/api.
PYTHONPATH=. .venv/Scripts/python -m scripts.jev_practices.report_memory_selection --split holdout --at 0.65
# The answers: build the plan, then run a self-contained copy where the models are.
PYTHONPATH=. .venv/Scripts/python -m scripts.memories.measure_selection_answers --standalone <path> --mode dry
# Measure N: rule N on two halves, then the names study of the answers.
PYTHONPATH=. .venv/Scripts/python -m scripts.jev_practices.report_memory_selection --names calibration,names_calibration
PYTHONPATH=. .venv/Scripts/python -m scripts.memories.measure_selection_answers --names --standalone <path> --mode dry
PYTHONPATH=. .venv/Scripts/python -m scripts.memories.measure_selection_answers --read-names <raw rows> --plan <plan>
# Measure I: the four instructions on the same facts.
PYTHONPATH=. .venv/Scripts/python -m scripts.memories.measure_selection_answers --names --tune --standalone <path> --mode dry
```

Rows, reports and the campaign journal (the rule as written, every reading with its hour):
`apps/api/.tmp/jev-practices/` (`rows/memory_selection.jsonl`, `report/`, `JOURNAL.md`),
outside git like every campaign's.
