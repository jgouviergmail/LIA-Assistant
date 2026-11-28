# Anthropic open-loop extraction incident — 2026-11-22

## Evidence and impact

- Production read-only investigation: the API container logged four open-loop
  extractions since its current startup, three completed and one failed at
  `2026-11-22T09:30:33Z` (10:30:33 Europe/Paris).
- The failed call used `claude-haiku-5-5`, adaptive thinking, medium effort and
  a configured output budget of 10,000 tokens. It reported 2,224 input tokens
  and zero output tokens. The parser recorded `no tool call, empty answer`.
- This was a post-response extraction failure: the chat response had completed;
  this extraction applied no open-loop changes. Existing records were preserved
  and the failed call's spend was recorded. The missing answer cannot establish
  whether there were commitments to extract.
- Production and local `structured_output.py` SHA-256 matched before edits:
  `8bd8b111892279e40c561e47045c8ace613ab5dec95fd589986f062f2e12641b`.
  Production uses `langchain-anthropic` 1.5.6 and `anthropic` 0.122.0.

## Root cause

The structured-output door relies on optional tool use whenever thinking is on.
An `auto` tool choice allows a model to finish without calling the extraction
tool; a prompt cannot enforce the result contract. The error then incorrectly
states that this model refuses forced tool use. Haiku 5.5 accepts it, but forcing
the tool skips adaptive thinking, so that would change the configured behavior.
The installed LangChain adapter also drops forced tool choice when adaptive
thinking is configured: changing LIA's predicate alone would not fix the wire.

The appropriate contract for supported models and compatible schemas is native
JSON output (`output_config.format`), preserving the configured thinking and
effort. Schemas with dynamic keys or unsupported grammar constraints must keep
their existing tool path, without silently changing their data model.

Provider references checked on 2026-11-22:

- [Thinking and tool use](https://platform.claude.com/docs/en/build-with-claude/thinking-tool-workflows)
- [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)

## Qualification journal

The observed incident is a P2 reliability defect in a background extraction,
not evidence of lost existing records or a failed chat response. It can miss
new or updated commitments from the affected turn; their presence cannot be
established from an absent model answer.

The fix is at the shared structured-output boundary. Native JSON admission
reads the declared Claude surface, preserves the original Pydantic schema and
rejects dynamic or unsupported shapes before any request. Both buffered and
streamed results retain token callbacks and configured thinking; an unusable
result is still a failure and does not trigger another generation. Other
providers keep their routing, with result settlement shared after buffering.

The real Anthropic and LangChain SDKs run in the regression tests, with only
HTTP replaced by controlled responses. This proves request serialization,
parsing, streaming and accounting callbacks; it does not constitute a live
provider replay. Native JSON can add first-schema compilation latency, and the
vendor can still refuse a schema at its internal grammar-complexity limit.

- Baseline: regression file, 6 failed / 4 passed, exit 1. All six extraction
  success scenarios reproduced the original `StructuredOutputError` through the
  real SDK and a controlled HTTP transport.
- First implementation: the six success cases passed. The truncation regression
  exposed LangChain's partial-JSON repair returning a shorter valid model. Native
  JSON now validates the original text before the provider's truncation verdict;
  the same settlement is used after reasoning streaming and buffering.
- Final boundary review: two additional regressions proved that a provider
  `refusal` could otherwise validate as `{"items":[]}` (2 failed / 2 passed,
  exit 1, buffered and streamed). Native JSON now honors the explicit refusal
  before accepting or repairing any payload, and logs that observed verdict.
- Initial focused qualification: 63 passed, exit 0. The streaming fixture then
  exposed an incomplete simulated usage event: this pinned SDK reads complete
  input/output usage from `message_delta`. The fixture now mirrors that wire;
  no production accounting behavior was changed.
- The raw provider stop reason was not retained for the incident. The logs prove
  an unusable empty answer and the optional-tool request path, not why the
  provider chose to end without output. No missing commitment is inferred.
- No Git operation, production mutation or paid model replay performed.

### Final verification

Commands run from the repository root unless an API working directory is stated.
Logs are in the local `.tmp-codex/anthropic-open-loop/` directory.

| Check | Result |
| --- | --- |
| Expanded LLM, legacy agent helper, Claude surface, open-loop extraction/wiring and prompt guards (command below, API directory) | Final run: exit 0, **2,941 passed**, 184.79 s. Includes both explicit-refusal cases and the legacy helper's real `include_raw` response shape. No pytest warning summary or post-summary resource error. Log: `qualified-final-corrected.log`. |
| Focused final SDK and diagnostic regressions (command below, API directory) | Exit 0: **48 passed**, 4.17 s, including buffered and streamed native JSON, explicit empty/populated results, malformed/refused/truncated responses, tokens and one-request assertions. |
| Non-incremental MyPy on the four affected source modules | Exit 0: no issues in four files. Existing unused-configuration notes for `feedparser.*` and `geoip2.*`. |
| `task lint:cc lint:cycles lint:hygiene lint:observability` | Exit 0. Complexity and import cycles remain within their existing baselines; hygiene, migration-head and metric-producer checks pass. No baseline was raised. |
| `task lint:docs:preview` | Exit 0: no living broken links, stale code paths, orphan documents, fact drift or language/map drift. |
| `task lint` | Exit 1 at the documentation audit: the new `anthropic_schema.py` link is absent from the Git index. The preview above clears it; no Git action was taken. Other checks were run independently to obtain their outcomes. |
| `task lint:backend` | Ruff passes; Black leaves 9,483 files unchanged; MyPy reports no issues in 4,586 source files. The final typed-test command exits 5 without a diagnostic (Task exit 201); a direct invocation of its exact Taskfile list subsequently passes: 223 files, exit 0. No type-checking options were relaxed. |
| `task test:backend:unit:fast` | Task exit 201 / pytest exit 1: **61,332 passed, 4 failed, 30 skipped**, 950.80 s. Details below; this is not an all-green gate. No pytest warning summary or post-summary resource error. |
| New-test strict typing | Exit 0: no issues in the two new test modules, with the Taskfile's strict typed-test import policy. Errors found by this additional check were fixed in the fixtures, without casts, ignores or `Any`. |
| `task lint:frontend` | Exit 0: installed packages match the lockfile; ESLint, accessibility/hooks/complexity/double-cast ratchets, World catalogue and non-incremental TypeScript pass. Existing ratchet debt remains within its baselines. |
| Final scoped size/complexity measurement using the repository's `code_lines` / `function_cc` | `structured_output.py`: 572 logical SLOC (down from 621 before this change); its existing native function is CC 29. New `structured_output_results.py`: 87 logical SLOC, maximum CC 9; `anthropic_schema.py`: 96 logical SLOC, maximum CC 10. |

The full unit run preceded the final explicit-refusal guard and collected the
two old error-wording assertions before they were
updated. Both subsequently pass in the 48-test regression run and the fresh
2,941-test expanded run. The other two failures are:

- `test_repository_doc_audit_has_no_living_broken_links`: the same new file absent
  from the Git index, cleared by documentation preview.
- `test_every_module_a_type_checked_file_imports_is_staged`: the production web
  bundle omits `e2e/fixtures/training-live`, imported by
  `src/lib/live/__tests__/training-close.test.ts`. This is a deployment packaging
  failure outside the Anthropic change; neither file nor the bundle script was
  modified here. The word “staged” in this guard refers to the deployment bundle,
  not to the Git index.

The skips are declared platform/feature exclusions (including POSIX-only tests),
not a new provider-key-dependent skip. No whole-suite success is claimed from
the targeted rerun.

Extending qualification to the legacy agent helper first produced 2,940 passes
and one failure: its fixture returned only the parsed model, omitting the raw
answer requested with `include_raw=True`. The fixture now reproduces that actual
SDK contract, and its Claude assertion checks native JSON explicitly. The fresh
2,941-test run above is after that correction and the final refusal guard.

Expanded behavioral command (API directory):

```text
.venv/Scripts/python -m pytest tests/unit/infrastructure/llm tests/agents/test_structured_output_helper.py tests/unit/core/test_claude_surface.py tests/unit/domains/agents/services/test_open_loop_extractor.py tests/unit/domains/agents/nodes/test_open_loop_extraction_wiring.py tests/unit/domains/agents/prompts/test_prompt_name_literal_sync.py tests/unit/domains/agents/prompts/test_prompt_placeholders_are_produced.py tests/unit/test_no_direct_structured_output_guard.py -q --no-cov --tb=short -o faulthandler_timeout=60
```

Focused regression command (API directory):

```text
.venv/Scripts/python -m pytest tests/unit/infrastructure/llm/test_structured_output_call_failures.py tests/unit/infrastructure/llm/test_structured_auto_tool_repairs.py tests/unit/infrastructure/llm/test_structured_output_anthropic_json.py -q --no-cov --tb=short
```

Source typing command (API directory):

```text
.venv/Scripts/python -m mypy --no-incremental src/infrastructure/llm/structured_output.py src/infrastructure/llm/structured_output_results.py src/infrastructure/llm/anthropic_schema.py src/core/claude_surface.py
```

New-test typing command (API directory; the dedicated cache isolates concurrent
repository checks; no diagnostic is ignored):

```text
.venv/Scripts/python -m mypy --strict --no-warn-unused-configs --follow-imports=silent --cache-dir ../../.tmp-codex/anthropic-open-loop/mypy-tests-cache tests/unit/infrastructure/llm/test_anthropic_schema.py tests/unit/infrastructure/llm/test_structured_output_anthropic_json.py
```

The direct typed-test replay reads `tasks.lint:backend.vars.TYPED_TESTS` from
`Taskfile.yml` with `yaml.safe_load`, then invokes that interpreter with
`-m mypy --strict --config-file=pyproject.toml --no-warn-unused-configs
--follow-imports=silent` and the unchanged list. This supplies the missing
subprocess verdict; the Task command itself is still reported as failed.
