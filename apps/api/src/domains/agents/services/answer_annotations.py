"""What the answering model declares after its answer, behind one call per seam.

The answering model appends declarations after its answer, each owned by its own
module: the psyche self-report (``psyche``), the tone register (``expressivity``,
ADR-253) and « nothing new » (a routine told to notify only of something new,
``nothing_new``). A fourth reaches the ``done`` chunk without the model: « no
answer was written » (``unanswered``, ADR-303 amendment 2026-11-24 — declared by
the node itself). The response node and the stream that assembles the ``done``
chunk are both frozen at their size: each calls ONE function here, and a fifth
declaration will not make either grow.

Every declaration is removed by ONE reader, whatever envelope the model gave it
(``answer_declarations.py``, ADR-253 amendment 2026-12-13): removed whether or not
its feature is on — a tag nobody asked for is still never shown — and read only
when it is. Each instruction says what its declaration means; one placement rule
says where they all go.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from src.domains.agents.expressivity.annotation import TONE_TAG_NAME
from src.domains.agents.expressivity.turn import (
    attach_tone_to_done,
    inject_tone_instruction,
    park_tone_annotation,
    tone_requested,
)
from src.domains.agents.prompts.prompt_loader import inject_before_final_reminder, load_prompt
from src.domains.agents.services.answer_declarations import (
    ANSWER_DECLARATIONS,
    DeclarationReading,
    declared_attributes,
    split_declarations,
    suspected_declarations,
)
from src.domains.agents.services.nothing_new import (
    NOTHING_NEW_TAG_NAME,
    attach_nothing_new_to_done,
    inject_nothing_new_instruction,
    is_complete_declaration,
    is_quiet_run,
    note_nothing_new,
)
from src.domains.agents.services.unanswered import attach_unanswered_to_done
from src.domains.psyche.constants import PSYCHE_EVAL_TAG_NAME
from src.domains.psyche.engine import PsycheAppraisal, PsycheEngine

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AnswerDeclarations:
    """What :func:`take_answer_declarations` leaves of an answer.

    Attributes:
        content: The answer without any declaration.
        psyche: The appraisal its self-report declared, or None — not asked for,
            not written, or unreadable.
    """

    content: str
    psyche: PsycheAppraisal | None


def inject_answer_declarations(base_system_prompt: str, *, psyche_requested: bool) -> str:
    """Ask the answering model for every declaration this turn reads, and say where they go.

    Each instruction says what its declaration means; ONE placement rule lists the
    requested declarations, in the registry's order. Measured 2026-12-13: the psyche
    instruction claimed « the very end of your response » and the tone instruction
    « a new line immediately following the response body » — two instructions for
    one last line, and the declaration squeezed between them was the one the model
    garbled.

    Args:
        base_system_prompt: The assembled response prompt.
        psyche_requested: Whether this turn asks for the psyche self-report.

    Returns:
        The prompt with each requested instruction, then the placement rule, before
        the final reminder; unchanged when nothing is requested.
    """
    prompt = base_system_prompt
    requested: set[str] = set()
    if psyche_requested:
        prompt = inject_before_final_reminder(
            prompt, str(load_prompt("psyche_self_report_instruction"))
        )
        requested.add(PSYCHE_EVAL_TAG_NAME)
    if tone_requested():
        prompt = inject_tone_instruction(prompt)
        requested.add(TONE_TAG_NAME)
    if is_quiet_run():
        prompt = inject_nothing_new_instruction(prompt)
        requested.add(NOTHING_NEW_TAG_NAME)
    if not requested:
        return prompt
    order = "\n".join(
        declaration.shape for declaration in ANSWER_DECLARATIONS if declaration.name in requested
    )
    placement = str(load_prompt("answer_declarations_placement")).format(declaration_order=order)
    return inject_before_final_reminder(prompt, placement)


def take_answer_declarations(
    final_content: str, run_id: str, *, psyche_enabled: bool
) -> AnswerDeclarations:
    """Read and remove every declaration the answer appended, whatever its envelope.

    Runs BEFORE the relevant-ids parsing: both modify the content. A repaired
    envelope is logged with the declaration and its form; what still LOOKS like a
    declaration near the answer's end is logged as a warning, never removed.

    Args:
        final_content: The model's answer, declarations included.
        run_id: The run the declarations belong to.
        psyche_enabled: Whether the psyche reads this turn's self-report.

    Returns:
        The answer without its declarations, and the self-report it carried.
    """
    content, readings = split_declarations(final_content)
    for reading in readings:
        if reading.form != "canonical":
            logger.info(
                "answer_declaration_repaired",
                run_id=run_id,
                declaration=reading.name,
                form=reading.form,
            )
    suspected = suspected_declarations(content)
    if suspected:
        logger.warning("answer_declaration_suspected", run_id=run_id, declarations=list(suspected))
    park_tone_annotation(declared_attributes(readings, TONE_TAG_NAME), run_id)
    note_nothing_new(
        any(
            reading.name == NOTHING_NEW_TAG_NAME
            and reading.form == "canonical"
            and is_complete_declaration(reading.raw)
            for reading in readings
        ),
        run_id,
    )
    return AnswerDeclarations(
        content=content, psyche=_read_psyche(readings, psyche_enabled, run_id)
    )


def _read_psyche(
    readings: tuple[DeclarationReading, ...], enabled: bool, run_id: str
) -> PsycheAppraisal | None:
    """The appraisal the self-report declared; a reading that fails costs it, never the answer."""
    if not enabled:
        return None
    attributes = declared_attributes(readings, PSYCHE_EVAL_TAG_NAME)
    if attributes is None:
        return None
    try:
        appraisal = PsycheEngine.appraisal_from_attributes(attributes)
    except Exception as e:
        logger.warning("psyche_eval_parse_failed", run_id=run_id, error_type=type(e).__name__)
        return None
    if appraisal is not None:
        logger.debug(
            "psyche_eval_parsed",
            run_id=run_id,
            valence=appraisal.valence,
            arousal=appraisal.arousal,
            dominance=appraisal.dominance,
            emotion=appraisal.dominant_emotion,
            intensity=appraisal.dominant_intensity,
            emotions=appraisal.emotions,
            quality=appraisal.quality,
        )
    return appraisal


def attach_answer_annotations_to_done(done_metadata: dict[str, Any], run_id: str) -> None:
    """Put the run's declarations into the ``done`` metadata, in place.

    Args:
        done_metadata: The ``done`` metadata assembled so far.
        run_id: The run whose declarations are taken.
    """
    attach_tone_to_done(done_metadata, run_id)
    attach_nothing_new_to_done(done_metadata, run_id)
    attach_unanswered_to_done(done_metadata, run_id)
