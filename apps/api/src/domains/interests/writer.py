"""Writes what LIA tells a person about one interest: one structured call (ADR-407).

The model is shown the dated articles a search found (or told that none is
available), its own recent messages about the interest, the last exchanges of the
discussion the message lands in (to open from where the conversation stands, never
dropping in out of nowhere), the personality the person chose and its current inner
state, and answers three things at once: whether there is something worth telling,
which articles the message tells, and the message.

Three rules the code holds, whatever the model answers:

- an abstention is an answer: nothing is sent, and nothing is written in its place;
- a message whose articles are unknown is never sent — its links and the memory of
  what was told would be guesses (:func:`settle`);
- a call that fails RAISES, its spend already settled: the caller sends nothing.
  Search results are never sent as a message (production, 2026-12-02: a failed
  writing step had handed the raw list of results to the person).

The prompt and its scaffolds are versioned files (``interest_content_prompt``,
``interest_content_lines``); this module only renders them. The conversation is
rendered by the door every opening notification shares (``shared/conversation_opening``).
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Final
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from pydantic import Field

from src.core.config import settings
from src.core.i18n import get_language_name
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.llm_usage import LLMBillingRecord
from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.time_utils import resolve_zone
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.interests.sources import without_sources_block
from src.domains.interests.stories import InterestStory
from src.domains.personalities.constants import default_personality_prompt
from src.domains.shared.conversation_opening import render_exchanges
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.message_view import present_label
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output
from src.infrastructure.llm.token_capture import TokenCaptureHandler
from src.infrastructure.llm.usage_metadata import model_name_of
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.owner_identity import owner_identity_block
from src.infrastructure.owner_identity_reader import load_owner_identity
from src.infrastructure.proactive.tracking import ambient_run_id, capture_spend_on_failure

logger = get_logger(__name__)

#: The slot the notification is written on, and the name its call is filed under.
WRITER_SLOT: Final = "interest_content"


class InterestMessage(OutputSchema):
    """What the writer answers about one interest."""

    worth_telling: bool = Field(description="Whether a message is worth sending.")
    articles: list[int] = Field(
        default_factory=list, description="The numbers of the articles the message tells."
    )
    message: str = Field(
        default="",
        description="The message, in the person's language; empty when not worth telling.",
    )


@dataclass(frozen=True)
class WritingSpend:
    """What one writing call cost, as the runner bills it.

    Attributes:
        tokens_in: Prompt tokens.
        tokens_out: Completion tokens.
        tokens_cache: Prompt tokens read from the cache.
        tokens_cache_write: Prompt tokens written to the cache.
        billing_records: The provider's own records of the call.
        model_name: The model that answered.
    """

    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cache: int = 0
    tokens_cache_write: int = 0
    billing_records: tuple[LLMBillingRecord, ...] = ()
    model_name: str = ""


@dataclass(frozen=True)
class WritingBrief:
    """Everything the writer is shown about one interest.

    Attributes:
        user_id: Whose interest.
        topic: The interest, as the person named it.
        category: Its category.
        user_language: The person's language.
        user_timezone: The person's zone (IANA name; the display default when None).
        now: The instant (aware).
        stories: The articles left to tell, newest first — none for a person no
            search source serves (the message is then a note from knowledge).
        recent_tellings: The last notifications about this interest: when each was
            sent and what it said, newest first.
        recent_exchanges: The last exchanges of the discussion the message lands in,
            oldest first; None when they could not be read (said to the writer as
            such, never as an empty conversation).
        personality_instruction: The personality the person chose (the default
            one when None).
    """

    user_id: UUID
    topic: str
    category: str
    user_language: str
    user_timezone: str | None
    now: datetime
    stories: tuple[InterestStory, ...] = ()
    recent_tellings: tuple[tuple[datetime, str], ...] = ()
    recent_exchanges: tuple[Exchange, ...] | None = ()
    personality_instruction: str | None = None


@dataclass(frozen=True)
class WrittenTelling:
    """What the writer produced.

    Attributes:
        message: The message; empty when the writer abstained.
        stories: The articles the message tells (none for a note from knowledge).
        spend: What the call cost, abstention included.
    """

    message: str
    stories: tuple[InterestStory, ...]
    spend: WritingSpend

    @property
    def worth_telling(self) -> bool:
        """Whether there is a message to send."""
        return bool(self.message)


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The material's scaffolds (``key|template``), read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("interest_content_lines"), 2))


def _age(then: datetime, brief: WritingBrief) -> str:
    """How old an instant is on the person's own calendar, in the model's words."""
    lines = _lines()
    if then >= brief.now:
        # A search that gives no date dates its stories when they were found.
        return lines["age_unknown"]
    zone = resolve_zone(brief.user_timezone)
    days = (brief.now.astimezone(zone).date() - then.astimezone(zone).date()).days
    if days <= 0:
        return lines["age_today"]
    return lines["age_yesterday"] if days == 1 else lines["age_days"].format(days=days)


def render_material(brief: WritingBrief) -> str:
    """The articles the writer is shown, numbered from 1, or the line saying there is none.

    Args:
        brief: What the writer is shown.

    Returns:
        The material block's text.
    """
    lines = _lines()
    if not brief.stories:
        return lines["no_article"]
    blocks: list[str] = []
    for number, story in enumerate(brief.stories, 1):
        block = [
            lines["article_head"].format(
                number=number, outlet=story.outlet, age=_age(story.published_at, brief)
            ),
            lines["article_title"].format(title=story.title),
        ]
        if story.summary:
            block.append(lines["article_summary"].format(summary=story.summary))
        blocks.append("\n".join(block))
    return "\n\n".join(blocks)


def render_recent_tellings(brief: WritingBrief) -> str:
    """The writer's own recent messages about the interest, one per line.

    Args:
        brief: What the writer is shown.

    Returns:
        The messages without their links, newest first, or the line saying there is none.
    """
    lines = _lines()
    told = [
        lines["recent_telling"].format(
            age=_age(sent_at, brief), message=" ".join(without_sources_block(text).split())
        )
        for sent_at, text in brief.recent_tellings
        if text.strip()
    ]
    return "\n".join(told) if told else lines["no_recent_telling"]


def settle(decision: InterestMessage, stories: tuple[InterestStory, ...]) -> WrittenTelling:
    """Hold the writer's answer to what can be sent (the spend is added by the caller).

    Args:
        decision: The model's answer.
        stories: The articles it was shown, in the order they were numbered.

    Returns:
        The message with the articles it tells, or an abstention: when the writer
        abstained, wrote nothing, or — shown articles — named none it was shown.
    """
    message = decision.message.strip()
    told = tuple(
        stories[number - 1]
        for number in dict.fromkeys(decision.articles)
        if 1 <= number <= len(stories)
    )
    if not decision.worth_telling or not message or (stories and not told):
        return WrittenTelling(message="", stories=(), spend=WritingSpend())
    return WrittenTelling(message=message, stories=told, spend=WritingSpend())


async def _inner_state(user_id: UUID) -> str:
    """The assistant's current inner state for this person, best-effort."""
    block = ""
    with suppress(Exception):
        from src.domains.psyche.service import build_psyche_prompt_block

        block = await build_psyche_prompt_block(user_id=user_id, user_timezone=None)
    return block or _lines()["no_inner_state"]


async def _portrait(user_id: UUID) -> str:
    """The person's portrait in brief, best-effort (empty when none)."""
    block = ""
    with suppress(Exception):
        from src.domains.journals.portrait_builder import build_journal_user_model_block

        block = await build_journal_user_model_block(
            user_id=user_id, format="brief", flow="interest"
        )
    return block


async def render_prompt(brief: WritingBrief) -> str:
    """The writer's prompt for one interest.

    Args:
        brief: What the writer is shown.

    Returns:
        The rendered prompt: its static part, the marker, then this call's data.
    """
    zone = resolve_zone(brief.user_timezone)
    prompt = read_prompt_file("interest_content_prompt").format(
        target_words=settings.interest_message_target_words,
        # The present in the shape the exchanges are stamped in, the zone named (ADR-381).
        current_datetime=present_label(zone, brief.now),
        user_language=get_language_name(brief.user_language),
        # Who the person is (ADR-412): the conversation it opens from is theirs.
        owner_identity=owner_identity_block(await load_owner_identity(brief.user_id)),
        personality_instruction=brief.personality_instruction or default_personality_prompt(),
        psyche_context=await _inner_state(brief.user_id),
        interest_topic=brief.topic,
        interest_category=brief.category,
        recent_tellings=render_recent_tellings(brief),
        recent_exchanges=render_exchanges(brief.recent_exchanges, zone),
        material=render_material(brief),
    )
    portrait = await _portrait(brief.user_id)
    return f"{prompt}\n{portrait}" if portrait else prompt


async def write_telling(brief: WritingBrief) -> WrittenTelling:
    """Ask the writer what to tell the person about one interest.

    Args:
        brief: What the writer is shown.

    Returns:
        The message with the articles it tells, or an abstention — its spend in
        both cases.

    Raises:
        Exception: The call failed or its answer could not be read. What it spent
            is already settled under the sweep's run; nothing is to be sent.
    """
    llm = get_llm(WRITER_SLOT)
    config = get_llm_config_for_agent(settings, WRITER_SLOT)
    model_name = model_name_of(llm) or config.model
    capture = TokenCaptureHandler(model_name)
    prompt = await render_prompt(brief)

    async with capture_spend_on_failure(
        capture,
        user_id=brief.user_id,
        task_type="interest",
        target_id=WRITER_SLOT,
        model_name=model_name,
        source="proactive",
        run_id=ambient_run_id(),
    ):
        decision = await get_structured_output(
            llm=llm,
            messages=single_call_messages(prompt),
            schema=InterestMessage,
            provider=config.provider,
            node_name=WRITER_SLOT,
            config=RunnableConfig(callbacks=[capture]),
            user_id=str(brief.user_id),
        )

    records = capture.get_billing_records(model_name)
    settled = settle(decision, brief.stories)
    logger.info(
        "interest_message_written",
        user_id=str(brief.user_id),
        worth_telling=settled.worth_telling,
        declared_worth_telling=decision.worth_telling,
        articles_shown=len(brief.stories),
        articles_told=len(settled.stories),
        message_length=len(settled.message),
        tokens_in=capture.tokens_in,
        tokens_out=capture.tokens_out,
    )
    return WrittenTelling(
        message=settled.message,
        stories=settled.stories,
        spend=WritingSpend(
            tokens_in=capture.tokens_in,
            tokens_out=capture.tokens_out,
            tokens_cache=capture.tokens_cache,
            tokens_cache_write=capture.tokens_cache_write,
            billing_records=records,
            model_name=records[-1].model_name if records else model_name,
        ),
    )
