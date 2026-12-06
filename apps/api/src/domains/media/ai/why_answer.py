"""« Why watch it »: what the model is handed, and what of its answer is admitted (2026-12-05).

The model is handed the catalogue's facts on the work, TMDB's facts on its makers and the pages
of specialised sites the research kept (``why_research``), each numbered. What it writes is held
by the CODE, never trusted: a point that names no page handed to it, or whose quotation the
page does not hold (``core/quote_location``, typography alone forgiven), is set aside and
counted; every text is cut on a word to its stated bound; a career written with nothing on
the makers is dropped. The sources shown are the pages kept points cite, numbered again from 1.
The makers' other works come from TMDB's facts, never from the model's words.
"""

from __future__ import annotations

from collections.abc import Sequence

import structlog

from src.core.constants import (
    MEDIA_AI_WHY_CAREER_CHARS,
    MEDIA_AI_WHY_PITCH_CHARS,
    MEDIA_AI_WHY_POINT_CHARS,
    MEDIA_AI_WHY_POINTS_MAX,
    MEDIA_AI_WHY_QUOTE_CHARS,
    MEDIA_AI_WHY_TIP_CHARS,
    MEDIA_AI_WHY_TIPS_MAX,
)
from src.core.i18n import get_language_name
from src.core.prompt_store import read_prompt_file
from src.core.quote_location import locate_quote
from src.core.text_clip import clip_on_word
from src.domains.media.ai.answers import CitedLine, WorkWhy
from src.domains.media.ai.schemas import WhyAnswer, WhyCareer, WhyCited, WhySource
from src.domains.media.ai.why_people import Career, CareerWork
from src.domains.media.ai.why_research import WhyPage, WhyResearch

logger = structlog.get_logger(__name__)

WHY_PROMPT = "media_why"
#: What the model is told when a block holds nothing.
_NONE = "(none)"
#: The research's outcome, as the model is told it (technical English: only the model reads it).
_RESEARCH_SAID = {
    "used": "used, {pages} page(s) of specialised sites",
    "empty": "made, but no page of a specialised site was found",
    "unavailable": "could not be made: write from the catalogue's facts alone",
    "disabled": "not offered here: write from the catalogue's facts alone",
}


def _words(text: str) -> str:
    """A text as one line of plain words."""
    return " ".join(text.split())


def _work_label(work: CareerWork) -> str:
    """One of a maker's works, as the model reads it."""
    details = [str(work.year) if work.year else None, "series" if work.kind == "tv" else "film"]
    if work.rating is not None and work.votes:
        details.append(f"rated {work.rating:.1f}/10 by {work.votes} TMDB users")
    if work.role == "creator":
        details.append("created")
    return f"{work.title} ({', '.join(part for part in details if part)})"


def careers_block(careers: Sequence[Career]) -> str:
    """What TMDB says of the work's makers, for the model.

    Args:
        careers: The careers read.

    Returns:
        One paragraph per maker, or ``(none)``.
    """
    if not careers:
        return _NONE
    paragraphs: list[str] = []
    for career in careers:
        role = "Director" if career.role == "director" else "Creator"
        born = ", ".join(part for part in (career.born, career.birthplace) if part)
        lines = [
            f"{role}: {career.name}"
            + (f" (born {born})" if born else "")
            + f"; {career.works_total} other work(s) on TMDB"
        ]
        if career.biography:
            lines.append(f"Biography: {_words(career.biography)}")
        if career.works:
            lines.append(
                "Most noted other works, the latest first: "
                + "; ".join(_work_label(work) for work in career.works)
            )
        paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs)


def pages_block(pages: Sequence[WhyPage]) -> str:
    """The specialised sites' pages, numbered, for the model.

    Args:
        pages: The pages the research kept.

    Returns:
        One block per page, or ``(none)``.
    """
    if not pages:
        return _NONE
    return "\n\n".join(
        f"[page {page.number}] {page.site.name} ({page.site.kind.value}), "
        f"searched for: {page.angle}, read={page.read}\n"
        f"Title: {page.title}\nWords: {page.text}"
        for page in pages
    )


def research_said(research: WhyResearch) -> str:
    """The research's outcome, as the model is told it."""
    return _RESEARCH_SAID[research.status].format(pages=len(research.pages))


def render_why_prompt(
    facts: str, research: WhyResearch, careers: Sequence[Career], language: str
) -> str:
    """The brief's prompt, its bounds and its data filled.

    Args:
        facts: The catalogue's facts on the work.
        research: What the specialised sites say of it.
        careers: What TMDB says of its makers.
        language: The reader's language.

    Returns:
        The rendered prompt.
    """
    return read_prompt_file(WHY_PROMPT).format(
        why_pitch_chars=MEDIA_AI_WHY_PITCH_CHARS,
        why_points_max=MEDIA_AI_WHY_POINTS_MAX,
        why_point_chars=MEDIA_AI_WHY_POINT_CHARS,
        why_quote_chars=MEDIA_AI_WHY_QUOTE_CHARS,
        why_career_chars=MEDIA_AI_WHY_CAREER_CHARS,
        why_tips_max=MEDIA_AI_WHY_TIPS_MAX,
        why_tip_chars=MEDIA_AI_WHY_TIP_CHARS,
        language_name=get_language_name(language),
        facts=facts,
        why_careers=careers_block(careers),
        why_research=research_said(research),
        why_pages=pages_block(research.pages),
    )


def _cited(
    lines: Sequence[CitedLine], pages: dict[int, WhyPage]
) -> tuple[list[tuple[WhyPage, str, str]], int]:
    """The points held to their pages: a page handed to the model, its own words found.

    Returns:
        The points kept (their page, text and the page's own quoted words), and how many were
        set aside.
    """
    kept: list[tuple[WhyPage, str, str]] = []
    dropped = 0
    for line in lines:
        page = pages.get(line.page)
        text = _words(line.text)
        quote = locate_quote(page.text, line.quote.strip()) if page and line.quote.strip() else None
        if page is None or not text or quote is None:
            dropped += 1
            continue
        if len(kept) < MEDIA_AI_WHY_POINTS_MAX:
            kept.append(
                (
                    page,
                    clip_on_word(text, MEDIA_AI_WHY_POINT_CHARS),
                    clip_on_word(quote, MEDIA_AI_WHY_QUOTE_CHARS),
                )
            )
    return kept, dropped


def _sources(cited: Sequence[tuple[WhyPage, str, str]]) -> dict[int, WhySource]:
    """The cited pages, by their number to the model, numbered again from 1 in their order."""
    numbers = sorted({page.number for page, _, _ in cited})
    pages = {page.number: page for page, _, _ in cited}
    return {
        number: WhySource(
            number=shown,
            site=pages[number].site.name,
            kind=pages[number].site.kind.value,
            url=pages[number].url,
            title=pages[number].title,
            read=pages[number].read,
        )
        for shown, number in enumerate(numbers, start=1)
    }


def admitted(answer: WorkWhy, research: WhyResearch, careers: Sequence[Career]) -> WhyAnswer:
    """What of the model's answer the page shows.

    Args:
        answer: The model's answer.
        research: The pages it was handed.
        careers: The makers' facts it was handed.

    Returns:
        The answer held to its pages and bounds.

    Raises:
        ValueError: The answer holds no pitch: nothing usable was written.
    """
    pitch = _words(answer.pitch)
    if not pitch:
        raise ValueError("media_why_no_pitch")
    pages = {page.number: page for page in research.pages}
    reception, dropped_reception = _cited(answer.reception, pages)
    anecdotes, dropped_anecdotes = _cited(answer.anecdotes, pages)
    if dropped_reception or dropped_anecdotes:
        # Counts only: a point's words may quote a page (ADR-317).
        logger.info(
            "media_why_points_set_aside",
            reception=dropped_reception,
            anecdotes=dropped_anecdotes,
        )
    sources = _sources([*reception, *anecdotes])
    # A career needs facts on the makers: TMDB's, or a page searched for them.
    told = bool(careers) or any(page.angle == "director" for page in research.pages)
    career = clip_on_word(_words(answer.career), MEDIA_AI_WHY_CAREER_CHARS) if told else ""
    tips = [clip_on_word(_words(tip), MEDIA_AI_WHY_TIP_CHARS) for tip in answer.tips if tip.strip()]
    return WhyAnswer(
        brief=clip_on_word(pitch, MEDIA_AI_WHY_PITCH_CHARS),
        reception=[
            WhyCited(text=text, page=sources[page.number].number, quote=quote)
            for page, text, quote in reception
        ],
        anecdotes=[
            WhyCited(text=text, page=sources[page.number].number, quote=quote)
            for page, text, quote in anecdotes
        ],
        career=career,
        careers=[
            WhyCareer(
                tmdb_id=career_read.tmdb_id,
                name=career_read.name,
                role=career_read.role,
                works=list(career_read.works),
                works_total=career_read.works_total,
            )
            for career_read in careers
        ],
        tips=tips[:MEDIA_AI_WHY_TIPS_MAX],
        sources=sorted(sources.values(), key=lambda source: source.number),
        research=research.status,
    )


__all__ = [
    "WHY_PROMPT",
    "admitted",
    "careers_block",
    "pages_block",
    "render_why_prompt",
    "research_said",
]
