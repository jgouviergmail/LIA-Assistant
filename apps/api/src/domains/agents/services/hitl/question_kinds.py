"""Which pending question the person's next message answers, and which waits for the app.

Every interaction names itself in its first action request (``action_requests[0]["type"]``),
read through ``core/hitl_question.interaction_type_of``, the one reader. A clarification and a choice among
shown items are answered by the next message, exactly as a typed message answers them in the
chat. Every confirmation waits in the app: a message sent from a person's own device never
confirms an act (external access, spec 2026-11-29 §7). A kind nobody declared waits too.

Both sets are declared, never derived: an interaction type added to ``HitlInteractionType``
without its place here stops the import, and so the boot (ADR-085 pattern, as the Telegram
keyboard's own table does).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from src.core.hitl_question import UNKNOWN_INTERACTION as UNKNOWN_INTERACTION
from src.core.hitl_question import interaction_type_of
from src.domains.agents.services.hitl.protocols import HitlInteractionType

#: Answered by the person's next message, wherever it is typed.
ANSWERED_BY_NEXT_MESSAGE: Final[frozenset[str]] = frozenset(
    {
        HitlInteractionType.CLARIFICATION.value,
        HitlInteractionType.ENTITY_DISAMBIGUATION.value,
    }
)

#: Confirmations: answered in the app, never by a message sent from a device.
CONFIRMATION_KINDS: Final[frozenset[str]] = frozenset(
    {
        HitlInteractionType.PLAN_APPROVAL.value,
        HitlInteractionType.TOOL_CONFIRMATION.value,
        HitlInteractionType.EDIT_CONFIRMATION.value,
        HitlInteractionType.DRAFT_CRITIQUE.value,
        HitlInteractionType.DESTRUCTIVE_CONFIRM.value,
        HitlInteractionType.FOR_EACH_CONFIRMATION.value,
    }
)


def answerable_by_next_message(pending: Mapping[str, Any]) -> bool:
    """Whether a message sent from a device may answer this pending question.

    Args:
        pending: The pending question's record.

    Returns:
        True for a clarification or a choice; False for every confirmation and any
        kind nobody declared.
    """
    return interaction_type_of(pending) in ANSWERED_BY_NEXT_MESSAGE


def assert_question_kinds_complete(kinds: Iterable[str]) -> None:
    """Refuse an interaction type this table does not class, or classes twice.

    Args:
        kinds: Every interaction type the application defines.

    Raises:
        RuntimeError: Naming the types left out, those classed twice and those no type carries.
    """
    wanted = set(kinds)
    classed = ANSWERED_BY_NEXT_MESSAGE | CONFIRMATION_KINDS
    missing = sorted(wanted - classed)
    twice = sorted(ANSWERED_BY_NEXT_MESSAGE & CONFIRMATION_KINDS)
    stale = sorted(classed - wanted)
    if missing or twice or stale:
        raise RuntimeError(
            f"HITL question kinds: unclassed {missing}, classed twice {twice}, unknown {stale}. "
            "Declare each interaction type in src/domains/agents/services/hitl/question_kinds.py."
        )


assert_question_kinds_complete(member.value for member in HitlInteractionType)
