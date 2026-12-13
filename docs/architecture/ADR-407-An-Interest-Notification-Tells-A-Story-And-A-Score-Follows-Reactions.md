# ADR-407: An interest notification tells a dated story, and a score follows the person's reactions

**Status:** Accepted, 2026-12-08. Owner request of 2026-12-08: the notifications about a
person's interests « focus on the highest scores », their weighting is « disproportionate and
badly calibrated », and their writing is « unpleasant and unnatural ». Two clarifications came
with the go-ahead: a thumbs-up must help keep a score high and a thumbs-down lower it; the
content must be « qualified, interesting or instructive », easy and pleasant to read, and
coloured by the personality the person chose.

Amends [ADR-131](ADR-131-Interest-Subject-Variety.md) (the draw) and
[ADR-135](ADR-135-Heartbeat-Interest-Quality.md) (the unified ledger, the heartbeat's
enrichment).

## Context

Measured in production on 2026-12-07, read-only, on the one account that receives these
notifications (13 active interests in 5 subjects, 120 notifications in 30 days, 4 a day):

- **The score weighed nothing.** `INTEREST_SUBJECT_WEIGHT_BETA` was 0: every SUBJECT took an
  equal share. Two interests alone in their subject were told 25 and 22 times in 30 days; each
  of the seven interests of the largest subject, 2 to 6 times. Fourteen draws out of 28 ignored
  the 36-hour subject rest (fail-open): on five subjects that fixed value silenced every
  candidate one draw in two.
- **The score was deaf, and decayed whatever the person did.** Its two counts grew without
  bound: an interest liked sixty times read 99 %, and a thumbs-down moved it to 98 %. Its decay
  read the last MENTION in conversation alone, so an interest whose every notification got a
  thumbs-up still faded: five were put to sleep in one week and seven reactivated by hand.
- **Nothing remembered what had been told.** The anti-repetition compared an embedding of the
  text with those of recent ones: 27 comparisons sat between 0.79 and 0.91 for a threshold of
  0.90, two were refused, and 47 % of the notifications linked an address already given for the
  same interest within seven days. The matter was a web search of the week: 41 % of the links
  were hub pages.
- **The writing was an essay.** The prompt asked for a « high-density intellectual discussion »
  of 180 to 250 words closed by an « expert-level question »: 190 to 248 words, 29 out of 29
  ending on a question of 32 words in the median. When the writing step failed, the raw list of
  search results was sent in its place (2026-12-02).

## Decision

### 1. The draw: tempered shares, an earned score, rests sized by the pool

`interests/selection.py` is a pure two-level draw (a subject, then one of its interests):

- an interest weighs `score ^ INTEREST_SCORE_HEAT_EXPONENT`, divided by a power of its
  subject's size (`INTEREST_SUBJECT_SIZE_EXPONENT`, 0.5): a subject of seven does not take seven
  shares, an interest alone in its subject does not take a whole one;
- the draw reads `p ~ mass ^ (1 + gamma) / (1 + recent tellings) ^ gamma` at both levels. The
  exponent `1 + gamma` is derived: with a bare mass the share actually sent settles on the
  `gamma / (1 + gamma)` power of the share stated (4.5 points off on the measured pool, 0.5 with
  it);
- an interest rests `INTEREST_RETURN_COOLDOWN_FRACTION` (one half) of a full rotation of the
  pool at the person's own daily rate, never under `INTEREST_PER_TOPIC_COOLDOWN_HOURS`; a
  subject rests the same fraction of its own return period (which IS ADR-131's 36 hours on
  twelve subjects). Neither outlasts the window the ledger remembers. The fixed
  `INTEREST_SUBJECT_COOLDOWN_HOURS` and `INTEREST_SUBJECT_WEIGHT_BETA` are gone;
- every ACTIVE interest is read (`get_scored_active_interests`), not the newest fifty.

Replayed over 30 days on six pool shapes and three daily rates: the most told interest goes
from 21.7 to 14.5 tellings, the least told from 3.8 to 6.3, the three most told from 54 % to
36 % of what is sent, the largest subject from 23 % to 37 % (ADR-131 aimed at 35 % at most).

### 2. The score: a bounded memory, and a thumbs-up is a sign of interest

- `user_interests.last_thumbs_up_at` is the second sign of interest. The decay and the
  dormancy read `last_signal_at`, the later of the last mention and the last thumbs-up;
  `last_mentioned_at` keeps its meaning (the portrait and the proactive discussions read it as
  « the person brought it up »). A thumbs-down lowers the score and refreshes nothing.
- The two counts are a memory of at most `INTEREST_EVIDENCE_CAP` signals (20: the last ten
  verdicts). When it is full, older evidence makes room in proportion, the contrary side rounded
  up (`interests/feedback_policy.py`): plain rounding left a row stuck at 16 and 4 for ever. A
  thumbs-down on a long-liked interest now costs nine points; six in a row bring it under the
  line where it falls asleep. Merges, manual edits and the migration bring a larger pair back
  under the bound in proportion (`bounded_evidence`).
- The bound is PUBLISHED (ADR-184): `InterestListResponse.evidence_cap`, the explanation, the
  edit form. The feedback route answers the interest as the verdict left it
  (`InterestFeedbackResponse`): the screen states the score, it no longer guesses « two more
  signals, a tenth of weight ».

### 3. The matter: dated stories the person was not told

- A source SEARCHES and answers `InterestStory` (`interests/stories.py`: a canonical address, a
  headline, what it reports, an outlet, a date, a fingerprint), the radio's own vocabulary
  (ADR-324 decision 40 reads it from there; the text helpers live in
  `domains/shared/web_articles.py`). Brave's NEWS endpoint over the days a story is worth
  telling (`INTEREST_STORY_MAX_AGE_DAYS`), the articles a Perplexity answer rests on, the
  instance's search in its news category — dated by the engine when it gives a date (the
  instance search door carries it, `WebLink.published`), else when found. A source never
  writes.
- The person's keys are read through ONE door, `interests/helpers.read_connector_api_key`:
  a key, no key (none, inactive, or revoked by the person or an administrator), or a read
  that failed, which RAISES (`ConnectorKeyUnreadable`). The sources of a search share one
  reading (`content_sources/base.ConnectorKeys`, once per person and connector, a failure
  never kept); a source that cannot tell whether it serves the person is BLIND, counted with
  the outages — read as « no key », a failure sent the search to the instance's or to a note
  written without any article. The radio keeps its tolerant reading
  (`get_connector_api_key`), now built on the same door and logged.
- `interest_notifications.story_keys` remembers what was told: for each story, a digest of its
  address and one of its headline's fingerprint (the same story under another outlet). The
  memory is the PERSON's, across interests, and both proactive flows write it (the heartbeat's
  enrichment reads the same stories and calls no model any more). The embedding column, its
  threshold and the « diversity angle » retry are gone. The memory does not start empty: the
  migration keeps, for every older message, the addresses its sources block linked, under the
  key a search computes today (`stories.story_item_key`, `sources.sources_block_urls`).
- How long a told story is remembered has ONE reading, for both flows
  (`story_finder.told_memory_start`): a day past the widest window a search can reach
  (`search_reach_days`). A service is asked for a recency filter that may be wider than the
  horizon (ten days are asked as a month), and a story it gives no date is dated when it was
  found: its age cannot leave it out, only the memory can.
- `InterestStoryFinder` asks the sources that serve the person, in a random order, until one
  has a story left, files every consultation, and says WHY it holds nothing (ADR-292): `found`,
  `nothing_new`, `unavailable`, `no_source`.
- One pass may try `INTEREST_DRAWS_PER_TICK` interests (3). An interest with nothing to tell is
  stamped (`user_interests.last_searched_at`) and rests like one that was told; another is
  drawn. Simulated with 30 % of dry interests: 2.80 sends a day with one draw, 3.89 with three,
  for 4 asked.

### 4. The writing: one call, a fact first, or nothing

- `interests/writer.py` makes ONE structured call on the `interest_content` slot
  (`InterestMessage`: `worth_telling`, `articles`, `message`). The model is shown the dated
  articles, its own last messages about the interest, the last exchanges of the discussion the
  message lands in, the personality the person chose and its current inner state, and may
  ABSTAIN.
- The message OPENS from where the conversation stands (owner request 2026-12-08), so that it
  never drops in the middle of a discussion out of nowhere: a few plain words — a change of
  subject said simply when the conversation was going on a moment ago, the thread taken up
  only when the news really continues it, the fact directly when it is older or empty; never a
  constructed link. The exchanges come through ONE door shared with the owner call and Live
  direct (`conversations/recent_exchanges.read_recent_exchanges`: visible rows of the person's
  Main, flattened by the reader's own flattener), stamped in the person's zone by the one stamp
  of ADR-381 (`message_view.written_stamp`), the present told in the same shape. A conversation
  that could not be read is said to the writer as such, never shown as empty. The read is a
  consultation of the person's conversation, filed on their register like the owner call's
  (`interest:recent_exchanges`, ADR-263) — so it happens only once a message is about to be
  written, at most once a pass, never for a pass that writes nothing.
- `interest_content_prompt.txt` asks for the fact in the first sentence, two or three precise
  details, about `INTEREST_MESSAGE_TARGET_WORDS` words (80, stated, never enforced by a cut),
  plain prose, the article's age said in everyday words, and no closing question unless a
  simple one. Its static part ends on the dynamic-context marker (ADR-309).
- Three rules the code holds whatever the model answers: an abstention sends nothing; a
  message whose articles are unknown is never sent (its links and its memory would be
  guesses); a call that fails raises with its spend settled — search results are never sent as
  a message.
- A person no search source serves is told from what the model knows: the same writer, shown
  no article, filed `llm_reflection`.
- The pass is the runner's `select_target` (`interests/telling.py` prepares the telling): a
  pass with nothing worth telling is a SKIP whose abstentions are billed under the sweep's own
  run; a source that cannot answer or a writing that breaks is a FAILURE
  (`ProactiveSelectionError`, ADR-303) and rests nothing.
- The notification's title is the interest itself; its links are those of the articles the
  message tells, appended by the code (ADR-131).
- Every draw is counted by what it came to (`interest_telling_outcomes_total{outcome}`, panel
  « Interest notifications prepared, by outcome » of dashboard 13): why notifications become
  rarer — every interest resting (`nothing_drawable`), nothing new, abstentions, a blind source
  — is read there, never guessed.

## What was removed

`content_generator.py`, `llm_reflection_source.py`, `wikipedia_source.py` (instantiated by
nobody), the prompts `interest_llm_reflection_prompt` and `interest_perplexity_system_prompt`,
the settings `INTEREST_SUBJECT_COOLDOWN_HOURS`, `INTEREST_SUBJECT_WEIGHT_BETA`,
`INTEREST_CONTENT_SIMILARITY_THRESHOLD`, `INTEREST_WIKIPEDIA_SEARCH_LIMIT`,
`INTEREST_PERPLEXITY_RECENCY_FILTER`, `INTEREST_PERPLEXITY_RETURN_RELATED_QUESTIONS`, and four
ledger reads nobody called. The legacy `uniform` draw stays, as ADR-131 kept it.

## Migrations

- `c4a8e1f0b7d2` adds `last_thumbs_up_at`, backfills it from the verdicts the audit trail kept,
  and brings the counts above the bound back under it (computed in bigint: a count typed by
  hand had no upper bound). Rehearsed read-only on production data: 6 rows rescaled, 17
  backfilled; the most liked interest goes from 0.516 to 0.957.
- `e9b2d4a7c1f6` adds `story_keys` and `last_searched_at` and drops
  `interest_notifications.content_embedding`, then fills `story_keys` with the addresses every
  older message linked. On the development database: 259 of 433 stored messages had a sources
  block, 774 keys kept.

## Measurements

- The draw: `tests/unit/domains/interests/test_selection_distribution.py` replays 30 days on
  the measured shapes; its thresholds hold on 40 seeds.
- The writer, on the development instance, for the proof account, on public feeds (2026-12-08):
  33 calls over three model families for 0.014 €. Every family abstained on off-topic material
  and on a story it had just told; the messages ran 31 to 94 words and none ended on a
  question. A first pass showed four defects the prompt now names: the publication date read
  as the event's, a conclusion the article does not draw, a closing sentence that restates the
  fact, and the prompt's own example copied when the interest resembled it.
- The opening, same instance and account (2026-12-08): 9 calls, three families, three
  situations of the same conversation, 0.0036 €. Every family marked a change of subject in a
  few words when the conversation was unrelated and twelve minutes old (« Autre sujet : », « À
  part ça, »), took up the thread when the news continued it (« Puisque tu prépares ton voyage
  en Islande, »), and opened on the fact when the last exchange was four days old.

## Consequences and limits

- The Bayesian model ADR-131 documented is now a bounded one: a score follows the recent
  reactions, not the whole history. A person's counts above 20 were rescaled once.
- An interest whose sources hold nothing new for its whole horizon is told less often. The
  first dial is `INTEREST_STORY_MAX_AGE_DAYS`.
- A notification told before `e9b2d4a7c1f6` is remembered by its addresses only (its
  headlines were never stored): the same story under ANOTHER outlet may be told once more.
- The writer reads the person's last exchanges (at most `INTEREST_OPENING_EXCHANGES`, each cut
  to `INTEREST_OPENING_EXCHANGE_CHARS`): a few hundred tokens more a call, sent to the model of
  the `interest_content` slot, which may differ from the chat's. An operator sets
  `INTEREST_OPENING_EXCHANGES=0` to have none read, nor filed.
- Every tunable of a telling is a setting, never a constant: besides those of the draw and the
  score, `INTEREST_STORY_SEARCH_COUNT`, `INTEREST_RECENT_TELLINGS_SHOWN`,
  `INTEREST_OPENING_EXCHANGES`, `INTEREST_OPENING_EXCHANGE_CHARS`,
  `INTEREST_PUSH_TITLE_MAX_CHARS`.
- Per-source statistics change: the instance's search is filed `searxng`, no longer `custom`
  (`ContentSource` declares it, and no longer names Wikipedia; rows filed before keep their
  source and the history screen still names them).
- The weight explanation the assistant's interest tools return is fully classified in the
  semantic census (sixteen entries of inherited debt removed).
- The interest sweep now closes the search clients it opened at the end of every pass.

## Amendment 2026-12-08 (b) — the heartbeat opens from the conversation too

The owner extended the opening to the heartbeat the same evening, agreed with the session that
owns the heartbeat: its notifications land in the same discussion, right after its last exchange.
The heartbeat also carries alerts read first on a lock screen, so the extension is targeted:

- ONE door now serves both notifications (`shared/conversation_opening`):
  `read_opening_exchanges` reads through the conversation's own door
  (`conversations/recent_exchanges.read_recent_exchanges`), files the read on the surface that
  made it (`interest:recent_exchanges`, `heartbeat:recent_exchanges`) and says an unreadable
  conversation as such; `render_exchanges` gives a model the lines of `recent_exchanges_lines`
  (they left `interest_content_lines`). The interest writer reads through it unchanged. The door
  lives in `shared`, not in `conversations`: `shared` already reads `conversations`, and the
  consultation register is a `shared` seam — the first placement closed an import cycle, which
  `task lint:cycles` refused.
- `heartbeat/opening.py` decides what a notification is shown: an urgent alert — rated `high`,
  or a departure advice whatever its rating, the one notification let through while the person
  writes — reads nothing and starts on the substance; any other reads the last
  `HEARTBEAT_OPENING_EXCHANGES` exchanges (each cut to `HEARTBEAT_OPENING_EXCHANGE_CHARS`; 0
  reads none, nor files), only once the message is about to be written, after the SMS gate. An
  empty conversation shows no section at all.
- `heartbeat_message_prompt.txt`: rule 3 « zero preludes » became « no greeting, no hollow
  prelude », and rule 7 says how the message opens when a CONVERSATION SO FAR is shown — the
  interest writer's doctrine, within the length of rule 2. The present the message reads is now
  in the stamps' shape, its zone named (`message_clock` through `present_label`, ADR-381); it
  used to read `08/12/2026 18:15`, a zone named nowhere, not even in its UTC fallback.
- Measured on the development instance for the proof account, three families, six situations
  (18 calls, 0.008 €, a first run whose times had already passed included): a few plain words
  after an unrelated exchange twelve minutes old (« Autre chose : », « Autre info : »), the
  thread taken up when the draft names the very event just discussed (« Pour ton dîner chez
  Paul demain à 20 h, … »), the substance directly after a conversation two days old and for a
  departure advice given while the person writes, a few neutral words when the conversation
  could not be read (« Au passage, »). When the draft concerns a plan the person only mentioned
  without the draft naming it (a run at the hour the rain starts, the draft speaking of their
  « retour »), two families out of three marked a change of subject rather than build the link:
  rule 4 keeps the draft's substance, and that is the price.
