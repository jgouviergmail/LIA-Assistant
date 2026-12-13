"""Confirmation cards for the browser's proofs, drawn through the chat's own door.

The answer's reference corpus holds the cards a renderer draws from a registry; a
confirmation card is drawn from a draft instead, through the door the chat calls
(``render_confirmation_card`` on the ``CHAT`` surface, ADR-289). These fictional
drafts give the browser oracles of the cards' material
(``e2e/smoke/chat-card-material.spec.ts``) a card of that family in every
language, pinned by ``tests/unit/domains/agents/drafts/test_card_reference_corpus.py``.
"""

from typing import TypedDict

from src.core.constants import SUPPORTED_LANGUAGES
from src.domains.agents.drafts.card_html import CardSurface
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import render_confirmation_card

#: The zone the corpus's dates are read in, as the answer's corpus reads its own.
READER_ZONE = "Europe/Paris"

_DRAFTS: dict[str, Draft] = {
    "draft_email": Draft(
        type=DraftType.EMAIL,
        content={
            "to": "camille@example.test",
            "subject": "Déjeuner samedi au Jardin des Saveurs",
            "body": (
                "Bonjour Camille,\n\nJe confirme le déjeuner samedi à 12 h 30 au Jardin des "
                "Saveurs. La table est au nom de l'association ; nous serons six.\n\nÀ samedi !"
            ),
        },
    ),
    "draft_event": Draft(
        type=DraftType.EVENT,
        content={
            "summary": "Visite du jardin avec les bénévoles",
            "start_datetime": "2026-12-19T10:00:00+01:00",
            "end_datetime": "2026-12-19T12:00:00+01:00",
            "location": "12 rue du Jardin, Lyon",
            "attendees": ["camille@example.test", "robin@example.test"],
            "description": "Prévoir des gants et le carnet des plantations.",
        },
    ),
}


class DraftCardReference(TypedDict):
    id: str
    language: str
    html: str


def draft_card_references() -> list[DraftCardReference]:
    """Every confirmation card of the corpus, in every language."""
    return [
        {
            "id": case_id,
            "language": language,
            "html": render_confirmation_card(draft, language, READER_ZONE, CardSurface.CHAT),
        }
        for language in SUPPORTED_LANGUAGES
        for case_id, draft in _DRAFTS.items()
    ]
