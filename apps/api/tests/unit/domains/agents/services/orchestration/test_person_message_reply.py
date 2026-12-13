"""A reply's quoted message reaches the turn after the person's own words (ADR-381 amendment).

The frame comes AFTER the words: the person's message vector embeds only its first
characters, so a quote placed first would push their words out of every lookup.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from src.core.reply_context import ReplyContext
from src.domains.agents.services.orchestration.person_message import person_message
from src.infrastructure.llm.message_view import written_at

pytestmark = pytest.mark.unit

LABEL = "Fri 11 Dec 2026, 09:02"


def _reply(quote: str, *, cut: bool = False) -> ReplyContext:
    return ReplyContext(
        message_id=UUID("00000000-0000-4000-8000-0000000000a1"),
        written_at=datetime(2026, 12, 11, 8, 2, tzinfo=UTC),
        written_label=LABEL,
        quote=quote,
        cut=cut,
        excerpt=quote[:40],
    )


def test_plain_words_are_unchanged() -> None:
    assert person_message("Hello").content == "Hello"


def test_reply_frame_follows_the_words() -> None:
    message = person_message("oui, je l'appelle ce soir", _reply("Tu as prévu de lui écrire ?"))
    assert message.content == (
        "oui, je l'appelle ce soir\n"
        f"[In reply to LIA's message of {LABEL}: «Tu as prévu de lui écrire ?»]"
    )
    assert written_at(message) is not None


def test_cut_reply_says_its_cut() -> None:
    message = person_message("et ensuite ?", _reply("Le début d'un long rapport", cut=True))
    assert message.content == (
        "et ensuite ?\n"
        f"[In reply to LIA's message of {LABEL}, its beginning only: «Le début d'un long rapport…»]"
    )


def test_frame_bytes_are_stable() -> None:
    reply = _reply("Une réponse avec des {accolades} et des « guillemets ».")
    assert person_message("oui", reply).content == person_message("oui", reply).content
    assert "{accolades}" in str(person_message("oui", reply).content)
