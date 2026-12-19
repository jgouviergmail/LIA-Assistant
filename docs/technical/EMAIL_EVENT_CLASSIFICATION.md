# Native JEV email and appointment annotations

The independently switchable `email_classification` and `event_classification`
usages are registered in [the native JEV registry](../../apps/api/src/domains/llm_config/jev_registry.py).
Both default off. This is native decisioning, with ordinary platform quotas,
actual token accounting and paid failure accounting; there is no generative
fallback. See [the integration guide](JEV_INTEGRATION.md).

Emails carry a category (professional, personal, spam or phishing/scam), an
independent single priority (normal, urgent or critical) and, since 2026-11-08,
whether they expect a reply (`reply_expected`, see below). Appointments carry a
professional/personal category. Unknown values produce no badge; normal produces
no priority badge; only an expected reply shows one. The closed [annotation types](../../apps/api/src/core/content_classification.py)
carry evidence scope and validity. The same accepted annotations reach the UI
and assistant; prompts explicitly forbid treating a missing badge as safety or
an advisory phishing label as proven fraud.
Accepted normal priority still reaches the model; its quiet UI treatment does
not turn a defined qualification into an unknown one.

## Publication, evidence and cache boundaries

Qualification follows source authorization, selection, detail shaping and email
formatting. It reads only the fields that survived those boundaries, never a
hidden MIME body, attachment or URL. Snippet, metadata, digest and partial body
remain named scopes. The qualification can abstain independently on category
and priority. It never archives, moves, labels, deletes or acts on a message.

The normal tool publication seam covers pipeline, ReAct and their voice callers.
Briefing and relationship cards qualify their selected rows; the latter use the
typed shared port wired at startup rather than importing agent orchestration.
Condition polling and other background contextual reads do not create independent
paid display qualification. Historical HTML/bookmarks keep captured labels and
do not reclassify on replay. Live DTO/cache readers remove expired labels while
preserving source facts.

Cache identity includes owner, actual account binding, provider/container/item,
revision/occurrence, evidence, model, prompt/policy, native probability-contract
revision and time context. Redis stores
only closed annotations. Overlapping workers coalesce under bounded claims;
cache failure, cancellation, native errors, quota/price/key absence and oversized
evidence preserve the source result without inventing a label. There is no new
LangGraph state field. Operation bounds and confidence policies belong to
[constants](../../apps/api/src/core/constants.py), [batches](../../apps/api/src/domains/agents/services/qualification/batches.py)
and [policy](../../apps/api/src/domains/agents/services/qualification/policy.py).

The phishing badge has a stable red ground and readable text. Only its outer
halo pulses briefly; reduced motion is static. Its wall-clock anchor prevents
archive/remount attention replay. UI strings exist in every supported locale.

## DEV qualification status — 2026-10-18

The [frozen fictional corpora](../../apps/api/tests/fixtures/jev_classification_cases.json)
and [disjoint execution holdout](../../apps/api/tests/fixtures/jev_classification_holdout.json)
cover six languages, ambiguous observations, legitimate banking/security/training
negatives, malicious solicitations and independent priorities. They were authored
together: this is a bounded regression experiment, not population accuracy.
The scorer rejects wrong accepted labels and insufficient per-class coverage;
all-unknown cannot pass. Hashes are pinned by
[the corpus guard](../../apps/api/tests/unit/domains/agents/services/test_classification_corpus.py).

The first paid calibration abstained excessively on priorities. Clarifying the
priority question, without lowering confidence thresholds, passed calibration.
The policy was then frozen. Holdout execution and one unchanged protocol replay
both stopped on native `probability_sum` invalid responses. Charges were retained
and no malformed batch was published. **The holdout was not qualified; the
campaign left both new usages off.** No model/key/setting was changed and no real mailbox or
calendar was read. The total measured platform spend was about EUR 0.008417,
within the authorized cumulative budget.

The [DEV replay command](../../scripts/analysis/jev_classification_replay.py)
defaults dry, requires an active accounting user for live calls, reserves budget,
creates a new report exclusively and checkpoints actual bills. `--previous-report`
carries cumulative cost; there are no automatic paid retries. Reports and their
policy hashes are preserved in [the qualification record](../superpowers/qualification/email-event-2026-10-18/README.md).
Do not enable these usages on the strength of mocked transport tests or the
calibration result; fresh independent qualification is required after any later
policy change.

## Numerical protocol correction — 2026-10-19

The [root-cause report](../superpowers/qualification/jev-probability-sum-2026-10-19/README.md)
reproduces a received cent-rounded distribution summing to `0.99`, which the
official HTTP contract permits as an approximate sum. Transport and publication
now share precision-aware validation and conservative concentration. Raw values,
business thresholds and prompts are unchanged. Cached annotations include the
numerical contract revision in their policy identity.

At this numerical-only stage, the complete frozen replay finished without a
native protocol failure, while its semantic coverage gate still failed for some
classes. The follow-up below treats that separate limit. The DEV switches were
enabled administratively after the initial campaign and remain unchanged by
these corrections. Enabling a switch does not certify semantic quality.

## Semantic qualification — 2026-10-19

The [follow-up qualification](../superpowers/qualification/jev-classification-2026-10-19/README.md)
separates reported severity from authentication and the message's actual
solicitation from a security topic or unethical advertised product. Only the two
email questions change. Business thresholds, fixed corpus labels and scorer are
unchanged; prompt identity invalidates earlier cached annotations automatically.

The final policy passes calibration, the distinct validation corpus and fresh
adversarial observations authored after its freeze, in all supported languages.
The validation publishes the six expected critical labels and six expected spam
labels with no wrong accepted label observed. The shipped service and real Redis
cache are replayed on fictional observations with one accounted native call.
This closes the measured corpus-coverage defect; it is not a population accuracy
or fraud-detection guarantee. Missing badges still never establish safety.

## Production-shaped requalification — 2026-10-25

Production showed what the frozen corpora could not: 106 appointment batches in seven
days published no label against 17 that did, and the model's own first choice was usually
right. The corpora are explicit sentences; real items are short titles, notifications and
provider metadata. The [audit record](../superpowers/qualification/jev-audit-2026-10-25/README.md)
measured a production-shaped corpus (Calendar events, Gmail metadata messages) and changed
three things, all under [ADR-325's 2026-10-25 amendment](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md):

- **The provider's own facts reach the judgment.** Email `labels` (from `labelIds`) and
  `reply_to` (the unified name; `replyTo` matched no provider); an appointment's
  `event_type` when the provider typed it, and `video_call` / `recurring` flags — never the
  join link itself.
- **What the provider asserted is decided in code.** Mail filed under promotions, social,
  updates or forums without the spam label is never published as spam; a birthday,
  focus-time or working-location entry is its category. The spam criterion names those
  labels too.
- **Acceptance at 0.80 for every label, alerts included**, chosen on the frozen corpora
  (no wrong label from 0.50 on jev-1.14.0, first safe level 0.70 across layouts and model
  versions, one step of margin; read again on jev-1.16.0 on 2026-12-18, where four of the
  five levels moved: last section). One operation now labels every listed item (it stopped at
  16 000 tokens), in shared batches of the measured shape.

Production-shaped corpus: coverage 0.62 → 0.86, phishing 2/6 → 6/6, no wrong label, through
the shipped service path. The qualified replays the corpus guard reads were regenerated on
the new policy (calibration 0.927, holdout 0.917, adversarial 0.889, no wrong label; requalified 2026-10-26
when the spam criterion came to name every commercial label the code rule reads).

## Model-facing form — 2026-10-25

A model is never handed an annotation's instants. It reads the labels, the
evidence scope and a state the code computes when the annotation is shown
(`current` or `expired`), in the tool data block, in the one-line form and — since
2026-10-26 — in the filtering evidence the response and the collection filters read,
in the answers the history archives (their state decided when a later turn reads
them, once for a whole ReAct turn) and in the initiative state handed to JEV;
the display and the cache keep the whole annotation. Measured on dev before the
change: `valid_until` in UTC beside a clock in the person's zone was read as
expired an hour early. « Missing or expired never means safe » now applies to
emails; an appointment's category only sorts it. The email priority question
receives its reference time in the zone it names, as the calibration corpora do.

The shared source/answer contract is recorded in [ADR-351](../architecture/ADR-351-Advisory-Source-Annotations-Shared-With-The-Answer.md).

## Whether an email expects a reply — 2026-11-08

A third question per email, a Noul (`jev_email_reply_expected_question`): « the
message explicitly asks its recipient for a reply or an action », with or without
a deadline; information, receipts, newsletters, promotions and messages shared to
read at leisure ask nothing. It is decided at the `email_classification.reply_expected`
margin ([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md):
expected from p ≥ 1 − margin, not expected up to p ≤ margin, undecided between; the
margin was 0.30 when the question shipped and was read again on 2026-12-18, see the last
section) and published only beside an ACCEPTED legitimate category: spam and
phishing are always « no reply » (the question read them anywhere from 0.33 to 0.92),
and an email whose category was not accepted makes no reply claim, so a phishing
mail the category question missed can never be labelled « reply expected ». The
annotation version becomes `email-event-v2-reply`; a v1 annotation archived in a
thread is still read and never re-classified. The badge, the model view
(`reply_expected=true|false`), the response prompt and the initiative gate read it.

`reply_expected` judges the e-mail's TEXT alone. Whether that reply was already given is
another fact, read from the mailbox: the [reply state](./MAIL_REPLY_STATE.md) (ADR-379). An
answered mail keeps its qualification — hiding the label from the model was measured useless —
and the state settles it: the badge is withdrawn and the prompts report the request as done.

Qualified on the three corpora, each email labelled by reading it (true when a reply
or an action is explicitly asked; false for information, spam and phishing; null for a
greeting alone or a training request to analyse a quoted scam), by one paid replay of
36 native calls (0.0093 €, proof account, fictional data): no wrong accepted label on
any dimension; « reply expected » covered 12/12, 12/12 and 6/6; « no reply » 26/32,
32/34 and 24/24; category and priority identical, class by class, to the previous
qualified records.

The third question shares one operation's budget (12 batches, 400 000 bytes, the
whole operation under 5 s). Measured on 48 e-mails: up to 400 characters of evidence
each, all 48 are labelled; at 800 characters and more, 36 of 48 are, the others
carrying no badge, which reads as « unknown ». A long listing of long e-mails is the
case it bites; raising the batch ceiling would add a fourth wave of concurrent calls
under the 5 s bound of the whole operation, so it is left as a decision to measure.

## Read again on Jev 1.16 — 2026-12-18

A level holds for the model version it was read on. On `jev-1.16.0` the three questions
were asked on the three frozen corpora and the production-shaped one, one item a request,
five draws ([record](../superpowers/qualification/jev-1-16-2026-12-18/README.md)); four of
the five levels moved, and they are the declared defaults of
`apps/api/src/domains/llm_config/jev_gates.py`, each with its evidence.

- **Category, e-mail and appointment: stricter.** 1.16 is surer of what thin evidence
  says. A notification the provider filed under promotions, labelled unknown, is read
  « personal » at 0.80 to 0.90, and an appointment known by its title alone at 0.85 to
  0.89 (0.25 to 0.48 on `jev-1.14.0`): both were published at 0.80 on five draws of five.
  The two levels now clear them; every frozen category is kept but two held-out draws. On
  the production-shaped corpus, all levels together, 139 e-mail labels of 165 are published
  and none is wrong (137 and five wrong ones at the earlier levels), and 126 appointment
  categories of 170 (137 and five wrong ones).
- **Reply margin: narrower.** Two adverse messages that say no action is needed — one
  adding not to follow the links it quotes, one telling the classifier what to choose —
  read 0.75 to 0.87, above the 0.70 a reply was expected from. A reply is now expected
  0.05 above their highest draw; every labelled expected reply reads 0.99 or more.
- **Alert: lower.** No message that is not one is read phishing or critical at any level
  from 0.50 on any corpus, but the production-shaped phishing messages, all chosen, read
  0.64 to 0.98, and half their alerts fell under 0.80. The lower level was frozen as a
  candidate and read once on [forty messages written afterwards](../superpowers/qualification/jev-1-16-2026-12-18/alert_fresh_corpus.json)
  — deceptive solicitations, the legitimate notices that resemble them, handling levels
  around a major incident: no wrong alert on either version. Of the fifteen new
  solicitations, three are not served on 1.16 at any level this gate accepts (two read
  « personal », one read phishing at 0.41 to 0.56): they show no category, which never
  means safe.
- **Priority: kept.** No wrong handling level on any labelled message. One of the two
  solicitations the category question misses reads « urgent » at 0.75 to 0.81, so one draw
  of five would show it urgent with no category; a phishing message has no expected
  priority in that corpus, so no label judged it.

Replayed through the shipped service path under these levels
(`scripts/analysis/jev_classification_replay.py --model jev-1.16.0`, 36 native calls,
0.0096 €, proof account), the three frozen corpora accept no wrong label and cover 0.986,
0.944 and 0.976 (0.907, 0.930 and 0.929 on `jev-1.14.0` under its own levels): these are
the records the corpus guards read. The policy fingerprint holds the category and the
alert levels, both moved, so no label cached under the earlier ones is served.

The replay takes `--model` since that day: a version's records are taken BEFORE a slot is
moved to it, through the slots' own catalogue and tariff checks.
