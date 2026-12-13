"""What a device whose key asks for concise answers is told of the acts waiting for it (ADR-420).

The card a person confirms is read in the app, whole: its body, its rows, its link. A device that
may read its answer aloud is told, in one line, which acts wait there — each by the one line that
names what is about to happen (``agents/drafts/summary_renderer``), up to
``EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED``, past it how many — never their card, never a link (the
view keeps the link). An act nobody can name makes the line the plain « a confirmation waits »,
never a guess.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from src.core.constants import EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED
from src.core.hitl_question import AskedDraft
from src.core.i18n_external_access import external_access_sentence
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.summary_renderer import render_summary

#: Between two acts named on one line, as the door names several discussions.
_ACTS_JOINER: Final = " ; "


def _named(draft: AskedDraft, language: str) -> str | None:
    """One act's summary, or None for a type nobody declared."""
    try:
        draft_type = DraftType(draft.draft_type)
    except ValueError:
        return None
    return render_summary(Draft(type=draft_type, content=dict(draft.content)), language)


def concise_confirmation(drafts: Sequence[AskedDraft], language: str) -> str:
    """The line a device asking for concise answers reads of a confirmation waiting in the app.

    Args:
        drafts: Every draft the question asks to confirm now
            (``core.hitl_question.drafts_asked``).
        language: The person's language.

    Returns:
        The acts to confirm, each by its summary; how many, past the bound; the plain « a
        confirmation waits » when the question names no act, or one nobody can name.
    """
    if len(drafts) > EXTERNAL_ACCESS_CONCISE_DRAFTS_NAMED:
        return external_access_sentence("confirm_concise_many", language, count=len(drafts))
    names = [name for name in (_named(draft, language) for draft in drafts) if name is not None]
    if not drafts or len(names) != len(drafts):
        return external_access_sentence("question_pending", language)
    return external_access_sentence("confirm_concise", language, what=_ACTS_JOINER.join(names))
