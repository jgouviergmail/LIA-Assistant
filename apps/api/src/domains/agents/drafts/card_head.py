"""What a draft's card is headed with: its emoji, its icon, its title (ADR-289, ADR-410).

ONE head for the card a person confirms (``preview_renderer``) and for the card
they read once it ran (``result_renderer``), which is the same card closed by its
outcome (owner rule 2026-12-08: « header et corps du brouillon et de la
confirmation doivent être homogènes »).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.i18n import resolve_language
from src.core.i18n_drafts import label_separator
from src.domains.agents.application.cards.door import card_look
from src.domains.agents.drafts.card_spec import CardSpec
from src.domains.agents.drafts.models import DraftType

if TYPE_CHECKING:
    from src.domains.agents.drafts.models import Draft

__all__ = ["card_head", "card_title"]


def card_head(draft: Draft, user_language: str | None = None) -> CardSpec:
    """What the card a person confirms is headed with: its emoji, its icon, its title.

    Args:
        draft: The draft to name.
        user_language: Language of the title and of the separator; the
            declared language when absent.

    Returns:
        The card's head, with no lines.
    """
    from src.domains.agents.drafts.display import get_draft_emoji, get_draft_icon

    user_language = resolve_language(user_language)
    # An application operation wears its own family's look (ADR-410); any other
    # draft, or an operation with no declared card yet, its type's.
    look = card_look(draft.content) if draft.type is DraftType.APPLICATION_ACTION else None
    emoji, icon = look or (get_draft_emoji(draft.type.value), get_draft_icon(draft.type.value))
    return CardSpec(
        emoji=emoji,
        title=card_title(draft, user_language),
        separator=label_separator(user_language),
        lines=(),
        icon=icon,
    )


def card_title(draft: Draft, user_language: str | None = None) -> str:
    """What a confirmation card is headed with: the thing's own name.

    Read from the display registry's ``item_label_fields`` — the same field a
    batch row is labelled by, so the chat, the ticket and a FOR_EACH list name
    a draft identically. A draft with nothing in that field is titled by its
    summary (« Email à ? ») rather than by a lone question mark.

    Args:
        draft: The draft to name.
        user_language: Language of the summary fallback.

    Returns:
        A one-line title, never empty.
    """
    from src.domains.agents.drafts.display import get_draft_display_config, item_label
    from src.domains.agents.drafts.summary_renderer import render_summary

    if draft.type is DraftType.APPLICATION_ACTION:
        # Its operation's title in the READER's language: the one its content
        # carries was written in the language of the run that prepared it (ADR-410).
        return render_summary(draft, resolve_language(user_language))
    # Named as a batch row is (``item_label``): the same words, the same spaces.
    label = item_label(get_draft_display_config(draft.type.value), draft.content)
    # The summary draws each value it quotes on one line, spelled (``render_summary``).
    return label or render_summary(draft, resolve_language(user_language))
