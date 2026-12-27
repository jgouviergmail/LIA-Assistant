# LLM Provider Parameter Constraints

> Technical reference for LLM parameter support across all providers.
> Used by `adapter.py`, `responses_adapter.py`, and `AdminLLMConfigSection.tsx`.

## Source of truth (v1.20.1+)

The matrix below documents **family-level** behaviour for human reference. The runtime authority is the `llm_models` catalogue in DB:

- 4 sampling acceptance flags per row: `supports_temperature`, `supports_top_p`, `supports_frequency_penalty`, `supports_presence_penalty`.
- **No reasoning shape declaration** since ADR-245 (v1.32.0). The accepted ladder is DERIVED from `(provider, model)` by `resolve_reasoning_profile` (`apps/api/src/infrastructure/llm/reasoning/profiles.py`), and the catalogue keeps exactly one say in it: `reasoning_enum_values` (JSONB list) may NARROW that ladder, never widen it. The columns that used to declare the shape — `reasoning_widget`, `reasoning_budget_range` — are dropped.

`AdminLLMConfigSection.tsx` reads these flags **per individual model** to decide which sliders to show — replacing the legacy `getModelConstraints()` regex matcher. `ProviderAdapter` still does final stripping at API call time, so the admin UI and the runtime stay aligned. See [LLM_CONFIG_ADMIN.md](./LLM_CONFIG_ADMIN.md) for the admin form details and [LLM_REASONING_IDENTITY.md](./LLM_REASONING_IDENTITY.md) for how a model's reasoning identity is written — checkboxes on its family's resolved ladder, which the column may only NARROW.

## Quick Reference Matrix

| Provider | temperature | top_p | freq_penalty | pres_penalty | reasoning_effort | max_tokens param |
|----------|:-----------:|:-----:|:------------:|:------------:|:----------------:|:----------------:|
| **OpenAI standard** (gpt-4o, gpt-4.1, gpt-4.1-mini/nano) | 0-2.0 | ✅ | -2 to 2 | -2 to 2 | — | `max_tokens` |
| **OpenAI reasoning** (gpt-5, gpt-5-mini/nano, o-series) | ❌ | ❌ | ❌ | ❌ | ✅ (varies) | `max_completion_tokens` |
| **OpenAI gpt-5.1/5.2 + effort=none** | 0-2.0 | ✅ | ❌ | ❌ | ✅ (incl. `none`) | `max_completion_tokens` |
| **OpenAI gpt-5.4, gpt-5.4-mini** (reasoning + vision) | ❌ | ❌ | ❌ | ❌ | ✅⁵ | `max_completion_tokens` |
| **Anthropic** (every generation, [`claude_surface.py`](../../apps/api/src/core/claude_surface.py)) | ≤ 1.0, omitted with thinking on or where sampling is refused⁷ | ❌¹ | ❌ | ❌ | ✅ → `thinking`⁷ | `max_tokens` |
| **Gemini** (2.0-flash, 2.5-flash/pro) | 0-2.0 | ✅ | ❌ | ❌ | ✅ → `thinking_*` + `include_thoughts`² | `max_output_tokens` |
| **DeepSeek chat** (V3, legacy) | 0-2.0 | ✅ | ✅ | ✅ | — | `max_tokens` (cap 8192) |
| **DeepSeek reasoner** (R1, legacy) | ❌ | ❌ | ❌ | ❌ | — | `max_tokens` (cap 64000) |
| **DeepSeek thinking family** (`deepseek-flash`, `deepseek-v4-pro`, retired `deepseek-v4-flash`) | 0-2.0⁶ | ✅⁶ | ✅⁶ | ✅⁶ | ✅ → `thinking.type` + `reasoning_effort` | `max_tokens` (cap = catalogue `max_output_tokens`, 64000 fallback; **includes the thinking**) |
| **Perplexity** (sonar, sonar-pro) | 0-2.0 | ✅ | 1.0-2.0³ | -2 to 2 | — | `max_tokens` |
| **Ollama** | 0-2.0 | ✅ | ~⁴ | ~⁴ | — | `max_tokens` |

⁵ gpt-5.4/gpt-5.4-mini: `reasoning_effort` is **NOT** sent when function tools are present in `/v1/chat/completions` — the two are mutually exclusive. `ResponsesLLM` automatically omits `reasoning_effort` when tools are bound.

¹ Anthropic: `top_p` is never sent — alongside `temperature` it is a 400.

² Gemini: the intent's level renders as `thinking_budget` (2.5) or `thinking_level` (3.x), decided by the resolved family — NO silent `medium → low` remap; a level the family does not offer is coerced to the nearest one it does, and the move is counted (`llm_reasoning_coerced_total`). `include_thoughts=True` is set alongside (config-driven, by the Gemini renderer in `reasoning/translate.py`) so the configured thoughts surface in the stream; the live reasoning stream does NOT inject it.

³ Perplexity: `frequency_penalty` uses multiplicative range (1.0 = no penalty, 2.0 = maximum). Different semantics from OpenAI's additive range.

⁴ Ollama: `frequency_penalty`/`presence_penalty` mapped internally to `repeat_penalty`. Behavior is model-dependent.

⁶ DeepSeek V4: temperature/top_p/penalties are **silently ignored by the API** when thinking is enabled (`reasoning_effort != none`). Our adapter strips them locally for honesty so the request log matches what the model actually consumes.

⁷ Anthropic thinking: the ladder a slot is offered is the resolved profile (`resolve_reasoning_profile`, ADR-245), and the request shape is the one the generation's row of [`claude_surface.py`](../../apps/api/src/core/claude_surface.py) declares (ADR-306) — adaptive thinking with its effort, a token budget, or the off switch that generation spells. Thinking on takes `temperature` out of the request (`sampling_omitted`), the configuration write path stores none by the same rule, and the admin UI hides the field for the same reasons. The live reasoning stream injects **nothing**: a "thinking" block appears only on a slot whose configuration asked for it.

---

## Detailed Provider Constraints

### OpenAI — Standard Models

**Models**: `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini`, `gpt-4.1-nano`, `gpt-4-turbo`

All sampling parameters are fully supported. No restrictions.

**Backend**: passes all parameters through `init_chat_model` or `ResponsesLLM`.

### OpenAI — Reasoning Models

**Models**: `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5.4`, `gpt-5.4-mini`, `o1`, `o1-mini`, `o3`, `o3-mini`, `o4-mini`

Detected by: `ModelCapabilitiesCache.is_reasoning_model(model_name)` — reads the `is_reasoning_model` flag from the `llm_models` catalogue (DB-source-of-truth, [ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)). Falls back to `REASONING_MODELS_PATTERN = r"^(o[0-9](-.*)?|gpt-5([.-].*)?)$"` only when the model is not in the cache (e.g. brand-new model added after the worker booted, before the next Pub/Sub tick).

| Parameter | Behavior |
|-----------|----------|
| `temperature` | Must be omitted or 1.0 — API rejects other values |
| `top_p` | Not supported — silently ignored or error |
| `frequency_penalty` | Not supported |
| `presence_penalty` | Not supported |
| `max_tokens` | Use `max_completion_tokens` (Chat Completions) or `max_output_tokens` (Responses API) |
| `reasoning_effort` | Supported with model-specific values (see table below) |

**reasoning_effort options by model:**

| Model | Supported values |
|-------|-----------------|
| `o1-mini` | — (not supported) |
| `o1`, `o3`, `o3-mini`, `o4-mini` | `low`, `medium`, `high` |
| `gpt-5`, `gpt-5-mini` | `minimal`, `low`, `medium`, `high` |
| `gpt-5-nano` | `minimal`, `low`, `medium`, `high` |
| `gpt-5.1` | `none`, `low`, `medium`, `high` |
| `gpt-5.2` | `none`, `minimal`, `low`, `medium`, `high`, `xhigh` |
| `gpt-5.4`, `gpt-5.4-mini` | `low`, `medium`, `high` (omitted when tools are present — see §gpt-5.4 constraint below) |

**Backend enforcement** (`responses_adapter.py`):
- `_is_reasoning_model()` — consults `ModelCapabilitiesCache.is_reasoning_model(model_name)` first (DB authoritative since v1.19.0); falls back to `REASONING_MODELS_PATTERN` regex when the model is not in the cache
- `_supports_sampling_params()` — returns `False` for reasoning models, **except** gpt-5.1/5.2+ with `reasoning_effort="none"`
- `is_responses_api_eligible()` — pattern-based check using `_RESPONSES_API_PATTERN = r"^(gpt-4\.1|gpt-5|o[1-9])"` (not a hardcoded list). All GPT-4.1+, GPT-5.x (including gpt-5.4), and o-series models are eligible; legacy models (gpt-4o, gpt-4-turbo, gpt-3.5) are not.
- Responses API path: temperature/top_p conditionally included via `_supports_sampling_params()`
- Chat Completions fallback: same conditional + `max_completion_tokens` always for reasoning models
- **Default reasoning_effort fallback**: If a reasoning model has no `reasoning_effort` configured (NULL in DB, absent from `LLM_DEFAULTS`), the adapter defaults to `"low"` across all 6 code paths (sync/streaming × Responses API/Chat Completions/Structured Output). This prevents models from consuming the entire output token budget on internal thinking and producing empty visible text. A structured log `reasoning_effort_defaulted` is emitted when this fallback activates
- **gpt-5.4+ tools guard**: `reasoning_effort` is omitted from Chat Completions requests when function tools are present (`has_tools` check in both sync and streaming paths)

**Backend enforcement** (`adapter.py`):
- `is_gpt51_plus_none` — inline check skips sampling param filtering for gpt-5.1+ with effort=none
- `temperature_override = "__OMIT__"` sentinel — removes temperature entirely for other reasoning models

### OpenAI — gpt-5.1/5.2 with effort=none

**Special case**: When `reasoning_effort="none"` is set on gpt-5.1 or gpt-5.2, the model disables its reasoning process and behaves like a standard model. In this mode:

- `temperature` and `top_p` become **available** again
- `frequency_penalty` and `presence_penalty` remain **unsupported**
- `max_completion_tokens` is still used (model family doesn't change)
- The `reasoning_effort="none"` value is explicitly sent to the API

**Frontend behavior**: The `getModelConstraints()` function accepts `reasoningEffort` as 3rd parameter. When `effort=none` is selected for gpt-5.1/5.2, temperature and top_p sliders dynamically appear.

**Frontend dropdown**: The reasoning_effort selector shows context-aware labels for the "unset" option:
- Models supporting `effort="none"` (gpt-5.1, gpt-5.2): displays "None (disabled)" — explicitly sends `none` to the API
- All other reasoning models (gpt-5, gpt-5-mini, o-series): displays "Default (model)" — sends NULL, backend defaults to `"low"`

**Tile display**: Shows `E:none + T:0.5` to indicate the hybrid state.

### OpenAI — gpt-5.4 / gpt-5.4-mini

**Models**: `gpt-5.4`, `gpt-5.4-mini`

These are reasoning models with **vision support** (image inputs accepted). The catalogue (`llm_models.is_reasoning_model = TRUE`) declares them as reasoning models — the `REASONING_MODELS_PATTERN` regex still matches their name and remains as a fallback. They behave like other gpt-5.x reasoning models, with one additional API-level constraint:

#### reasoning_effort + tools incompatibility

`gpt-5.4` and `gpt-5.4-mini` do **NOT** support `reasoning_effort` simultaneously with function tools in `/v1/chat/completions`. Sending both causes an API error.

**Backend enforcement** (`responses_adapter.py`):
- Both `_invoke_chat_completions()` and `_stream_chat_completions()` check `has_tools` before including `reasoning_effort`:
  ```python
  # IMPORTANT: gpt-5.4+ does NOT support reasoning_effort + function tools
  # in /v1/chat/completions — omit reasoning_effort when tools are present.
  if self._is_reasoning_model() and not has_tools:
      api_params["reasoning_effort"] = self.reasoning_effort or "low"
  ```
- This guard applies to **all** reasoning models (not only gpt-5.4) but is the primary motivation for the check.
- When `reasoning_effort` is omitted due to tools being present, no warning is logged — this is expected behaviour.

**Responses API path**: The Responses API does not have this restriction; `reasoning_effort` can coexist with tools. The constraint is specific to the `/v1/chat/completions` fallback path.

| Parameter | Behavior |
|-----------|----------|
| `temperature` | Not supported (reasoning model) |
| `top_p` | Not supported |
| `frequency_penalty` / `presence_penalty` | Not supported |
| `vision / image inputs` | **Supported** |
| `reasoning_effort` | Supported — omitted when tools are bound (Chat Completions only) |
| `max_tokens` | Use `max_completion_tokens` |

### Anthropic

**What each Claude generation accepts is ONE table**, [`claude_surface.py`](../../apps/api/src/core/claude_surface.py) (ADR-306): how it thinks, the depth an empty request runs at, whether a custom sampling value is accepted, whether `tool_choice` may force a tool, whether its thinking is bound to the conversation. The adapter ([`anthropic_kwargs.py`](../../apps/api/src/infrastructure/llm/providers/anthropic_kwargs.py)), the reasoning rules, the structured-output door and the configuration write path's temperature lock read it, never a model name; a generation the table does not declare is sent only what every generation accepts (`UNDECLARED_CLAUDE`).

| Parameter | Constraint |
|-----------|-----------|
| `temperature` | Omitted when thinking is on and on a generation that refuses a custom sampling value (`sampling_omitted`); otherwise capped at 1.0 |
| `top_p` | Never sent — alongside `temperature` it is a 400 |
| `frequency_penalty` / `presence_penalty` | Not Anthropic parameters — never sent |
| reasoning | The stored intent is rendered by `kwargs_for` on the generation's resolved profile (ADR-245), in the shape its row declares |

**Structured output** (ADR-100, ADR-306, amendment 2026-11-22). Declared generations
with `accepts_json_schema` use native JSON output (`output_config.format`) when
[`anthropic_schema.uses_native_json_schema`](../../apps/api/src/infrastructure/llm/anthropic_schema.py)
admits the schema. This enforces an explicit result, including an empty extraction,
while preserving the configured thinking and effort. A versioned directive maps
task wording about a structured tool to the JSON response. The original JSON text
is validated before repairs: the SDK can close incomplete JSON itself, which must
never turn a budget cut into a successful, shorter extraction (ADR-275).
An explicit provider refusal is rejected before accepting even schema-valid JSON.

Dynamic dictionaries, recursive/unsupported grammar constructs, a schema with an
optional property, one past the published ceiling on unions or past the size the
compiler was measured to take less a margin (`anthropic_schema.grammar_weight`: two per
property, three per array, one per alternative of a union, one per definition, up to
`ANTHROPIC_GRAMMAR_MEASURED_LIMIT` — ADR-306 amendment 2026-11-25 (b)), and undeclared/legacy
models retain their tool path. The schema is never narrowed to fit. Manual thinking rejects forced tool
use; adaptive thinking on accepting generations skips thinking when forced, and
some generations reject forcing outright. These combinations retain `auto`, whose
result is optional and may fail. A final miss reports the observed validation
reason, not an inferred model incompatibility; no second generation follows.
Mechanical repairs remain shared through
[`tool_call_rescue.repair_refused_answer`](../../apps/api/src/infrastructure/llm/tool_call_rescue.py).
Transport/provider failures remain `StructuredOutputCallError`, preserving their
cause and counted as `call_failed` (ADR-100 amendment 2026-10-23).

### Structured output: the form each provider reads

Every schema the structured-output door is given inherits `OutputSchema`
([`output_schema.py`](../../apps/api/src/infrastructure/llm/output_schema.py)); what is SENT depends
on what the provider does with it (ADR-306 amendments 2026-11-24 and 2026-11-25, decided once in
[`native_form.py`](../../apps/api/src/infrastructure/llm/native_form.py)):

| Request | Who | What it carries |
|---|---|---|
| `json_schema`, compiled into a grammar | Claude's native JSON (admitted schemas), OpenAI's strict mode (strict-compatible schemas), Ollama's `format` | The fixed shape: every property required, no other key, no `default`; a tagged union as `anyOf`, a tuple as `items` |
| `function_calling`, a function declared to a permissive decoder | Claude's tool, OpenAI's plain function, Gemini, DeepSeek and the others | The schema as Pydantic publishes it, its defaults kept; a tuple as `items` |
| Prompt-engineered JSON | Providers with no native door; DeepSeek with thinking on; Gemini for a union of objects | The fixed shape, written in the prompt |

The answer is always read by the class: a key left out takes its Python default, an extra key is
ignored. OpenAI's strict mode admits only the keywords documented or measured accepted
([`strict_schema.py`](../../apps/api/src/infrastructure/llm/strict_schema.py)). A refused request
shape (HTTP 400 or 422) is sent once in the provider's tolerant form
([`structured_output_forms.py`](../../apps/api/src/infrastructure/llm/structured_output_forms.py)).
`python -m scripts.llm.structured_schema_proof` sends every schema to each family through the
production door (a paid measurement, on the proof account). It states the bounds the read
enforces in its prompt and tells an answer whose SHAPE was not followed (`shape_broken`) from
one whose value broke a rule of the read (`content_refused`).

### Gemini

**Models**: `gemini-2.0-flash`, `gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-3-pro-preview`

**Structured output**: by function calling. A union of objects is not declared as a function
(the adapter drops `oneOf` and `const`, and the call comes back malformed as `anyOf`): it is
asked as prompt-engineered JSON (`native_form.native_door_carries`).

| Parameter | Constraint |
|-----------|-----------|
| `temperature` | Range 0.0-2.0 |
| `top_p` | Supported natively |
| `frequency_penalty` | Not supported — removed |
| `presence_penalty` | Not supported — removed |
| `reasoning_effort` | Mapped to `thinking_level`: `low`/`high` (only Gemini 2.5+ support thinking) |

**Backend mapping** (`adapter.py` L460-477):
- `minimal` → ignored
- `none` → ignored
- `low` → `low`
- `medium` → `low` (Gemini has no medium)
- `high` → `high`

**Model-level thinking support**:
- `gemini-2.0-flash`, `gemini-2.0-flash-lite`, `gemini-2.5-flash-lite`: **No** thinking — `thinking_level` NOT sent (backend guard + frontend hidden)
- `gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-3-pro-preview`: **Yes** — `thinking_level` mapped from `reasoning_effort`

**Frontend**: Exposes reasoning_effort dropdown only for thinking-capable models. Note: `medium` is mapped to `low` by the backend since Gemini only supports two thinking levels.

**Response content shape (Gemini 3.x)** ⚠️

Gemini 3.x (e.g. `gemini-3-pro-preview`, `gemini-3.5-flash`) returns `AIMessage`/`AIMessageChunk.content` as a **`list[dict]` of content blocks** (`[{"type": "text", "text": "...", "index": 0}]`), not a plain `str` like earlier Gemini and other providers. Code that treats LLM message content as a string then breaks: regex / `.strip()` / `.lower()` raise `AttributeError`/`TypeError`; a list assigned to a `str`-typed Pydantic field (e.g. `ChatStreamChunk`) raises `ValidationError` and aborts the SSE stream; `json.loads(list)` raises `TypeError`; f-strings silently embed the dict repr.

**Always normalize via `coerce_content_to_text()`** (`src/infrastructure/llm/message_text.py`) — or LangChain's `BaseMessage.text` — before any string operation on an LLM message's `.content`. This is independent of the response model: in a mixed-provider setup, Gemini-produced list-content messages sitting in the conversation history break a non-Gemini response node's history formatting too. Shared chokepoints already hardened: the SSE token formatter (`format_token_chunk`), `format_conversation_history`, and the `structured_output` JSON-mode fallback.

### DeepSeek

**deepseek-chat (V3, legacy — slated for deprecation)**:
- All standard parameters supported
- `reasoning_effort` not applicable — removed
- `max_tokens` capped at 8192
- Per upstream community confirmation in [issue #37178](https://github.com/langchain-ai/langchain/issues/37178), DeepSeek already routes `deepseek-chat` to `deepseek-v4-flash` on the backend; the legacy name is preserved for backward compatibility but should be deactivated in our catalogue once the V4 entries are seeded.

**deepseek-reasoner (R1, legacy — slated for deprecation)**:
- Deterministic model — no sampling parameters
- `temperature`, `top_p`, `frequency_penalty`, `presence_penalty` all removed
- `reasoning_effort` not applicable — removed
- `max_tokens` capped at 64000
- Does NOT support tools or structured output

**deepseek-flash, deepseek-v4-pro, and the retired deepseek-v4-flash (the thinking family)**:

`deepseek-flash` is the vendor's **current** name (DeepSeek-V4.1-Flash, vision capable); `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp` are retired aliases the API still accepts, and `deepseek-v4-pro` is DeepSeek-V4-Pro. They share ONE API shape — **the same model invoked with or without thinking mode** (toggle per-request), thinking **enabled by default at effort `high`** — so they form one reasoning family, declared ONCE in [`reasoning/profiles.py`](../../apps/api/src/infrastructure/llm/reasoning/profiles.py) (`DEEPSEEK_THINKING_PREFIXES`, read by the adapter and the structured-output detour through `is_deepseek_thinking_model`). Until 2026-09-12 the three readers each kept a private `startswith("deepseek-v4-")`, so a row created for `deepseek-flash` fell through all of them: no ladder offered in the admin UI, no off switch sent, the V3 output cap applied, and every short-budget call came back empty.

The stored `ReasoningIntent` is translated by the single seam (ADR-245); the family ladder is the vendor's documented `low/high/max` plus the off switch:

| LIA level | API mapping |
|-----------|-------------|
| `none` | `extra_body = {"thinking": {"type": "disabled"}}` |
| `low`, `high`, `max` | `extra_body = {"thinking": {"type": "enabled"}, "reasoning_effort": "<level>"}` |
| any other stored level | coerced onto that ladder (ties break upward, never to `none`), counted and logged |

**`is_reasoning_model` in the catalogue**: `true` for the whole family — they CAN think when asked. The toggle in Configuration LLM (effort=none vs anything else) controls per-node behavior.

**Sampling params silently ignored when thinking ON**: `temperature`, `top_p`, `frequency_penalty`, `presence_penalty` are accepted by the API but ignored. The adapter strips them locally for transparency.

**`max_tokens` INCLUDES the thinking.** Measured 2026-09-12 on `deepseek-flash`: a request for 150 tokens came back with `completion_tokens_details.reasoning_tokens = 150`, an empty `content` and `finish_reason = "length"` — the whole budget went to the hidden chain of thought. A caller that needs a short answer must therefore ask for **no reasoning** rather than a small budget (`short_answer_config` in `core/llm_config_helper.py`, used by the reminder job): a cap that includes the thinking is not a cap on the answer.

**`max_tokens` cap**: the catalogue row's `max_output_tokens` (384 000 for `deepseek-flash`), 64 000 as the fallback for a model nobody has seeded ([`providers/deepseek_limits.py`](../../apps/api/src/infrastructure/llm/providers/deepseek_limits.py)).

**Critical: `reasoning_content` round-trip in tool flows.** The DeepSeek V4 API rejects multi-turn requests with a `400 invalid_request_error` if a prior assistant message's `reasoning_content` is not echoed back in the next request:

```
The reasoning_content in the thinking mode must be passed back to the API.
```

The pinned `langchain-deepseek` (1.1.0 verified against the tag source during the 2026-08-16 ecosystem upgrade, 1.2.1 against the installed source on 2026-12-23) still does NOT do this round-trip — its `_get_request_payload` delegates to `BaseChatOpenAI`, which serializes messages via `_convert_message_to_dict` and drops `additional_kwargs`. Six upstream PRs over six months have attempted to fix this; none has been merged.

We work around this with a **local subclass** `ChatDeepSeekPatched` ([`apps/api/src/infrastructure/llm/providers/_deepseek_patched.py`](../../apps/api/src/infrastructure/llm/providers/_deepseek_patched.py)) that overrides `_get_request_payload` to re-inject `reasoning_content` from `AIMessage.additional_kwargs` into the outgoing payload's assistant messages. The patch is unconditional (applies to all DeepSeek invocations) and is a no-op when `additional_kwargs` is empty.

**Tracking upstream**: [issue #37178](https://github.com/langchain-ai/langchain/issues/37178), [PR #37179](https://github.com/langchain-ai/langchain/pull/37179) (auto-closed by bot for procedural reasons, not technical). When a release of `langchain-deepseek` ships the round-trip natively, our `_deepseek_patched.py` module can be deleted and the adapter switched back to bare `ChatDeepSeek`.

**Forced `tool_choice` not supported with thinking ON.** The DeepSeek API rejects requests that combine `thinking.type=enabled` with a forced `tool_choice` (the form `{"type": "function", "function": {"name": "..."}}` used internally by LangChain's `with_structured_output(method="function_calling")`). The error message paradoxically references `deepseek-reasoner` even when the request targets `deepseek-flash` / `deepseek-v4-pro`:

```
Error code: 400 - 'deepseek-reasoner does not support this tool_choice'
```

…because thinking-mode requests are routed to a reasoner-style backend internally. Tools-with-`tool_choice="auto"` is fine; only the forced form is rejected.

**Our resolution**: `get_structured_output()` ([`apps/api/src/infrastructure/llm/structured_output.py`](../../apps/api/src/infrastructure/llm/structured_output.py)) detects this combination via `_is_v4_thinking_enabled(llm)` and downgrades to the JSON-mode fallback path (`response_format={"type": "json_object"}`), which does not use `tool_choice`. The fallback parses the JSON output via Pydantic on our side. Schema conformance is enforced by the prompt + Pydantic validation rather than by the API.

**Implication for admins**: a node that needs strict structured output (`query_analyzer`, `semantic_validator`, `planner`, etc.) on a model of the thinking family will go through the JSON-mode fallback whenever `reasoning_effort != "none"`. If you want the more reliable native function-calling path, set `reasoning_effort="none"` for that node (thinking off behaves like V3 `deepseek-chat`).

### Perplexity

**Models**: `sonar`, `sonar-pro`, `sonar-reasoning`, `sonar-reasoning-pro`

Uses OpenAI-compatible API (`base_url: https://api.perplexity.ai`).

| Parameter | Constraint |
|-----------|-----------|
| `temperature` | 0.0-2.0 (reduced effect on reasoning models) |
| `top_p` | Supported |
| `frequency_penalty` | Supported (range 1.0-2.0, multiplicative, NOT additive like OpenAI) |
| `presence_penalty` | Supported (range -2.0 to 2.0) |
| `reasoning_effort` | Not applicable — reasoning is model-intrinsic for sonar-reasoning variants |

### Ollama

Uses OpenAI-compatible API (custom `base_url`).

| Parameter | Constraint |
|-----------|-----------|
| `temperature` | Supported (passed to model options) |
| `top_p` | Supported |
| `frequency_penalty` | Partially supported (mapped to `repeat_penalty` internally) |
| `presence_penalty` | Partially supported (mapped internally, behavior model-dependent) |
| `reasoning_effort` | Not applicable |

---

## Implementation Files

| File | Role |
|------|------|
| [`adapter.py`](../../apps/api/src/infrastructure/llm/providers/adapter.py) | Main LLM factory — provider detection, constraint enforcement, Chat Completions |
| [`responses_adapter.py`](../../apps/api/src/infrastructure/llm/providers/responses_adapter.py) | OpenAI Responses API wrapper — `_is_reasoning_model()`, `_supports_sampling_params()` |
| [`constants.py`](../../apps/api/src/domains/llm_config/constants.py) | `LLM_DEFAULTS`, `REASONING_MODELS_PATTERN` (regex fallback only since v1.19.0 — primary detection lives in `ModelCapabilitiesCache`) |
| [`model_capabilities_cache.py`](../../apps/api/src/infrastructure/llm/model_capabilities_cache.py) | `ModelCapabilitiesCache` singleton — reads `llm_models` table at boot, exposes `is_reasoning_model()` and `get(model_name)` in O(1). DB-authoritative source of all 8 capability flags. |
| [`schemas.py`](../../apps/api/src/domains/llm_config/schemas.py) | Pydantic validation — `temperature: 0-2.0`, `reasoning_effort` Literal |
| [`AdminLLMConfigSection.tsx`](../../apps/web/src/components/settings/AdminLLMConfigSection.tsx) | Frontend constraints — `getModelConstraints()` |

## Key Patterns

### Adding a New Provider

1. Add constraint enforcement in `adapter.py` (`_prepare_provider_config` or dedicated method)
2. Add frontend constraints in `getModelConstraints()` switch case
3. Add provider to `LLMTypeConfigUpdate.provider` Literal in `schemas.py`
4. Update this document

### Adding a New Model Family

1. (Preferred, v1.19.0+) Open *Administration → Tarification LLM Texte → Ajouter*, set `is_reasoning_model = TRUE` on the new catalogue row. The cache invalidates cross-worker via Pub/Sub and `_is_reasoning_model()` will resolve correctly without any code change. (Legacy fallback) If the model is not yet in the catalogue, check that its name matches `REASONING_MODELS_PATTERN` — update the regex if needed.
2. If reasoning model with special modes (like gpt-5.1 effort=none), update:
   - `_supports_sampling_params()` in `responses_adapter.py`
   - `is_gpt51_plus_none` in `adapter.py`
   - `getModelConstraints()` in `AdminLLMConfigSection.tsx`
3. Update reasoning_effort options in frontend
4. Update this document
