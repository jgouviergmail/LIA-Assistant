"""One action contract for live and restored draft approval cards."""

from collections.abc import Sequence
from typing import Any, Final

from src.core.field_names import FIELD_STANDING_OFFER
from src.domains.agents.authority.offer import standing_offer
from src.domains.agents.drafts.models import DraftAction, DraftType

from .draft_modifier import is_editable
from .schemas import SANDBOX_EGRESS_ACTIONS, SANDBOX_EGRESS_ACTIONS_NO_DATA

#: The card's answer that confirms AND stops asking about its act toward its targets (ADR-418).
CONFIRM_ALWAYS_ACTION: Final = "confirm_always"


def draft_available_actions(
    draft_type: str, draft_content: dict[str, Any], *, standing: bool = False
) -> list[dict[str, Any]]:
    """Publish the scopes the draft accepts, including the no-data-only variant.

    Args:
        draft_type: The draft's type.
        draft_content: What its card shows.
        standing: Whether the card offers « Confirm and stop asking » (``draft_card_controls``
            decides it, from the draft's offer).

    Returns:
        The card's buttons, in the order they are drawn.
    """
    if draft_type == DraftType.SANDBOX_EGRESS.value:
        summary = draft_content.get("data_summary")
        available = not isinstance(summary, dict) or summary.get("available", True)
        actions = SANDBOX_EGRESS_ACTIONS if available else SANDBOX_EGRESS_ACTIONS_NO_DATA
        return [{"action": a.action, "label": a.label, "style": a.style.value} for a in actions]
    if draft_type == DraftType.BROWSER_TAKEOVER.value:
        # The page is taken from the card itself (the live view), which answers for the
        # person when they are done: the one button left declines (ADR-403).
        return [{"action": DraftAction.CANCEL.value, "label": "cancel", "style": "secondary"}]
    confirm = {"action": DraftAction.CONFIRM.value, "label": "confirm", "style": "primary"}
    always = (
        [{"action": CONFIRM_ALWAYS_ACTION, "label": CONFIRM_ALWAYS_ACTION, "style": "secondary"}]
        if standing
        else []
    )
    cancel = {"action": DraftAction.CANCEL.value, "label": "cancel", "style": "destructive"}
    if not is_editable(draft_type, draft_content):
        # Nothing of such a draft is editable: it shows what stands elsewhere (a page's own
        # form, a record about to be deleted), or this very card shows nothing to change
        # (an auto-reply being turned off). « edit » would promise a change no instruction
        # can make — the dispatch answers one asked anyway without a model.
        return [confirm, *always, cancel]
    return [
        confirm,
        *always,
        {"action": DraftAction.EDIT.value, "label": "edit", "style": "secondary"},
        cancel,
    ]


def draft_card_controls(
    draft_type: str, draft_content: dict[str, Any], *, alone: bool
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """A draft card's buttons and, shown alone, what « stop asking » would grant (ADR-418).

    A lot confirmed whole offers no « stop asking »: one click would grant targets the
    person never saw one by one.

    Args:
        draft_type: The draft's type.
        draft_content: What its card shows.
        alone: Whether the card shows this draft alone (no lot confirmed whole).

    Returns:
        The buttons, and the offer the second step of « stop asking » lists (None: none).
    """
    offer = standing_offer(draft_type, draft_content) if alone else None
    return draft_available_actions(draft_type, draft_content, standing=offer is not None), offer


def _shown_alone(request: dict[str, Any]) -> bool:
    """Whether a stored request shows one draft, not a lot confirmed whole."""
    batch_total = request.get("batch_total")
    return not (isinstance(batch_total, int) and batch_total > 1)


def with_available_actions(
    requests: list[dict[str, Any]],
    published: Sequence[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Retain replay fields, copy published buttons and repair legacy drafts.

    The stream's presentation contains fewer replay fields than the interrupt.
    Only its actions and its « stop asking » offer are projected back; neither input
    is mutated. Old records predate action persistence and use the same draft
    contract at read time.
    """
    result = []
    for index, request in enumerate(requests):
        presentation = published[index] if index < len(published) else request
        actions = presentation.get("available_actions") or request.get("available_actions")
        offer = presentation.get(FIELD_STANDING_OFFER) or request.get(FIELD_STANDING_OFFER)
        if not actions and request.get("type") == "draft_critique":
            actions, offer = draft_card_controls(
                request.get("draft_type", "unknown"),
                request.get("draft_content") or {},
                alone=_shown_alone(request),
            )
        projected: dict[str, Any] = {"available_actions": actions} if actions else {}
        if offer:
            projected[FIELD_STANDING_OFFER] = offer
        result.append({**request, **projected} if projected else request)
    return result
