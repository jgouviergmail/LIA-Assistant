# ADR-306 — The Claude request surface is declared once; the prompt cache is shaped, and billed, the way the vendor measures it

**Status**: accepted — 2026-09-23 (the OpenAI half, section 7, the same day); amended 2026-09-30 (Sonnet 5.5, GPT-6.1 Sol), 2026-10-08 (Haiku 5.5, Sonnet 5.5's cache read), 2026-11-11 (Fable 5.2) and 2026-11-22 (native JSON extraction)
**Amended**: 2026-10-22 by [ADR-362](ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md) — in a tool loop the history's end is a read point too; a frequent turn a person waits for writes its two cross-turn read points for the hour, billed 2x through every pricing door and recorded per call; an earlier turn's thinking goes back to the model that wrote it on a generation that keeps it without binding it
**Amends**: ADR-087 (the thin `ChatOpenAICached`), ADR-244 (model capability catalogue), ADR-245 (one reasoning intent, one seam), ADR-263 lot 7 (Article-12 inference parameters), ADR-272 (every euro the platform pays is counted), ADR-284 (the `DYNAMIC CONTEXT` convention of the versioned prompts)

## Context

Eight Claude models the Claude API serves were missing from the catalogue:
`claude-fable-5-1`, `claude-fable-5`, `claude-opus-5-5`, `claude-opus-5`,
`claude-sonnet-5`, `claude-opus-4-8`, `claude-opus-4-7` and `claude-sonnet-4-5`. Adding
rows was the small part. Each generation accepts a different request, and every
difference was **measured on the Claude API before it was written down** (2026-09-23,
validation requests at `max_tokens` 0 or 16, about 0.09 USD in all):

| Fact | Where it bites |
|---|---|
| A non-default `temperature` is a 400 (« `temperature` is deprecated for this model ») from Opus 4.7 on; `top_p` next to `temperature` is a 400 from Claude 4.5 on | every slot on a new model |
| A forced `tool_choice` is refused by Fable 5.1 and Opus 5.5 | structured output's forced-tool door |
| Thinking comes in six shapes: none (3.5), a token budget (4.5), adaptive (4.6), adaptive opt-in with `display` (Opus 4.7/4.8), on unless disabled (Opus 5, Sonnet 5), always on — no off switch (Fable 5, Fable 5.1, Opus 5.5) | the reasoning family, the admin ladder |
| A request naming no depth runs at `high` — `medium` on Opus 5.5 — wherever thinking is on by default | the thinking-budget guard |
| Fable 5.1 and Opus 5.5 bind a thinking block to the conversation that produced it: once the history before it changed — the system prompt LIA rebuilds every turn is enough — an account created from 2026-08-31 gets a 400; the `thinking-binding-controls-2026-08-01` beta with `prefix_mismatch_behavior: "drop_block"` drops the block instead | every multi-turn conversation |
| `ChatAnthropic` publishes `output_config` to the callbacks but not its `effort` field | the Article-12 register never saw the depth |

Five defects were found on the way, the last one on OpenAI's side:

1. **The context-window table handed 200K to Opus 4.7 and 4.8** — `claude-opus-4` came
   before the newer names it prefixes — and 200K to the Opus/Sonnet 4.6 pair, whose
   window is 1M.
2. **The prompt cache paid only on half the turns.** Every turn that carries agent
   results has TWO system messages, which langchain merges into a list of blocks; the
   breakpoint sat on the last block — the turn's data. Measured on Sonnet 5 with the
   real `response` prompt: the second call read 0 cached tokens and REWROTE 5,222 at
   1.25x, where a single system block read 5,074 and wrote 88. A rolling breakpoint was
   also written on every single-shot call, whose tail is never read again.
3. **A cache write was billed at the input price.** Claude bills it at 1.25x (the
   5-minute TTL); the ledger priced the written tokens as plain input — 25 % short on
   every write, silently.
4. **Cached tokens were billed twice on four surfaces, every provider.**
   `TokenCaptureHandler` — a ninth copy of the usage arithmetic ADR-272's amendment
   thought it had closed — handed the RAW input (cache reads included) to callers
   that priced `tokens_cache` on top: the heartbeat decision, the open-loop
   extraction, the meeting minutes and the relationship debrief's displayed cost. And
   the relayed peer message was tracked with `model_name=None`: priced at zero.
5. **GPT-5.6 and GPT-6 rewrote their whole prompt on every call.** Those two OpenAI
   generations cache by breakpoint and bill a write at 1.25x; the breakpoint OpenAI
   places by default ends after the turn's data, so a call sharing the static part with
   the previous one read 0 tokens and rewrote 2,873 (gpt-6-luna, the real `response`
   prompt) — and the ledger priced the rewrite as plain input.

## Decision

### (1) One declaration of the Claude request surface

`core/claude_surface.py` holds `CLAUDE_SURFACES`, one row per generation — ordered
prefixes, the thinking shape, the implicit depth, whether sampling and a forced tool
are accepted, whether thinking blocks are bound to their conversation — and
`claude_surface(model)` answers for any name; an undeclared Claude name gets the
strictest answer (no sampling, no forced tool). It imports nothing from `src`. Every
reader asks it rather than a model name: the reasoning rules (`_claude_profile`
derives the family from the row), the adapter's sampling decision
(`anthropic_kwargs.prepare_anthropic_kwargs`, extracted so `adapter.py` stays under
its size cap), the structured-output door, and the admin write path's temperature lock
(`sampling_omitted`). A guard test holds the table against every measured model,
dated snapshot names included.

### (2) Reasoning: a family for the display-era generations

`anthropic_adaptive_display` (ADR-245) renders a level as
`thinking: {type: adaptive, display: summarized|omitted}` plus `effort`, `none` as
`thinking: {type: disabled}` where the generation can switch it off, and
`provider_default` as nothing. `display` follows the intent's `exclude_from_output`.
The ladder is the Models API's (`low…xhigh…max`; no `none` on always-on generations,
so the admin UI never offers an off switch the API refuses), and
`ReasoningProfile.implicit_level` states the depth an empty request runs at — declared
only where the vendor documents it, so no other family changes. The effort travels in
`output_config` (merged with any `output_config` the escape hatch set), which is what
`ChatAnthropic` publishes: `inference_params` reads `output_config.effort` and a
disabled `thinking`, so the Article-12 row now carries the depth.

### (3) What each generation refuses is never sent

No `temperature` on a generation that refuses sampling, whatever the slot says, and
none while thinking is on (the older rule); `top_p` and the penalties never reach a
Claude model. Structured output now prefers native JSON for admitted schemas and
declared generations (amendment below); other schemas keep the tool path. Where a
forced tool is refused or would skip configured thinking, that path uses auto —
never a forced attempt that fails first. On the binding generations
the request carries the beta header and `block_binding.prefix_mismatch_behavior:
drop_block`, as a safety net for the one case the payload policy cannot see (a history
the state reducer trimmed in the middle of a tool loop).

### Amendment 2026-11-22 — An extraction requires an explicit result

Production lost an `OpenLoopExtraction` on Haiku 5.5 with adaptive thinking:
the optional tool request completed with no usable content and no tool call.
The model's empty answer is not an empty extraction. The final error also
claimed the model refused forced tools, although Haiku accepts them: forcing
skips adaptive thinking and the pinned LangChain client drops that choice.

`ClaudeSurface.accepts_json_schema` declares the native JSON capability beside
the other generation facts. `anthropic_schema.uses_native_json_schema` admits
fixed-shape schemas within the vendor's optional/union ceilings (as it then stood: what it
holds a schema to since is the amendment of 2026-11-25 (b)); dynamic keys,
recursive or unsupported grammar constructs retain the tool path. Nothing
changes the schema's defaults or discards its dictionary keys to fit a grammar.
The native path keeps thinking, effort, tracking and reasoning streaming. It
adds `structured_output_json_directive`, a versioned explanation of the wire
format, so task instructions about a structured tool do not conflict with JSON.

`structured_output_results.settle_native_result` validates the unmodified JSON
text, for buffered and streamed responses alike: LangChain's JSON parser can
complete truncated JSON before Pydantic sees it. An explicit provider refusal
remains a failure even when its text parses as a valid empty extraction. A complete
original result is accepted even at the token boundary; an incomplete result stopped by the budget
is refused before any repair (ADR-275). A final auto-tool miss carries its actual
validation reason and private diagnostic payload, never an invented 400.

References: [native JSON output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs),
[thinking and forced tools](https://platform.claude.com/docs/en/build-with-claude/thinking-tool-workflows).

### (4) The payload is shaped for the cache (`providers/anthropic_payload.py`)

The factory's request-payload hook runs ONE policy, `shape_claude_payload`:

- **The static prefix is marked wherever it is.** The system prompt is split at
  `DYNAMIC CONTEXT` whether it arrives as a string or as a list of blocks; a constant
  block before the prompt joins the cached prefix; a breakpoint a caller placed is
  kept. A prompt without the marker gets no breakpoint (ADR-284's convention).
- **The rolling breakpoint only where it is read**: a request offering more than one
  tool, or carrying a tool result, is a loop and gets the root-level automatic
  breakpoint; a single call does not. At four explicit breakpoints nothing is added
  (automatic plus four is a documented 400).
- **A previous turn's thinking is not replayed.** Thinking blocks of assistant turns
  before the last real user message are removed (the current tool loop keeps its own,
  as the API requires). On the binding generations a replayed block is a 400; on the
  generations that keep previous thinking it is billed as input on every later turn.
- **Only the 5-minute TTL is written** (measured: 89 % of LIA's cache reuse happens
  within five minutes); a test holds every breakpoint the policy writes to
  `{"type": "ephemeral"}`.

### (5) A cache write is billed at its price, on every path

`UsageTokens.cache_write` is the fourth count of the one usage reader: the part of
`prompt` written to the provider's cache. It is read wherever it is reported — the
generic `cache_creation` (what a call WITHOUT tools reports: measured, 5,076 written
tokens and no TTL keys) and the TTL breakdown langchain-anthropic fills when the
response carries one, which a TOOL-BOUND call does (measured: 23,097 under
`ephemeral_5m_input_tokens`, the generic key zeroed) — both shapes reach the ledger,
and nothing counts twice.
The count is neutral; **what a write costs is the tariff's**:
`CachedModelPrice.cache_write_multiplier`, set from the model's provider when the
price index is built — 1.25 for every Anthropic tariff
(`PROMPT_CACHE_WRITE_MULTIPLIER`) and every OpenAI one (section 7), 1.0 elsewhere.
`get_cached_cost_usd_eur`
adds `writes × input × (multiplier − 1)`, the input price being a time slot's where
one applies.

Every door that turns counts into euros takes the writes —
`get_cached_cost_usd_eur`, `record_node_tokens`, `track_proactive_tokens`,
`record_instance_llm_spend`, the metrics cost — and the carriers that hold counts
between a call and its price carry them (`TokenExtractor`, `TokenCaptureHandler`,
`ProactiveTaskResult`, `TokenAccumulator`, the heartbeat's two generators, the
meetings' `SynthesisUsage`, telephony's `SynthUsage`, the reminder's result, the
interest analysis and its Redis round trip, and the display summary `LLMUsage`).
`test_cache_write_reaches_every_price` walks `src/` and refuses a call to a pricing
door that does not pass the writes explicitly — `0` where the priced thing has no
prompt cache (characters, embeddings), where the explicit zero is the decision.

`TokenCaptureHandler` now counts through the one reader (cache reads out of
`tokens_in`), which ends the double billing of cached tokens on its four surfaces;
telephony's own subtraction went with it. The relayed peer message names the model
that answered. The two near-identical interest recorders became one that takes a
`UsageTokens` — the file had grown past its size cap. `calculate_total_cost_from_logs`,
which rebuilt costs from token columns and had no caller, is deleted: a cost rebuilt
from counts can no longer be right, since the write surcharge is not a column.

### (6) The catalogue, the prices, and the guards on the write path

The eight rows reach every instance by the reference seed AND migration
`c3e7a1f5d9b2` (production never replays the seed), provenance `verified`, guarded
equal; each tariff is the pricing page's (cache hits at 0.1x, 0.025x on Fable 5.1,
0.05x on Opus 5.5, stored as the cached price). A guard holds every Claude row's
sampling flags to the surface and its ladder to the family. The context-window table
lists the newer names first. `validate_thinking_token_budget` reads an empty level as
the profile's implicit depth, so a slot on an always-on or default-on generation with a
small `max_tokens` is refused like any heavy one — and the admin toast names that depth
instead of advising an off switch the model does not have. The admin UI documents the
three new families (`anthropic_4_7`, `anthropic_5`, `anthropic_always_on`).

### (7) OpenAI: the writes are priced, the static prefix is marked where the model accepts it

From GPT-5.6 on, OpenAI caches a prompt by breakpoint and bills a write at 1.25x the
input price (a 30-minute TTL, its only value); earlier models cache by automatic prefix
and charge nothing for a write. Measured the same day on the Responses API, two calls
per model sharing the real `response` static prefix:

| Models | Reports a write | Accepts `prompt_cache_breakpoint` |
|---|---|---|
| gpt-6-astra, gpt-6-sol, gpt-6-luna, gpt-5.6-sol, gpt-5.6-terra, gpt-5.6-luna | yes (`cache_write_tokens`) | yes |
| gpt-5.5, gpt-5.4-mini, gpt-5.2, gpt-5.1, gpt-5, gpt-5-mini, gpt-5-nano, o4-mini, o3, gpt-4.1(-mini) | `0` | no — 400 « not supported on this model » |
| gpt-4o-mini (Chat Completions) | no such field | not tried |

- **The price is one line**: `_CACHE_WRITE_MULTIPLIERS` gives OpenAI Anthropic's 1.25.
  The provider-wide rule is exact because a write is reported only where it is billed,
  and it keeps no list of models: a later generation that bills its writes is priced
  the day it is served.
- **The shape** (`providers/openai_payload.py`, applied by `ChatOpenAICached` to every
  request): the static prefix gets an explicit breakpoint, cut at `DYNAMIC CONTEXT` —
  a string content becomes two `input_text` blocks whose concatenation is the original
  text; a marker opening a system message puts it on the one before; no marker, no
  breakpoint. The request stays in **implicit** mode: explicit mode looks up explicit
  breakpoints only, and a tool loop reads its previous iteration through the implicit
  breakpoint and the earlier message endings that mode also looks up.
- **Only the declared families are sent one** (`gpt-6`, `gpt-5.6`, and a name
  continuing either with a dash): the field refuses every call of an earlier model, so
  a family is declared once measured, never read off a version number. A guard holds
  the catalogue's matches equal to the measured list — wider is an outage, narrower a
  model rewriting its whole prompt.
- **The cache key stops at the first marker too.** `compute_prompt_cache_key` hashed
  the pre-marker part of EVERY system message, so a second one without the marker —
  a ReAct turn's context blocks, a response's agent results — was hashed whole and
  changed the key on every turn. From GPT-5.6 on a key is a cache partition: a call
  sharing the previous one's static prefix read 0 tokens under a new key and 2,831
  under the same (gpt-6-luna). The key now covers what the breakpoint covers.
- The price follows what the vendor REPORTS and the shape what the model ACCEPTS, on
  purpose: a model the shape does not know yet is still billed right.
- No new probing surface: the only prefix the breakpoint makes shareable across
  accounts is the static part of a versioned prompt, public text in this repository.

### Measured

On Docker dev (2026-09-23), two calls through LIA's own chain — `get_llm` (payload
shaping), the tracking callback, `TokenExtractor`, `record_node_tokens` and the
pricing cache rebuilt from the dev database — on Sonnet 5 with a fresh static prefix:
the first WROTE 5,076 tokens and was recorded at 0.012884 USD, exactly the vendor's
arithmetic on the provider's raw report (72 × 2 + 5,076 × 2.50 + 5 × 10 per million);
the pre-change ledger would have recorded 0.010346. The second READ the 5,076 tokens
and was recorded at 0.0012092. Migration `c3e7a1f5d9b2` ran on dev: 8 rows, 8 tariffs.

The OpenAI half, through the same chain on gpt-6-luna and gpt-5.6-terra: the first
call WROTE 2,879 tokens and was recorded at 0.000363175 and 0.0072635 USD — the
published arithmetic, cache writes at 0.125 and 2.50 per million; the second READ
2,832 and wrote 47, recorded at 0.000037495 and 0.0007499 USD. Without the
breakpoint every call is a first one (gpt-6-luna: 0 read, 2,873 rewritten). With a
second, marker-less system message in front of the question, the same pair read 0
before the key change and 2,831 after it (the key identical on both calls).

## Stated limits

- **The per-call token columns do not carry the write count**; the cost does. A cost
  recomputed from `token_usage_logs` columns and a tariff is short by the surcharge on
  a call that wrote.
- **Only the 5-minute TTL is priced.** LIA never writes another (guarded); a write an
  operator forced to 1 hour through the `provider_config` escape hatch would be billed
  at 1.25x instead of 2x.
- **On GPT-5.6 and GPT-6 the tail is still written at 1.25x.** The implicit
  breakpoint covers the turn's data, the history and the question on every call, and
  only a call that repeats them reads it back — a tool loop's next iteration does, a
  single call's does not. Explicit mode would bill that tail at 1x, at the price of
  every read a tool loop makes.
- **The cross-turn cache of a ReAct call is bounded by its tool list.** Measured on
  dev (2026-09-23): the tools are 82 % of a turn's first call (70 schemas, ~22K
  tokens), and ADR-293's relevance selection changed the list between every pair of
  consecutive turns observed (Jaccard 0.67). Claude and OpenAI put the tools FIRST in
  the cached prefix, so the second of two turns reads nothing — and moving the
  per-turn context after the history does not change that (0 % in both shapes, real
  calls, 70 real schemas); with an identical list it reads 83 %, 91 % with the
  context moved. DeepSeek renders the system prompt BEFORE the tools: 5 % today,
  26 % with the context moved, 92 % with an identical list as well. Within a turn's
  loop the prefix is stable and read. A stable list is a trade against ADR-293's
  relevance: not decided here.
- The implicit depth is declared for the Claude generations alone; DeepSeek's default
  thinking is not (the validator is unchanged for it).
- Claude 4.7+ tokenizes about 30 % denser than earlier generations: local estimates
  (tiktoken) under-count those models; billing reads the provider's report.
- The retired `claude-3-5-*` rows stay active in the catalogue: deactivating them is
  ADR-244's retirement flow, not this change. The Mythos models are Project Glasswing
  only — absent from the Models API of an ordinary organisation — so not offered,
  though the surface already answers for their names. Fast mode and `inference_geo`
  are not used.

## Rejected

- **Reading only Anthropic's TTL breakdown to find a write.** Written first; the
  runtime probe showed the path LIA runs never carries it, so every write read as
  zero while a unit test agreed with itself.
- **A write price column in the tariff table.** The surcharge is a multiple of the
  input price on every Claude model; a column would be one more number to keep equal
  to its rule.
- **Keeping previous turns' thinking for cache stability.** The system prompt changes
  every turn anyway, and on the binding generations a kept block is a 400.
- **The 1-hour TTL.** Twice the write price, for reuse that happens inside five
  minutes.
- **A write multiplier per OpenAI model.** The first idea; the reporting measurement
  made it unnecessary — a model that does not bill a write reports none — and a list
  would have left the next generation unpriced until somebody remembered it.
- **OpenAI's explicit mode.** It bills a single call's tail at 1x instead of 1.25x,
  but looks up explicit breakpoints only: a tool loop would lose the implicit
  breakpoint and the earlier message endings it reads today.
- **A version rule (« 5.6 and later ») for the breakpoint.** It is OpenAI's own
  wording, but a model it misjudges refuses every call; a declared family costs one
  line once the next generation is measured.

## Amendment 2026-09-30 — Claude Sonnet 5.5 and GPT-6.1 Sol

Two models joined the catalogue (seed and migration `fc0147eeb095`, guard
`test_sonnet_5_5_and_gpt_6_1_sol_migration_guard.py`). Both names START with an older
model's name, and every rule table of this ADR matches by prefix: each would have
inherited its predecessor's rules in silence.

- **Claude Sonnet 5.5 is a seventh thinking shape** (`between_tools` in
  `core/claude_surface.py`, family `anthropic_between_tools`). Read on the vendor's
  migration guide and thinking reference, **not measured** — the Anthropic account had
  no credit left, and the owner forbids any other Anthropic call than the free model
  listing: `disabled` is a 400; the lowest setting is `thinking: {type:
  "between_tools"}`, which turns off the up-front thinking only (the notes written
  between tool calls still come back as thinking blocks); it takes no other field
  (`display`, a budget or `block_binding` beside it is a 400) and no effort above
  `high`. The ladder's `none` renders exactly that — no effort, the API default
  `high` being accepted — and `_degrade_thinking_binding` attaches the binding control
  to `adaptive` and `enabled` only (the vendor's rule), so a turned-off Sonnet 5.5 call
  goes without the drop-instead-of-refuse net: the prior turns' blocks are stripped
  anyway, and a head trim of the reducer inside one tool loop on an account created
  from 2026-08-31 is the stated residual risk. Everything else is Opus 5.5's surface:
  sampling and forced `tool_choice` refused, thinking bound to the conversation,
  implicit depth `high`. The row sits BEFORE the Opus 5 / Sonnet 5 row, whose
  `claude-sonnet-5` prefix would have sent `disabled` and forced the structured-output
  tool — two 400s. The Article-12 reader reads `between_tools` as the ladder's `none`.
- **GPT-6.1 Sol has no off switch**: « the none and minimal reasoning efforts are not
  supported » (model page), measured the same day — `none` is a 400 `unsupported_value`
  — so it joins Astra's rule, before the `gpt-6` prefix that would hand it Sol's
  `none`. It is a **cache family of its own** (`gpt-6.1` in `_BREAKPOINT_FAMILIES`),
  measured before it was declared (about 0.004 USD, budget approved): 1,454 tokens
  written at the explicit breakpoint, the same 1,454 read back by the next call. The
  family rule (the family itself, or the family and a dash) kept it out of `gpt-6`,
  as designed. Its cached input is 5 % of the input price (0.10 USD), not 10 %.

## Amendment 2026-10-08 — Claude Haiku 5.5 and Sonnet 5.5's cache read

Seed and migration `36ecac9a51ea`, guard
`test_haiku_5_5_and_sonnet_5_5_cache_read_migration_guard.py`. Everything below was read
on the vendor's overview, migration guide, effort and thinking references, pricing page
and release notes — **not measured** (no Anthropic spend).

- **Claude Haiku 5.5 takes Opus 5's thinking shape** (`default_on`): thinking on unasked,
  `disabled` accepted at `high` effort or below, a budget or `between_tools` a 400, five
  effort levels with `medium` unasked; non-default sampling refused. It is the first
  generation that **binds its thinking to the conversation AND accepts a forced
  `tool_choice`** (the response then opens on the tool call): the two columns of
  `ClaudeSurface` are independent facts, and the module no longer says one implies the
  other. The static window table gained its 1M (the 128K default answered before).
- **Haiku 5.5 is priced by prompt length**: 0.10 / 0.01 / 0.50 USD per million tokens
  « for prompts up to 100,000 tokens », 5x above. LIA carries the first tier only, the
  seed's convention for every tiered tariff (GPT-6 above 272K, Qwen), so above that size
  the recorded cost is lower than the bill; the vendor states neither whether cached
  tokens count toward the threshold nor whether the higher tier covers the whole request.
  Its 5-minute cache write (0.125) is the 1.25x multiplier already applied to every
  Anthropic tariff.
- **Sonnet 5.5's cache read fell to 0.10** (0.05x the input price, release note of
  2026-10-07; every other price unchanged). The migration retires the shipped 0.20 row
  only where it still holds that value — an administrator's price stands.

## Amendment 2026-11-11 — Claude Fable 5.2

Seed and migration `5cccb7a8d77f`, guard `test_claude_fable_5_2_migration_guard.py`; the
migration's statements run on a real PostgreSQL in
`tests/integration/test_claude_fable_5_2_migration.py`. The surface was read on the
vendor's overview, « What's new in Claude Fable 5.2 » and effort reference, then
**measured on the Claude API the same day** (the Models API and nine requests, budget
approved, 0.016 USD at list price):

| Sent | Answered |
|---|---|
| Models API | 1M in, 128K out; effort `low` to `max`; thinking `adaptive` only (`enabled`, `disabled` and `between_tools` unsupported) |
| `tool_choice` `tool` or `any` | 400 « tool_choice: type "tool" and "any" are not supported for this model » (`auto` with the same tool: 200) |
| `thinking: {type: "disabled"}` | 400 « "thinking.type.disabled" is not supported for this model » |
| `temperature: 0.5` | 400 « `temperature` is deprecated for this model » |
| a thinking block replayed after the `system` prompt changed | 400 « The block is bound to a different conversation » |
| the same, under `drop_block` and its beta header | 200, `input_transformations`: `thinking_dropped`, `prefix_binding_mismatch` |
| the same block, the prefix unchanged | 200, the block read (billed as input) |

The implicit `high` effort and the prices are the vendor's pages'.

- **Claude Fable 5.2 keeps Fable 5.1's surface**: thinking always on, `high` unasked,
  sampling and a forced `tool_choice` refused, thinking bound to its conversation. It
  joins that row of `core/claude_surface.py` instead of gaining one. Its name starts
  with `claude-fable-5`, so until the row named it the model resolved to **Fable 5's**
  surface, and the catalogue row alone made it selectable with two defects: the
  structured-output door forced its tool (a 400 on this model), and an earlier turn's
  thinking could be replayed to it (`anthropic_thinking` reads the same row) with no
  binding control beside it — refused by the model's own prefix check. The guard holds
  its surface, ladder and window to the vendor's pages, like Sonnet 5.5's and Haiku 5.5's.
- **Its prefix check applies to every account**, whatever its age — on Fable 5.1, to
  accounts created from 2026-08-31. The `drop_block` control and its beta header are
  accepted as before, and they always ride its thinking, which is never anything but
  `adaptive`: a stale block is dropped, not refused, and nothing changes in what LIA
  sends.
- **Only Fable 5.2 and Mythos 5.2 read its thinking blocks**; any other model drops
  them, unbilled. LIA sends no earlier turn's thinking back to a binding generation,
  so a slot moved to or from this model loses nothing it was sending.
- **The tariff is the list price**: 8 / 0.20 / 40 USD per million tokens, the cache read
  at 0.025x the input like Fable 5.1's, the whole 1M window at this one rate. The
  5-minute and 1-hour cache writes (10 and 16) are the 1.25x and 2x multipliers already
  applied to every Anthropic tariff; fast mode (16 / 80) is not used.

## Amendment 2026-11-24 — A schema any grammar accepts, and a refused shape sent once without one

Measured that day: Claude's native JSON refused, on every call, a schema of fourteen optional
properties (« Schema is too complex for compilation »), thirteen passing. The admission above
counts the vendor's EXPLICIT ceilings; the vendor also enforces internal limits on the compiled
grammar that no static count predicts (its structured-outputs page, « Schema complexity limits »),
and each optional property « roughly doubles a portion of the grammar's state space ». The door
raised the refusal and the feature it served stopped. Every slot may be set to any provider, and
OpenAI's strict schema, Gemini's constrained decoding and Ollama's `format` compile grammars too:
the decision covers every schema and every slot.

- **At the source**: every schema the door is given inherits `OutputSchema`
  (`infrastructure/llm/output_schema.py`). The schema SENT lists every property as
  required, admits no other key and carries no `default` (nested models alike); the READ is
  unchanged — a key the model left out takes its Python default, an extra key is ignored. Nothing
  optional is left to count against a grammar, and a fixed shape is also what OpenAI's strict mode
  admits. `tests/unit/test_output_schema_census_guard.py` finds every schema reaching the door
  (relays found by the AST, run-time sites and callable objects declared) and holds it to the base;
  its `LEGACY` set is shrink-only.
- **At the door** (`infrastructure/llm/structured_output_forms.py`): a refusal of the request's
  SHAPE — HTTP 400 or 422, before any byte — is answered by the SAME request sent once in the
  provider's tolerant form: its native door with no grammar where it has one (Claude's tool,
  offered under thinking and forced otherwise; OpenAI's non-strict function) when the refused form
  was the constrained one, else the prompt-engineered JSON, which sends no schema to any decoder.
  It is kept only if it validates; the first refusal is what is said when it fails too. The
  outcome classifies the refusal, never its words. What was accepted is remembered per (provider,
  model, schema) in the process, so the next call does not pay the refused round trip again
  (measured: a refusal took about 34 s to come back). A refusal no other shape heals (401, 403,
  404, 413) and one after the first streamed byte are said as themselves, as before.
- **Seen**: `llm_structured_output_outcomes_total` with the outcomes `form_rescued` and
  `form_refused`, on the panels that already read the counter, and the core alert
  `StructuredOutputFormRefused` (zero threshold, runbook). A rescued call is a degraded call: the
  cure is the schema.
- **Rejected**: lowering the admission ceiling to the count measured that day (a number the vendor
  does not publish and may change, and a schema of fewer optional properties can still be too
  large); falling back on every 4xx (an authentication or a size refusal is not healed by a form);
  reading the error's words.

## Amendment 2026-11-25 — Every schema sent to every family: the form each one reads

The census' `LEGACY` set is empty: every schema the door is given inherits `OutputSchema`, the
shape is given at SEND time to the whole tree (a nested model an API also publishes keeps its
own schema), and the door holds it again at run time (`require_fixed_shape`). Then every schema
was SENT to each family through the production door
(`apps/api/scripts/llm/structured_schema_proof.py`, a measurement, on the proof account). What
the first run refused, and what each refusal changed:

| Measured | Cause | Decision |
|---|---|---|
| OpenAI strict, 3 schemas: « 'oneOf' is not permitted », « array schema missing items » | A tagged union is published as `oneOf` beside a `discriminator`, a tuple as `prefixItems` with no `items`; the strict analysis judged both compatible | What a grammar compiles carries a tagged union as `anyOf` (its branches exclude one another by their tag) and a tuple as `items`, the union of its members, bounded by its length (`output_schema`). The strict analysis admits only the keywords documented or measured accepted, and no array without `items` (`strict_schema`) |
| Claude native JSON, 2 schemas: « The compiled grammar is too large » | Nothing optional and few unions: the vendor's « additional internal limits ». With every property required, schemas the optional ceiling used to keep on the tool path were admitted | The admission also bounds the SIZE. That day's bound — the nodes it walked, 69 compiled, 73 and 81 refused — was three points of one count; the unit the compiler refuses on was measured the same evening and replaced it (amendment (b) below) |
| Gemini function calling, 5 schemas: `MALFORMED_FUNCTION_CALL`, nothing produced; the same 5 returned a call when sent as Pydantic publishes them | A permissive decoder holds a call to `required` and has no way to write « none » | Only a `json_schema` request — one a provider COMPILES — carries the fixed shape. A DECLARED function (`function_calling`, the auto tool) carries the schema as Pydantic publishes it, its defaults saying what may be left out, its tuples as `items` (`output_schema.request_form`, decided by `native_form`) |
| Gemini function calling, the 2 tagged unions: a string, an unreadable tag or `MALFORMED_FUNCTION_CALL`, in every declared form (sixteen calls of sixteen) | Its adapter drops `oneOf` and `const` from a function declaration; as `anyOf` the call is malformed or its tag unreadable. Older than this amendment: these contracts never answered there | A union of objects is not declared as a function to Gemini: it is asked as prompt-engineered JSON from the start (`native_form.native_door_carries`), which answered four of four |
| OpenAI strict, an answer cut at the output budget read as « Pydantic validation failed », resent three times | The OpenAI SDK parses a Pydantic schema itself, inside the call: the cut JSON failed before any message existed | The provider's verdict is read from the HTTP body the adapter attaches to the exception, and from the Chat Completions parse's own type (`output_truncation.is_failed_parse_truncated`): a truncation, never resent (ADR-275) |

The whole census sent again (52 schemas, three families, 0.019 €) met no refused request shape:
OpenAI 52 of 52, Claude 51, Gemini 49. The others were answers the read refused: one schema's
content rule on both (the proof asked for one-word texts), and Gemini's two tagged unions —
which the fourth decision then moved to the prompted JSON, where both answered through the door.
The proof could not then say which of the two it had met, so it was given the means: its prompt
states, for each schema, the bounds the read enforces (several adapters move a bound out of the
schema they send, or drop it), and what a read refuses is filed by its KIND — a value that
broke a rule (`content_refused`, the proof's own fault), a shape that was not followed
(`shape_broken`, a decoder's), nothing readable (`no_answer`), by the refusals' types and
paths, never a word of the answer. Sent a last time (0.020 €): 52 of 52 on each of the three
families — 155 answers read, one cut at the proof's own output cap.
Ollama's `format` could not be reached from the development stack and stays unproven.

- **What 2026-11-24 rejected, and what stands**: a measured ceiling was rejected as the CURE, and
  it still is — the cure is the schema's form, and the tolerant form remains the net for what no
  measurement foresaw. The size ceiling is an admission of its own: without
  it, every worker's first call of an oversized schema was a certain refusal. It errs on one
  side only: a schema between the ceiling and the vendor's real limit loses the grammar's
  guarantee, never its answer.
- **Not decided here**: Gemini's native response schema (`json_schema`), which its adapter
  recommends over function calling. Measured on the two tagged unions it answered neither
  (« too many states for serving », an unparsable answer); moving the door to it is a decision
  of its own, with a measurement of the whole census.

## Amendment 2026-11-25 (b) — The size Claude's compiler refuses on, measured

The size ceiling above rested on three points of one count — 69 nodes compiled, 73 and 81 did
not — with no margin, and it counted what the admission happened to walk. The vendor says its
internal limits « do not reduce to a single dimension ». So the dimension was measured
(`apps/api/scripts/llm/claude_grammar_ceiling.py`, a measurement, on the instance's key: 344
requests, 183 accepted, 0.046 €). Each schema left in the door's own form
(`anthropic.transform_schema`) with one output token and thinking off: a refusal is an HTTP 400
before any token, an accepted request costs its input. Synthetic fixed-shape schemas grew along
ONE dimension until the answer changed — doubling, then bisection, each boundary asked twice —
then the three real schemas of the boundary were grown and shrunk the same way.

| Measured (largest that compiles / smallest refused) | Says |
|---|---|
| Six flat families — strings, integers, booleans, dates, enumerations of eight values, names of forty characters: 73 / 74 properties, each | A property weighs the same whatever its type, its format or the length of its name |
| The sectioned document with 2 048 more enumeration values still compiles; the slides with every value removed, and both with no description nor title, keep their verdicts | The values of an enumeration and every description weigh nothing |
| References to ONE definition of three strings: 70 / 71 (281 nodes once expanded). Eight definitions beside strings, each referenced once (53 / 54) or twice (45 / 46) | A definition is counted once however often it is referenced, and weighs by itself |
| Arrays of strings alone: 29 / 30. Beside strings: one array 71 / 72, eight arrays of arrays 41 / 42, eight nullable arrays 45 / 46, eight arrays of references 50 / 51 | An array weighs a property and a half, at each level |
| Unions beside strings: eight nullable 57 / 58, sixteen nullable 41 / 42, eight of two scalars 57 / 58, eight of three alternatives 53 / 54, eight of two objects 50 / 51, eight nullable references 54 / 55 | A union weighs half a property per alternative, `null` included |
| Inline objects of three strings 18 / 19, arrays of them 13 / 14 | An inline object weighs its properties and nothing more |
| The first boundary asked of a second model generation: 73 / 74 | The limit is the compiler's, not a model's |

**The size is linear**: 2 per property, 3 per array, 1 per alternative of a union, 1 per
definition reached, and a schema compiles up to 147. The twenty-three synthetic boundaries are
drawn exactly. So are the real ones: the sectioned document weighs 141 and compiles with three
more strings (147), not four (149); with one more array (146), not two (151); the query analysis
weighs 158 and compiles once six of its unions are removed (146), not five (148). The node count
was wrong both ways: it admitted thirty arrays (61 nodes), which the API refuses, and refused
seventy references to one definition, which compile.

**One measured point is missed, on the safe side**: the slides weigh 150 and compiled with one
union removed (148). The real weights lie slightly under the integers the boundaries draw; no
measured schema was admitted that the API refused.

**The published ceilings.** Seventeen parameters carrying a union are refused in the vendor's
own words (« too many parameters with union types »), and a definition is counted once: nine
references to a definition of two unions compile. Twenty-five optional parameters are refused
likewise — but 16, 20 and 24 optional strings alone answer « Schema is too complex » (24 after
more than three minutes), where 8 compile: the published 24 is out of the compiler's reach.

- **The admission's unit is the measured one** (`anthropic_schema.grammar_weight`, its four
  weights and the limit in `core/constants.py`). A schema is admitted up to
  `ANTHROPIC_GRAMMAR_MEASURED_LIMIT` less `ANTHROPIC_GRAMMAR_MARGIN` (147 − 4). The margin is
  what the measurement leaves open: each weight was drawn to a range only (an array under 3.104,
  an alternative under 1.063, a definition under 1.25), and on a schema built like the largest
  ones sent — twelve arrays, ten alternatives, eight definitions — those ranges add up to 3.9.
- **No optional property is admitted**, whatever the published ceiling says: the door sends
  fixed shapes, and the unit holds for them alone.
- **The union ceiling counts a definition once**, as measured.
- **Held**: `tests/unit/infrastructure/llm/test_anthropic_schema.py` rebuilds the bench's own
  families and holds the weight to every boundary they drew; a family added to the bench must
  bring its boundary there.

What it changes: no verdict of the census (49 schemas of 52 admitted; the slides and the query
analysis keep their tool path, the sectioned document is admitted two units under the ceiling).
A schema made of references is now admitted where the node count refused it; one made of arrays
is refused where the node count sent it to a certain refusal.

**Stated limits.** The unit was measured on fixed shapes, five kinds of scalar and the
constructs Pydantic writes for the census; `allOf` and patterns are not admitted at all. The
vendor may move its limit: the tolerant form stays the net, `StructuredOutputFormRefused` the
signal, and the bench the way to measure again (about 0.05 €).

**Rejected**: the node count kept with a margin (it under-weighs arrays, over-weighs unions and
counts a shared definition at each reference); a register of schemas proven to compile, keyed
by their shape (a contributor without a provider key could no longer change a schema);
weighing optional properties (each « roughly doubles a portion of the grammar's state space »,
and the door sends none).

## Amendment 2026-12-21 — Claude Opus 5.6 and Claude Sonnet 5.6

Seed and migration `35eb3a80c073`, guard `test_claude_5_6_migration_guard.py`; the
migration's statements run on a real PostgreSQL in
`tests/integration/test_claude_5_6_migration.py`. Everything below was read on the vendor's
models overview, both migration guides, the thinking, effort, structured outputs, server
tools and refusal references and the pricing page. Each model's card
(`GET /v1/models/{id}`, not billed, read on 2026-12-22 with the dev instance's key) confirms
the identifier, the 1M window, the 128K output, images, native JSON output, the effort
levels and the thinking types: `adaptive` alone. **Measured on 2026-12-22** (0.53 EUR, granted
by the owner): each accepted the 61 schemas of the census, in the form LIA sends them. How a
declined request comes back was met the same day (ADR-310 amendment 2026-12-22); how an unmatched
output does is read, not measured. **Measured on 2026-12-23** (0.48 EUR, granted by the
owner): the four production prompts whose answer holds a `reasoning` field — query analyzer,
plan validator, confirmation classifier, initiative — built by the production code on small
fictional inputs and asked through the door on each slot's own settings, were answered 24
times of 24 by Opus 5.6, three times each at `low` and at `medium`: the field written every
time, no `refusal` stop. The Sonnet was not asked.

- **Both keep Opus 5.5's surface, the Sonnet included**: thinking always on, `medium`
  unasked, sampling and a forced `tool_choice` refused, thinking bound to its conversation,
  on every account like Fable 5.2's. Sonnet 5.6 leaves Sonnet 5.5's shape: `between_tools`
  is a 400 on it, so its ladder has no `none`. They join Opus 5.5's row of
  `core/claude_surface.py` instead of gaining one. Until the row named them, both resolved
  to the Opus 5 / Sonnet 5 row, whose prefixes start their names, and the catalogue row
  alone would have made them selectable with two certain refusals (a slot stored at `none`
  sent `disabled`; the structured-output door forced its tool on every schema it sends as
  one) and no binding control beside their thinking.
- **An output the provider declares unmatched is discarded, never repaired.** With
  structured outputs, both models may stop on `schema_enforcement_failed`: HTTP 200, billed,
  the content missing, cut or wrong. « Discard the invalid output, and retry a limited
  number of times » (migration guides). LIA read that verdict nowhere, and the mechanical
  repair of the native JSON door closed `{"items":[` into a valid empty extraction: a
  failure filed as « nothing found » (the failing test came first).
  `output_truncation.is_schema_unmatched` reads it, and `settle_native_result` rejects the
  answer before any parse and any repair, complete JSON included. It is neither a truncation
  nor a refusal, the two verdicts nothing resends (ADR-275): the same request may be
  answered the next time, so `get_structured_output_with_retry` asks again within its bound,
  and a caller that does not retry degrades as for any unusable answer. The vendor says the
  same of strict tools; LIA sends none to Claude.
- **A request carries both halves of a search the provider runs, or neither**: the rule and
  the defect it closes are ADR-404's (amendment 2026-12-21).
- **The refusal category `cryptanalysis`** joins the closed vocabulary of
  `output_refusal.py` (Opus 5.5 and the 5.6 pair state it; the SDK's type does not list it
  yet). An unknown category is still read as the bare refusal.
- **The tariffs are the list prices**, the 5.5 pair's: 4 / 0.20 / 20 USD per million tokens
  for Opus 5.6, 2 / 0.10 / 10 for Sonnet 5.6, the cache read at 0.05x the input, the whole
  1M window at this one rate. The 5-minute and 1-hour cache writes (5 and 8, 2.50 and 4) are
  the 1.25x and 2x multipliers already applied. No introductory rate is published, and the
  batch discount is not expressed: LIA sends no batch.
- **Opus 5.6 requires the vendor's 30-day data retention**, as the Fable 5 family already
  did; Sonnet 5.6 does not. An account under the standard retention meets it. An
  organization under zero data retention that the vendor has not admitted gets a 400 on every
  request: the setting is the operator's account's, LIA neither reads nor changes it.

**Stated limits.** The vendor advises using a JSON answer at `end_turn` only; LIA keeps the
exception ADR-275 chose, a complete and valid JSON under the `max_tokens` verdict. It also
advises about twice the expected output in `max_tokens`: a slot's budget is its
administrator's (`llm_config_overrides`), and nothing here raises it.
