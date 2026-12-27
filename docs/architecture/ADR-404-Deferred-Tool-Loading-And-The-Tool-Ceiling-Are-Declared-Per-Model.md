# ADR-404: Deferred tool loading and the tool ceiling are declared per model

**Status:** Accepted, 2026-12-07 — owner request of 2026-12-07: declare for each model whether
it accepts deferred tool loading, with groups matching LIA's domains; let the models that do
not fall back on a declared maximum number of tools; qualify every model the database holds
from the vendors' official pages, the attribute imported and exported by the workbook; and
withdraw frequent exchanges where a model fails on the whole catalogue and defers nothing.
Journal: [the deferred tool loading plan](../superpowers/plans/2026-12-07-deferred-tool-loading.md).
Builds on [ADR-308](ADR-308-ReAct-Cross-Turn-Prompt-Cache.md),
[ADR-311](ADR-311-Exchange-Rhythm-Is-The-Persons-Choice.md), [ADR-244](ADR-244-LLM-Catalogue-Truth.md) and
[ADR-293](ADR-293-React-Tools-Bound-By-Relevance.md).

## Context

Frequent exchanges (ADR-308, ADR-311) bind EVERY ReAct tool on every turn, so the next turn
reads the prefix back from the provider's cache. The catalogue has grown to 369 tools,
78K to 125K tokens of schemas depending on the tokenizer. Measured on 2026-12-07, with paid
calls through LIA's own factory and the ReAct node's path, one question with every tool bound:

- many models refuse that request — HTTP 500 (gpt-6-luna, gpt-6.1-sol, gpt-6.2-sol,
  gpt-5.6-sol, gpt-5.3-codex, o3, gpt-5-mini, gpt-5-nano), HTTP 400 (gpt-4o and gpt-4o-mini:
  « Expected an array with maximum length 128 »), a lost connection (gpt-4.1-mini, o3-pro), or
  a response `incomplete` (reason `max_output_tokens`) with **no token billed and no error**
  (gpt-6-sol, gpt-6.1-terra, gpt-6-astra, gpt-6.2-astra, gpt-5.4-mini, gpt-4.1). LangChain raises
  nothing on the last form: the loop would read an empty message as a cut answer (ADR-275);
- every one of them accepts 128 tools (29K tokens);
- 369 MINIMAL tools pass on gpt-6-luna where 369 real ones fail: the limit is the volume;
- every Gemini model refused every request binding LIA's reminder and routine tools —
  `nth_weekday` is a pair, published as `prefixItems`, which Gemini's function declarations do
  not read (« items: missing field »). A ReAct turn on Gemini binding one of those tools
  failed, and every frequent one did.

Two vendors offer deferred tool loading, documented on their own pages the same day: OpenAI's
`tool_search` with namespaces (« In the Responses API, only gpt-5.4 and later models support
tool_search »; loaded tools are « injected at the end of the context window » to preserve the
cache) and Anthropic's tool search tool with `defer_loading` (Claude 4.5 and later; deferred
tools are excluded from the system-prompt prefix). Google's tool retrieval is a preview of the
Interactions API only (« The generateContent method doesn't support it »). DeepSeek, Qwen and
Ollama offer none.

## Decisions

1. **Two catalogue columns, declared, never imported**: `llm_models.supports_deferred_tools`
   (the vendor defers tool loading for this model on the API LIA calls it through) and
   `llm_models.max_tools` (the most tools LIA may bind to one request eagerly; NULL = no
   known ceiling), `ck_llm_models_max_tools_positive`. No vendored registry carries either
   (the catalogue sync's exclusion test names them). Migration `fe468ff245d8` qualifies the
   rows an instance holds; the seed bundle's own block sets the rows a fresh install inserts,
   a guard holding the two lists equal (`test_tool_capacity_migration_guard.py`). The admin
   model form and the workbook (schema version 6) edit both; an emptied ceiling travels as its
   clearing (`clear_max_tools`), as an emptied cached price does.
2. **One mechanism per provider, never per model** (`infrastructure/llm/tool_deferral.py`,
   `DEFERRAL_MECHANISMS`): OpenAI declares every function deferred inside one namespace per
   group plus the hosted `tool_search`; Anthropic declares the BM25 search tool, never
   deferred, then every tool deferred with its group's label leading its description, the
   groups announced in the system prompt. One rule says where the flag means something
   (`deferral_admissible`: a model that calls tools, of a provider LIA has a mechanism for):
   the write path refuses it elsewhere (`DeferredToolsUnsupportedError`, a 400), the
   workbook's preview names the row first (`deferred_tools_unsupported`), and the form
   disables it, from a list a contract test pins to the backend.
3. **Groups are LIA's domains** (`nodes/react_tool_binding.tool_groups`): one group per
   `DOMAIN_REGISTRY` domain, with that domain's own description; a domain whose tools declare
   several binding units is one group per unit (the settings hold 203 tools in 44 units, and a
   hosted search loads a group WHOLE); a tool of no domain joins its agent's group, described
   by what its tools are for. Groups follow the tools' order, so the bytes repeat from one turn
   to the next. Namespace names carry the `lia_` prefix: `browser` is a reserved namespace
   (HTTP 400, measured). Anthropic reads the groups in a `ToolGroups` section placed at the end
   of the prompt's STATIC part, which frequent exchanges keep leading and cached.
4. **One door for the capacity** (`core/tool_capacity.py`): `slot_tool_capacity` (deferral and
   ceiling of the slot's model, deferral only where a mechanism exists), `eager_tool_ceiling`
   (the operator's cap lowered to the model's ceiling), `every_tool_token_budget` (moved here
   from the selector), `frequent_exchanges_supported`. The agents' boot step publishes the
   instance's ReAct catalogue (count and schema tokens), which the forecast reads; an account's
   own catalogue differs (the connectors it lacks, the personal MCP servers it adds), so its
   turn still checks its own count and counts a fallback.
5. **Frequent exchanges need a model that takes every tool**: deferred, or the instance's whole
   catalogue within the eager ceiling a turn applies (the operator's cap lowered to the model's)
   and the allowed share of its window — a rhythm every turn would fall back from is not
   offered. Otherwise the effective rhythm is occasional — the one reader
   `effective_exchange_rhythm` applies it, so the turn, the runtime context and the
   profile agree — the stored choice stays (a switch removes the capability, never the record),
   the API refuses to write « frequent », the profile publishes `frequent_exchanges_available`
   and the usage settings disable the option with the reason.
6. **A deferring model is always offered every tool deferred** on a frequent turn: same
   success as binding everything where both work (12/12 on the bench), 8 to 20 times fewer
   input tokens. The ceiling bounds every EAGER binding of the loop — the relevance selection
   and the degraded path that binds everything without a ranking. A frequent turn whose account
   holds more tools than the ceiling keeps the relevance selection, counted
   (`react_cross_turn_cache_fallback_total{reason="model"}`). How each turn offered its tools is
   counted (`react_tool_binding_total{shape}`, panel « ReAct Tool Binding (by shape) »).
7. **A tool reaches Gemini in the published schema, made portable**
   (`providers/gemini_chat.portable_schema`): a tuple's `prefixItems` becomes `items` (its one
   item schema, else `anyOf` of the distinct ones), its length bounds kept. The canonical
   schemas and the semantic registry (ADR-335) are untouched.
8. **A new model is measured, not assumed**: `scripts/llm/tool_capacity_proof.py` asks the
   whole catalogue eagerly, then one tool and `DEFERRED_TOOLS_PROBE_CEILING` tools on a refusal,
   and, where a mechanism exists, deferred requests whose tool must be found. It writes
   nothing; an administrator sets the two columns.

## Measurements (2026-12-07, dev, paid calls)

**The whole catalogue, eagerly** (369 tools): accepted by gpt-5, gpt-5.1, gpt-5.2, gpt-5.4,
gpt-5.5, gpt-5.6-luna, gpt-5.6-terra, deepseek-flash, deepseek-v4-flash, deepseek-v4-pro,
every Qwen 3.6-4 model, every Gemini model still served (after decision 7) and
claude-haiku-5-5. Refused, then 128 accepted: the models named in Context — their ceiling is
128. gpt-5-pro and gpt-5.2-pro were not probed (over a dollar a passing probe): they carry the
ceiling every measured model of their vendor accepts.

**Deferred search** (twelve French requests, the expected tool called within the turn):

| Model : shape | Found | Input tokens per turn |
|---|---|---|
| gpt-6-luna : namespaces | 11/12 (1 lost connection) | 17.7K |
| gpt-5.6-luna : namespaces | 12/12 | 21.2K |
| gpt-5.6-luna : every tool bound | 12/12 | 176.5K |
| gpt-6.2-sol : namespaces | 12/12 | 17.6K |
| claude-haiku-5-5 : BM25 alone | 9/12 | 13.8K |
| claude-haiku-5-5 : BM25 + groups | 12/12 | 20.6K |
| claude-haiku-5-5 : regex + groups | 10/12 (1 lost connection) | 29.2K |
| claude-haiku-5-5 : every tool bound | 11/12 (1 lost connection) | 412.2K |
| claude-sonnet-5-5 : BM25 + groups | 11/12 (1 lost connection) | 15.4K |

**End to end** (the chat route, the whole graph, real models, the proof account, frequent
exchanges, three cases including a two-turn one): gpt-6-luna deferred 3/3, claude-haiku-5-5
deferred 3/3, deepseek-flash every tool bound 3/3 (120K to 126K tokens read from cache per
call), gpt-5-mini withdrawn to occasional with no error (its two misses are the model's own
choices of place, the right tools bound).

## Consequences

- What changes for a model that defers: a frequent turn carries the groups, not the schemas,
  and loads what it searches — its first call costs 5K to 17K tokens instead of 78K or more.
- What is lost: nothing measured. A deferred request still SENDS every definition (both
  vendors need them to search): the request body stays about 470 KB, as binding everything did.
- Limits: the MCP sub-loops (`mcp_react_agent`, `mcp_app_react_agent`) bind one server's tools,
  never the catalogue: the ceiling does not bound them, and a server wider than its model's
  ceiling fails as before. Gemini's deferral is not used (another API, in preview). The
  frequent-exchanges forecast reads the instance's catalogue, never an account's (whose personal
  MCP servers can make it larger): the turn still
  checks its own count.
- Observed, not treated here: in DEV about one call in forty with a body near 470 KB ends with
  « Server disconnected without sending a response » (OpenAI and Anthropic, eager or deferred);
  in production, one lost model call in fourteen days, none on ReAct. Ten models active in the
  catalogue are no longer served by their vendor (claude-3-5-haiku-20241022,
  claude-3-5-sonnet-20241022, o1-mini, gpt-4o-search-preview, gpt-4o-mini-search-preview,
  computer-use-preview, gpt-5-search-api — refused by the Responses API —, qwen3-max,
  gemini-2.5-flash-lite, gemini-4-argon): the catalogue's retirement procedure (ADR-244)
  decides.

## Amendment 2026-12-07 (b) — an earlier turn reaches a model as what it SAID; a paused turn goes on

**Measured regression (dev, the same day).** A Claude turn called a LIA tool AND searched
for tools in one reply; the vendor returned the search's `server_tool_use` in that reply
and its `tool_search_tool_result` at the head of the NEXT reply, the turn's answer. On the
next turn the history kept the answer whole and dropped the reply that carried
`tool_calls` — the search's other half. Every later call of the conversation was refused
(« Each `tool_search_tool_result` block must have a corresponding `server_tool_use` block
before it »): the thread was wedged. Production, without deferral, was not affected.

**The rule.** The conversational door, `filter_conversational_messages`, already kept a
conversation and not its execution — but judged a reply by its `tool_calls` alone, and this
ADR put a second kind of execution INSIDE the answer. An earlier reply now reaches a model
as what it said: its words (`SPOKEN_BLOCK_TYPES`, `infrastructure/llm/tool_call_blocks`),
and a reasoning block only before the words it led to (a reasoning item must be followed by
what it produced; the reasoning behind a removed call goes with it). Every other block —
any tool's use or result, client, server or hosted, and any type nobody declared — is
execution traffic and stays in its turn. A reply with no such block passes by identity (no
byte of an older history changes); one left with no words leaves the history. The current
turn is untouched: a loop replays its own traffic whole.

**Measured on the real API** (claude-haiku-5-5, a synthetic history in the observed shape,
through the real window and binding): the door neutralized, the measured 400; the door
active, an answer. A COMPLETE pair kept in an earlier reply was accepted even with no search
tool bound — a prediction of ours this disproved — but it loaded the referenced tool again
(4 800 input tokens against 3 259 once the door keeps the words). Converted for another
provider, an earlier Claude reply breaks: Gemini's converter raises (« Unrecognized message
part type: server_tool_use »), the Chat Completions one forwards it raw; the Responses one
drops it. `test_react_history_provider_traffic.py` runs the window then the three
converters, and fails on the old door. On OpenAI (Responses API, real item ids) every shape
met was accepted once projected — no reasoning, reasoning right before the message, and
reasoning only before the search (the message kept without its reasoning) — at 545 to 564
input tokens against 3 161 to 3 478 for the raw reply, whose search reloaded the tools.

**A paused turn goes on.** A vendor running a tool itself may pause a long turn
(`stop_reason: "pause_turn"`); the reply is unfinished and the turn continues once it is
sent back as is. `output_truncation.is_turn_paused` reads that verdict beside the truncation
one; the router sends such a reply back to the model after any calls it carries ran, the
budgets of `react_exit_reason` still bounding it, and a loop that stops on one reports a cut,
never a finished answer (`loop_cut_reason`). A real pause cannot be forced; its faithful
stand-in was measured — a real reply (thinking on) cut right after its `server_tool_use`,
sent back as the last message: the vendor ran the search and finished the answer, and the
next turn, whose history dropped the paused reply (no words) and kept the continuation as
its thinking and text, was accepted.

**Not treated.** A reducer that trims the head INTO a very long turn could still separate
the two halves of a pair inside that turn — the same class as a tool call and its result,
older than this ADR.


## Amendment 2026-12-12 — a model that defers does so on every turn, whatever the rhythm

**Measured** (ReAct audit of 2026-12-12, production, 7 days, aggregates read-only): 90 ReAct
turns out of 92 ran as occasional exchanges, the choice of every active account. Each bound
about a hundred tools by relevance (ADR-293; 104 at the median: the detected domains', two per
other family, the semantic tail), about 50K tokens of schemas on every call, and left some 350
tools out of reach for the whole turn, while the slot's model defers tool loading. Decision 6
scoped deferral to frequent turns, the problem it solved; nothing measured tied it there.

**The rule.** `react_turn_layout.deferred_tool_loading()` reads the slot's model alone
(`slot_tool_capacity(REACT_SLOT).defers`): a model that defers is offered every tool deferred on
every turn, and the setup that selects and every call that binds read that one answer. The
rhythm keeps what it decides: where the turn's context sits, how the history drops, the cache
horizon, and, for a model that does not defer, every tool or the relevance selection.

**Measured before the change** (dev, the 14 days to 2026-12-12, counts only): since the fix of
amendment (b), 63 deferred turns and 259 model calls answered, none lost, none refused; the six
refusals of the period all fell on 2026-12-07 at 13:31, the wedge amendment (b) fixed that day.
The lost connections observed above with a body near 470 KB did not recur in real use (0 of
259). A lost answer is still never relaunched (ADR-221): after the deployment, production
watches `llm_api_calls_total{node_name="react_call_model",status="error"}`.

**What changes**: on an occasional turn with a deferring model, no call carries the hundred
schemas of the relevance selection (about 50K tokens in production) — the groups, then the
schemas of what the model loads — and every tool is within reach;
`react_tool_binding_total{shape="deferred"}` counts those turns. The occasional option's
description and the FAQ say it, in the six languages.
**What does not change**: a model that does not defer (the relevance selection of ADR-293, the
ceiling); frequent exchanges; the administrator's lever, `llm_models.supports_deferred_tools`,
which withdraws deferral from every turn at once.

**Proofs**: `tests/unit/domains/agents/nodes/test_react_turn_layout.py::TestDeferredToolLoading`
(the model alone decides; the setup node, run whole, declares every tool deferred on a turn of
either rhythm, and a mutant restoring the rhythm gate fails it);
`tests/unit/domains/agents/services/test_react_tool_selector_every_tool.py::TestDeferred` (every
tool, whatever the rhythm, above every count and window). Real turns in dev, 2026-12-12 (the
proof account in occasional exchanges, the chat route, the slot's deferring model): a percentage
and a date asked together — 359 tools declared, none bound eagerly (`bound_tool_tokens` 0),
`calculate` and `date_time` loaded and called in one message, the right figure in the answer;
« what are my routines » — `get_lia_routines` found at the first call (the recovery pass that
followed is ADR-310's, unchanged).

## Amendment 2026-12-21 — both halves of a search, or neither

**The defect**, older than the models that brought it to light. A Claude reply may call a
LIA tool AND search in one go. The search is then left pending: the API runs it on the next
request and opens the next reply on its result, provided the tools' results come back alone
(« Reply to those responses with only `tool_result` blocks, or the request returns a 400
error », Opus 5.6 migration guide, which adds that this model mixes the two more often than
Opus 5.5). Two things the loop does on purpose broke that promise:

- a note the person joins to the turn (ADR-385) is shown right after the tools' results, and
  the adapter puts both in one user message: that call is refused, and so is every later one
  of the turn, since the note keeps its place and the search never got its result;
- a recovery pass (ADR-310) takes the draft out of the thread. A draft that opened on the
  search's result takes it away, and the call before it stays alone.

The case this ADR had left untreated is the same class: the reducer that trims the head into
a very long turn leaves a result without its call.

**The rule.** `providers/anthropic_server_tools.whole_server_exchanges`, called by Claude's
request hook, sends both halves of an exchange or neither. A call stays when its result
follows it in the request, or when it is in the last reply and nothing but tool results
comes after (a paused reply sent back as is included): the API completes it then. Anything
else goes, and the model searches again if it still needs to. The decision reads the request
alone, so it is the same at every later call of the turn: what precedes the loop's thinking
does not move, which a generation that binds it checks (ADR-306). A dropped block is logged
by its count (`claude_unpaired_server_blocks_dropped`).

**Proofs**: `tests/unit/infrastructure/llm/providers/test_anthropic_server_tools.py` writes
the vendor's rule as an oracle and applies it to what the real client would send, through the
loop's own note and recovery builders; six of its cases failed before the change. Not
measured on the real API (no paid call).

**The Claude 5.6 pair defers its tools** (`supports_deferred_tools`, migration
`35eb3a80c073`): both are named in the tool search tool's compatibility table.

**Measured on 2026-12-22** with decision 8's probe (2.24 EUR, granted by the owner). Both accept the
whole catalogue eagerly, 378 tools. Deferred, Sonnet 5.6 found and called its tool in two requests
of two. Opus 5.6 declined both, for the prompt and not for the tools: the probe carries the loop's
own, which asked it to write its reasoning. Without that passage it found its tool twice of two.
The passage is no longer sent to these models (ADR-310 amendment 2026-12-22); the probe has not been
run again since, and `--deferred-only` asks that half alone.

## Amendment 2026-12-23 — a function LIA binds says `strict: false`: its optional parameters stay optional

**The question** the dependency uplift of that day left open. From langchain-openai 1.8 the
library writes `strict: false` on a function tool nobody gave a mode; LIA had kept its request
as it was — the key absent — until the two forms were measured on real answers (owner's
go-ahead for the measurement, 2026-12-23).

**What the vendor says** (function calling guide, read that day). On the Responses API a
tool sent WITHOUT the key is normalised into strict mode when its schema allows it, and
falls back to non-strict otherwise, the response echoing it with `strict: false`;
`strict: true` on a schema that does not meet the requirements is refused; `strict: false`
keeps best-effort calling.

**Measured** on the development instance with LIA's own client and payload, the response
object read whole (`gpt-5.4-mini`, `gpt-5.6-luna`, `gpt-6-luna`, levels none and low;
252 billed requests, 0.24 EUR):

- **Every registered tool, 379 of them.** Key absent: 352 resolved strict, 27 fell back
  (`if`/`then`, `allOf`, `oneOf`, `minProperties`, `prefixItems`, `uniqueItems`); of the 152
  tools with optional parameters, 149 were resolved strict. `strict: true`: 24 refused, and
  one refused tool refuses the whole request.
- **A tool resolved strict has every parameter required.** The weather tool came back with
  `required: ["location", "units"]`, `units` being a plain string with a default.
- **Five read tools, three arms asked in turn** (36 calls per arm): every call valid against
  LIA's own schema in the three arms. Key absent or `true`: no optional parameter was ever
  left out. `false`: 3 to 8 left out of 15.
- **Six rich tools, four of them tools that act** (never executed, 24 calls per arm): every
  call valid in the three arms. Key absent: none of 69 optional parameters left out (43 to
  47 written null, 22 to 26 given a value) and about 520 output tokens for six calls;
  `false`: 57 to 60 left out and about 230 output tokens. Only the strict arms produced
  `calendar_id: "primary"` on an event creation — one provider's identifier, where the tool
  resolves the person's own calendar — `repeat: "once"`, and more often a search radius.
- **Deferred tools** (namespaces and the hosted search): the API accepts `strict: false`
  inside a namespace and echoes it; the same split (none left out against 38 to 40, 408
  output tokens against 215), the search and the call unchanged.
- The key written costs 3 to 7 % more input tokens on the tools' part of the prompt, which
  is cached with the prefix.

**The decision.** Every function LIA binds on the Responses API says `strict: false`, unless
it names its mode:

- a tool bound eagerly takes the library's default: LIA's override in
  `providers/responses_adapter.py`, and its import of a private switch of the library, are
  gone;
- a deferred function is built by `llm/tool_deferral._deferred_function`, which writes it —
  the library's default stops at the functions at the top of the list;
- a SCHEMA answered through a function (`with_structured_output(method="function_calling")`)
  keeps the implicit mode, as the library leaves it: that is structured output, checked
  against its schema, not a tool the model may call.

What it changes for a deployment on OpenAI models: the model leaves out what the request
did not say, as it does on every other provider, and the tool's own defaults apply. Nothing
changes for the other providers.

**Rejected.** Keeping the key absent: the mode of each tool is then decided by the vendor's
normaliser (352 against 27, moving with a schema keyword), every optional parameter is
forced, and the override rested on a private name of the library. `strict: true`: 24 tools
refuse it, and it measured no gain in validity.

**Proofs**: `tests/unit/infrastructure/llm/providers/test_responses_adapter_native.py` (on
the wire: a bound tool, a tool that names its mode, a deferred tool inside its namespace, a
schema answered through a function) and `tests/unit/infrastructure/llm/test_tool_deferral.py`.
The bench was a throwaway kept outside the repository; its method is the one above.

## Amendment 2026-12-25 — what a group says leaves no tool out

**The defect, measured.** Two questions about something said in an earlier discussion were asked
on the development instance, one per engine (two turns, 0.02 EUR, granted by the owner), the
ReAct slot on a model that defers. The pipeline answered right: its planner reads the tools of
the domain. The ReAct loop searched the memories five times, then the calendar, the mail and
the files, never the past discussions, and answered that no trace was found, which was false.
The logged request says why. With every tool deferred the model starts with the groups' words
and nothing else, and the `memory` group said only what LIA REMEMBERS; the tool that reads what
was said, `search_conversations_tool`, is in that group and nothing told the model. A tool the
announcement leaves out is a tool the model takes LIA to lack: it never searches it.

**Where it comes from.** A domain's description is written to ROUTE a request, and it goes
stale the day a tool joins the domain. Three had become false or half true, each true when it
was written:

| Domain | What its description said | Written | The tool that joined |
|---|---|---|---|
| `memory` | what LIA remembers, nothing of what was said | 2026-09-25 | `search_conversations_tool`, 2026-11-14 |
| `sms` | « No sending » | 2026-10-20 | `send_sms_tool`, `reply_sms_tool`, 2026-11-28 (ADR-394) |
| `telephony` | « NOT for […] reading past call history » | 2026-07-17 | `get_calls_tool`, 2026-08-02; `call_me_tool`, 2026-09-16 |

Decision 8's probe could not see it: it asked for two tools whose groups say them. The
question the turn missed is now its third.

**The extent**, counted without a model on the whole catalogue (every flag on: 382 tools, 86
groups). 39 groups carry a domain's own words, and the bound on a namespace's description cut
28 texts short, 23 of them lists of what the tools are for. Said neither by their purpose nor by
their name: 166 tools in the prompt's announcement, 273 in the namespaces.

**The rule.** One function says what a model reads of a group before it loads any tool of it,
for both mechanisms: `tool_deferral.group_announcement`. The group's words come first, then the
names of its tools, unless the words are made of what each tool is for
(`ToolGroup.says_every_tool`) and are whole. In a namespace the words keep their bound and the
whole text takes a second one (`DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS`), which every group
of LIA's own catalogue fits; a personal MCP server that brings dozens of tools may be cut, between
two names, and the cut is marked. A namespace names only the tools the turn offers. The
`ToolGroups` line says what the names are, and that a tool named there must still be searched.

**The three descriptions are corrected**, because the pipeline's query analyzer reads them and
nothing else of a domain. Other domains leave tools out without denying them (contacts, e-mail,
calendar, files, weather, tasks): the loop now names them, and amendment (b) rewrites their words
for the analyzer, with measures.

**What it costs**, counted: the prompt's announcement goes from 7,022 to 7,964 tokens, in the
cached prefix; the namespaces' descriptions from 4,957 to 7,247. Grouping and wording stay
under 5 ms a call.

**What is seen.** The question that failed was asked again that evening, once, on the same model
and settings, amendment (b) in place (0.012 EUR, granted by the owner): the loop called the tool
of past discussions first, found the message and gave the three facts. The probe then asked both
vendors its three questions over the whole catalogue (382 tools, 0.008 EUR): each model found and
called the three tools, the third being that one. OpenAI therefore takes a namespace described by up to 1,023
characters, where LIA had sent none longer than 400; it publishes no maximum (its public API
specification, read that day, states none), so the bounds stay LIA's own. Twenty-four ReAct turns
of another bench had read the corrected text before that, on the model whose turn had failed: they
found and called their tools, three model calls a turn in the median, as before. An offline BM25
ranking of the deferred tools, an indication only since the vendor's index is not public, finds
377 of the 382 in the first five by their own name.

**Rejected.** Naming the tools of every group: about 2,400 tokens more instead of 900, for tools
whose purpose is already said. Correcting the descriptions alone: the next tool that joins a
domain brings the defect back. Binding, undeferred, the tools of the domains the router chose:
the tools lead the prefix, which would change with every request. Listing the groups in the
prompt for OpenAI too: the same text twice.

**Proofs**: `tests/unit/infrastructure/llm/test_tool_deferral.py` (the text, its bounds, the
tools a turn does not offer), `tests/unit/domains/agents/nodes/test_react_tool_binding.py` (the
real catalogue, whole: each tool is said by its purpose or its name, on both providers),
`tests/unit/domains/agents/registry/test_domain_says_its_tools_guard.py` (every description) and
`tests/unit/scripts/test_tool_capacity_proof.py` (the probe's third question, and what it says
of a model that reads the memories instead).

## Amendment 2026-12-25 (b) — a domain says each of its tools, and one door says which domain a tool belongs to

**What was still unsaid, counted** (every flag on: 215 tools in 40 domains, the settings counted
by binding unit). With the three false descriptions corrected, 45 tools of 13 domains were said
by no word of their domain's description, and 38 of the 45 setting units. The query analyzer
routes on these descriptions and reads nothing else: a request for one of those tools reached its
domain only when the model guessed it.

**The measure** (agreed by the owner, 0.61 EUR of the 0.65 granted): the real prompt and the whole
menu, on the model that serves the slot. The requests were written before any wording: one per
unsaid tool in French, to write the descriptions with; one per tool in the five other languages,
read once the wording was frozen; controls, whose domain must not move; traps, aimed at the new
words themselves; and the native cases of the
[taxonomy qualification](../technical/TAXONOMY_QUALIFICATION.md).

| Requests | Right domain, before | after | One domain too many, before | after |
|---|---|---|---|---|
| Calibration, French (74) | 48 | 70 | 18 | 8 |
| Held out, five languages (75), read blind | 48 | 69 | 19 | 5 |
| Controls (43) | 42 | 42 | 0 | 0 |
| Traps (36) | 35 | 35 | 2 | 4 |
| Native cases (50) | 50 | 50 | 1 | 2 |

The held-out line is the wording as it was when that half was first read; the calibration line, the
wording one step earlier. The six misses were then read and a few words touched up: the final
wording names 72 of the 75, a figure that is no longer blind. The controls, the traps and the
native cases were replayed on the final wording. The model is not deterministic on a borderline
request, even at temperature zero: a gap of two or three requests between two single draws is
noise.

**The descriptions.** Twenty are rewritten. Each says what a person asks for, never a tool's name,
and where two domains share a word it says who answers (« NOT for blocking a sender or erasing
messages (use setting) »): the frontier left unsaid is what the traps caught. The settings name
what they govern. `query` is read by the ReAct loop alone, where that domain opens the skills:
its description says the skills.

**What it costs.** The analyzer's menu, whole, goes from 14,634 to 15,277 tokens before the
request's own words, at the full input price since the menu sits outside the cached prefix: about
0.00006 EUR a turn on the model measured, 6 % of an analysis. What a deferring loop reads of the
groups goes from 7,964 to 8,235 tokens in the prompt and from 7,247 to 7,469 in the namespaces, in
the cached prefix, for 85 groups: the self-diagnosis tools have joined the group of `devops`.

**The guard.** `test_domain_says_its_tools_guard.py` holds words copied from each description
beside the tools they announce. A tool that joins a domain reds until the description says it, and
so do words that leave a description. Words found where it says what the domain is NOT for announce
nothing: that is how `telephony` had denied its own call history. What another domain answers on
purpose is declared with its reason. It is a test and not a boot assert: a wording never stops
production.

**Two defects the count brought out.**

1. *Four tools no plan was ever offered*: `platform_health_tool`, `platform_metrics_tool`,
   `platform_logs_tool` and `platform_incidents_tool`, of `devops_diagnostics_agent`. The domain of
   an agent had three readings: the taxonomy's (`agent_names`), the registry's index (the longest
   prefix, the only one the guard of
   [ADR-254](ADR-254-Embedding-Convergence-And-Shock-Absorbers.md) watched) and the catalogue's
   (the name without `_agent`: `devops_diagnostics`, which no request names). The pipeline's filter,
   its scoring, the outcome evidence and the semantic validator used the third; the ReAct loop, which
   filters by no domain, had the tools. The planner's links between values used the third too: no plan
   was told that the list of incidents gives the identifier that opens one. There is ONE door,
   `domain_taxonomy.home_domain`: the registry's reading is deleted and every reader asks the door.
   `services/catalogue/test_cross_domain_reachability.py` walks the whole catalogue, each tool
   offered, scored and counted under its domain, and `registry/test_agent_domain_registration.py`
   refuses a module that takes an agent's name apart, unless it declares what it reads there.
2. *A domain in the menu of accounts that can use none of its tools*: `devops`. The menu withdrew
   what a switch closes, never what the person's own conditions withhold, so an ordinary account
   paid that description at each turn and could be routed to a domain with nothing to offer.
   `domain_availability._withdraw_unoffered_domains` withdraws it.

Both were replayed on the development instance with a plan and no model: an administrator is offered
the four tools and the executor runs them; an ordinary account no longer has the domain in its menu,
and the tool refuses it.

**In a namespace, words give way to names.** The longer description of `email` pushed two of its
tools' names out of the bound. `group_announcement` now cuts the words, down to
`DEFERRED_TOOLS_GROUP_DESCRIPTION_MIN_CHARS`, before it cuts a name: a shorter sentence still points
at the group, a missing name is a tool the model never searches.

**Rejected.** Listing the tools in the description: the first wording, the closest to such a list,
named 62 of the 74 calibration requests and lost a native case. A second derivation kept for the
registry's index: two readings of one fact is how the four tools were lost while the guard was green.

**Proofs**, under `tests/unit/domains/agents/`: `registry/test_domain_says_its_tools_guard.py` (each
description, and the guard on its own failing cases); `registry/test_tool_domain_resolution.py` and
`registry/test_agent_domain_registration.py` (the door, and the modules that may open no other);
`services/catalogue/test_cross_domain_reachability.py` (the whole catalogue);
`services/analysis/test_domain_availability_turn_catalogue.py` (the menu of an account that can use
none of a domain's tools); `semantic/test_semantic_reasoning_scenarios.py` (the links a plan is told
of) and `nodes/test_react_tool_binding.py` (the groups).
