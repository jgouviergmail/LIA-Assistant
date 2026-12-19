"""Prepares what LIA tells a person about ONE interest (ADR-407).

Search what is left to tell, then have it written — or say why nothing is told:

- ``told`` — a message is ready, with the articles it tells;
- ``nothing_new`` — the person's sources answered and hold nothing they were not
  told already: the interest rests;
- ``not_worth`` — the writer read what was found and abstained: the interest rests,
  and what the abstention cost is billed here (the runner bills what is sent);
- ``unavailable`` — sources serve this person and none could answer; ``failed`` —
  the writing call broke. Neither says anything about the interest: it does not
  rest, and nothing is sent in its place.

A person no search source serves is told from what the model knows: the same
writer, shown no article.

No session is held across a search or a model call: what the writer is shown of
the ledger is read first, in a session of its own (ADR-304). Where the conversation
stands is asked only once a message is about to be written.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from src.core.config import settings
from src.domains.interests.notification_repository import InterestNotificationRepository
from src.domains.interests.services.content_sources.base import StoryRequest
from src.domains.interests.services.content_sources.story_finder import (
    SearchOutcome,
    StorySearch,
    told_memory_start,
)
from src.domains.interests.stories import InterestStory
from src.domains.interests.story_repeat import observe_story_repeats
from src.domains.interests.writer import WritingBrief, WritingSpend, write_telling
from src.domains.shared.conversation_opening import ConversationReading, no_conversation
from src.infrastructure.database import get_db_context
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.proactive.tracking import ambient_run_id, track_proactive_tokens

if TYPE_CHECKING:
    from src.domains.interests.models import UserInterest

logger = get_logger(__name__)

#: The source a message written without any article is filed under.
KNOWLEDGE_SOURCE = "llm_reflection"


class StoryFinding(Protocol):
    """What searches a person's sources for an interest's stories."""

    async def find(self, request: StoryRequest) -> StorySearch:
        """The stories left to tell, or why there is none."""
        ...


class TellingOutcome(StrEnum):
    """What preparing a telling about one interest came to."""

    TOLD = "told"
    NOTHING_NEW = "nothing_new"
    NOT_WORTH = "not_worth"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"

    @property
    def rests_the_interest(self) -> bool:
        """Whether the interest was looked at and found to hold nothing to tell now."""
        return self in (TellingOutcome.NOTHING_NEW, TellingOutcome.NOT_WORTH)


@dataclass(frozen=True)
class InterestTelling:
    """What LIA is about to tell a person about one interest: the sweep's target.

    Attributes:
        interest: The interest told.
        message: The message, as written (the links are appended at delivery).
        stories: The articles the message tells (none for a note from knowledge).
        source: Where its matter comes from (``brave``, ``perplexity``, ``searxng``,
            or ``llm_reflection`` for a note from knowledge).
        spend: What writing it cost.
    """

    interest: UserInterest
    message: str
    stories: tuple[InterestStory, ...]
    source: str
    spend: WritingSpend

    @property
    def id(self) -> UUID:
        """The interest's id: what the sweep's run is filed against."""
        return self.interest.id


@dataclass(frozen=True)
class Preparation:
    """What preparing a telling answered.

    Attributes:
        outcome: What it came to.
        telling: The telling, when the outcome is ``told``.
    """

    outcome: TellingOutcome
    telling: InterestTelling | None = None


@dataclass(frozen=True)
class Reader:
    """The person a telling is prepared for.

    Attributes:
        user_id: Their id.
        language: Their language.
        timezone: Their zone (IANA name), None for the display default.
        personality_instruction: The personality they chose, None for the default.
        locality: Their city, when content is anchored locally.
    """

    user_id: UUID
    language: str
    timezone: str | None = None
    personality_instruction: str | None = None
    locality: str | None = None


async def _told_so_far(
    reader: Reader, interest_id: UUID, now: datetime
) -> tuple[frozenset[str], tuple[tuple[datetime, str], ...]]:
    """What the person was already told: every story's key, and the interest's last messages."""
    async with get_db_context() as db:
        ledger = InterestNotificationRepository(db)
        told_keys = await ledger.get_told_story_keys(reader.user_id, since=told_memory_start(now))
        recent = await ledger.get_recent_tellings(
            interest_id, limit=settings.interest_recent_tellings_shown
        )
    return told_keys, recent


async def _bill_abstention(reader: Reader, interest_id: UUID, spend: WritingSpend) -> None:
    """Bill a writing call that ended on « nothing worth telling » — never raises.

    The runner bills a sweep from the content it returns, and an abstention returns
    none: filed under the sweep's own run, so what it read and what it cost point at
    one another (ADR-263).
    """
    if not (spend.tokens_in or spend.tokens_out or spend.billing_records):
        return
    try:
        await track_proactive_tokens(
            user_id=reader.user_id,
            task_type="interest",
            target_id=str(interest_id),
            conversation_id=None,
            tokens_in=spend.tokens_in,
            tokens_out=spend.tokens_out,
            tokens_cache=spend.tokens_cache,
            tokens_cache_write=spend.tokens_cache_write,
            model_name=spend.model_name,
            billing_records=spend.billing_records,
            source="proactive",
            run_id=ambient_run_id(),
        )
    except Exception as error:  # noqa: BLE001 — accounting never breaks the sweep
        logger.warning(
            "interest_abstention_billing_failed",
            user_id=str(reader.user_id),
            error_type=type(error).__name__,
        )


async def prepare_telling(
    interest: UserInterest,
    reader: Reader,
    *,
    finder: StoryFinding,
    now: datetime,
    conversation: ConversationReading = no_conversation,
) -> Preparation:
    """Search what is left to tell about an interest and have it written.

    Args:
        interest: The interest drawn.
        reader: The person it is told to.
        finder: The search over the person's own sources.
        now: The instant (aware).
        conversation: Where the conversation stands, asked only once a message is about
            to be written: reading it is a consultation of the person's words, never
            one that serves nothing.

    Returns:
        The telling, or why there is none: a search or a writing that broke is an
        outcome, never an exception.

    Raises:
        Exception: The ledger of what the person was told could not be read. Nothing
            was searched or written; the sweep files the pass as failed.
    """
    told_keys, recent = await _told_so_far(reader, interest.id, now)
    search = await finder.find(
        StoryRequest(
            interest_id=str(interest.id),
            topic=interest.topic,
            user_id=str(reader.user_id),
            user_language=reader.language,
            now=now,
            told_keys=told_keys,
            locality=reader.locality,
        )
    )
    if search.outcome is SearchOutcome.NOTHING_NEW:
        return Preparation(TellingOutcome.NOTHING_NEW)
    if search.outcome is SearchOutcome.UNAVAILABLE:
        return Preparation(TellingOutcome.UNAVAILABLE)

    recent_exchanges = await conversation()
    try:
        written = await write_telling(
            WritingBrief(
                user_id=reader.user_id,
                topic=interest.topic,
                category=interest.category,
                user_language=reader.language,
                user_timezone=reader.timezone,
                now=now,
                stories=search.stories,
                recent_tellings=recent,
                recent_exchanges=recent_exchanges,
                personality_instruction=reader.personality_instruction,
            )
        )
    except Exception as error:  # noqa: BLE001 — nothing is sent in a failed writing's place
        logger.warning(
            "interest_writing_failed",
            user_id=str(reader.user_id),
            interest_id=str(interest.id),
            error_type=type(error).__name__,
        )
        return Preparation(TellingOutcome.FAILED)

    if not written.worth_telling:
        await _bill_abstention(reader, interest.id, written.spend)
        return Preparation(TellingOutcome.NOT_WORTH)
    # Observed beside the telling, never applied to it: what is sent is the writer's.
    await observe_story_repeats(reader.user_id, written.stories, now=now)
    return Preparation(
        TellingOutcome.TOLD,
        InterestTelling(
            interest=interest,
            message=written.message,
            stories=written.stories,
            source=search.source or KNOWLEDGE_SOURCE,
            spend=written.spend,
        ),
    )
