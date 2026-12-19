"""Whether a story LIA just chose to tell was already told to the person — observed, never applied.

Two memories already stand between a person and a repeat: the digests of every story told
(its address, its headline: ``stories.untold_stories``) and the interest's last messages,
which the writer reads before choosing. Neither sees the same EVENT under another outlet's
headline when it was told for another interest, or longer ago than the messages the writer
is shown. How often that happens is not known: no record keeps it.

This observation asks the decision provider, for each story the writer chose, whether one of
the person's last messages — whatever their interest — already told that event. Nothing is
withheld, delayed or reworded on its answer. Each answer is compared with the writer's
choice, which tells a story only when it finds it worth telling: a disagreement is a
possible repeat, and the statistics count them at every threshold
(``jev_fallback_agreement``; an observing usage, ADR-325 amendment 2026-12-15 (b)).

Best-effort end to end: a switched-off usage reads nothing, and a failure of any kind
leaves the telling exactly as it was.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from time import perf_counter
from typing import Final
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue

from src.core.constants import JEV_STORY_REPEAT_MESSAGES_MAX
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.interests.notification_repository import InterestNotificationRepository
from src.domains.interests.services.content_sources.story_finder import told_memory_start
from src.domains.interests.sources import without_sources_block
from src.domains.interests.stories import InterestStory
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer, compare_with_fallback
from src.domains.llm_config.jev_gates import leans_present
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import load_jev_snapshot
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.infrastructure.database import get_db_context
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import NoulQuestion
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds
from src.infrastructure.proactive.tracking import ambient_run_id

logger = structlog.get_logger(__name__)

USAGE: Final = JevUsage.STORY_REPEAT


def repeat_questions(stories: Sequence[InterestStory]) -> dict[str, NoulQuestion]:
    """One condition per story: does it report an event a message already told.

    Args:
        stories: The stories to judge, in the order ``repeat_state`` numbers them.

    Returns:
        The questions, keyed ``story1``, ``story2``…
    """
    template = NoulQuestion.model_validate_json(load_prompt("jev_story_repeat_question"))
    keys = [f"story{number}" for number in range(1, len(stories) + 1)]
    return {key: template.filled(story_key=key) for key in keys}


def repeat_state(
    stories: Sequence[InterestStory], told_messages: Sequence[str]
) -> dict[str, JsonValue]:
    """What the decision provider is shown: the messages already sent, and the stories.

    Args:
        stories: The stories the writer chose to tell.
        told_messages: The person's last messages, newest first, as they were sent.

    Returns:
        The state the questions name (``already_told``, ``stories.story1``…).
    """
    return {
        "already_told": [
            " ".join(without_sources_block(message).split()) for message in told_messages
        ],
        "stories": {
            f"story{number}": {"title": story.title, "summary": story.summary}
            for number, story in enumerate(stories, 1)
        },
    }


async def _messages_already_sent(user_id: UUID, now: datetime) -> tuple[str, ...]:
    """The person's last interest messages, whatever the interest, in a session of its own."""
    async with get_db_context() as db:
        return await InterestNotificationRepository(db).get_recent_messages(
            user_id, since=told_memory_start(now), limit=JEV_STORY_REPEAT_MESSAGES_MAX
        )


async def _ask(
    user_id: UUID, stories: Sequence[InterestStory], now: datetime
) -> DecisionAttempt | None:
    """The provider's answers, or None when there is nothing to ask or nobody to ask."""
    snapshot = await load_jev_snapshot(USAGE)
    if not snapshot.requested:
        return None
    told = await _messages_already_sent(user_id, now)
    if not told:
        return None
    return await choose_many_with_jev(
        usage=USAGE,
        user_id=user_id,
        run_id=ambient_run_id() or f"story_repeat_{uuid4()}",
        state=repeat_state(stories, told),
        questions=repeat_questions(stories),
        snapshot=snapshot,
    )


async def observe_story_repeats(
    user_id: UUID, stories: Sequence[InterestStory], *, now: datetime
) -> None:
    """Observe whether the stories about to be told were already told; never raises.

    A cancellation is not swallowed: the sweep that awaits this owns it.

    Args:
        user_id: The person they are told to.
        stories: The stories the writer chose (none for a note written from knowledge).
        now: The instant of the telling (aware).
    """
    if not stories:
        return
    started = perf_counter()
    try:
        attempt = await _ask(user_id, stories, now)
        if attempt is not None:
            await _record(user_id, attempt, stories, started)
    except Exception as error:  # noqa: BLE001 — an observation never breaks a telling
        logger.info("interest_story_repeat_unobserved", error_type=type(error).__name__)


async def _record(
    user_id: UUID, attempt: DecisionAttempt, stories: Sequence[InterestStory], started: float
) -> None:
    """File what was observed: the outcome, and each answer beside the writer's decision."""
    outcome = "observed" if attempt.outcome == "success" else attempt.outcome
    await record_action(
        user_id,
        attempt.diagnostic,
        action="observed",
        outcome=outcome,
        target="interest_telling_unchanged",
        # The diagnostic panel names each answer by its story's headline (ADR-325 §5).
        decision_labels=lambda: {
            f"story{number}": story.title for number, story in enumerate(stories, 1)
        },
    )
    count_jev_outcome(USAGE, outcome)
    jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
        perf_counter() - started
    )
    if attempt.outcome != "success":
        return
    for answer in attempt.nouls.values():
        # The compared term: whether the story repeats one already told. The writer told
        # it, so its own decision is « no » for every story asked about.
        compare_with_fallback(
            UnappliedAnswer(USAGE, "repeat", answer.noul, leans_present(answer.noul)), False
        )


__all__ = ["USAGE", "observe_story_repeats", "repeat_questions", "repeat_state"]
