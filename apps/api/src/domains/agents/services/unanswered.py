"""An answer the model did not write is said, never shown as an empty success.

ADR-303 amendment 2026-11-24. On that morning six routines of ten « succeeded »
with nothing in the chat: the answering model's provider had declined each
answer (Claude, ``stop_reason: refusal``), the response node passed the empty
content on, the person read nothing, no notification left, and the routine's
week said it ran. The same silence followed the node's own timeout and error
fallbacks: an apology in the chat, a success for the routine.

Four cases leave the node without an answer, and each is said:

- the provider declined, or the model returned no text (:func:`settled_answer`):
  the person reads why, in their language (``core/i18n_unanswered``), in place
  of the empty answer — and in place of a few words a refusal cut, since the
  node then replaces what the stream showed;
- the node's own call timed out or raised (:func:`failed_answer`): the node's
  existing apology, unchanged.

Each is declared for the run, parked here by run id and attached to the ``done``
chunk (:func:`attach_unanswered_to_done`, through ``answer_annotations``) — the
hand-off the « nothing new » declaration uses. The engine that drives a run with
nobody watching reads it as a failure (``out_of_turn_run``): a routine is marked
failed and owes its notice, never a success with an apology for an answer. Every
case is counted (``response_answer_not_produced_total{reason}``).
"""

from __future__ import annotations

import time
from typing import Any, Final

import structlog
from langchain_core.messages import AIMessage

from src.core.i18n_unanswered import UnansweredKind, unanswered_message
from src.domains.agents.prompts import get_error_fallback_message
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.observability.metrics_langgraph import response_answer_not_produced_total

logger = structlog.get_logger(__name__)

__all__ = [
    "DONE_KEY",
    "FAILURE_CODE",
    "attach_unanswered_to_done",
    "failed_answer",
    "settled_answer",
]

#: Key of the declaration in the ``done`` chunk's metadata; its value is the reason.
DONE_KEY: Final = "answer_not_produced"
#: The failure code an engine settles the run with.
FAILURE_CODE: Final = "answer_not_produced"
#: How long a declaration waits for its ``done`` chunk before it is forgotten.
_DECLARATION_TTL_SECONDS: Final = 300

#: run id -> (reason, when declared). Written by the response node deep in the
#: graph, popped where the ``done`` chunk is assembled, with no state in between.
#: Identifiers and bounded reasons only, never content.
_declared: dict[str, tuple[str, float]] = {}
_now = time.monotonic


def _declare(run_id: str, reason: str) -> None:
    response_answer_not_produced_total.labels(reason=reason).inc()
    _declared[run_id] = (reason, _now())


def settled_answer(result: AIMessage, content: str, *, run_id: str, language: str | None) -> str:
    """The text the turn answers with: the model's own, or the sentence that says it wrote none.

    A call is an answer the node goes on with; an explicit provider refusal is
    not one, even with a few words before it (a cut, not an answer); neither is
    a reply with no text. The node compares what this returns with the model's
    text, so a sentence makes it replace whatever the stream already showed — a
    cut, a reply of blanks — and the thread keeps the sentence.

    Args:
        result: What the answering model returned; its metadata carries the
            provider's verdict.
        content: Its text, as the node normalised it.
        run_id: The run the answer belongs to.
        language: The person's language.

    Returns:
        ``content`` itself when it is an answer — a declaration an earlier
        attempt of the run left is then dropped; else the sentence.
    """
    refusal = None if result.tool_calls else provider_refusal(result)
    if result.tool_calls or (refusal is None and content.strip()):
        _declared.pop(run_id, None)
        return content
    reason = refusal or "empty"
    _declare(run_id, reason)
    metadata = result.response_metadata or {}
    logger.warning(
        "response_answer_not_produced",
        run_id=run_id,
        reason=reason,
        provider=metadata.get("model_provider"),
        model=metadata.get("model_name"),
    )
    kind: UnansweredKind = "refused" if refusal is not None else "empty"
    return unanswered_message(kind, language)


def failed_answer(run_id: str, error_type: str, language: str | None) -> AIMessage:
    """The node's apology when its own call timed out or raised, declared for the run.

    Args:
        run_id: The run the answer belongs to.
        error_type: The exception's type name (``TimeoutError`` for the call's bound).
        language: The person's language.

    Returns:
        The apology the node always gave, as the turn's answer.
    """
    _declare(run_id, "timeout" if error_type == "TimeoutError" else "error")
    return AIMessage(content=get_error_fallback_message(error_type, language=language))


def attach_unanswered_to_done(done_metadata: dict[str, Any], run_id: str) -> None:
    """Put the run's declaration into the ``done`` metadata, in place, once.

    Args:
        done_metadata: The ``done`` metadata assembled so far.
        run_id: The run whose declaration is taken.
    """
    now = _now()
    for stale in [key for key, (_, at) in _declared.items() if now - at > _DECLARATION_TTL_SECONDS]:
        del _declared[stale]
    declared = _declared.pop(run_id, None)
    if declared is not None:
        done_metadata[DONE_KEY] = declared[0]
