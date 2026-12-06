"""Why watch it, and a translation (lot H): one work, read on the server, asked once.

Neither answer holds anything of the person: the facts are the work's, the text its source's.
So each is kept for the INSTANCE, one per work (or text) and language, billed to the click
that made it and served to every other reader for nothing (families ``media:ai:why`` and
``media:ai:translation``, GLOBAL). An answer about a broadcast is kept until it ends; about a
film, ``MEDIA_AI_SHARED_TTL_SECONDS``.

« Why watch it » compiles what is said of a work, never its synopsis again (owner request
2026-12-05): a kept answer is served first; otherwise the specialised sites are researched
(``why_research``) and its makers' careers read on TMDB (``why_people``) before the model
writes, and what it wrote is held to its pages (``why_answer``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from src.core.constants import (
    MEDIA_AI_HELD_MIN_SECONDS,
    MEDIA_AI_SHARED_TTL_SECONDS,
    MEDIA_AI_TRANSLATION_PREFIX,
    MEDIA_AI_WHY_FORM,
    MEDIA_AI_WHY_PREFIX,
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_TRANSLATION_LLM_TYPE,
)
from src.core.i18n import get_language_name
from src.core.i18n_types import Language, iso_639_1_code
from src.core.prompt_store import read_prompt_file
from src.domains.media.ai.answers import TranslatedText, WorkWhy
from src.domains.media.ai.door import (
    Answered,
    Kept,
    MediaAIFeature,
    MediaAIRun,
    MediaAISection,
    NoUsableAnswer,
    media_ai_click,
)
from src.domains.media.ai.errors import MEDIA_AI_NOTHING_TO_TRANSLATE, refuse
from src.domains.media.ai.facts import digest
from src.domains.media.ai.llm import ask_media_slot
from src.domains.media.ai.schemas import TranslationAnswer, WhyAnswer, WorkRequest
from src.domains.media.ai.why_answer import admitted, render_why_prompt
from src.domains.media.ai.why_people import read_careers
from src.domains.media.ai.why_research import WhyResearch, research_work
from src.domains.media.ai.works import matched_film_people, read_work, work_section

TRANSLATE_PROMPT: Final = "media_translate"


def kept_for(ends_at: datetime | None, now: datetime) -> int:
    """How long an answer about a work is kept: until a broadcast ends, else the shared time."""
    if ends_at is None:
        return MEDIA_AI_SHARED_TTL_SECONDS
    left = int((ends_at - now).total_seconds())
    return min(MEDIA_AI_SHARED_TTL_SECONDS, max(MEDIA_AI_HELD_MIN_SECONDS, left))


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


def _noted(research: WhyResearch) -> tuple[tuple[MediaAISection, ...], tuple[MediaAISection, ...]]:
    """What the research consulted, and what of it could not be read, as the register names it."""
    opened: list[MediaAISection] = []
    failed: list[MediaAISection] = []
    if research.provider is not None and research.searched:
        opened.append(research.provider)
        if research.failed:
            failed.append(research.provider)
    if research.pages_asked:
        opened.append("page")
        if not research.pages_opened:
            failed.append("page")
    return tuple(opened), tuple(failed)


async def why_watch(
    reference: WorkRequest, *, user_id: UUID, language: Language, code: str, now: datetime
) -> Answered[WhyAnswer]:
    """Why a work may be worth the person's time, from what critics and references say of it.

    Args:
        reference: The work, as the page names it.
        user_id: The account that clicked: it pays when nothing was kept, and its search reads.
        language: The reader's language, canonical.
        code: The country the work is read for.
        now: The present.

    Returns:
        The brief, and what it cost now.
    """
    async with media_ai_click(MediaAIFeature.WHY) as click:
        section = work_section(reference)
        work = await click.read(
            read_work(reference, code=code, language=language, now=now), section
        )
        facts = "\n".join(work.lines)
        reference_key = reference.model_dump_json(exclude={"request_id"})
        kept = Kept(
            f"{MEDIA_AI_WHY_PREFIX}:{language}:{digest(MEDIA_AI_WHY_FORM, code, reference_key, facts)}",
            WhyAnswer,
            kept_for(work.ends_at, now),
        )
        held = await click.held(kept)
        if held is not None:
            return held
        research = await click.read(research_work(work.subject, owner=user_id, language=language))
        opened, failed = _noted(research)
        click.note(opened=opened, failed=failed, duration_ms=research.duration_ms)
        people = work.people
        if work.matched_film is not None:
            # A broadcast's film is read on TMDB for its makers, filed as TMDB's films: failed
            # only when TMDB did not answer (one row per section: a careers' miss is partial),
            # nothing filed when the instance's TMDB is off (it was never opened).
            people, read = await click.read(
                matched_film_people(work.matched_film, code=code, language=language)
            )
            if read != "off":
                click.note(opened=("film",), failed=("film",) if read == "failed" else ())
        # A film's or a series' careers are read from the TMDB section already filed.
        careers = (
            await click.read(read_careers(people, language=language, exclude=work.tmdb_work))
            if people
            else ()
        )
        prompt = render_why_prompt(facts, research, careers, language)

        async def brief(run: MediaAIRun) -> WhyAnswer:
            answer = await ask_media_slot(run, prompt, WorkWhy)
            try:
                return admitted(answer, research, careers)
            except ValueError as nothing:
                raise NoUsableAnswer from nothing

        return await click.ask(
            user_id=user_id,
            language=language,
            slot=MEDIA_CURATOR_LLM_TYPE,
            work=brief,
            kept=kept,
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
