"""Read and carry the per-turn tone annotation.

The tag travels IN BAND, appended after the answer:

    <lia_tone register="warm" intensity="0.6" accent="nod"/>

That is not a shortcut — it is the only shape that satisfies both halves of the
requirement. The signal has to be declared by the model that wrote the answer
(nothing else knows the register it chose) AND it has to land at the instant the
answer lands (the avatar reacts on completion, and a background pass loses that
race — production logs show the existing fire-and-forget appraisal missing it on
most turns). An in-band tag on the same generation costs no extra call and
arrives with the last token.

The pattern is deliberately identical to the psyche self-report tag, which has
carried this exact contract in production for months: the tag is kept out of the
SSE stream so nothing flashes on screen or reaches the chat voice
(``agents/services/streaming/machine_tags.py``), and removed from the persisted
content in the response node.

Three invariants:

- **Stripping removes the same span, wherever it runs.** Two independent
  strippers is how a tag ends up in a database row — or in the chat voice: every
  declaration leaves the stream and the stored answer through ONE reader
  (``agents/services/answer_declarations.py``), pinned by tests on both sides.
- **A malformed tag is stripped anyway**, whatever part of it the model garbled,
  its opening included (ADR-253 amendment 2026-12-13): the annotation is lost,
  the answer is not.
- **An unknown register yields NO annotation**, never a made-up one. A face
  nobody designed is worse than no reaction at all.
"""

from __future__ import annotations

import time as _time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

import structlog

from src.domains.agents.expressivity.vocabulary import (
    normalize_accent,
    normalize_intensity,
    normalize_register,
)

logger = structlog.get_logger(__name__)

# =============================================================================
# The tag
# =============================================================================

#: The tag's name, declared once: its opening and the declarations registry derive
#: from it (``agents/services/answer_declarations.py``).
TONE_TAG_NAME: Final[str] = "lia_tone"

#: The tag's opening, as the token stream recognises it before it is complete.
TONE_TAG_MARKER: Final[str] = f"<{TONE_TAG_NAME}"

#: Every attribute the tag may carry: a line made of these alone is a tone
#: declaration whatever envelope the model gave it (ADR-253 amendment 2026-12-13).
TONE_ATTRIBUTES: Final[frozenset[str]] = frozenset({"register", "intensity", "accent"})

# =============================================================================
# The annotation
# =============================================================================


@dataclass(frozen=True, slots=True)
class ToneAnnotation:
    """How THIS answer was said, as the model that wrote it declares.

    Attributes:
        register: One of ``TONE_REGISTERS`` — the speech act.
        intensity: Stage direction in [0, 1]; the renderer overplays it.
        accent: One of ``TONE_ACCENTS``; ``none`` most of the time.
    """

    register: str
    intensity: float
    accent: str

    def to_wire(self) -> dict[str, Any]:
        """Serialize for the SSE ``done`` metadata (frontend contract)."""
        return {
            "register": self.register,
            "intensity": self.intensity,
            "accent": self.accent,
        }


# =============================================================================
# Parsing
# =============================================================================

#: What an intensity becomes when the model omits it. Mid-range on purpose: a
#: register declared without a dial still deserves to be played.
DEFAULT_INTENSITY: Final[float] = 0.5


def tone_from_attributes(attributes: Mapping[str, str] | None) -> ToneAnnotation | None:
    """Read what the tone tag declared into an annotation.

    Finding and removing the tag — whatever envelope the model gave it — is the
    answer's job (``agents/services/answer_declarations.py``, ADR-253 amendment
    2026-12-13); its attributes arrive here, keys in lower case.

    Args:
        attributes: The tag's attributes, or None when no tag was declared.

    Returns:
        The annotation, or None when no register — or one outside the vocabulary
        — was declared: a face nobody designed is worse than no reaction.
    """
    if not attributes:
        return None
    register = normalize_register(attributes.get("register"))
    if register is None:
        return None
    intensity = normalize_intensity(attributes.get("intensity"))
    return ToneAnnotation(
        register=register,
        intensity=DEFAULT_INTENSITY if intensity is None else intensity,
        accent=normalize_accent(attributes.get("accent")),
    )


# =============================================================================
# In-process per-run registry (written in the graph, popped by the SSE layer)
# =============================================================================
# Same shape and the same reasoning as ``store_psyche_summary``: the response
# node parses the tag deep inside the graph, and the ``done`` chunk is assembled
# in the API layer with no state in between.

_ANNOTATION_TTL_SECONDS: Final[int] = 300

_tone_annotations: dict[str, tuple[float, ToneAnnotation]] = {}


def store_tone_annotation(run_id: str, annotation: ToneAnnotation) -> None:
    """Hold the annotation until the ``done`` chunk is built."""
    _tone_annotations[run_id] = (_time.monotonic(), annotation)


def pop_tone_annotation(run_id: str) -> ToneAnnotation | None:
    """Take the annotation for a run, evicting anything stale first.

    A run that ends without its ``done`` chunk (an HITL interrupt, a dropped
    connection) leaves an entry behind; the TTL sweep is what keeps this from
    growing for the life of the process.
    """
    now = _time.monotonic()
    stale = [
        key for key, (at, _) in _tone_annotations.items() if now - at > _ANNOTATION_TTL_SECONDS
    ]
    for key in stale:
        del _tone_annotations[key]

    entry = _tone_annotations.pop(run_id, None)
    return entry[1] if entry is not None else None
