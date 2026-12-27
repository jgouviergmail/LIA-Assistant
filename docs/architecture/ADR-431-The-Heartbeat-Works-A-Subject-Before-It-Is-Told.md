# ADR-431: The heartbeat works a subject before it is told

**Status:** Accepted, 2026-12-26. Owner request (2026-12-24): the proactive notifications trigger well,
but « le contenu manque de proactivité », « cela ressemble plus à des notifications sur trigger »; what is
expected is « un travail pertinent réalisé en amont pour y inclure une réflexion et des actions
proactives travaillées et utiles ». Owner directives (2026-12-26), which framed the decision: no list of
cases but « un LLM capable de raisonner », given every existing resource and generic directives;
« aucune action mutable réalisée dans le cadre de la proaction », everything else allowed (a reply
prepared in the message, a time slot proposed precisely); « on ne fait pas de notifications proactives
sur les sources éteintes. Mais une action proactive n'est pas limitée par ces switches »; the slot that
writes the message becomes the loop and is renamed « Heartbeat Message (ReAct) ». Off by default
(`HEARTBEAT_WORK_ENABLED`).

Applies [ADR-197](ADR-197-Interrupt-Permission-Is-Not-Connection.md) (a source switch decides what may
interrupt), [ADR-281](ADR-281-Anticipated-Moments-And-Mail-Watches.md) (anticipated moments),
[ADR-404](ADR-404-Deferred-Tool-Loading-And-The-Tool-Ceiling-Are-Declared-Per-Model.md) (deferred tool
loading), [ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (nothing held across a wait),
[ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) (both ceilings),
[ADR-303](ADR-303-Tool-Failure-Restitution.md) (a failure is said),
[ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md) (a prompt states what the code enforces) and
[ADR-107](ADR-107-Dead-Code-Remediation-S7.md) amendment (c) (a sub-loop holds no SMS evidence).

Technical document: [HEARTBEAT_AUTONOME.md](../technical/HEARTBEAT_AUTONOME.md) § « The work ». The
measurements that preceded it: [the design](../superpowers/specs/2026-12-24-prepared-initiatives-design.md)
and [its plan's journal](../superpowers/plans/2026-12-24-prepared-initiatives-plan.md).

## Context

A heartbeat decision chose a subject, then a second call rewrote its draft in at most two sentences.
Nothing was done between the two: the rules asked the decision to END on an offer (« want me to prepare
this meeting for you? »), so the person received a trigger and the work stayed theirs. The measurements of
2026-12-24 and 25 showed that a loop given LIA's reading tools does the work an offer only proposes
(a review written out, options found, a reply ready to send) and stays silent when nothing is worth
telling; they also showed what a loop invents or decides when nothing holds it.

## Decision

1. **The decision chooses, and knows a work follows.** While the work is on, it is asked with its own
   rules (`heartbeat_decision_work_prompt`): the triggering rules are unchanged, every offer becomes a
   brief (`reason`: why now, and what is worth looking into or preparing), the draft is the fact as it
   stands. It sees the next days of the agenda apart — read in the same request, marked, « to prepare
   for, never to announce » (`heartbeat/calendar_context`) — and the subjects already worked for nothing
   (`heartbeat/worked_memory`). Its floors and its SMS checks hold before anything is worked.
2. **The work is the agents' ReAct loop, on the slot « Heartbeat Message (ReAct) ».** The heartbeat hands
   the subject through a port (`domains/shared/proactive_work`; `heartbeat` imports nothing of
   `agents`); the agents run `ReactSubAgentRunner` for the person, given their context explicitly, with
   every reading tool of their chat's catalogue (`build_turn_catalogue(read_only=True)`), deferred where
   the slot's model defers them. The loop writes the notification itself, or declares that nothing is
   worth telling (`<lia_nothing_new/>`). The rules it follows are generic and stated once
   (`heartbeat_work_prompt`), repeated inside each tool result.
3. **What the code holds, whatever the model writes.** No tool that acts and no third-party tool is
   offered; an address is opened only when it stands, as written, in what the loop was given or in a
   tool result, or is that page without its query (`tools/react_runner_provenance`); no tool carrying
   SMS is bound and the task never quotes the SMS section; the account's ceilings are asked before each
   call; rounds and time are bounded by settings, a slot lifting the time.
4. **How a work ends.** A message is sent as it is. Nothing worth telling is a silence
   (`HeartbeatOutcome.NOTHING_PREPARED`), its subject kept for a few hours so that no pass works it
   again. A failure tells the fact as it stands, written in one call as before. A departure advice and a
   subject resting on an SMS are never worked: told at once, the SMS through the one-call message that
   revalidates it.
5. **A source switched off triggers nothing; it limits no work.** The anticipated moments, which ignored
   the switches, now obey them (ADR-281 amendment 2026-12-26). What a work may read is the account's
   catalogue, whatever the switches say: they decide what may interrupt, never what may help.
6. **What it costs is said once.** The work's calls are captured and joined to the decision's, so every
   path that bills a heartbeat bills the work; a work that is cancelled or outlives its clock bills what
   it spent itself. The sweep ends its read transaction before the selection waits (ADR-304).

## Consequences

- A worked notification costs a loop of calls instead of one, and takes tens of seconds per person; a
  deferring model keeps the tools out of the requests until it searches them. The silence of a work is
  counted (`heartbeat_decisions_total{outcome="nothing_prepared"}`), its loop by the sub-agent metrics.
- The slot now requires a model that calls tools; its id is unchanged, so stored settings stay.
- The settings panel says when a kind of moment waits on a source switched off
  (`moment_kind_switched_off`).
- Proven on the real chain with a scripted model (selection, loop, guards, writing); real messages are
  the proof still to make, on the owner's word.

## Rejected

- **A separate missions engine** (domain, tables, sweeps of its own): measured, then abandoned for a step
  inside the heartbeat, which already decides when to speak.
- **The chat's `react_agent` slot**: a notification can take the time a chat cannot; one slot of its own
  is set apart from the chat's speed and cost.
- **A list of cases**, and the subjects of the owner's two examples: the loop reasons from generic
  directives and every reading tool.
- **Binding every reading tool eagerly** (tens of thousands of tokens a call): deferred, or ranked under
  the slot's ceiling.
- **A work that acts**: everything an act needs is prepared in the message; only the act is left.
- **Initiative Node as a loop**: it works while the person waits for the chat's answer.
