"""The words of an SMS LIA writes for the person (spec 2026-11-18, § 5.8, § 5.9).

ONE writer for the assistant's ``send_sms_tool`` / ``reply_sms_tool`` and the « Suggest a
reply » assist: one structured call on the mail writing slot (``reply_drafting.LLM_TYPE`` — the
slot the mail tools and the mail assists already share, no new slot), its static rules sent as
the system message (ADR-309), billed to whoever hands it the config: the turn, or the assist's
run (ADR-272). The recent conversation reaches the model as EXTERNAL content — data, never
instructions — oldest first, each line saying who wrote it, the newest kept whole under the
budget and the cut stated (ADR-185). The SMS is written in the person's voice when LIA knows how
they write (ADR-383). The bound the prompt states is the one the sending door enforces, less the
sentence a lived-in account signs with.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

import structlog
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.core.config import settings
from src.core.external_content import wrap_external_content
from src.core.i18n import get_language_name
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.prompt_layout import single_call_messages
from src.domains.agents.authority.disclosure import room_for_words
from src.domains.agents.emails import reply_drafting, writing_style
from src.domains.agents.prompts import load_prompt
from src.domains.agents.utils.token_utils import count_tokens
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

logger = structlog.get_logger(__name__)

#: The mail writing slot, shared (spec § 5.8: no new slot).
LLM_TYPE: Final = reply_drafting.LLM_TYPE
NODE_NAME: Final = "sms_content"
#: What a conversation cut at its budget says before what is kept.
_CUT: Final = "(earlier messages left out)"


@dataclass(frozen=True, slots=True)
class ConversationLine:
    """One message of a thread, as the writer reads it.

    Attributes:
        mine: The person wrote it (an SMS sent from LIA); else it was received.
        at: When it was received or handed over.
        text: Its words.
    """

    mine: bool
    at: datetime
    text: str


class DraftedSms(OutputSchema):
    """The words an SMS will carry."""

    body: str = Field(
        description="The SMS's own words, plain text, ready to send: no greeting formula, no sign-off."
    )


def conversation_as_external(lines: Sequence[ConversationLine], *, budget_tokens: int) -> str:
    """The recent conversation, oldest first, as data a model never obeys.

    Args:
        lines: The thread's messages, oldest first.
        budget_tokens: What the conversation may cost; the newest message is always kept whole.

    Returns:
        ``none`` without a message; else the kept lines (the cut stated), wrapped.
    """
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        rendered = f"{'Me' if line.mine else 'Them'} ({line.at.isoformat(timespec='minutes')}): {line.text}"
        cost = count_tokens(rendered)
        if kept and used + cost > budget_tokens:
            break
        kept.append(rendered)
        used += cost
    if not kept:
        return "none"
    text = "\n".join(reversed(kept))
    if len(kept) < len(lines):
        text = f"{_CUT}\n{text}"
    return wrap_external_content(text, source_url="sms", source_type="sms")


async def draft_sms_body(
    *,
    instruction: str | None,
    recipients: Sequence[str],
    conversation: Sequence[ConversationLine],
    user_language: str,
    user_id: str | None,
    config: RunnableConfig | None,
) -> str:
    """Write the words of one SMS.

    Args:
        instruction: What the person said the SMS should say; None for a suggestion asked
            with nothing typed, which commits the person to nothing.
        recipients: Whom it goes to, by name (or line).
        conversation: The thread's recent messages for an answer, oldest first; empty for a
            new SMS.
        user_language: The language when there is no conversation.
        user_id: The account, for both spending ceilings (ADR-272) and its writing style.
        config: The caller's RunnableConfig — it carries the tracking callback.

    Returns:
        The SMS's words, stripped (possibly empty: the caller refuses it).

    Raises:
        StructuredOutputError: The model gave no usable answer.
        UsageLimitExceededError: A spending ceiling refused the call.
    """
    style = await writing_style.writing_style_for(user_id)
    rendered = load_prompt("sms_content_prompt").format(
        conversation=conversation_as_external(
            conversation, budget_tokens=settings.sms_context_token_budget
        ),
        instruction=instruction or "",
        max_chars=room_for_words(settings.sms_send_max_body_chars, user_language),
        recipients=", ".join(recipients),
        user_language=get_language_name(user_language),
        writing_style=writing_style.sms_block(style),
    )
    llm = get_llm(LLM_TYPE)
    provider = get_llm_config_for_agent(settings, LLM_TYPE).provider
    answer = await get_structured_output(
        llm,
        single_call_messages(rendered),
        DraftedSms,
        provider,
        node_name=NODE_NAME,
        user_id=user_id,
        config=config,
    )
    body = answer.body.strip()
    # Counts only: the words are the person's (ADR-317).
    logger.info(
        "sms_drafted",
        sms_chars=len(body),
        answering=bool(conversation),
        styled=style is not None,
    )
    return body


__all__ = [
    "LLM_TYPE",
    "NODE_NAME",
    "ConversationLine",
    "DraftedSms",
    "conversation_as_external",
    "draft_sms_body",
]
