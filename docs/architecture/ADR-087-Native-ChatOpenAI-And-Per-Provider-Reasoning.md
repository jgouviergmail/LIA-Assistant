# ADR-087: Native ChatOpenAI + Config-Driven Per-Provider Reasoning Strategy

**Status**: ✅ ACCEPTED (2026-05-31)
**Deciders**: Engineering (LIA LLM infrastructure), `jgouviergmail`
**Related**: ADR-078 (LLM Catalogue DB Source of Truth), ADR-026 (LLM Model Selection)

> **Amended by [ADR-306](ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md)
> (2026-09-23).** `ChatOpenAICached` no longer exists for the cache key alone: on
> GPT-5.6 and GPT-6, which cache by breakpoint and bill a write at 1.25x, it also
> places a breakpoint at the end of the static prefix
> (`providers/openai_payload.py`) — without it every call rewrote its whole prompt.

> **Partially superseded (2026-08-27, v1.32.0) by [ADR-245](ADR-245-Reasoning-Unification.md)**:
> the per-provider builders this ADR introduced
> (`infrastructure/llm/providers/reasoning_builders.py`, `build_*_reasoning`) are
> **deleted**, along with the `llm_models.reasoning_widget` column that dispatched
> between them. One `ReasoningIntent` and one translator replace them; the accepted
> ladder is derived from (provider, model) rather than declared. What this ADR
> decided and ADR-245 keeps: reasoning is **config-driven, never injected** — a
> reasoning block appears only where an administrator asked for one.

---

## Context and Problem Statement

Two coupled problems surfaced while wiring **live reasoning streaming** (showing an
agent's chain-of-thought in the progress UI) across all configured providers.

**1. The custom `ResponsesLLM` was a maintenance liability.** LIA shipped a
~1800-line `BaseChatModel` subclass that reimplemented, by hand, OpenAI message
conversion, streaming, structured output, tool calling and usage extraction — a
workaround for gaps in `langchain-openai` circa v1.0.0. Those gaps are gone in
`langchain-openai >= 1.1`: native `ChatOpenAI(use_responses_api=True,
output_version="responses/v1")` provides Responses-API caching, multi-turn, native
tool calls, structured output, **reasoning-summary streaming** and standard
`usage_metadata`. The custom class was also effectively sync-only, which blocked
reasoning streaming on OpenAI entirely.

**2. Reasoning is not uniform across providers, and the API constraints are hard.**
Verified against provider docs (2026-05):

- **OpenAI** streams a reasoning summary only on *free-form* generation; a **forced**
  `tool_choice` (what `with_structured_output` does under the hood) suppresses it,
  and the streaming `json_schema` path rejects non-strict schemas (HTTP 400).
- **Anthropic** *rejects* a forced `tool_choice` whenever extended thinking is enabled
  (`400: "Thinking may not be enabled when tool_choice forces tool use."`), and
  forbids a custom `temperature`/`top_p` while thinking is on. Thinking shape is
  per-model: opus-4-6 / sonnet-4-6 use **adaptive** (`thinking={type:adaptive}` +
  `effort`); opus-4-5 / haiku-4-5 use **manual** (`thinking={type:enabled,
  budget_tokens}`).
- **DeepSeek V4** emits `reasoning_content` natively but rejects forced `tool_choice`
  under thinking (handled via the JSON-mode fallback).
- **Gemini** computes thoughts but omits them unless `include_thoughts=True`.

An earlier iteration injected `thinking`/`include_thoughts` at stream time via
`.bind()`. That was an injection: it overrode the admin's per-agent config and
surfaced a "reasoning" block for agents the user had not enabled reasoning on.

**Question**: How do we stream reasoning across providers without (a) maintaining a
bespoke OpenAI client, (b) breaking structured-output nodes on the providers whose
APIs reject a forced tool under reasoning, and (c) injecting a reasoning display the
admin did not configure?

---

## Decision

**1. Remove the custom `ResponsesLLM`; use native `ChatOpenAI`.** The only custom
code retained is `ChatOpenAICached` — a ~1-method subclass overriding
`_get_request_payload` to inject LIA's static-prefix `prompt_cache_key` (the one
optimisation langchain cannot derive on its own). If that optimisation is ever
dropped, the module collapses to a plain `ChatOpenAI`.

**2. Reasoning is config-driven, never injected.** Reasoning is enabled *solely* by
the per-model kwargs built in the factory (`reasoning_builders.build_*_reasoning`)
from the admin "Configuration LLM" matrix. `reasoning_stream` no longer binds any
`thinking`/`include_thoughts`; it only streams what the configured model already
emits. A reasoning block therefore appears **only** for agents the admin enabled it
on (gating by construction).

**3. Structured output uses an auto-tool path where a forced tool breaks.** When the
model is OpenAI-with-reasoning or Anthropic-with-thinking, `get_structured_output`
binds the schema as a tool with `tool_choice="auto"` (the only API-supported
combination) plus a one-line directive `SystemMessage`, then validates the tool-call
args into the schema. On OpenAI a missing tool call falls back to the buffered
forced-tool path; on Anthropic-with-thinking there is **no** forced-tool fallback
(it would 400) — a `StructuredOutputError` is raised instead.

**4. Anthropic sampling lock.** When reasoning enables thinking on Anthropic, the
admin UI locks `temperature`/`top_p`, the service forces them to `None`, and the
factory omits them at call time (defense in depth, three layers, all config-driven).

**5. A separate global `effort` for opus-4-5.** Anthropic `output_config.effort` is,
on opus-4-5 only, an orthogonal global token-spend control (distinct from the
thinking budget). Modeled as `llm_models.effort_values` +
`llm_config_overrides.effort` and exposed as an optional dropdown in Configuration
LLM. 4.6+ fold effort into their adaptive `reasoning_effort` enum and do not get this
separate field.

---

## Architecture

```
Configuration LLM (admin)  ->  llm_models matrix (reasoning_widget, effort_values)
                                      |
        get_llm(agent) --> reasoning_builders.build_{openai,anthropic,gemini,deepseek}_reasoning
                                      |  (per-model kwargs: thinking / effort / include_thoughts)
                                      v
                    ProviderAdapter.create_llm  -->  native ChatOpenAI / ChatAnthropic / ...
                                      |
   get_structured_output --> forced tool (default)  OR  auto-tool path
                                                         (OpenAI+reasoning, Anthropic+thinking)
                                      v
              reasoning_stream.stream_reasoning_events  (streams ONLY what the model emits)
```

---

## Consequences

### Positive

- ~1800 lines of bespoke OpenAI code deleted; behaviour now tracks `langchain-openai`.
- Live reasoning on the highest-latency paths (response synthesis, ReAct loop,
  planner) where it most helps perceived latency.
- No injection: reasoning display is gated by the admin config, per the product rule
  "show a thought only if there is one".
- Anthropic structured nodes no longer 400 under thinking.

### Negative / Trade-offs

- The auto-tool path prepends one `SystemMessage` (minor prompt-shape change vs the
  forced tool) and, under `tool_choice="auto"`, the model *could* decline the tool —
  mitigated by the directive and, on OpenAI, a buffered fallback; on Anthropic it
  fails loud.
- Structured-output nodes do not stream reasoning on Anthropic (forced/auto tool both
  suppress it there) — accepted, consistent with the provider's behaviour.
- `effort_values` is not exposed in the LLM Pricing CRUD (legacy opus-4-5 only) — a
  documented, assumed edge-case (recovery is a one-line SQL UPDATE).

---

## Alternatives Considered

- **Keep `ResponsesLLM`, add async streaming to it** — rejected: re-investing in a
  workaround the upstream library has obsoleted.
- **Inject `thinking` at stream time via `.bind()`** — rejected: overrides admin
  config and forces a reasoning display the user did not enable.
- **Disable thinking for structured nodes** — rejected: `.bind(thinking=disabled)`
  does not override construction (still 400s); and it would silently drop a
  capability the admin enabled.
- **Two-pass (free-form reason -> parse)** — rejected: doubles latency/tokens.

---

## References

- `apps/api/src/infrastructure/llm/providers/responses_adapter.py` (`ChatOpenAICached`, `create_responses_llm`)
- `apps/api/src/infrastructure/llm/providers/reasoning_builders.py` (`build_*_reasoning`)
- `apps/api/src/infrastructure/llm/structured_output.py` (`_structured_via_auto_tool`, `_anthropic_thinking_on`)
- `apps/api/src/infrastructure/llm/reasoning_stream.py` (no-injection streaming)
- `apps/api/alembic/versions/2026_05_31_0001-anthropic_thinking_config.py`, `…0002-anthropic_global_effort.py`
- `docs/technical/LLM_PROVIDER_CONSTRAINTS.md`
- Anthropic docs: extended-thinking, adaptive-thinking, effort (platform.claude.com, 2026-05)
- ADR-078 (LLM Catalogue DB Source of Truth)

---

## Amendment 2026-12-22 — the live reasoning has not shown since 2026-06-02

This ADR brought the live reasoning on 2026-05-31, under langchain-core 1.2.31. Version 1.4.0, taken
on 2026-06-02, answers in one piece, even to `astream_events`, any client whose `streaming` is set
to `False`. The factory sets it on every slot but the three whose words are shown as they come. So
the planner, the ReAct loop and the initiative ask for a stream, receive one piece, and show nothing
of what the model thinks. Probed on the installed clients: six providers of seven are in this case,
Ollama alone still streams. On the development instance, 67 chat slots of 71 show nothing. The
answers are the same and nothing failed, so nothing said it.

The code and the documents now say it (`infrastructure/llm/reasoning_stream.py`). Bringing the
display back changes how each of these calls is made: that is the owner's decision, and it is not
taken here.

What a stream answers is judged like an answer in one piece (ADR-275 amendment 2026-12-22 (b)). Its
calls are read again from the text they were written in, and a stream that brings no answer raises:
nothing is bought a second time.

## Amendment 2026-12-23 — the live reasoning is retired

The owner decided it on 2026-12-23: « on retire le chemin mort ». Decision 2 keeps its first half,
reasoning is config-driven and never injected, and loses the display it was written for.

What left:

- the module `reasoning_stream` whole: the capture of a model's reasoning through
  `astream_events`, its coalescer, and the `reasoning` sub-type of the `execution_step` channel;
- its four callers: the ReAct call node, the planner, the initiative node and the structured
  door's `reasoning_emit` parameter. Each asks ONE request, in one piece, whose failure is its
  caller's: the « buffered twin of a failed stream » no longer exists, so the rule of ADR-221
  (never a second generation after a call that may have run) holds there by construction;
- what only that path kept alive: the module `streamed_calls`, the « stream began » note of
  `client_retries`, `enrich_config_preserving_callbacks`, and the OpenAI branch of the auto-tool
  door, which existed only for whoever watched. Decision 3 now holds for Claude alone, whose
  auto-tool request is its last door: a refusal is final and a reply with no usable call is
  refused there;
- on the web: the « 💭 » block of the progress bubble, the reasoning field of the per-message
  trace ([ADR-133](ADR-133-Execution-Trace-Per-Message.md)) and the step kind the companion's
  face recorded for it.

What stays: the administrator's setting (`ReasoningIntent.exclude_from_output`,
[ADR-245](ADR-245-Reasoning-Unification.md)) and what each provider is asked for it. The reasoning
a reply carries is read where it always could be, in the administrator's debug panel
(`observability/debug_values.py`).

What is lost: on Ollama alone the display still worked, its client having no `streaming` field
to switch off. It leaves with the rest.

Nothing in `src` asks a model for a stream of events any more
(`tests/unit/infrastructure/llm/test_one_request_per_model_call.py`). A display that comes back
brings back what a streamed call owes: no relaunch after its first byte (ADR-221), a tool call
read again from the text it was written in (ADR-275 amendment 2026-12-22), a silence bound and
an end signal of its own.
