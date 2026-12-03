"""Tonight for me (lot H): the section's picks, a model writing only their reasons.

The picks are the section's own (``domains/media/tonight.py``, which the home card reads too):
TV, cinema and fresh cached Stream offers, chosen by rule.

The model writes ONE reason per pick from the picks' facts alone. Only what it wrote is kept —
for the account, its country, its TV day, its language and the facts it was handed (``digest``)
— and laid on picks read afresh at every click, so where they come from and what could not be
read is always now's; other picks ask again, and nothing outlives the TV day. An answer giving no
pick a reason is no answer: it is billed, said as a failure and never kept.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Final
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import (
    MEDIA_AI_HELD_MIN_SECONDS,
    MEDIA_AI_REASON_MAX_CHARS,
    MEDIA_AI_TONIGHT_PREFIX,
    MEDIA_CURATOR_LLM_TYPE,
)
from src.core.i18n import get_language_name
from src.core.i18n_types import Language
from src.core.prompt_store import read_prompt_file
from src.core.text_clip import clip_on_word
from src.domains.media.ai.answers import TonightReasons
from src.domains.media.ai.door import (
    Answered,
    Kept,
    MediaAIFeature,
    MediaAIRun,
    NoUsableAnswer,
    media_ai_click,
)
from src.domains.media.ai.facts import broadcast_lines, digest, film_lines, stream_lines
from src.domains.media.ai.llm import ask_media_slot
from src.domains.media.ai.schemas import TonightAnswer, TonightBroadcastPick, TonightFilmPick
from src.domains.media.ai.works import served_country
from src.domains.media.schemas import GuideState
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.tonight import TonightPicks, read_tonight
from src.domains.media.tv_windows import evening_bounds
from src.domains.media.works import WorkRef

TONIGHT_PROMPT: Final = "media_tonight"


def answer_of(picks: TonightPicks) -> TonightAnswer:
    """The page's answer for the picks, before any reason; dated once the guide is read.

    Args:
        picks: The section's picks.

    Returns:
        The answer, every reason empty.
    """
    ready = picks.guide_state is GuideState.READY
    return TonightAnswer(
        country=picks.country,
        zone=picks.zone.key,
        day=picks.tv_day if ready else None,
        guide_state=picks.guide_state,
        pool=picks.pool,
        broadcasts=[
            TonightBroadcastPick(broadcast=candidate.broadcast, channel=candidate.channel)
            for candidate in picks.broadcasts
        ],
        cinema_state=picks.cinema_state,
        film=TonightFilmPick(film=picks.film) if picks.film is not None else None,
        stream=picks.stream,
    )


def picks_block(answer: TonightAnswer, zone: ZoneInfo, film_genres: Sequence[str]) -> str:
    """The picks as a model is handed them: numbered, facts only, hours in the guide's zone."""
    blocks = [
        "\n".join(
            [
                f"Pick {number} (TV):",
                *broadcast_lines(pick.broadcast, channel=pick.channel.name, zone=zone),
            ]
        )
        for number, pick in enumerate(answer.broadcasts, start=1)
    ]
    if answer.film is not None:
        number = len(answer.broadcasts) + 1
        lines = film_lines(answer.film.film, genres=film_genres)
        blocks.append("\n".join([f"Pick {number} (cinema, showing now):", *lines]))
    for pick in answer.stream.picks:
        number = len(blocks) + 1
        lines = stream_lines(WorkDetail(work=pick.work))
        blocks.append("\n".join([f"Pick {number} (Stream, {pick.source}):", *lines]))
    return "\n\n".join(blocks)


def render_tonight_prompt(picks: str, language: str) -> str:
    """The reasons' prompt, its bound and its data filled."""
    return read_prompt_file(TONIGHT_PROMPT).format(
        reason_max_chars=MEDIA_AI_REASON_MAX_CHARS,
        language_name=get_language_name(language),
        picks=picks,
    )


def with_reasons(answer: TonightAnswer, reasons: TonightReasons) -> TonightAnswer:
    """The picks with the reasons the model gave, each cut to its bound; the first per pick wins.

    A reason for no listed pick is set aside; a pick the model left without one stays without.
    """
    said: dict[int, str] = {}
    for reason in reasons.reasons:
        words = " ".join(reason.reason.split())
        if words and reason.pick not in said:
            said[reason.pick] = clip_on_word(words, MEDIA_AI_REASON_MAX_CHARS)
    broadcasts = [
        pick.model_copy(update={"reason": said.get(number)})
        for number, pick in enumerate(answer.broadcasts, start=1)
    ]
    film = answer.film
    if film is not None:
        film = film.model_copy(update={"reason": said.get(len(broadcasts) + 1)})
    first_stream = len(broadcasts) + int(film is not None) + 1
    stream = answer.stream.model_copy(
        update={
            "picks": tuple(
                pick.model_copy(update={"reason": said.get(number)})
                for number, pick in enumerate(answer.stream.picks, start=first_stream)
            )
        }
    )
    return answer.model_copy(update={"broadcasts": broadcasts, "film": film, "stream": stream})


def gives_a_reason(answer: TonightAnswer) -> bool:
    """Whether at least one pick carries a reason."""
    reasons = [pick.reason for pick in answer.broadcasts]
    if answer.film is not None:
        reasons.append(answer.film.reason)
    reasons.extend(pick.reason for pick in answer.stream.picks)
    return any(reasons)


async def tonight_for_me(
    *,
    user_id: UUID,
    language: Language,
    code: str,
    favorites: Sequence[str],
    now: datetime,
    stream_preferences: StreamPreferenceValues | None = None,
    kept_refs: Sequence[WorkRef] = (),
) -> Answered[TonightAnswer]:
    """Tonight's picks and why each is worth the evening.

    Args:
        user_id: The account that clicked: it pays when nothing was kept.
        language: The reader's language, canonical.
        code: The country the picks are for.
        favorites: The person's favourite channels (source ids), in their order.
        now: The present.
        stream_preferences: Stored Stream choices, detached from their session.
        kept_refs: Typed watchlist identities, never inferred from a title.

    Returns:
        The picks, their reasons, and what they cost now; no model is asked when there is
        nothing to pick.
    """
    async with media_ai_click(MediaAIFeature.TONIGHT) as click:
        zone = served_country(code)
        # The evening the home card reads too, filed as it files it (``briefing:media``).
        picks = await click.read(
            read_tonight(
                code=code,
                zone=zone,
                favorites=favorites,
                language=language,
                now=now,
                stream_preferences=stream_preferences,
                kept_refs=kept_refs,
            ),
            "tonight",
        )
        answer = answer_of(picks)
        if not answer.broadcasts and answer.film is None and not answer.stream.picks:
            return click.without_a_model(answer)
        block = picks_block(answer, zone, picks.film_genres)
        prompt = render_tonight_prompt(block, language)
        # Tonight's TV day in the country, whatever the guide's state (a guide not read yet
        # dates itself in UTC): what the picks are of. They stop being worth keeping when its
        # evening ends, at 01:00: past it, tonight is the next evening, another key.
        day = picks.tv_day
        evening_ends = evening_bounds(day, zone)[1]
        held_for = max(MEDIA_AI_HELD_MIN_SECONDS, int((evening_ends - now).total_seconds()))

        async def reasons(run: MediaAIRun) -> TonightReasons:
            said = await ask_media_slot(run, prompt, TonightReasons)
            if not gives_a_reason(with_reasons(answer, said)):
                raise NoUsableAnswer
            return said

        answered = await click.ask(
            user_id=user_id,
            language=language,
            slot=MEDIA_CURATOR_LLM_TYPE,
            work=reasons,
            kept=Kept(
                f"{MEDIA_AI_TONIGHT_PREFIX}:{user_id}:{code}:{day.isoformat()}:"
                f"{language}:{digest(prompt)}",
                TonightReasons,
                held_for,
            ),
        )
        return Answered(with_reasons(answer, answered.value), answered.usage, answered.held)


__all__ = [
    "answer_of",
    "gives_a_reason",
    "picks_block",
    "render_tonight_prompt",
    "tonight_for_me",
    "with_reasons",
]
