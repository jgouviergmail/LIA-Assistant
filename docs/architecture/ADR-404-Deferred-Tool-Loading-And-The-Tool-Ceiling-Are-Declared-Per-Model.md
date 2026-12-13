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
   and, where a mechanism exists, two deferred requests whose tool must be found. It writes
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
