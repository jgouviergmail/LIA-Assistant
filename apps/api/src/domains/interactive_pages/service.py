"""One page, written, checked and kept (ADR-370).

Pipeline: the writer of the ``interactive_page`` slot (structured output) when
a mode needs one, the checks of ``document.py``, then the attachments storage and
the document card, through the door generated documents use. Failures propagate
to the TOOL layer, which turns them into honest outputs: nothing here fakes a
success, and no card is queued for a page that does not exist on disk.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import (
    INTERACTIVE_PAGE_BYTES_PER_OUTPUT_TOKEN,
    INTERACTIVE_PAGE_LLM_TYPE,
)
from src.core.i18n import get_language_name
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.map_tile_providers import map_tile_providers
from src.core.prompt_layout import single_call_messages
from src.domains.document_generation.sanitize import sanitize_filename_stem
from src.domains.document_generation.service import StoredDocument, store_document
from src.domains.interactive_pages.data_slot import (
    DATA_ELEMENT,
    DATA_ELEMENT_ID,
    DATA_PLACEHOLDER,
    SHOWS_ELEMENT_ID,
    SHOWS_PART,
    with_data,
    without_data,
)
from src.domains.interactive_pages.document import (
    PageRefusal,
    clean_source,
    kept_bytes,
    page_file,
    refusal_of,
)
from src.domains.interactive_pages.page_run import run_page
from src.domains.interactive_pages.prompts import (
    load_page_data_prompt,
    load_page_lines,
    load_page_prompt,
)
from src.domains.interactive_pages.run_note import repair_note
from src.domains.interactive_pages.schemas import PageContent, PageMode, PageSource
from src.domains.interactive_pages.verdict import PageVerdict
from src.domains.rag_spaces.datasets.material import read_artefact_data
from src.domains.shared.artefact_fields import Entry
from src.infrastructure.llm.factory import get_llm
from src.infrastructure.llm.structured_output import (
    StructuredOutputTruncatedError,
    get_structured_output_with_retry,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_interactive_pages import (
    interactive_page_run_defects_total,
    interactive_page_runs_total,
)

logger = get_logger(__name__)

#: What the page is called on disk, and how the chat card names its format.
PAGE_FILE_EXTENSION: Final = "html"
PAGE_MIME_TYPE: Final = "text/html"
#: The stem of a page that names itself nothing a filesystem accepts.
_FALLBACK_STEM: Final = "page"
#: A mode that shows what exists has no writer to pay.
_VERBATIM_MODES: Final = frozenset({PageMode.SHOW, PageMode.CODE})


class PageSourceNotFoundError(Exception):
    """A mode that works from an existing page found none in this conversation."""


class PageOutputTruncatedError(Exception):
    """The writer was cut at the slot's output budget: a cut page never runs (ADR-275)."""

    def __init__(self, budget_tokens: int) -> None:
        super().__init__(f"page output cut at the slot budget of {budget_tokens} tokens")
        self.budget_tokens = budget_tokens


class PageRefusedError(Exception):
    """A page that would load and do nothing is said, never shown."""

    def __init__(self, refusal: PageRefusal) -> None:
        super().__init__(f"page refused: {refusal.value}")
        self.refusal = refusal


@dataclass(frozen=True, slots=True)
class PageData:
    """The data a page is built on, which the host holds.

    Attributes:
        text: What goes in the page's data element (``data_slot.encoded``).
        told: What the writer is told of it: its form, and all of it or a sample.
    """

    text: str
    told: str


@dataclass(frozen=True, slots=True)
class PageRequest:
    """One call, as the tool resolved it.

    Attributes:
        mode: What is asked.
        user_id: The account the file and the spend belong to.
        conversation_id: Stable business provenance of the stored file.
        delivery_runtime_id: Root runtime receiving the ephemeral card.
        instructions: What the page must do, or the change to make.
        source_data: Facts the page must use.
        base: The existing page the mode works from, ``None`` for a new page.
        requested_filename: Stem the person asked for; wins over the writer's.
        language: Backend-canonical language of the page's text.
        config: RunnableConfig carrying the run's callbacks, or ``None``.
        data: The data a written page is built on, ``None`` for a page that holds its
            own. The writer writes the page's data element; the host fills it.
    """

    mode: PageMode
    user_id: uuid.UUID
    conversation_id: str
    delivery_runtime_id: str | None
    instructions: str
    source_data: str
    base: PageSource | None
    requested_filename: str
    language: str
    config: RunnableConfig | None
    data: PageData | None = None


@dataclass(frozen=True, slots=True)
class ProducedPage:
    """A page that passed every check.

    Attributes:
        title: Its title, empty when it has none.
        source: The page as written.
        stored: Its file; ``None`` for a mode that files nothing.
        truncated_source: The writer read less of ``source_data`` than it was
            given: a cut is stated, never silent.
        run: What the run of the page shown established; ``None`` for a mode that writes
            nothing (a page shown as it exists was run when it was written).
        found_first: What the run of its first version found, when that version went
            back to its writer; ``None`` when no correction was asked.
        corrected: The page shown is the corrected one.
    """

    title: str
    source: str
    stored: StoredDocument | None
    truncated_source: bool = False
    run: PageVerdict | None = None
    found_first: PageVerdict | None = None
    corrected: bool = False


def _slot_budget_bytes() -> int:
    """What the writer's slot can produce, in bytes of page.

    Returns:
        The slot's ``max_tokens`` read through the measured ratio.
    """
    slot = get_llm_config_for_agent(settings, INTERACTIVE_PAGE_LLM_TYPE)
    return int(slot.max_tokens * INTERACTIVE_PAGE_BYTES_PER_OUTPUT_TOKEN)


def prompt_values(request: PageRequest) -> dict[str, str | int]:
    """Every placeholder of the page prompt, its ceiling included.

    What the checks ENFORCE, the prompt PUBLISHES (ADR-184): the writer reads the
    tighter of the setting and of what its own output budget can hold.

    Args:
        request: The call.

    Returns:
        The ``str.format`` mapping the prompt file expects.
    """
    ceiling = min(settings.interactive_page_max_bytes, _slot_budget_bytes())
    return {
        "language": get_language_name(request.language),
        "instructions": request.instructions,
        "source_data": request.source_data[: settings.document_generation_max_source_chars],
        "data": _data_section(request.data),
        "current_page": _current_page(request),
        "max_page_kb": ceiling // 1024,
        "map_tile_sources": map_tile_sources(),
    }


def _current_page(request: PageRequest) -> str:
    """The page a writer revises, as a writer wrote it.

    The data the host put in a page is taken out before a writer reads it: it is far too
    much to be copied back, and the host puts the call's data in the page the writer
    returns. A page whose data element holds what the call has no data for (a page somebody
    pasted, its own settings) is handed whole: taken out, it would be gone from the revision.

    Args:
        request: The call.

    Returns:
        The existing page, or an empty string for a new one.
    """
    if request.base is None:
        return ""
    if request.data is None:
        return request.base.html
    return without_data(request.base.html)[0]


def _data_section(data: PageData | None) -> str:
    """What the writer is told of the data its page is built on; nothing for a page with none.

    Args:
        data: The call's data.

    Returns:
        The section naming the element to write and what the data holds, or an empty string.
    """
    if data is None:
        return ""
    return load_page_data_prompt().format(
        element=DATA_ELEMENT,
        element_id=DATA_ELEMENT_ID,
        placeholder=DATA_PLACEHOLDER,
        shows_id=SHOWS_ELEMENT_ID,
        shows_part=SHOWS_PART,
        told=data.told,
    )


def map_tile_sources() -> str:
    """The map tile sources the writer may use, one per line.

    The list the frame's policy is built from (``document.page_frame``), read
    from the same setting: a source the writer is told about loads, and no other.

    Returns:
        One line per allowed source, or the line saying there is none.
    """
    lines = load_page_lines()
    providers = map_tile_providers(settings.interactive_page_map_providers)
    if not providers:
        return lines["map_no_source"]
    return "\n".join(
        lines["map_source"].format(
            label=provider.label,
            url_template=provider.url_template,
            min_zoom=provider.min_zoom,
            max_zoom=provider.max_zoom,
            credit=provider.credit,
        )
        for provider in providers
    )


async def _call_page_llm(request: PageRequest) -> PageContent:
    """Have the page written. Module-level seam, patched in unit tests.

    Args:
        request: The call. ``user_id`` is passed EXPLICITLY: the door resolves an
            owner from ``config.metadata``, which LangGraph never fills.

    Returns:
        The writer's page.

    Raises:
        StructuredOutputTruncatedError: The writer was cut at its budget.
    """
    rendered = load_page_prompt().format(**prompt_values(request))
    # The literal satisfies the LLMType Literal; the constant feeds the
    # str-typed config-helper lookup (same value, as for documents).
    llm = get_llm("interactive_page")
    provider = get_llm_config_for_agent(settings, INTERACTIVE_PAGE_LLM_TYPE).provider
    return await get_structured_output_with_retry(
        llm=llm,
        messages=single_call_messages(rendered),
        schema=PageContent,
        provider=provider,
        node_name=INTERACTIVE_PAGE_LLM_TYPE,
        config=request.config,
        user_id=request.user_id,
    )


async def _written_page(request: PageRequest) -> PageContent:
    """The page a mode works with: what exists, or what the writer returns.

    Args:
        request: The call.

    Returns:
        The page, its name included.

    Raises:
        PageSourceNotFoundError: The mode works from a page, and there is none.
        PageOutputTruncatedError: The writer was cut at its budget.
    """
    base = request.base
    if base is None and request.mode is not PageMode.CREATE:
        raise PageSourceNotFoundError
    if base is not None and request.mode in _VERBATIM_MODES:
        return PageContent(filename_stem=base.title, title=base.title, html=base.html)
    try:
        return await _call_page_llm(request)
    except StructuredOutputTruncatedError as exc:
        budget = get_llm_config_for_agent(settings, INTERACTIVE_PAGE_LLM_TYPE).max_tokens
        logger.warning(
            "interactive_page_output_truncated",
            user_id=str(request.user_id),
            budget_tokens=budget,
        )
        raise PageOutputTruncatedError(budget) from exc


def _composed(source: str, title: str, request: PageRequest) -> tuple[str, PageRefusal | None]:
    """The page as it will be shown, and why it cannot be shown when it cannot.

    The ceiling published to the writer weighs what the writer WROTE: the page without the
    data the host puts in it. The data has its own bound, the caller's, and the page as
    a whole the one of what a message keeps. CPU-bound on a page of a few hundred
    kilobytes: the caller runs it through ``asyncio.to_thread``.

    Args:
        source: The page as written, or as it exists for a mode that writes nothing.
        title: Its title.
        request: The call.

    Returns:
        The page with the call's data in its data element when the mode wrote it, and the
        refusal, ``None`` for a page that can be shown.
    """
    code, _ = without_data(source)
    refusal = refusal_of(code, max_bytes=settings.interactive_page_max_bytes)
    if refusal is not None:
        return source, refusal
    if request.data is not None and request.mode not in _VERBATIM_MODES:
        filled = with_data(source, request.data.text)
        if filled is None:
            return source, PageRefusal.NO_DATA_ELEMENT
        source = filled
    if kept_bytes(source, title) > settings.widget_persist_max_bytes:
        return source, PageRefusal.TOO_HEAVY
    return source, None


class PageOutcome(StrEnum):
    """What became of a written page once run before being shown. What the counter names."""

    #: Its first run found no fault.
    CLEAN = "clean"
    #: Found at fault, sent back to its writer once: the correction runs clean.
    CORRECTED = "corrected"
    #: The correction is kept, with lighter faults left.
    IMPROVED = "improved"
    #: The correction failed or did no better: the first version is shown, at fault.
    KEPT_FIRST = "kept_first"
    #: The check is switched off, or the browser was away: shown as written.
    NOT_RUN = "not_run"


@dataclass(frozen=True, slots=True)
class _Shown:
    """The page a call shows, once run.

    Attributes:
        written: What its writer returned.
        source: The page as it will be shown, its data in it.
        run: What its run established.
        found_first: What the run of its first version found, when that version went
            back to its writer.
        corrected: The page is the corrected one.
    """

    written: PageContent
    source: str
    run: PageVerdict
    found_first: PageVerdict | None = None
    corrected: bool = False

    @property
    def outcome(self) -> PageOutcome:
        """What became of the page."""
        if not self.run.ran:
            return PageOutcome.NOT_RUN
        if self.found_first is None:
            return PageOutcome.CLEAN
        if not self.corrected:
            return PageOutcome.KEPT_FIRST
        return PageOutcome.IMPROVED if self.run.defects else PageOutcome.CORRECTED


def _held_data(data: PageData | None) -> Sequence[Entry] | None:
    """The data a page is held to show: a dataset's entries, None for anything else.

    A page may keep its own things in its data element (a page somebody pasted): what is
    no dataset holds the page to nothing but working.
    """
    return read_artefact_data(data.text) if data is not None else None


async def _corrected(
    request: PageRequest, written: PageContent, source: str, found: PageVerdict
) -> tuple[PageContent, str] | None:
    """The page its writer corrects from what a run found.

    The writer reads the same request, the page it wrote (without the data the host put in
    it) and the facts of the run. Whatever goes wrong with the correction leaves the first
    page standing: a page is never lost to the attempt to better it.

    Args:
        request: The call.
        written: What the writer first returned.
        source: The page as run.
        found: What its run found.

    Returns:
        What the writer returned and the page as it would be shown; None when the
        correction gave nothing that can be shown.
    """
    again = replace(
        request,
        mode=PageMode.REVISE,
        base=PageSource(html=source, title=written.title),
        instructions=f"{request.instructions}\n\n{repair_note(found)}",
    )
    try:
        rewritten = await _call_page_llm(again)
    except Exception as error:
        logger.warning(
            "interactive_page_correction_failed",
            user_id=str(request.user_id),
            error_type=type(error).__name__,
        )
        return None
    corrected, refusal = await asyncio.to_thread(
        _composed, clean_source(rewritten.html), rewritten.title, again
    )
    if refusal is not None:
        logger.warning(
            "interactive_page_correction_refused",
            user_id=str(request.user_id),
            refusal=refusal.value,
        )
        return None
    return rewritten, corrected


async def _run_and_corrected(request: PageRequest, written: PageContent, source: str) -> _Shown:
    """Run a written page; found at fault, send it back to its writer ONCE, keep the better.

    Args:
        request: The call.
        written: What the writer returned.
        source: The page as it would be shown.

    Returns:
        The page to show with what its run established: the first, or its correction when
        its own run finds it strictly better.
    """
    data = await asyncio.to_thread(_held_data, request.data)
    first = await run_page(source, data)
    shown = _Shown(written, source, first)
    if first.needs_repair:
        shown = replace(shown, found_first=first)
        again = await _corrected(request, written, source, first)
        if again is not None:
            rewritten, corrected = again
            second = await run_page(corrected, data)
            if second.better_than(first):
                shown = _Shown(rewritten, corrected, second, found_first=first, corrected=True)
    interactive_page_runs_total.labels(outcome=shown.outcome.value).inc()
    for defect in first.defects:
        interactive_page_run_defects_total.labels(defect=defect.value).inc()
    logger.info(
        "interactive_page_run",
        user_id=str(request.user_id),
        outcome=shown.outcome.value,
        ran=shown.run.ran,
        defects=[defect.value for defect in shown.run.defects],
        first_defects=[defect.value for defect in first.defects],
        corrected=shown.corrected,
        seconds=round(first.seconds, 2),
    )
    return shown


async def produce_page(request: PageRequest) -> ProducedPage:
    """Write or fetch one page, check it, run it, and file it when the mode keeps one.

    Args:
        request: The call.

    Returns:
        The page and its file.

    Raises:
        PageSourceNotFoundError: The mode works from a page, and there is none.
        PageOutputTruncatedError: The writer was cut at its budget.
        PageRefusedError: The page could not work.
        Exception: Model and storage failures propagate: the TOOL layer turns
            them into honest outputs.
    """
    written = await _written_page(request)
    source, refusal = await asyncio.to_thread(
        _composed, clean_source(written.html), written.title, request
    )
    if refusal is not None:
        logger.warning(
            "interactive_page_refused",
            user_id=str(request.user_id),
            refusal=refusal.value,
            mode=request.mode.value,
        )
        raise PageRefusedError(refusal)
    if request.mode is PageMode.CODE:
        return ProducedPage(title=written.title, source=source, stored=None)
    shown: _Shown | None = None
    if request.mode not in _VERBATIM_MODES:
        shown = await _run_and_corrected(request, written, source)
        written, source = shown.written, shown.source
    truncated = (
        request.mode not in _VERBATIM_MODES
        and len(request.source_data) > settings.document_generation_max_source_chars
    )

    stem = sanitize_filename_stem(
        request.requested_filename or written.filename_stem, fallback=_FALLBACK_STEM
    )
    stored = await store_document(
        user_id=request.user_id,
        conversation_id=request.conversation_id,
        delivery_runtime_id=request.delivery_runtime_id,
        data=page_file(source),
        stem=stem,
        extension=PAGE_FILE_EXTENSION,
        mime_type=PAGE_MIME_TYPE,
    )
    return ProducedPage(
        title=written.title,
        source=source,
        stored=stored,
        truncated_source=truncated,
        run=shown.run if shown is not None else None,
        found_first=shown.found_first if shown is not None else None,
        corrected=shown is not None and shown.corrected,
    )
