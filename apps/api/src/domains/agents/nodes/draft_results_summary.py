"""What the response reads once the turn's drafts were decided (spec 2026-10-29 D7).

Two cases, never both:

- the decision came back to the PLAN (``plan_resume``): steps waited for it,
  work ran beside the acts (``told``), or a step of the plan asked it — every
  tool call, and every question a resumed step asked. The orchestrator
  executed the decided drafts (``executed_drafts``) and ran what waited. Those
  drafts are never executed again — the resume cleared the decision, and the
  ledger would only serve a record anyway (probe Hb, 2026-10-29). The answer is
  then WRITTEN: the
  model reads each executed act's plain account (it must never author card
  markup; the performed-actions directive of ADR-263 §23 states the same acts as
  its own) COMPOSED with the results the resume reported — replacing the summary,
  as below, would drop the very step the person waited for, or the archiving they
  asked for beside a refused deletion (« OK, c'est annulé », measured
  2026-10-30). A confirmed tool call's step is reported too (``acted``, owner
  rule 2026-10-31): its account says it ran, its step says what it returned — a
  dedicated agent's task, a read asked under « always ask ». A decision no step
  of the plan asked (a draft without a step) is executed here and joins the
  accounts. A ReAct call that asked an act as one step of a journey is the same
  case in the other engine (``react_call_resume``, ADR-059 amendment (k)): the
  tools node executed the decision, the call ran its next part and the loop
  answered — the accounts are composed with that answer;
- otherwise the turn did nothing but the decided acts and what they read: the
  drafts are executed now and their card REPLACES the summary.

An execution may RETURN an answer to be read (``drafts/result_channel``): an
operations report. Two readers, two forms, one description. The person reads
it whole under the card (``render_execution_result``); the model reads it as
external content under the budget one tool result may take
(:func:`execution_account`) — in the written answer's accounts, and on every
later turn through the archived message's view (:func:`card_answer_message`).
What learns from LIA's own words never reads it (:func:`own_words`).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Final

from langchain_core.messages import AIMessage

from src.core.external_content import wrap_external_content
from src.core.i18n_api_messages import APIMessages
from src.core.i18n_types import SupportedLanguage
from src.domains.agents.constants import STATE_KEY_REACT_ASKING_CALL
from src.domains.agents.drafts.card_html import CardSurface, card_surface
from src.domains.agents.drafts.card_spec import ReturnedAnswer
from src.domains.agents.drafts.executed import executed_entries
from src.domains.agents.drafts.models import DraftAction
from src.domains.agents.drafts.result_renderer import render_execution_result, returned_answers
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_DRAFT_ACTION_RESULT,
    STATE_KEY_EXECUTED_DRAFTS,
    STATE_KEY_HELD_PLAN,
)
from src.domains.agents.tools.text_window import read_window_budget, window_of
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, MODEL_VIEW_VERSION

#: What a returned answer is named in its external-content envelope.
_ANSWER_SOURCE_TYPE: Final = "draft_result"


def answer_for_model(answer: ReturnedAnswer, source: str) -> str:
    """One returned answer as the model reads it: where it lies, then its text as data.

    The text is whatever the execution's source holds — a report quotes server
    logs — so it is external content; it takes what ONE tool result may take in
    the reading model's window (ADR-286), and says whether that is all of it.

    Args:
        answer: The answer, as returned.
        source: What names the execution in the envelope (the draft's id).

    Returns:
        A line of technical English (only the model reads it, ADR-323), then the
        window of the text in its envelope.
    """
    window = window_of(answer.text, 0, read_window_budget())
    whose = f" of '{answer.label}'" if answer.label else ""
    where = (
        f"Returned answer{whose}: characters {window.offset}-{window.end} of {window.total_chars}"
    )
    rest = (
        "the whole answer."
        if window.next_offset is None
        else "the person was shown all of it; what follows this window is not in your context."
    )
    return f"{where}; {rest}\n{wrap_external_content(window.content, source, _ANSWER_SOURCE_TYPE)}"


def execution_account(record: dict[str, Any]) -> str:
    """What the MODEL reads of one executed decision: the act, then what it returned.

    The model never receives a result card (it must not author card markup) nor
    the person's view of an answer; it reads the act's plain account and each
    returned answer as bounded external content.

    Args:
        record: A decision's execution record (``to_agent_result()``).

    Returns:
        The account; the act's plain account alone when nothing was returned.
    """
    source = str(record.get("draft_id") or record.get("draft_type") or "draft")
    parts = [render_execution_result(record, with_body=False)]
    parts.extend(answer_for_model(answer, source) for answer in returned_answers(record))
    return "\n\n".join(part for part in parts if part)


def card_answer_text(
    action: str | None,
    summary: str,
    record: Mapping[str, Any] | None,
    language: SupportedLanguage | None,
) -> str:
    """What a turn answered by its card says, with no model call.

    Args:
        action: The decision (a ``DraftAction`` value).
        summary: The results summary the decision's execution left — its card.
        record: The executed decision's record, None when nothing was executed.
        language: The person's language, for the fixed sentences.

    Returns:
        A confirmed decision's card (the fixed « done » sentence when there is
        none); for a cancellation, « cancelled » — or its card when the
        action could not be withdrawn, which the card says.
    """
    if action in (DraftAction.CONFIRM.value, DraftAction.CONFIRM_BATCH.value):
        return summary or APIMessages.draft_action_completed(language)
    if (record or {}).get("status") == "error":
        return summary
    return APIMessages.draft_cancelled(language)


def own_words(summary: str, record: dict[str, Any] | None) -> str:
    """The part of a card-answered turn that LIA states itself: the act.

    What an execution returned is external content shown to the person; it is
    no word of LIA's, and nothing that learns from LIA's answers (the journal's
    extraction) may read it as one — an operations report quotes server logs.

    Args:
        summary: What the person is shown.
        record: The executed decision's record, None when nothing was executed.

    Returns:
        The summary itself for an act; the act alone, as the person's surface
        draws it, when the execution returned an answer under it.
    """
    if not record or not returned_answers(record):
        return summary
    return render_execution_result(record, surface=card_surface(), with_body=False)


def card_answer_message(summary: str, record: dict[str, Any] | None) -> AIMessage:
    """The message a turn answered by its card ends on.

    The person reads ``summary`` — the card, and under it whatever the
    execution returned. A later turn's model reads the card's words flattened,
    which is everything for an act; for an execution that RETURNED an answer it
    reads the account instead (a semantic view, ADR-332), so the answer stays
    in the conversation's memory under a stated budget. A device that asked for
    concise answers heard one line, not the card (ADR-420): the model reads the
    account there too, so the act keeps its rows in the conversation's memory.

    Args:
        summary: What the person is shown.
        record: The executed decision's record, None when nothing was executed.

    Returns:
        The assistant message, carrying a model view when an answer was returned
        or the person heard the act in one line.
    """
    message = AIMessage(content=summary)
    concise = card_surface() is CardSurface.CONCISE
    if not record or not (returned_answers(record) or concise):
        return message
    view = {"version": MODEL_VIEW_VERSION, "content": execution_account(record)}
    return message.model_copy(update={"additional_kwargs": {MODEL_VIEW_KEY: view}})


def decision_answered_by_its_card(state: Mapping[str, Any]) -> dict[str, Any] | None:
    """The decision the response answers with its card alone — None when it WRITES.

    After a resume the answer is written: the resumed steps' results need words,
    and a later round's decision joins the accounts the model reads.
    """
    if state.get(STATE_KEY_EXECUTED_DRAFTS):
        return None
    decision: dict[str, Any] | None = state.get(STATE_KEY_DRAFT_ACTION_RESULT)
    return decision


async def summary_with_drafts(
    state: Mapping[str, Any],
    summary: str,
    execute: Callable[[], Awaitable[dict[str, Any] | None]],
) -> tuple[str, dict[str, Any] | None]:
    """The results summary after the drafts, and the record the turn is judged on.

    Args:
        state: The graph state.
        summary: The results summary built so far.
        execute: Executes the decision still pending, if any (None when none is).

    Returns:
        The summary to answer from, and the record the turn is judged on (None
        when no draft was decided).
    """
    executed = list((state.get(STATE_KEY_EXECUTED_DRAFTS) or {}).values())
    record = await execute()
    if not executed:
        if record:
            card = render_execution_result(record, surface=card_surface())
            if card:
                summary = card.strip()
        return summary, record
    records = [*executed, *([record] if record else [])]
    accounts = [execution_account(entry) for entry in records]
    # The summary holds the steps the resume reported — those it ran, the work
    # done beside the acts (``told``) and what the confirmed tool calls returned
    # (``acted``); with none of them, only stale results.
    parts = [account for account in accounts if account] + (
        [summary] if _summary_is_live(state) and summary else []
    )
    return "\n\n".join(parts), _judged(records)


def _summary_is_live(state: Mapping[str, Any]) -> bool:
    """Whether the summary tells what happened AFTER the acts, rather than stale results.

    A plan's resume reported steps (those it ran, work beside the acts, what a confirmed
    call returned); a ReAct call that went on after its act (ADR-059 amendment (k)) left
    the loop to answer — the accounts alone would drop the page the person agreed to reach.
    """
    held_plan = state.get(STATE_KEY_HELD_PLAN) or {}
    return bool(
        held_plan.get("resumed")
        or held_plan.get("told")
        or held_plan.get("acted")
        or state.get(STATE_KEY_REACT_ASKING_CALL)
    )


def _judged(records: list[dict[str, Any]]) -> dict[str, Any]:
    """The record the turn is judged on: one decision, or every round's acts as one batch.

    A round whose approved act FAILED must weigh on the turn like the last one.
    """
    if len(records) == 1:
        return records[0]
    entries = [entry for record in records for entry in executed_entries(record)]
    return {"action": DraftAction.CONFIRM_BATCH.value, "data": {"batch_results": entries}}
