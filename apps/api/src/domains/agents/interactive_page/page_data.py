"""The data a page is built on (ADR-370): a dataset by its reference, or what the page carries.

A page that presents what a set of documents gives is built on a dataset
(``extract_documents_data_tool``): the host puts the data in the page, the writer is told
its form. This module decides, for one call, what that data is:

- a mode that writes nothing (``show``, ``code``) is built on nothing: the page shown
  already holds what it holds, and no dataset is read;
- a call that names a dataset takes its data, a revision included: « add last year's
  documents » extends the dataset, and the page follows;
- a revision that names none keeps the data its page carries. Asked later than a dataset
  is kept, the page is its own record;
- any other page is built on none.

The bound a page's data has is held here, before a writer is paid, with the figures: a
dataset is never shown in part (decision D-D, 2026-12-24).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from src.core.config import settings
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.dataset_reading import (
    ReadDataset,
    built_on,
    read_artefact_dataset,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.interactive_pages.data_slot import encoded, without_data
from src.domains.interactive_pages.schemas import PageMode, PageSource
from src.domains.interactive_pages.service import PageData
from src.domains.rag_spaces.datasets.material import read_artefact_data

#: The modes a writer works in: the only ones that put data in a page.
_WRITING_MODES: Final = frozenset({PageMode.CREATE, PageMode.REVISE})


@dataclass(frozen=True, slots=True)
class PageBuiltOn:
    """The data of one call.

    Attributes:
        data: What the host puts in the page, and what the writer is told of it.
        read: The same data as it was read: what the page's result says of it, all of it
            or the documents the page shows.
    """

    data: PageData
    read: ReadDataset


def _held_to_the_bound(read: ReadDataset) -> PageBuiltOn | UnifiedToolOutput:
    """The call's data, or the refusal of data a page cannot carry."""
    facts, bound = read.facts, settings.interactive_page_data_max_bytes
    if facts["data_bytes"] > bound:
        return UnifiedToolOutput.failure(
            message=(
                f"The data weighs {facts['data_bytes']} bytes ({facts['documents']} "
                f"document(s), {facts['records']} record(s)): a page carries at most "
                f"{bound} bytes of data. Build the page on fewer documents, transcribed "
                "into a dataset of their own. No page was produced."
            ),
            error_code=ToolErrorCode.CONSTRAINT_VIOLATION.value,
        )
    return PageBuiltOn(data=PageData(text=encoded(read.data), told=read.told()), read=read)


async def page_built_on(
    user_id: UUID, reference: str, mode: PageMode, base: PageSource | None
) -> PageBuiltOn | UnifiedToolOutput | None:
    """What a call's page is built on.

    Args:
        user_id: The account of the call.
        reference: The dataset the call names, empty for none.
        mode: What is asked.
        base: The existing page the mode works from, ``None`` for a new page.

    Returns:
        The data and what the result says of it; None for a page built on none; the
        failure to return as is when the dataset is not kept or weighs more than a page
        carries.
    """
    if mode not in _WRITING_MODES:
        return None
    if reference:
        read = await read_artefact_dataset(user_id, reference)
        return read if isinstance(read, UnifiedToolOutput) else _held_to_the_bound(read)
    if base is None:
        return None
    _, held = without_data(base.html)
    carried = read_artefact_data(held) if held is not None else None
    if carried is None:
        return None
    return _held_to_the_bound(
        ReadDataset(dataset=None, data=carried, facts=built_on(carried, None))
    )
