# ADR-275 — A truncated structured output is a refusal, never a rescue

**Status:** Accepted — 2026-09-08; amended 2026-09-27 (the ReAct loop) and
2026-12-22 (every provider's word for a cut answer)
**Amends:** ADR-220 (shared JSON recovery), ADR-226 (document generation — "an
overflow fails honestly"), ADR-258 (a permanent meeting failure is not
requeued), ADR-272 (every spend site answers to both ceilings); the amendment
also amends ADR-248 (the ReAct invariants) and ADR-263 lot 8 (the stop reason)

---

## Context

`json_recovery.extract_json_payload` closes an open JSON structure
mechanically — it was written for fences, prose and trailing commas — and
`_rescue_structured_from_text` then validates what is left. Nothing read
`finish_reason`.

**Measured 2026-09-08** by cutting a valid document payload at 100 positions:
**12 report cuts and 14 deck cuts validated as SHORTER documents**. A report
missing its last three sections was rendered, stored, and announced *"generated
successfully"* — the exact opposite of what ADR-226 states ("an overflow fails
honestly rather than shipping a silently truncated file"). And when the repair
did NOT validate, `get_structured_output_with_retry` replayed the same prompt
three times: a truncation is deterministic, so each retry bought the identical
refusal at full price.

Every structured caller was exposed, not only documents: meeting minutes, the
relationship debrief, the planner, the semantic validator.

The defect had **three doors**, and only two were in the design:

| Door | Providers | How the cut answer survived |
|---|---|---|
| `_buffered_invoke` (native) | OpenAI, Anthropic, DeepSeek, Google | `include_raw` bundle → `rescue_tool_call` → `_rescue_structured_from_text` |
| `_structured_via_auto_tool` | OpenAI reasoning, thinking Claude | a cut answer read as a "miss", then a second full call |
| `_get_json_mode_fallback` | **Ollama, Perplexity** | **found during review**: `json_recovery` is called deliberately here, its own comment naming truncation as a case it "handles" — the shortened object came back with no parsing error at all |

A second finding on the same door: `resolve_owner` reads
`config["metadata"]["user_id"]`, and LangGraph never puts it there (probed:
only `thread_id` is merged into the run metadata). The document service knew
the account and did not pass it, so at that door only the INSTANCE ceiling was
asked — enforcement held solely because the turn entrance asks the per-account
one. `test_every_spend_site_is_bounded` accepts
`get_structured_output_with_retry` by NAME ("carrying the owner"); this call
carried nothing.

## Decision

1. **One predicate reads the provider's own verdict**
   (`infrastructure/llm/output_truncation.py::is_output_truncated`): OpenAI
   chat `finish_reason=length`, Responses `status=incomplete` +
   `incomplete_details.reason=max_output_tokens`, Anthropic
   `stop_reason=max_tokens`, Ollama `done_reason=length`, Google
   `finish_reason=MAX_TOKENS`. Each shape was read in the installed adapter and
   is pinned by a fixture. Doubt never invents a refusal: no metadata, no
   verdict.

2. **It runs at all THREE doors, before any rescue**, and raises
   `StructuredOutputTruncatedError(StructuredOutputError)`.

3. **A complete answer is never refused.** The verdict is consulted only once
   no complete answer exists: a payload the provider parsed without any repair
   (native `parsed`, a validating tool call, a bare `json.loads`) is
   syntactically closed, so the budget stopped the stream *after* the object
   ended and nothing was lost. Refusing it would cost a valid document and a
   second bill. Both directions are pinned: a cut answer is refused, a whole
   one carrying the same `finish_reason=length` is kept. *(What a library
   parsed proves nothing of it: amendment 2026-12-22 (b).)*

4. **Nothing retries it.** `get_structured_output_with_retry` re-raises it
   without a second attempt, and the two application-level replays found in the
   blast radius are closed the same way:
   - `semantic_validator` retried once (it exists for a residual EMPTY-answer
     rate, which a second attempt squares — it cannot complete what a budget
     cut) and now falls open at once;
   - `meetings/processing` marked every `StructuredOutputError` as
     `transient=True`, so a cut minutes synthesis was re-driven by the reaper
     until the attempt budget ran out, each attempt paid. A truncation is
     PERMANENT: new code `synthesis_too_long`, `transient=False`, six locales —
     the same doctrine as the permanent transcription codes (ADR-258).

5. **The refusal is actionable.** The document tool names the budget: *"The
   document exceeded the output budget of the document_generation slot (N
   tokens). No document was produced. Ask for a shorter document, or split it
   into several documents."* No card, no phantom success.

6. **The document service passes `user_id` to the structured door.** The
   guard's blind spot — a "bounded caller" accepted by name — is recorded here;
   tightening `test_every_spend_site_is_bounded` to require the `user_id=`
   keyword is a follow-up audit, because other `TURN` modules may legitimately
   rely on the turn entrance.

## Consequences

- Every structured caller now fails honestly where it used to receive a
  silently shortened object, or pay for three identical retries. Watched
  through the `structured_output_truncated` log event: no new Prometheus
  metric, because a metric no panel reads is a metric nobody acts on
  (ADR-148), and the existing structured-failure counters already fire.
- ADR-226's honesty sentence is true for the first time.
- **Stated limit, wrong** (corrected by the amendment 2026-12-22 (b)): the
  streaming reasoning path was said to hold no raw message, and to be unable to
  shorten silently because a cut tool call fails to parse. It holds one, and
  the library closes the call instead of failing.
- A meeting cut at the budget now dead-letters immediately with a message the
  person can act on, instead of retrying to the same end.

## Alternatives rejected

1. **Detect truncation from the text** (unbalanced braces, a trailing comma):
   that is exactly what `json_recovery` does, and it cannot tell a cut object
   from a deliberately short one. The provider knows; we ask it.
2. **Refuse on the verdict alone, whatever came back**: simpler, and it throws
   away complete documents whose object closed on the last allowed token —
   a false positive paid twice.
3. **Retry with a smaller ask** (fewer sections, a shorter budget): inventing a
   different request the caller never made, and hiding a budget problem the
   operator should see in the slot configuration.
4. **A dedicated Prometheus counter**: the metric-coverage ratchet would demand
   a panel for a rare event the existing failure counters and the log already
   carry.

---

## Amendment 2026-09-27 — the ReAct loop: a cut output never enters the thread

### Context

The decision above covered the three STRUCTURED doors. The ReAct loop reads
free text through `stream_reasoning_events` and nothing there read the
verdict: `react_call_model_node` wrote every reply to `messages`, and
`react_finalize_node` published the last one as the answer.

**Measured on production, 2026-09-25 → 26.** The third model call of a relayed
phone call (ADR-301) ran to its output budget: **20 000 tokens, 71 822
characters, no tool call**. The loop served it, and the thread kept it — ONE
thread per account, shared by the chat, the voice relays and every routine. The
model then copied it into later calls: the relayed live session three minutes
later, then **seven routines out of seven** the next morning, each stopping
after one iteration with no tool run and no e-mail sent (an evening chat turn in
between, and the eighth routine at 07:00, answered normally). Two
different instructions came back with **exactly 73 193 characters**: verbatim
recopy. Each copy of ~20 000 tokens pushed the rest of the history out of the
reducer's token window (141 → 28 messages). `token_usage_logs.status`,
`agent_decisions.outcome` and `scheduled_action_runs.outcome` all said
*success*; the owner reset the conversation by hand, after which every run was
normal. Since 2026-09-05 (the capture of inference parameters) exactly nine
production calls reached their output cap: these nine, all in that thread. What
made the model degenerate the first time is not knowable — the reset purged the
thread, Langfuse is off, and logs carry no content by design (ADR-317) — which
is precisely why the system must contain it rather than hope it never recurs.

### Decision

1. **A reply the provider cut is neither an answer nor a plan, and it never
   reaches `messages`** (`nodes/react_output_guard.py::model_call_update`,
   the ONLY writer of a model call's update). Its text stops wherever the
   budget fell; its tool calls may be the unfinished half of a plan — running
   part of it would act on a decision the model never completed. The
   call still advances the iteration and charges its seconds: it ran, and it
   was billed.
2. **It ends the loop through the ONE stop predicate.** The guard writes
   `react_output_truncated` (declared in `MessagesState`, reset by
   `react_turn_reset()` — the guard test refuses one without the other), and
   `react_exit_reason` returns `output_truncated`, first: when the cut call
   also exhausted a budget, the cut is what explains an answer with nothing in
   it. The router finalizes on it (logged once, where the output was refused —
   never as a time budget), the decision register records it as the turn's
   `stop_reason` (ADR-263 lot 8), and `STOP_REASON_WORDING` says it in six
   languages (the boot guard reads the predicate's returns).
3. **The finalize node explains with the same predicate**
   (`react_budget.loop_cut_reason`, its only reader of the stop condition):
   an empty final message and `truncation.reason = output_truncated`, so the
   response node synthesises from the tool results that DID come back under
   the existing `react_truncation_directive` — ADR-248 invariant 1's path. A
   recovery pass whose call was cut hands its draft back (ADR-310: a complete
   answer is never traded for nothing). A final answer given ON the last
   allowed iteration stays a finished answer.
4. **Nothing retries it.** Same doctrine as point 4 above, and a second reason
   specific to the loop: a turn that already acted (a sent e-mail, a created
   event) would act twice.
5. **It is counted and shown**: `react_output_truncated_total` on dashboard 20
   (« Model Outputs Cut at the Budget », expected 0), the `output_truncated`
   verdict on the turn's panel, and one `react_output_truncated` warning with
   facts only (output and reasoning tokens, characters, call counts). Unlike
   the structured doors — whose refusal raises an error the existing counters
   already count — the loop's cut left no failure ANYWHERE; that invisibility
   is what let it run for twelve hours.

### Measured before trusting the design

The loop judges the AGGREGATE of a stream, not a buffered reply. Pinned by
`tests/unit/infrastructure/llm/test_output_truncation_streamed.py`: through the
production OpenAI-compatible client on a fake SSE transport, the aggregate
carries `finish_reason=length` (and not on `stop`); a verdict an adapter puts in
`generation_info` (Gemini `finish_reason`, Ollama `done_reason`) is merged into
the message metadata by langchain-core; Anthropic writes `stop_reason` on its final
chunk — only while `stream_usage` is on, which the adapters keep for accounting
(ADR-220): switching it off would blind this guard too. A library upgrade that
loses either path fails the build instead of blinding the guard. The incident itself is replayed on the real nodes,
router and reducer (`test_react_output_truncation.py`): the next turn's model
is never shown the cut text.

### Alternatives rejected

1. **Keep the message but mark it**: every later call would still be shown the
   text the model copied — the contagion channel is the persistence itself.
2. **Retry the call**: a loop that already acted would act again, and a cut
   provoked by the history repeats with the same history.
3. **Detect a cap from the token count** (`completion_tokens ≥ max_tokens`):
   a second, derived reading of what the provider states outright — the
   predicate above is the one reading.
4. **An alert**: no ReAct metric carries one; the answer now states the
   interruption to the person, the panel shows the rate, and the register
   keeps the reason.

## Amendment 2026-12-22 — every provider's word for a cut answer

**The defect.** The predicate read one word per provider, and three providers have more than
one. Those answers passed for complete: the ReAct loop wrote them to the thread, the repair
closed their open JSON, the direct calls sent them out.

| Provider | Word | What it says |
|---|---|---|
| Anthropic | `stop_reason: model_context_window_exceeded` | The context window is full. Every model since Claude 4.5 accepts a request whose input and `max_tokens` exceed it together. « Treat the response as truncated. » |
| Google | `finish_reason: CONTINUATION` | « The per-request token limit, but generation is not yet complete » (the installed SDK). |
| DeepSeek | `finish_reason: insufficient_system_resource`, `aborted` | The provider interrupted the generation, with an HTTP 200. |

They were found while adding the Claude 5.6 pair, whose migration guides ask for the first one.

**The rule.** All of them are cuts for whoever reads the text: `is_output_truncated` is true,
and the logic of none of its readers had to change. What differs is what the same request may
bring the next time, and one function decides it, `raise_truncated`. A limit would be met
again: `StructuredOutputTruncatedError`, never retried, permanent for a meeting. An
interruption may not be: `StructuredOutputError`, which the retry wrapper asks again within
its bound (`is_generation_interrupted`).

**What is said.** The decision register no longer names a cause it cannot know: « cut before
its end », in six languages, where it said « at its maximum length ». The provider's own word
stays on the debug panel.

**The guard.** `tests/unit/infrastructure/llm/test_output_truncation.py` sorts every stop the
installed Anthropic (beta ones included), OpenAI and Google SDKs declare: an upgrade that
brings a new one fails until someone says what LIA does with it. Played with the constants of
the day before, it names the two words that were missed.

The other providers publish their words outside any SDK LIA installs, so nothing watches them.
Read on 2026-12-22: DeepSeek's are above; Qwen's API reference and Ollama's source have one
word for a cut, `length`, which was already read; no list was found for Perplexity.

**Proofs.** Read in the vendors' references and SDKs, then played through the production
Claude and DeepSeek clients on a fake transport. Not measured on the real APIs.

## Amendment 2026-12-22 (b) — « whole » is read here, never taken from a library's parser

**The defect.** Decision 3 kept « a payload the provider parsed without any repair ». On the
installed libraries (langchain-core 1.5.6) that proves nothing:

- a streamed call is rebuilt by a parser made to show it while it is being written. It closes
  what is open and drops characters from the end until something reads;
- the library's JSON and Pydantic parsers do the same to an answer in one piece: on the door that
  uses them (Ollama's `json_schema`), a cut answer was accepted every time;
- Claude's API sends a call as an object, whole in shape and cut in its values. The vendor: run a
  call only when the stop reason is `tool_use`, « even a closed block isn't safe to run ».

And the verdict was read only once no answer had come. An answer its provider DECLINED after
writing it whole was therefore used: six of six, on the six ways the door asks. One of them reads
a confirmation, where « declined » became « confirm ».

**The rule.** One order, for every door, in one piece or streamed
(`structured_output_results.settle_answer`):

| | The answer | What becomes of it |
|---|---|---|
| 1 | its provider says to discard it: declined (ADR-303), or out of its schema (ADR-306) | refused, however whole it looks |
| 2 | whole: a text read strictly to its end, or a call an adapter read to its end | kept, even on the last allowed token |
| 3 | cut | refused, before any repair |
| 4 | complete but misspelt | repaired (ADR-100) |
| 5 | anything else | a miss |

A stream's calls are read again from the text they were written in (`streamed_calls`), so whoever
consumes a stream meets the message an answer in one piece would have been. No call of a reply
Claude cut is ever a whole one; its native JSON is, once read to its end.

**Who may ask again.** One rule for the same request, `client_retries.may_be_asked_again`: an
answer the model finished and nobody could use is asked again within the caller's bound; one that
was cut, refused or declined (`StructuredOutputDeclinedError`) never is. « Sending the same
request to the same model usually returns another refusal », says the vendor, and a declined
answer was bought up to three times.

**Nothing is bought twice in one call.** A stream that brought no answer used to be asked again in
one piece, and the pair remembered in each worker (ADR-091). What the stream produced is now
judged like any other answer, so the second purchase, its memory and
`llm_reasoning_stream_double_call_total` are gone.

**Proofs.** `test_structured_output_wire_verdicts.py` plays every provider, every form it is asked
in and every ending, in one piece and streamed, through the installed clients on a fake
transport. 246 of its cases failed on the code before. Not measured on the real APIs.

## Amendment 2026-12-23 — no call that binds a tool is streamed

The live reasoning display is retired
([ADR-087](ADR-087-Native-ChatOpenAI-And-Per-Provider-Reasoning.md), amendment of the same day),
and it was the only consumer of a stream of a tool-bound call. `streamed_calls` leaves with it:
nothing reads a stream's calls again from their text, because no such stream is asked for.

What holds the rule now:

- every door of the structured output asks its provider in one piece, a client built to stream
  included (`_in_one_piece`), and the auto-tool door is Claude's alone: a miss there is refused,
  a failed call raised as itself, never answered by another request;
- a JSON answer is still validated as the text it arrived as, so a client that reads every
  answer as a stream by construction (Ollama's) changes nothing to the verdict;
- only a slot that writes words for a person is built to stream, and none of those binds a
  tool: the factory's list is held exhaustive over the slot registry
  (`test_one_request_per_model_call.py`), with the guard that nothing in `src` asks a model for
  a stream of events.

The wire-verdict proofs keep two ways of asking, a client built in one piece and a client built
to stream by itself; the third, the watched call, left with the code it covered.

## Amendment 2026-12-23 (b) — a stop word nobody knows ends no answer

**Found.** Every verdict above reads a word the provider gives the end of its answer, and each
list of words was open: a word in none of them ended a FINISHED answer. Read in the installed
adapters that day: langchain-google-genai writes `UNKNOWN_<n>` for a reason its SDK cannot
name; langchain-openai copies the status of a Responses API answer into `finish_reason`, and
four of its six states (`failed`, `cancelled`, `in_progress`, `queued`) were read by nobody, as
was an `incomplete` answer whose reason was neither of the two the SDK declares; and a word a
provider adds tomorrow needs no SDK upgrade to arrive.

**Decision.** The owner asked for it on 2026-12-23. The vocabulary is closed, in one place
(`output_truncation`):

- every word LIA reads an end from is declared there, sorted: the model ended its answer or
  handed over its calls; a cut; an interruption; a word another predicate reads (a refusal, a
  pause, an unmatched schema, an incomplete answer through its reason); a word an SDK declares
  and that stays read as before (below);
- a word in none of those lists, in `stop_reason`, `finish_reason` or `done_reason`, is an
  INTERRUPTION (`unknown_stop`, read by `is_generation_interrupted`), and so is a Responses API
  answer that never completed. Every reader of a cut follows with no change of its own: a
  text is withheld, a structure is kept only if it came whole and is never repaired, the loop
  ends on `output_truncated`, and the same request may be asked again, within its caller's
  bound. No call of a reply Claude ended on an unknown word is used (`may_close_a_cut_call`);
- where the SDK parses the answer inside the call (OpenAI's strict schema), the same verdict is
  read from the response object the failed parse carries (`is_failed_parse_interrupted`):
  until then it read as the model's validation defect;
- a stream is judged on its END: a refusal holds whatever chunk says it, and how the answer
  ended is what the last chunk that names an end says (`names_an_end`), because a frame may
  carry a word of its own for « not finished yet »;
- each unknown word is logged once per worker (`model_stop_word_unknown`, with its field and
  what names the provider), a bounded number of them, and the verdict never depends on it.

**Left as they were.** Ten words an SDK or a vendor declares keep the reading they had, each
with its reason in the module: `compaction` (no request of LIA asks for one), Gemini's
`FINISH_REASON_UNSPECIFIED`, `OTHER`, `MALFORMED_FUNCTION_CALL`, `UNEXPECTED_TOOL_CALL`,
`TOO_MANY_TOOL_CALLS`, `NO_IMAGE` and `IMAGE_OTHER`, Ollama's `load` and `unload`. An answer
that holds nothing is read as empty whatever ended it. `OTHER` is the open one: Google does not
say whether the text before it is whole, and it is still read as an answer.

**What it costs.** A provider that starts ending FINISHED answers on a new word has its texts
withheld and its unfinished structures refused until the word is sorted here: a degradation
that is said (the log line, the existing counters of cut answers), where the opposite error was
silent. The census test fails on any word an installed SDK declares and nobody sorted, so an
upgrade cannot bring one in unseen; a word no SDK types (DeepSeek's, Ollama's, any compatible
server's) is caught only when it is met.

**Proofs.** `test_output_truncation.py` sorts every word the installed SDKs declare, with
DeepSeek's and Ollama's references. `test_stop_words_on_the_wire.py` plays the client LIA builds
for each of the seven providers on a transport with no network: a finished answer ends on a
known word in one piece and once a stream's chunks are added up, and an unknown one withholds
the answer through each of them, shown as it comes included. `test_structured_output_wire_verdicts.py`
plays the same end through every door of the structured output. Nineteen mutations of the
three modules were run in memory against those tests.

**A gateway's own word is declared by its operator** (added the same day, at the owner's
request). The cost above falls hardest on a compatible gateway that ends EVERY finished
answer on a word of its own: no SDK declares it, so nothing warns before the first answer is
withheld, and the remedy was a change of code. `LLM_FINISHED_STOP_WORDS` names such words
(comma-separated, case kept, empty by default): a declared word ends a finished answer for
every reader, through the one predicate that decides « LIA reads an end from this word »
(`output_truncation._reads_an_end_from`). The closed vocabulary keeps its two properties. A
word LIA sorts is read there first, so declaring `length` or `max_tokens` changes nothing: an
operator can add a finished end, never turn a cut into an answer. And the setting holds words
only — one token of a stop word's shape, of a log line's length, sixteen at most — or the
application refuses to start (`core/config/llm.py`). The word applies to every provider: a
deployment declares what its own gateway says, and a real provider's new word is still
sorted in the code. Proofs: `test_llm_stop_words_settings.py`, and
`TestAWordItsOperatorDeclared` in `test_output_truncation.py`.
