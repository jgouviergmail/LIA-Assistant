"""Why watch it, and a translation (lot H): one work, read on the server, asked once.

Neither answer holds anything of the person: the facts are the work's, the text its source's.
So each is kept for the INSTANCE, one per work (or text) and language, billed to the click
that made it and served to every other reader for nothing (families ``media:ai:why`` and
``media:ai:translation``, GLOBAL). An answer about a broadcast is kept until it ends; about a
film, ``MEDIA_AI_SHARED_TTL_SECONDS``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from src.core.constants import (
    MEDIA_AI_BRIEF_MAX_CHARS,
    MEDIA_AI_HELD_MIN_SECONDS,
    MEDIA_AI_SHARED_TTL_SECONDS,
    MEDIA_AI_TRANSLATION_PREFIX,
    MEDIA_AI_WHY_PREFIX,
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_TRANSLATION_LLM_TYPE,
)
from src.core.i18n import get_language_name
from src.core.i18n_types import Language, iso_639_1_code
from src.core.prompt_store import read_prompt_file
from src.core.text_clip import clip_on_word
from src.domains.media.ai.answers import TranslatedText, WorkBrief
from src.domains.media.ai.door import (
    Answered,
    Kept,
    MediaAIFeature,
    MediaAIRun,
    NoUsableAnswer,
    media_ai_click,
)
from src.domains.media.ai.errors import MEDIA_AI_NOTHING_TO_TRANSLATE, refuse
from src.domains.media.ai.facts import digest
from src.domains.media.ai.llm import ask_media_slot
from src.domains.media.ai.schemas import TranslationAnswer, WhyAnswer, WorkRequest
from src.domains.media.ai.works import read_work, work_section

WHY_PROMPT: Final = "media_why"
TRANSLATE_PROMPT: Final = "media_translate"


def kept_for(ends_at: datetime | None, now: datetime) -> int:
    """How long an answer about a work is kept: until a broadcast ends, else the shared time."""
    if ends_at is None:
        return MEDIA_AI_SHARED_TTL_SECONDS
    left = int((ends_at - now).total_seconds())
    return min(MEDIA_AI_SHARED_TTL_SECONDS, max(MEDIA_AI_HELD_MIN_SECONDS, left))


def render_why_prompt(facts: str, language: str) -> str:
    """The brief's prompt, its bound and its data filled."""
    return read_prompt_file(WHY_PROMPT).format(
        brief_max_chars=MEDIA_AI_BRIEF_MAX_CHARS,
        language_name=get_language_name(language),
        facts=facts,
    )


def render_translate_prompt(text: str, source_code: str, language: str) -> str:
    """The translation's prompt, its languages and its text filled.

    The source is given as its ISO 639-1 code, which a model reads for any language: a text TMDB
    holds only in its original language may be in one outside the six, which no name of ours
    covers (naming it through the six would name the default language instead).
    """
    return read_prompt_file(TRANSLATE_PROMPT).format(
        source_code=source_code,
        target_language=get_language_name(language),
        text=text,
    )


def _words(said: str) -> str:
    """What a model said, as one paragraph; none at all is no answer."""
    words = " ".join(said.split())
    if not words:
        raise NoUsableAnswer
    return words


async def why_watch(
    reference: WorkRequest, *, user_id: UUID, language: Language, code: str, now: datetime
) -> Answered[WhyAnswer]:
    """Two or three sentences on why a work may be worth the person's time.

    Args:
        reference: The work, as the page names it.
        user_id: The account that clicked: it pays when nothing was kept.
        language: The reader's language, canonical.
        code: The country the work is read for.
        now: The present.

    Returns:
        The brief, and what it cost now.
    """
    async with media_ai_click(MediaAIFeature.WHY) as click:
        work = await click.read(
            read_work(reference, code=code, language=language, now=now), work_section(reference)
        )
        facts = "\n".join(work.lines)
        prompt = render_why_prompt(facts, language)

        async def brief(run: MediaAIRun) -> WhyAnswer:
            answer = await ask_media_slot(run, prompt, WorkBrief)
            return WhyAnswer(brief=clip_on_word(_words(answer.brief), MEDIA_AI_BRIEF_MAX_CHARS))

        return await click.ask(
            user_id=user_id,
            language=language,
            slot=MEDIA_CURATOR_LLM_TYPE,
            work=brief,
            kept=Kept(
                f"{MEDIA_AI_WHY_PREFIX}:{language}:{digest(code, reference.model_dump_json(exclude={'request_id'}), prompt)}",
                WhyAnswer,
                kept_for(work.ends_at, now),
            ),
        )


async def translate_work(
    reference: WorkRequest, *, user_id: UUID, language: Language, code: str, now: datetime
) -> Answered[TranslationAnswer]:
    """A work's synopsis or description in the reader's language.

    Args:
        reference: The work, as the page names it.
        user_id: The account that clicked: it pays when nothing was kept.
        language: The reader's language, canonical.
        code: The country the work is read for.
        now: The present.

    Returns:
        The translation, and what it cost now.

    Raises:
        BaseAPIException: ``media_ai_nothing_to_translate`` when there is no text, or when
            it is already in the reader's language (no model is asked).
    """
    async with media_ai_click(MediaAIFeature.TRANSLATE) as click:
        work = await click.read(
            read_work(reference, code=code, language=language, now=now), work_section(reference)
        )
        if not work.text or work.text_language in (None, iso_639_1_code(language)):
            refuse(MEDIA_AI_NOTHING_TO_TRANSLATE)
        text: str = work.text
        source: str = work.text_language or ""
        prompt = render_translate_prompt(text, source, language)

        async def translated(run: MediaAIRun) -> TranslationAnswer:
            answer = await ask_media_slot(run, prompt, TranslatedText)
            words = answer.text.strip()
            if not words:
                raise NoUsableAnswer
            return TranslationAnswer(text=words, source_language=source)

        return await click.ask(
            user_id=user_id,
            language=language,
            slot=MEDIA_TRANSLATION_LLM_TYPE,
            work=translated,
            kept=Kept(
                f"{MEDIA_AI_TRANSLATION_PREFIX}:{language}:{digest(code, reference.model_dump_json(exclude={'request_id'}), prompt)}",
                TranslationAnswer,
                kept_for(work.ends_at, now),
            ),
        )


__all__ = [
    "kept_for",
    "render_translate_prompt",
    "render_why_prompt",
    "translate_work",
    "why_watch",
]
