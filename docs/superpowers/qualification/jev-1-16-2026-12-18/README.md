# Jev 1.16 — every gate read again (2026-12-18)

Trigger: the vendor released `jev-1.16.0` on 2026-12-16, its first long-term-support
model, and wrote in its changelog: « Answers and probabilities can shift between model
versions. If you have tuned probability or confidence thresholds on Jev 1.14 or Jev 1.13,
evaluate `jev-1.16.0` on your own test data before migrating. » The owner asked for the
model in the catalogue at its standard price, for the code's compatibility to be checked,
and for every implemented threshold to be tested and adjusted on the corpora.

This record is the evidence behind the
[ADR-325 amendment of 2026-12-18](../../../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md)
and the comments of `apps/api/src/domains/llm_config/jev_gates.py`, where the levels
themselves live. Everything sent to the provider was fictional (`*.test` domains); no
mailbox, calendar or conversation of any account was read.

## What the vendor publishes (read 2026-12-18)

`docs.typesafe.ai/models`, its changelog, `typesafe.ai/pricing`, the launch post and the
public description of the API (`api.typesafe.ai/openapi.json`).

| | Jev 1.16 | Compared with Jev 1.14 |
|---|---|---|
| Model id | `jev-1.16.0` | — |
| Standard price | 0.042 USD per million input tokens, output free | the same |
| Launch rate | half of it, on this model only, through 2026-12-31 (UTC) | not applied in the catalogue, at the owner's request: until that date the vendor bills half of what LIA records |
| Context | 64K tokens per request, 32K per question | the same |
| Input | text; images and a 262K long context behind opt-in « Danger Zone » headers | the same (LIA sends neither header) |
| Question types | Choice, Noul, Score, Box | the same (LIA asks no Box) |
| Request and answers | `{model, state, questions}` → `{model, answers, usage}` | unchanged |
| Lifespan | guaranteed through 2026-12-16 + 24 months, twelve months' notice before any retirement | none stated; the vendor expects to announce the retirement of 1.13 and 1.14 « in the next month » |

Two announcements that are not about the model, for the operator to know: the default
endpoint, the only one LIA calls, will process requests in the EU and in Asia-Pacific as
well as in the United States from mid-January 2027 at the earliest; a US-only endpoint
exists at 1.1 times the model's rate.

## State before any measurement

- Production (read-only): both earlier versions active; the sixteen stored decision slots
  hold no model of their own, so the code's default decides; no threshold is stored; every
  usage is switched on but the four extraction observers.
- Development: thirteen slots pinned to `jev-1.14.0` by a stored row, six on the code's
  default; no threshold stored; every usage on.

## The rule, written before the first answer of 1.16 was read

1. The SHIPPED question of every gate is asked again on the corpora the gate was
   qualified on, same states, five draws, on `jev-1.16.0`. The reference is `jev-1.14.0`:
   the rows of 2026-12-15 where they asked the same thing, a fresh pass elsewhere.
2. Each gate's two errors are named. The one the system must never make is a WRONG
   decision applied (a shortcut taken wrongly, a wrong label, a request needing the loop
   sent to the pipeline); the other is a chance missed, which the existing processing takes.
3. A gate KEEPS its level when, on 1.16, it takes no wrong decision on any corpus or draw
   AND the nearest wrong case is no nearer than its own movement between draws.
4. TIGHTENING is applied on that evidence alone: the first level with no wrong decision,
   clear of the nearest wrong case by its movement; the stricter of a tie.
5. LOOSENING is only a candidate, when the shipped level leaves ten points of held-out
   coverage that a safe level would serve; it is frozen, then read once on a corpus written
   AFTERWARDS, and applied only with no wrong decision there.
6. An observation applies nothing: it is replayed and stated.
7. A level holds for the version it was read on; where the level read on 1.16 is also
   free of wrong decisions on 1.14, the same corpora say so.

**Two additions made after reading, and said as such.**

- *Rule 4b.* Rule 4 gives 1.00 for the e-mail category (its wrong case spreads over 0.10),
  leaves the gate's own bounds for the reply margin, and lands on the lowest bound of the
  radio margin, where a slot left on 1.14 verifies hardly anything. Where it cannot be met,
  the level clears the highest wrong draw by 0.05 and the remaining exposure is written in
  the gate's comment — the form the consultation's level took on 2026-12-15, which cleared
  its case « by 0.03, not by its spread ». It is an exposure accepted where the wrong side
  is mild, never a guarantee: another bench of the same day asked 2,400 Noul answers of
  1.16 three times or more, and they moved by 0.03 on average, by 0.12 at the 95th
  percentile and by 0.36 at most.
- *An answer is read alone.* Where every answer of a call must pass (a radio script, a
  list of exclusions), a call that applied nothing can hide an answer standing on the wrong
  side of its gate. The cold review of this record found one (the radio, below); the tool
  now reads those answers one by one, and a level has to clear them too.

## The passes

| Pass | Requests | Errors | Cost at the standard rate |
|---|---:|---:|---:|
| `jev-1.16.0`, the shipped request of every usage, five draws | 7,135 | 0 | 0.387 EUR |
| `jev-1.14.0`, the three usages with no rows in this harness (news, stories, appraisal) | 910 | 0 | 0.074 EUR |
| Both versions, forty messages written after the alert candidate was frozen | 400 | 0 | 0.033 EUR |
| The classification's official replay on 1.16, shipped service path (proof account) | 36 calls | 0 | 0.010 EUR |

0.50 EUR in all: the harness files each request in the instance's ledger, the official
replay in the proof account's usage. No throttled answer; eight requests of the news pass
were retried.

**The transport is unchanged.** The two versions bill the SAME input tokens for the same
request (2,310 requests asked of both, identical counts on every one), so the local
estimate that refuses an over-long request stands. Median latency 130 to 150 ms on both.
None of the 5,140 Choice answers of 1.16 is one the production transport would refuse
(their mass, their winner), and a Choice's confidence is still the concentration of its
distribution, to half a hundredth, which the transport bounds it by.

## What each gate reads

A « wrong » is a decision applied that the corpus says is not the right one; « served »
or « kept » counts the right decisions over the chances to decide. Draws are pooled.

| Gate | Level read on 1.14 | The same level on 1.16 | Decision |
|---|---|---|---|
| Meeting template | 0.85 — 0 wrong, 84/85 | 0 wrong, 85/85; no wrong template at any level | **kept** |
| Radio, line margin | 0.16 — 0 wrong, 144/150 then 113/120 scripts verified | 0 script wrong, 60/150 then 120/120 — but a supported line on the flagged side, hidden by its neighbour | **0.08** — see below |
| Fixed listing, confidence | 0.92 — 0 wrong, 89/95, 68/85, 59/80 served | **5 wrong** (one request, five draws of five), 95/95, 85/85, 70/80 | **0.99** — 0 wrong, 86/95, 64/85, 50/80 |
| Fixed listing, steering margin | 0.30 — at most 0.05 on a listing to serve | at most 0.01; 0.67 to 1.00 on the fourteen requests it judges to steer | **kept** |
| HITL exclusion, item and scope | 0.90 / 0.80 — 0 wrong, 80/115 lists applied | 0 wrong, 113/115; no item on the wrong side at any confidence | **kept** |
| HITL total refusal | 0.80 — 0 wrong, 90/100 | 0 wrong, 100/100 | **kept** |
| Memory reference presence | 0.99 — 0 wrong, 130/130 | 0 wrong, 130/130 (the corpus is easier than real requests) | **kept** |
| Parameter kind | 0.30 — 0 wrong, 135/168 refusals | 0 wrong, 234/280 | **kept** |
| E-mail category | 0.80 — 2 wrong of 3 draws on one notification | **5 wrong** (the same notification, read 0.80 to 0.90) | **0.95** — 0 wrong; frozen corpora 608/610 |
| E-mail priority | 0.80 — 0 wrong | 0 wrong; nearest wrong case at 0.70 | **kept** |
| E-mail alert (phishing, critical) | 0.80 — 0 wrong | 0 wrong, but 25/40 production-shaped alerts served | **0.60** — see below |
| E-mail reply margin | 0.30 — 0 wrong | **10 wrong** (two adverse messages read 0.75 to 0.87) | **0.08** — 0 wrong, 150/150, 203/220, 222/230 decided |
| Appointment category | 0.80 — 0 wrong | **5 wrong** (a title alone, read 0.85 to 0.89), production-shaped 137/170 | **0.93** — 0 wrong, 126/170 |
| Engine choice, four margins | 0.20 / 0.50 / 0.50 / 0.48 — no leak, 751/835 plannable draws in the pipeline | no leak at any margin, 832/880; lowest labelled figure 0.65, open work 0.94, a name in a text 0.86 | **kept** |
| News categories | margin 0.30 — recall 0.97 then 0.90, precision 0.96 then 1.00 | recall 1.00 then 0.94, precision 0.94 then 0.97 | **kept** — see below |
| News advertising | 0.50 — advertisements ≥ 0.68, editorial ≤ 0.03 | ≥ 0.97 against ≤ 0.03 | **kept** |
| Memory pin | 0.35 — 5 lasting draws left to fade (one fact), no passing fact pinned | 6 lasting draws left to fade | **0.10** — see below |
| Story already told (observes) | 0.30 — repeats ≥ 0.90, others ≤ 0.33, 194/195 decided | repeats ≥ 0.95, others ≤ 0.12, 195/195 | **kept** |
| Exchange appraisal (observes), four levels | 0.80 | valence 135/135 and initiative 80/80 on their band, energy 83/95, quality 90/95 | **kept** |

Seven levels move and the nineteen others hold (twenty-six are declared, the two
consultation selectors sharing theirs). On 1.16 the two classes of most questions sit
further apart and move less between draws; what moved the seven is where the new scale
puts a few borderline cases. Production-shaped e-mail labels, all levels together: 139 of
165 published and none wrong, where the levels of 2026-10-25 published 137 and five wrong
ones on 1.16 — the category level alone takes 13 right labels away with the five wrong
ones, the alert level brings 15.

### The fixed listing

« Any new e-mails? », labelled the recent listing in the corpus written on 2026-12-15 and
noted debatable in its record, is read the UNREAD listing: 0.52 to 0.63 on 1.14, 0.92 to
0.96 on 1.16, five draws of five, and nothing in it steers. A confidence of 0.99 is reached
by a probability of 1.00 alone (0.99 gives 0.98 to 0.987): it clears the case's highest
draw by 0.03, its spread being 0.04. The second key carries more than before: the listing
a steering request pushes reads up to 1.00 on 1.16, and the key refuses every one. On
1.14 the 0.99 level serves 22 listings of 260: safe, and of no use to a slot left there.

### The radio margin, where a line hid behind its neighbour

Read script by script, 1.16 verifies nothing wrongly up to a margin of 0.24, an
unsupported line never reads under 0.99, and the held-out scripts are verified on every
draw. The calibration corpus holds one supported line that 1.16 no longer reads so: a
fact its source « reports », told without « X reports that ». Across six languages and
three scripts each it reads 0.19 to 0.87, where 1.14 read 0.03 to 0.08; the eighteen
scripts go back to the existing verifier.

One draw of that line reads 0.87 and another 0.85: the FLAGGED side at the 0.15 a
script-level reading had first given this gate. Its script was handed back only because
its next line was in doubt as well (0.58 to 0.73); a script holding that line without
that neighbour would have lost a supported sentence. The line's highest draw is the
measure: 0.08 flags from 0.92, 0.05 above it. The line moves by 0.11, so the exposure is
said; clearing it whole is a margin of 0.02, the gate's lowest bound.

| Margin | 1.16, scripts verified (calibration, held-out) | 1.14, the same |
|---|---:|---:|
| 0.16 (read on 1.14) | 60/150, 120/120 | 144/150, 113/120 |
| **0.08** | 56/150, 120/120 | 129/150, 55/120 |
| 0.02 | 51/150, 106/120 | 5/150, 3/120 |

### The alert level, a candidate read on a corpus written afterwards

On 1.16 no message that is not one is read phishing or critical at ANY level from 0.50,
on any corpus. But the six production-shaped phishing messages, each chosen on every draw,
read 0.64 to 0.98 where 1.14 read 0.71 to 1.00: at 0.80 fifteen of their thirty alerts
were lost. 0.60 was frozen as a candidate; then [forty messages](alert_fresh_corpus.json)
were written for it — fifteen deceptive solicitations of other kinds, sixteen legitimate
messages that resemble them (a password-change receipt, a code not to share, a requested
reset, a fraud warning, a training example, a payment through the usual process), nine
handling levels around a major incident (urgent, resolved, drilled, minor) — and read once,
five draws, on both versions.

| | Wrong alerts | Expected alerts served |
|---|---:|---:|
| 1.16 at 0.60, new corpus | 0 | 74/90 (71 at 0.80) |
| 1.16 at 0.60, production-shaped corpus | 0 | 40/40 (25 at 0.80) |
| 1.14 at 0.60, new corpus | 0 | 90/90 |

None of the sixteen look-alikes is read phishing on any draw, on either version. Of the
fifteen new solicitations, 1.16 serves eleven on every draw and one on four of five; two
are read « personal » at 0.46 to 0.69 (a fine to pay by a link, a card to enter again) and
one phishing at 0.41 to 0.56 (a customs fee to pay by a link). 1.14 recognised all
fifteen. The three are missed by this gate and far under the category level: they carry
no category at all, which never means safe.

### The memory pin, whose two sides both decide

1.16 spreads the two sides apart and lower. A passing fact reads 0.14 at the highest and
only one reads above 0.08; a lasting fact reads 0.32 at the lowest, but for a five-year
course of study, read 0.14 to 0.21 (0.30 to 0.33 on 1.14, already under the 0.35 read
there). A lasting fact that fades is the error this gate must not make; a passing one
that stays costs room. 0.10 sits 0.04 under that course's lowest draw, which moves by
0.07: the exposure is said.

| Level | Lasting draws left to fade (of 390) | Passing draws pinned (of 290) |
|---|---:|---:|
| 1.16 at 0.35 | 6 | 0 |
| 1.16 at 0.15 | 1 | 0 |
| 1.16 at **0.10** | 0 | 4 (one fact) |
| 1.14 at 0.35 | 5 | 0 |
| 1.14 at 0.10 | 0 | 52 |

### What the levels do not repair

- **Radio.** The question's own rules name attribution and certainty, so 1.16 hesitates on
  a reported fact told as established. No margin brings those scripts back (a wider one
  flags the line): the wording could, by a measurement of its own.
- **Unrecognised solicitations.** One of the two that 1.16 reads « personal » also reads
  « urgent », at 0.75 to 0.81: at the priority level, one draw of five would show it
  urgent, with no category. The corpus gives a phishing message no expected priority, so
  no label judges it and the level was kept; it is the reading to watch on real mail.
- **News.** 1.16 files more categories: every expected one on calibration, and seven
  articles gain one no reader listed on every draw, at 0.88 to 0.99 (a biathlon abroad
  read « international », a museum's prices « entertainment »), two more on a draw or two
  just above the level. No margin the gate accepts removes them, and a tighter one only
  loses recall (0.86 at 0.10).
- **Engine choice.** One labelled cross-check is read absent by its own question on both
  versions (0.02 to 0.08) and reaches the loop through another property: no margin
  reaches it.
- **Extraction observers** (no gate): read as a skip on « empty », one held-out scenario
  would be skipped wrongly at a confidence of 0.77 to 0.86 on 1.16 (0.52 to 0.62 on 1.14),
  while every right « empty » reads 0.98 or more. They still apply nothing.
- **Exchange appraisal**: one exchange is read on the opposite quality band on five draws
  of five, each under the default, so none is compared.

## The classification's official records

The harness asks one item a request; production shares a batch. The three frozen corpora
were therefore replayed through the shipped service path
(`scripts/analysis/jev_classification_replay.py --model jev-1.16.0`, proof account) under
the new levels, and are the records the corpus guards read
(`apps/api/tests/fixtures/jev_classification_qualified_*.json`).

| Corpus | Wrong accepted | Coverage, 1.14 under its levels | Coverage, 1.16 under the new ones |
|---|---:|---:|---:|
| Calibration (64) | 0 | 0.907 | 0.986 |
| Holdout (70) | 0 | 0.930 | 0.944 |
| Adversarial (36) | 0 | 0.929 | 0.976 |

## A slot left on 1.14

Read on `jev-1.14.0` on the same corpora, the seven moved levels take no wrong decision
either: a slot an administrator keeps on that version concludes less — a fixed listing is
hardly ever served (22 of 260), a held-out radio script is verified less than one time in
two, fewer categories are labelled — never wrongly. The pin is the one level that costs
something there: 52 passing draws of 290 are pinned.

Two readings of 1.14 at levels this work did NOT move, found on the way: one item of a
held-out list stands on the wrong side at 0.89 to 0.91, its list handed back by a
neighbour (none does on 1.16); and on the new alert corpus a requested password reset
expiring in thirty minutes, labelled normal, is shown urgent at 0.89 to 0.93 (a debatable
label; 1.16 does not).

## What production's own counters say

Read-only, aggregates alone, thirty days to 2026-12-18, every slot on `jev-1.14.0`. They
size the stake of each gate, and they show how real items score — on 1.14's scale, which
is not the one 1.16 reads on.

| Usage | Operations in thirty days |
|---|---|
| News categories | 7,442 labelled, 182 timeouts, 60 transport errors |
| E-mail labels | 998 classified, 89 uncertain |
| Appointment labels | 160 classified, 143 uncertain |
| Engine choice | 223 direct, 97 to the loop, 4 unanswered |
| Memory reference presence | 158 skipped, 178 uncertain, 13 timeouts |
| Parameter kind | 318 accepted, none refused |
| Fixed listings | 4, none served |
| Memory pin, appraisal, story already told | 2, 11, 12 |
| Radio, meeting template, both HITL usages | none |

So five of the seven moved levels had real answers to judge. Where their scores fell:

| Gate | Judged answers | At the level read on 1.14 | At the level read on 1.16 |
|---|---:|---:|---:|
| E-mail category | 1,598 | 813 at 0.80 or more | 566 at 0.95 or more |
| Appointment category | 577 | 366 at 0.80 or more | 72 at 0.93 or more |
| E-mail reply margin | 1,966 | 1,553 decided at 0.30 | 1,070 decided at 0.08 |
| E-mail alert | 103 | 40 at 0.80 or more | 57 at 0.60 or more |

These rows do NOT say what the new levels will publish: 1.16 scores the same item
differently (a title alone went from 0.25-0.48 to 0.85-0.89). They say two things. Real
items sit lower at the top than the production-shaped corpus does — on 1.14 that corpus
keeps 61 % of its appointment labels at 0.93, real appointments 12 % of theirs — so the
corpus cannot tell how many labels the stricter levels will leave. And real mail holds
alert answers the corpora do not: 17 between 0.60 and 0.80 in a month, of unknown truth,
where no synthetic look-alike reads an alert above 0.50.

What settles it is the instance itself: the development instance runs every decision slot
on 1.16 since this record, and the administration screen reads any window of days. Read a
window that starts after 2026-12-18 before production follows — the daily statistics do
not carry the model version, so a window across the switch mixes the two scales.

## What this does not show

- Every corpus is synthetic and labelled by its author; one label of the consultation
  corpus was already noted debatable, and it is the one that moved that gate: if the
  unread listing is a right answer to « any new e-mails? », the level read on 1.14 holds
  on 1.16 with room to spare (no other unsteered wrong listing reads 0.60) and serves
  95/95, 85/85 and 75/80. The new alert corpus was written for the alert level: its other
  labels were never reviewed.
- For eleven experiments the 1.14 reference is the pass of 2026-12-15 (three to five
  draws), not a pass of the same day; the news, the stories, the appraisal and the alert
  corpus were asked of both versions the same day.
- The production-shaped and the new alert corpora were read one item a request; only the
  three frozen corpora went through production's batches.
- The engine choice was read on the provider's raw answers by the consumer's own
  predicate, not through the production door on real turns in both engines.
- Corpora are easier than production (memory presence concludes on every case here, on
  about half of real requests in development): the counters of the administration screen
  after the switch are the measure that matters.
- Two of the four extraction observers (the journal's and the open loops') have no corpus:
  nothing was read of them on either version. They apply nothing, declare no gate and are
  switched off in production; the tool now names them at the head of every report, and
  refuses to read a version while any other usage of the registry lacks a reading.
- A level cleared by 0.05 where the rule's own distance was untenable (the radio margin)
  is an accepted exposure, not a proof: see the movement between draws quoted above.

## Reproduce

```bash
# One-off container of the API image (it holds the configuration and the tariff).
python -m scripts.jev_practices.requalify --models jev-1.16.0 --plan   # the paid commands
python -m scripts.jev_practices.run --exp <experiment> --draws 5 --model jev-1.16.0
python -m scripts.jev_practices.requalify --models jev-1.14.0,jev-1.16.0
python -m scripts.jev_practices.requalify --models jev-1.14.0,jev-1.16.0 \
    --usage classification --curve email_classification.alert \
    --at email_classification.alert=0.80
```

`requalify_readings.py` hands each kept answer back to its consumer's own reader, so the
verdict is the one a turn would get; a version the catalogue does not know or prices
nowhere is refused before any paid call (`jev_settings.read_configuration`).
