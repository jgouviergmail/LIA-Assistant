# StructuredOutputFormRefused — Runbook

**Severity**: warning
**Component**: llm
**Impact**: a provider refused the request **shape** of a structured call. The door sent the same
request once in the provider's form with no grammar: with `form_rescued` the feature got its
answer, one refused round trip later; with `form_refused` it got none.

---

## Definition

```promql
sum by (provider, schema) (increase(llm_structured_output_outcomes_total{outcome=~"form_rescued|form_refused"}[1h])) > 0
```

Counted by `infrastructure/llm/structured_output_forms.py` (ADR-306, amendments of 2026-11-24
and 2026-11-25). A provider compiles some request forms into a grammar — Claude's native JSON,
OpenAI's strict schema, Ollama's `format` — and refuses one past internal limits its explicit
limits do not state; a permissive validator refuses a shape too (Gemini's function
declarations). The refusal is an HTTP 400 or 422 before any byte; the same request without a
grammar (Claude's tool, OpenAI's non-strict function, else the prompt-engineered JSON) is then
sent once. Only the outcome classifies the refusal, never its words.

### Why this alert exists

On 2026-11-24 a schema with fourteen optional properties was refused by Claude on every call
(« Schema is too complex for compilation »), thirteen passing; the door raised the refusal and the
feature it served stopped. Any slot may be set to any provider, so a schema that compiles today
may be refused tomorrow by the next model an administrator picks.

---

## Diagnosis

1. Which schema and provider? The alert's labels; the log lines `structured_output_form_rescued`
   and `structured_output_form_refused` add the model, the status and the tolerant form tried.
2. Which form was refused? The log line `using_native_structured_output` of the call says it
   (`use_strict_mode`, and Claude's native JSON when the schema was admitted). Every schema the
   door is given is an `OutputSchema` (`tests/unit/test_output_schema_census_guard.py`, the
   run-time check `require_fixed_shape`): what a grammar compiles is sent fixed-shape, a declared
   function as Pydantic publishes it. Each provider's admission decides which one is asked
   (`anthropic_schema`, `strict_schema`, `native_form`).
3. `form_refused` (both forms failed): the request itself is invalid for that model (a parameter,
   a context length, an attachment), not its schema. Read the provider's error in the API logs
   (`llm_api_call_failed`, `classified_error=invalid_request`).

## Remedy

- A refused grammar: remove properties, arrays or `X | None` unions (what Claude's compiler
  weighs: `anthropic_schema.grammar_weight`; names, descriptions and enumeration values weigh
  nothing), or teach the admission what was refused — a keyword outside the strict subset
  (`strict_schema._STRICT_KEYWORDS`), a size the measured limit no longer describes
  (`ANTHROPIC_GRAMMAR_MEASURED_LIMIT`) — so the schema takes its permissive path without the
  refused round trip.
- Measure before deciding: `python -m scripts.llm.structured_schema_proof --schemas <Name>`
  sends the schema to each family through the production door and says what each accepted
  (it spends money, on the proof account). When Claude refuses a schema its admission let
  through, the vendor moved its limit: `python -m scripts.llm.claude_grammar_ceiling --model
  <model> --budget-eur 0.01 --grow <Name>` draws it again around that schema (ADR-306
  amendment 2026-11-25 (b)).
- The rescue is remembered per worker for that (provider, model, schema): after a restart the
  first call pays one refused round trip again until the schema is fixed.
- Never raise the threshold: a rescued call is a degraded call, a refused one a lost answer.
