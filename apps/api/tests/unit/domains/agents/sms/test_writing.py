"""The ONE writer of an SMS's words (spec 2026-11-18, § 5.8, § 5.9).

The assistant's tools and the « Suggest a reply » assist share it: one structured call on the
mail writing slot (no new slot), billed through the config it is handed; the recent
conversation reaches the model as data, oldest first, each line saying who wrote it, the
newest kept whole under the budget and the cut stated; the bound is the one the door enforces.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import BaseMessage

from src.core.config import settings
from src.core.external_content import EXTERNAL_CONTENT_OPEN_TAG
from src.domains.agents.api.resident_scope import lived_in_turn_ctx
from src.domains.agents.authority.disclosure import room_for_words
from src.domains.agents.emails import reply_drafting
from src.domains.agents.sms import writing
from src.domains.agents.sms.writing import (
    ConversationLine,
    DraftedSms,
    conversation_as_external,
    draft_sms_body,
)

pytestmark = pytest.mark.unit


def _line(mine: bool, minute: int, text: str) -> ConversationLine:
    return ConversationLine(mine=mine, at=datetime(2026, 11, 19, 8, minute, tzinfo=UTC), text=text)


def test_the_conversation_reads_oldest_first_says_who_wrote_and_is_data() -> None:
    rendered = conversation_as_external(
        [_line(False, 0, "Tu viens ce soir ?"), _line(True, 5, "Oui !")], budget_tokens=500
    )
    assert rendered.startswith(EXTERNAL_CONTENT_OPEN_TAG)
    them = rendered.index("Them (2026-11-19T08:00+00:00): Tu viens ce soir ?")
    me = rendered.index("Me (2026-11-19T08:05+00:00): Oui !")
    assert them < me
    assert "left out" not in rendered


def test_a_conversation_past_its_budget_keeps_the_newest_whole_and_says_the_cut() -> None:
    lines = [_line(False, minute, f"message {minute} " + "mot " * 40) for minute in range(10)]
    rendered = conversation_as_external(lines, budget_tokens=60)
    assert "message 9" in rendered and "message 0" not in rendered
    assert "(earlier messages left out)" in rendered


def test_the_newest_message_is_kept_even_alone_past_the_budget() -> None:
    rendered = conversation_as_external([_line(False, 1, "mot " * 400)], budget_tokens=10)
    assert "Them (" in rendered and "left out" not in rendered


def test_no_conversation_reads_none() -> None:
    assert conversation_as_external([], budget_tokens=500) == "none"


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What the writer hands the structured door, kept; the person writes « Short and warm »."""
    kept: dict[str, Any] = {}

    async def structured(
        llm: object,
        messages: list[BaseMessage],
        schema: type[DraftedSms],
        provider: str,
        **kwargs: Any,
    ) -> DraftedSms:
        kept.update(llm=llm, messages=messages, schema=schema, provider=provider, **kwargs)
        return DraftedSms(body="  Oui, vers 20 h !  ")

    async def style(user_id: str | None) -> str | None:
        assert user_id == "owner"
        return "Short and warm."

    monkeypatch.setattr(writing, "get_structured_output", structured)
    monkeypatch.setattr(writing, "get_llm", lambda llm_type: f"llm:{llm_type}")
    monkeypatch.setattr(
        writing, "get_llm_config_for_agent", lambda cfg, llm_type: SimpleNamespace(provider="p")
    )
    monkeypatch.setattr(writing.writing_style, "writing_style_for", style)
    return kept


async def test_the_writer_renders_every_fact_on_the_mail_slot_and_bills_the_call(
    seen: dict[str, Any],
) -> None:
    config = {"callbacks": []}
    body = await draft_sms_body(
        instruction="dis oui, vers 20 h",
        recipients=["Alice"],
        conversation=[_line(False, 0, "Tu viens ce soir ?")],
        user_language="fr",
        user_id="owner",
        config=config,
    )
    assert body == "Oui, vers 20 h !"
    # The mail writing slot, shared: no new slot (spec § 5.8).
    assert writing.LLM_TYPE == reply_drafting.LLM_TYPE
    assert seen["llm"] == f"llm:{reply_drafting.LLM_TYPE}" and seen["provider"] == "p"
    assert seen["node_name"] == writing.NODE_NAME
    assert (seen["user_id"], seen["config"]) == ("owner", config)
    system, dynamic = (str(message.content) for message in seen["messages"])
    # The rules are the static part, sent as the system message; the facts follow (ADR-309).
    assert "You write ONE SMS" in system and "You write ONE SMS" not in dynamic
    for fact in (
        "dis oui, vers 20 h",
        "Alice",
        "Short and warm.",
        "Tu viens ce soir ?",
        "French",
    ):
        assert fact in dynamic
    assert str(settings.sms_send_max_body_chars) in system + dynamic


async def test_a_model_s_writer_is_told_the_room_the_sentence_leaves(
    seen: dict[str, Any],
) -> None:
    """What a lived-in account sends is signed: the bound told is the one held (ADR-184)."""
    held = lived_in_turn_ctx.set(True)
    try:
        room = room_for_words(settings.sms_send_max_body_chars, "fr")
        await draft_sms_body(
            instruction="dis oui",
            recipients=["Alice"],
            conversation=(),
            user_language="fr",
            user_id="owner",
            config=None,
        )
    finally:
        lived_in_turn_ctx.reset(held)
    told = "".join(str(message.content) for message in seen["messages"])
    assert str(room) in told and str(settings.sms_send_max_body_chars) not in told


async def test_a_suggestion_with_no_instruction_commits_the_person_to_nothing(
    seen: dict[str, Any],
) -> None:
    """« Suggest a reply » may be pressed with nothing typed: the writer is told so (§ 5.9)."""
    await draft_sms_body(
        instruction=None,
        recipients=["Alice"],
        conversation=[_line(False, 0, "Tu viens ce soir ?")],
        user_language="fr",
        user_id="owner",
        config=None,
    )
    system, dynamic = (str(message.content) for message in seen["messages"])
    assert "Instruction from the person (may be empty): \n" in dynamic
    # The rule for the empty case is static: it never moves the cached prefix.
    assert "Without an instruction" in system
    assert "commit the person to nothing" in system
