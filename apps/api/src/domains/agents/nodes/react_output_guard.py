"""A model output cut at its budget, or declined, is neither an answer nor a plan.

``react_call_model_node`` writes each model reply to ``messages``: the thread,
checkpointed and replayed to every later call of the account's conversation. A
reply the provider cut (ADR-275, amended) — at its output budget, with the context
window full, or by interrupting it — has no place there. Its text stops wherever the cut fell —
measured on 2026-09-25, 71 822 characters and
no tool call; its tool calls may be the unfinished half of a plan. Kept, it was
copied verbatim by the model into later turns of the thread — seven routines out
of seven the next morning — while every register called those turns a success.

A reply the provider DECLINED (``provider_refusal``) has none either (ADR-310
amendment 2026-12-22). Its blocks are incomplete, a whole tool call among them must
not run, and a conversation that keeps it keeps being declined. Read as a reply, it
was an empty answer nobody was told of: 24 calls of the loop out of 869 on the
generation in service.

So the node hands its reply to :func:`model_call_update`. A complete reply is
written, and a call whose arguments did not read is answered with it
(``utils/unreadable_calls``). A cut or declined one is not: counted, shown on the turn's
panel, logged by its facts, and only the flag that ends the loop is written —
``react_exit_reason`` reads it, one predicate for the router and the finalize
node (ADR-248 invariant 2). The call itself stays charged: it ran, and the
provider billed it.
"""

from __future__ import annotations

from typing import Any

import structlog
from langchain_core.messages import AIMessage

from src.core.turn_verdicts import note_verdict
from src.domains.agents.utils.unreadable_calls import answer_unreadable_calls
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_refusal import REFUSAL_REASONS, provider_refusal
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.llm.usage_metadata import reasoning_tokens_of, tokens_from_response
from src.infrastructure.observability.metrics_react import (
    react_output_refused_total,
    react_output_truncated_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

__all__ = ["model_call_update"]

export_at_zero(react_output_refused_total, reason=REFUSAL_REASONS)


def model_call_update(
    response: AIMessage, *, iteration: int, elapsed_seconds: float
) -> dict[str, Any]:
    """The state update of one model call of the loop.

    Args:
        response: The model's reply, as the stream aggregated it.
        iteration: The loop's iteration counter BEFORE this call.
        elapsed_seconds: The turn's reasoning seconds, this call included
            (ADR-170: compute time, never the wall clock).

    Returns:
        The reply under ``messages`` when it is complete, with the answer of each
        call that did not read; instead of it, the ``react_output_refused`` flag
        when the provider declined, the
        ``react_output_truncated`` one when it cut the reply. All advance the
        iteration and charge the seconds.
    """
    update: dict[str, Any] = {
        "react_iteration": iteration + 1,
        "react_elapsed_seconds": elapsed_seconds,
    }
    # First: a refusal the budget cut too is a refusal, which is why nothing came.
    refusal = provider_refusal(response)
    if refusal is not None:
        react_output_refused_total.labels(reason=refusal).inc()
        note_verdict("output_refused", f"react_agent:{refusal}")
        logger.warning("react_output_refused", reason=refusal, **_facts(response, iteration))
        update["react_output_refused"] = True
    elif is_output_truncated(response):
        react_output_truncated_total.inc()
        note_verdict("output_truncated", "react_agent")
        logger.warning("react_output_truncated", **_facts(response, iteration))
        update["react_output_truncated"] = True
    else:
        written, answers = answer_unreadable_calls(response)
        update["messages"] = [written, *answers]
    return update


def _facts(response: AIMessage, iteration: int) -> dict[str, int]:
    """What a line may say of a reply that is not kept (ADR-317).

    Counts only: the text is the model's, the calls' arguments the person's.
    """
    return {
        "iteration": iteration + 1,
        "output_tokens": tokens_from_response(response).completion,
        "reasoning_tokens": reasoning_tokens_of(response),
        "content_chars": len(coerce_content_to_text(response.content)),
        "tool_calls": len(response.tool_calls),
        "invalid_tool_calls": len(response.invalid_tool_calls),
    }
