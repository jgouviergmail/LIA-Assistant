# ADR-336 — Requested outcomes checked against canonical observations

**Status:** Accepted — implemented and qualified locally; deployment is not certified.
**Date:** 2026-10-07
**Deciders:** The owner authorized factual simulations and semantic improvements;
Codex recorded the implementation choices and their measured limits.
**Scope:** Query analysis, tool observations, ReAct recovery, checkpoints and final synthesis.

**Amends:** [ADR-310](ADR-310-ReAct-Turn-Judged-On-Its-Result.md),
[ADR-303](ADR-303-Tool-Failure-Restitution.md) and
[ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md).

## Context and problem statement

ADR-310 allows bounded recovery when the loop declares an unresolved fact. Its
truthfulness still depends on the model identifying its own gap. A successful
tool response can describe the wrong date, an incomplete list or a prepared
draft while the final text claims the user's request was completed. A delegated
MCP report does not expose enough canonical observations to prove each action
that an inner assistant says it performed.

These are different states from a transport failure. The assistant needs an
independent record of the explicit requested results and of what the tools
actually established, while avoiding another verifier model on every turn.

## Decision

1. **Extract explicit obligations from the current request.** The analyzer
   supplies structured requested outcomes with literal source anchors and
   constraints such as operation, exact field value, count, date and same-item
   matching. The application validates those anchors against the person's
   actual current query. An analyzer inference is not a new user obligation.
   Extraction remains model-dependent: an omitted or misunderstood obligation
   cannot be certified by this mechanism.
2. **Anchor relative dates on the server.** The request day and timezone are
   captured for the turn and retained through checkpoint/resume. Civil dates
   preserve their calendar day; timestamps with offsets are compared in the
   request timezone. A resume on a later day must not change what “tomorrow”
   meant. An unreadable or malformed date does not corroborate a date prefix.
3. **Observe canonical outputs before model projection.** Available tool
   identity, arguments, explicit success and completeness markers, and actual
   structured data produce the evidence. A pending confirmation stays pending;
   an opaque or delegated result stays unknown. MCP safety annotations do not
   prove an action verb. Incompleteness in metadata overrides a completion claim
   in data, and lack of a cursor alone does not prove exhaustive retrieval.
4. **Judge the requested constraint, not textual similarity.** Exact supported
   scalar values, full lexical boundaries and same-item constraints prevent a name,
   decimal, mailbox or URL prefix from satisfying a different requested value.
   Scalar matching currently compares string representations, so a numeric value
   and its identical textual representation are not distinguished. Counting
   across pages would require verified identity and page-chain evidence; that
   pagination proof is not implemented. Independent observations remain unknown
   when only their unverified sum could satisfy the requested minimum.
   The status vocabulary distinguishes satisfied, missing, failed, partial,
   pending confirmation and unknown. Unknown is not a success or permission to
   infer hidden execution.
5. **Keep compact evidence in state.** Constraint-specific verdicts and observed
   counts travel through JSON-compatible checkpoint state instead of duplicating
   entire raw tool payloads. This is an outcome ledger, not a second data
   registry or a replacement for effect accounting.
6. **Canonical gaps also reach recovery and final synthesis.** Missing, failed
   or partial requested results can activate the existing bounded recovery
   mechanism even if the model omitted its `<unresolved>` declaration. Recovery
   stays read-only and cannot replay a mutation or an opaque delegation to
   establish a result. Pending and unknown states retain their distinct
   meaning. Final synthesis receives the verified coverage and gaps, with the
   existing budget exits and stop predicate still controlling execution.

The source-level proof boundary is
[ADR-335](ADR-335-Canonical-Semantic-Proofs-And-Constructible-Dependencies.md).
This decision strengthens the result checks in ADR-310; it retains that ADR's
transient recovery instructions, complete replacement answer and draft fallback.

## Considered options and trade-offs

| Option | Benefit | Reason for the decision |
|---|---|---|
| Trust the final reply or model-declared gaps | No extra application state | A model can omit a gap or mistake a draft for an executed action |
| Add a verifier model after every turn | Flexible natural-language assessment | Additional latency/cost and another probabilistic claim without stronger source evidence |
| Persist complete tool payloads in another ledger | Easy later reinspection | Duplicates the registry and expands checkpoints and prompts |
| Anchored obligations with compact canonical verdicts | Independent, reproducible checks of supported constraints | Selected; bounded by extraction quality and the explicit tool contracts |

## Consequences

The assistant can distinguish useful partial work from false completion and
carry a verified gap into an honest answer. Conservative unknown states can
leave a request unresolved even when an external assistant claims success.
No instruction to recover authorizes another write, overrides HITL or expands
the person's request. More exact checks do not make an extraction model
deterministic or certify external provider accuracy.

## Validation and follow-up

The [execution qualification](../technical/SEMANTIC_EVOLUTION_QUALIFICATION.md)
records result, delegation, lexical and date oracles, as well as the bounded
real-model comparison. The [recorded component observations](../superpowers/qualification/semantic-components-2026-10-06.json)
retain the measured counterexamples.

Representative tests cover
[requested outcomes](../../apps/api/tests/unit/domains/agents/semantic/test_requested_outcomes.py)
and [delegated evidence](../../apps/api/tests/unit/domains/agents/semantic/test_delegated_outcome_evidence.py).
Extend supported constraints only with both a satisfying canonical observation
and a near-match that must remain unsatisfied. Future production evaluation
must separately measure extraction omissions and actual end-to-end completion.

## Amendment 2026-10-12 — a page cut at the tool's cap is not a gap

Decision 6 let a started read that returned `partial` activate the bounded
recovery pass. A read is `partial` whenever its result carries `truncated`,
`has_more` or a next-page token — the normal outcome of any calendar window
holding more events than the tool's cap, and of any mailbox with a next page.
Measured on the owner's dev turns of 2026-10-12: 4 ReAct turns of 4 took a
pass that ended `still_unresolved`, two model calls and 10 to 15 s each (one
of them rewriting the whole answer); on an agenda question the loop re-read 21
windows. On production over seven days: 21 turns of 65 took a pass, 14
fruitless, a median of two iterations added. The pass cannot succeed: the cut
is structural, the model already holds the page and ADR-286's note states the
cut to it; and `observed_recovery_outcome` kept `still_unresolved` while the
flag stood. The directive also told the model « your answer declared » facts it
had never written.

**Decision.** Among started reads, only a read that FAILED is an observed gap
(`react_observed_gaps.observed_gaps`). The goal-level verdicts are unchanged:
a requested goal left missing or failed, or partial when the request demanded
completeness (`requires_complete`, anchored on an exhaustive quote), still
reaches recovery and the final synthesis. A gap the model declares itself
(ADR-310) is untouched. The pass log counts declared and observed gaps apart
(`declared_count`, `observed_count`) and the directive names the facts as
« declared in your answer above, or observed by the system ». Pinned by
`test_a_page_cut_at_the_tool_s_cap_is_not_an_observed_gap` beside the tests
that keep a failed read and a demanded completeness as gaps.

## Amendment 2026-11-16 — a withheld answer hands its turn's reads to the response

Decision 6 suppresses the loop's completion claim when a requested result has a
known gap, « so the response can synthesize from the actual tool results ». The
response received none. Read on a traced turn during the ADR-390 qualification
(E06, « what day must I return the books to the library? »): the loop read the
reminder holding the day and wrote a correct answer; the requested result sat in
the domain the analyzer had guessed (the tasks, which no connector served), its
only tool failed, the coverage withheld the answer — and the response node's
input held the failed verdict, the runtime failures and nothing else. The turn's
registry and its tool results reached it only BESIDE a non-empty answer
(`_apply_react_passthrough`); `drop_current_turn_responses` removes every message
after the question, on the promise that `agent_results` keeps the answer. A budget
exit (ADR-248, invariant 1, whose directive tells the response that « the tool
results already in this context ARE valid ») took the same path to the same
nothing. Measured: the answer « I could not find the return date » on four loop
draws of four.

**Decision.** `orchestration/tool_data_projection.react_handover` decides what a
ReAct turn hands its response: its answer when it delivered one; otherwise the
turn's registry and the reads `react_turn_tool_data` collects — this turn's tool
messages (counted from the END, `current_turn_responses`) that returned a result,
as the loop read them, minus failures (the failures directive states them,
ADR-303), calls that never ran, acts (their own directive, ADR-263 §23) and reads
whose items the registry already shows. They travel as one step payload the
response's data section already reads (ADR-347, `FIELD_TOOL_DATA`), under the
response slot's budget. The coverage itself is unchanged: a requested result
whose guessed source failed still withholds the claim — kept, because a source the
person NAMES and never connected must not be answered « nothing there » on the
loop's word; telling a named source from a guessed one would change the
analyzer's contract, left to the owner.

Proven by `tests/unit/domains/agents/nodes/test_react_withheld_answer_data.py`
and on the traced turn: the response's input now holds the reminder and the
forecast, and the answer gives the day and its weather.

## Amendment 2026-12-11 — the pass says it only reads, and an act is told by its outcome

**Measured** (production, 2026-12-11, read-only). The booking turn of ADR-059
amendment (l) declared « booking not done » in `<unresolved>`. The pass it bought
called the browsing task again, and decision 6 refused it
(`react_call_execution._recovery_guard`: a tool that can act). The refusal told the
model the mechanism (« Recovery passes may read evidence only… report the unresolved
action »), and the model wrote it into the answer: « this pass only allows reading the
site, and a booking is a write ». The person read it as LIA's limit on that site. The
recovery directive had never said that the pass only reads: enforced, not published
(ADR-184).

**Decision.**

- The directive publishes the rule in the words the refusal states
  (`RECOVERY_READ_ONLY_RULE`, « from now on in this turn only tools that read run »,
  held to the directive by a test): told first, the model is not led to a call that
  will be refused.
- The refusal states the same rule, then what the answer tells: the act as the
  earlier calls of the turn left it (done, awaiting the person, or not done, with what
  blocked it and what they can do), never the refusal. The directive closes the same
  way: the answer speaks of outcomes, never of the pass.
- The refusal stays a call that never ran (`tool_call_not_run`): no verdict is counted.

**Limits.** A pass still refuses a browsing task, even one that only reads. Whether a
tool whose effect is decided inside the call (`EFFECT_DECIDED_INSIDE`) may run in a
pass is left to the owner. The wording informs the model; a real turn shows whether
the answer now speaks of the outcome alone.

**Proven.** `tests/unit/domains/agents/prompts/test_react_recovery_doctrine.py`
(`test_the_pass_publishes_that_it_only_reads`) and
`tests/unit/domains/agents/nodes/test_react_checkpointed_execution.py`
(`test_recovery_reads_only_and_preserves_completed_results`).

## Amendment 2026-12-12 — a failure forces a pass only when the turn can still act on it

**Measured** (ReAct audit of 2026-12-12, production, 7 days, aggregates read-only): 27 recovery
passes for 78 finalized turns, none resolved (`react_recovery_turns_total`: 2 partial, 21 still
unresolved). Of the 18 passes the code forced, 9 followed a refusal of LIA's own limiter on
`fetch_web_page_tool`, whose window outlasts the pass: 0 of 23 refused reads recovered. Two
defects stood behind decision 6:

- every started read that FAILED forced a pass, whatever its code — a limiter window, a refused
  access, a switched-off capability, a connector the account lacks: the same source refuses
  again, and the turn cannot change it;
- a failed read stood for the whole turn: when the loop corrected the call itself (the first
  rung of ADR-310 — the same tool, other arguments, another signature), the code still forced a
  pass after the correction, and `observed_recovery_outcome` reported a pass that corrected it
  as `still_unresolved`.

**Decision.**

1. A read observation keeps its failure's structural code (`ReadObservation.error_code`, read by
   `core/tool_outcome.error_code_of`, never from a text — ADR-303).
2. `FAILED_READ_LEAVES_A_CHANCE` (`nodes/react_observed_gaps.py`) says for every `ToolErrorCode`
   whether a failed read leaves its turn something a pass can do: the call corrected
   (`INVALID_INPUT` and the other argument codes), a transient failure (`TIMEOUT`,
   `EXTERNAL_API_ERROR`, `INTERNAL_ERROR`, …) do; a limiter window, an access or configuration
   refusal, a switched-off capability, a source with no such item or nothing (`NOT_FOUND`,
   `EMPTY_RESULT` — an empty read can answer a question) and a choice only the person can make
   (`DISAMBIGUATION_REQUIRED`) do not. A third party's own code, or none (an observation a
   checkpoint kept before the code was), keeps the pass it always had. Declared for every code,
   checked at boot (`assert_failed_read_verdicts_completeness`, `StartupCompletenessError`).
3. A failed read that a LATER read of the same tool answered (a result, empty or cut at the cap),
   made by ANOTHER model message, is no gap: the observations keep the order the reads happened
   in (`_book_read` re-books a read at the end) and the message that made each
   (`ReadObservation.message_id`). A success before the failure, another tool's, a sibling of
   the same message (several pages fetched at once, one refused: asked beside it, it corrects
   nothing) or a read whose message was not recorded answers nothing.
4. Unchanged: a goal left missing, failed or partial (the coverage); a gap the model declares
   itself — no pass is forced on a refused read, and the model's own `<unresolved>` still buys
   one; a page cut at the cap; the read-only pass.

**Not measured, deduced** (owner's rule: a rule is played on real cases before it is
recommended): the verdicts of the codes production did not show (2 passes of 27 came from
« another failure »). Each follows from what the code means within a turn; a wrong `False`
costs a pass the model can still buy by declaring the gap, a wrong `True` a pass forced as
before.

**Proofs**: `tests/unit/domains/agents/nodes/test_react_checkpointed_execution.py` — the
limiter's refusal through the real execution path (its code recorded, no pass forced); each
code the turn cannot change; the codes that keep their pass, an unknown code and an old
observation; the model still declaring what a refused read left unknown; a failure answered by
a later read of its tool (no pass, a pass that corrected it reported `resolved`); a success
before the failure, another tool's success, a sibling of the same message and an unrecorded
message answering nothing; a read retried in a later message after another success that fails
again; the verdict of every code, and the boot refusing one without. Six mutants of the rule,
the order, the message, the code's reading and the boot check, all detected. A real turn in dev
(2026-12-12, the proof account, a page answering 403): the read kept `FORBIDDEN` and its
message, and wrote no started-read gap; the pass that followed came from the request's own
coverage (« the page's content: failed ») and the model's declaration, both kept.

## Amendment 2026-12-13 — the withheld answer handed over: measured, not adopted

The ReAct audit (lot 2b) proposed handing the loop's withheld answer to the response beside
the reads, the verdict unchanged. **Measured** first: in production over 7 days, 30 ReAct
answers of 88 were withheld by the coverage — never a final message reduced to its reasoning —
and the response always received reads (19) or registry items (11). A bench on three real
withheld turns in dev (the proof account; the real `response_node` run twice on the state just
before it, in a separate process) answered the same with and without the loop's answer: a page
refused (403), a source the account never connected, a question half obtained. The loop's own
words carried mechanism (« this pass only allows reading ») the response, rightly, did not
repeat. **Decision: the coverage keeps withholding the claim** (amendment 2026-11-16 stands).

**Found by the same bench, not treated here** — reported to the owner: on the half-obtained
turn (« the time in Tokyo, and what does that page say? »), both variants gave the time and
said nothing of the page, although the response's directive held the page's `failed` verdict,
the typed `FORBIDDEN` failure and the rule « say what succeeded as well as what failed ». The
response does not yet hold that rule when another requested result succeeded; changing its
prompt touches every engine and is left to the owner, with a bench across the response slots.

## Amendment 2026-12-25: a text read by windows says that it goes on

**The defect.** Decision 3 reads completeness from explicit markers. Two readers each kept their
list of them (the judge of a requested result, the reuse of a read), and neither knew
`next_offset`, by which a window of a long text or a page of a list says where the next one
starts. The tool's words told the model that the text went on; the verdict did not: « résume tout
le contrat » answered from the first window of a document was `unknown`, never `partial`, so no gap
reached the recovery pass or the final synthesis. No windowed reader may be reused within a turn
today (none declares a reuse TTL), so the second list was a trap waiting for one.

**Decision.** « Is this the whole of it? » has one reading, `core/tool_outcome.declared_completeness`,
beside « did this call succeed? »: False when the payload says it is a part, whatever else it
says; True when it says it is the whole; None when it says neither. The last window of a text says
nothing more than that nothing follows it, so a request for everything stays `unknown` there, as
decision 3 wants. A page cut at a tool's cap is still no gap unless the request demanded
completeness (amendment 2026-10-12).

## Implementation references

- [Requested outcome contracts](../../apps/api/src/domains/agents/analysis/requested_outcomes.py)
- [Canonical observation and coverage](../../apps/api/src/domains/agents/services/outcome_evidence.py)
- [Final synthesis directive](../../apps/api/src/domains/agents/services/outcome_directive.py)
- [Observed ReAct gaps](../../apps/api/src/domains/agents/nodes/react_observed_gaps.py)
