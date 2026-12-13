"""The two seams the response node needs, and nothing else.

Both of these lived inside ``response_node`` for exactly one commit, which was
long enough for the file-size and complexity ratchets to say what they always
say about that file: a logical file never grows. They were right on the merits
too — asking the model for a register and reading the register back are the
expressivity domain's job, and the node's job is to call one function each.

Everything here is a no-op when the feature is off: the tag is never requested,
so there is nothing to read. Removing the tag from the answer is not this module's
job: every declaration leaves the answer through ONE reader, feature on or off
(``agents/services/answer_declarations.py``, ADR-253 amendment 2026-12-13).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import structlog

from src.core.config import settings
from src.domains.agents.expressivity.annotation import (
    pop_tone_annotation,
    store_tone_annotation,
    tone_from_attributes,
)
from src.domains.agents.prompts.prompt_loader import (
    inject_before_final_reminder,
    load_prompt,
)

logger = structlog.get_logger(__name__)


def inject_tone_instruction(base_system_prompt: str) -> str:
    """Ask the model to declare the register of the answer it is about to write.

    Independent of the psyche on purpose — one says how LIA feels over time, the
    other how THIS sentence was said, and folding them together is what made
    every turn land on the same face (ADR-253).

    Args:
        base_system_prompt: The assembled response prompt.

    Returns:
        The prompt with the instruction placed before the final reminder, or
        unchanged when the feature is off.
    """
    if not tone_requested():
        return base_system_prompt
    return inject_before_final_reminder(
        base_system_prompt, str(load_prompt("expressivity_tone_instruction"))
    )


def tone_requested() -> bool:
    """Whether this turn asks the answering model for its register.

    One predicate, read where the instruction is injected and where the
    declarations' placement is composed, so the two never disagree.
    """
    return settings.expressivity_enabled


def park_tone_annotation(attributes: Mapping[str, str] | None, run_id: str) -> None:
    """Read the register the answer declared, and park it for the ``done`` chunk.

    The tag itself was already removed from the answer, whatever its envelope
    (``agents/services/answer_declarations.py``); nothing downstream in the graph
    reads the annotation.

    Args:
        attributes: The tag's attributes, or None when none was declared.
        run_id: Pipeline run the annotation belongs to.
    """
    if not tone_requested():
        return
    try:
        annotation = tone_from_attributes(attributes)
    except Exception as e:
        # A tone the avatar will not play is never worth failing a response for.
        logger.warning("expressivity_tone_parse_failed", run_id=run_id, error_type=type(e).__name__)
        return
    if annotation is not None:
        store_tone_annotation(run_id, annotation)
        logger.debug(
            "expressivity_tone_parsed",
            run_id=run_id,
            register=annotation.register,
            intensity=annotation.intensity,
            accent=annotation.accent,
        )


def attach_tone_to_done(done_metadata: dict[str, Any], run_id: str) -> None:
    """Put the turn's register into the SSE ``done`` metadata, in place.

    Same per-run hand-off as the psyche summary, and the same reason: the tag
    is parsed deep in the graph, the chunk is assembled in the API layer, and
    there is no state in between.

    A failure here costs a face, never a response — the ``done`` chunk carries
    the token accounting and the generated artefacts, and none of that may be
    lost because an avatar wanted an expression.
    """
    if not settings.expressivity_enabled:
        return
    try:
        annotation = pop_tone_annotation(run_id)
        if annotation is not None:
            done_metadata["expressivity"] = annotation.to_wire()
    except Exception as e:
        logger.debug("expressivity_done_metadata_failed", run_id=run_id, error=str(e))
