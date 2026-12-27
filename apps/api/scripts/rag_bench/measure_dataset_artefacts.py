"""Is an artefact built on a dataset built on ALL of it?

A MEASUREMENT, never a gate: real calls of the ``document_extraction``, ``interactive_page``
and ``document_generation`` slots of the instance it runs on, under the ceilings of the
PROOF account alone (``scripts/proof_account.py``). No turn is open, so the spend is filed
in no register of LIA: it does not show in its cost screens. Nothing is written: the
fictional corpus (``whole_documents_corpus``) is read from memory, no file is stored and no
card is queued.

For each request of the bench, on the documents it is about:

1. the documents are transcribed into a dataset (``rag_spaces/datasets``), as the tool does;
2. a PAGE is written on it by the page writer, told the form of the data, and the host
   puts the data in it (``interactive_pages``). The page is judged as written: does it carry
   the data, does its script read the data element, how many of the data's own figures its
   CODE writes (a writer that copies instead of reading), how much its code weighs;
3. a DOCUMENT of each format asked is written on it by the document writer, which patterns
   its tables; the rows are written from the data and the document is rendered. It is
   judged on what its tables took: how many of the records and remarks, which fields the
   data does not have, and how long the rendering of that many rows takes.

What a page SHOWS once it runs is another measurement (the page is run in a browser).

Run inside the dev API container::

    python -m scripts.rag_bench.measure_dataset_artefacts --out /app/.tmp/whole-documents/art.json
    python -m scripts.rag_bench.measure_dataset_artefacts --requests sheets --formats xlsx,pdf ...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Final
from uuid import UUID

from scripts.agents.measure_answer_media import _runtime
from scripts.proof_account import proof_user
from scripts.rag_bench.whole_documents_corpus import (
    REQUESTS,
    BenchRequest,
    FictionalDocument,
    corpus,
    documents_of,
)
from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.agents.interactive_page.page_data import PageBuiltOn, page_built_on
from src.domains.agents.tools.dataset_reading import carried_bytes, writer_told
from src.domains.document_generation import service as document_service
from src.domains.document_generation.context import build_render_context
from src.domains.document_generation.dataset_tables import TablesFilled, with_dataset_rows
from src.domains.document_generation.normalize import normalize_content
from src.domains.document_generation.renderers import render_document
from src.domains.document_generation.schemas import DocumentType, TableSheet
from src.domains.document_generation.tables import infer_column_types
from src.domains.interactive_pages import service as page_service
from src.domains.interactive_pages.data_slot import (
    DATA_ELEMENT_ID,
    declared,
    encoded,
    without_data,
)
from src.domains.interactive_pages.document import clean_source
from src.domains.interactive_pages.schemas import PageMode, PageSource
from src.domains.rag_spaces.datasets.dataset import Dataset, document_data
from src.domains.rag_spaces.datasets.material import artefact_data
from src.domains.rag_spaces.datasets.record_type import RecordType
from src.domains.rag_spaces.datasets.store import new_reference
from src.domains.rag_spaces.datasets.transcription import (
    Source,
    decide_record_type,
    transcribe_documents,
)
from src.domains.shared.artefact_fields import RECORDS, REMARKS
from src.infrastructure.database.session import get_db_context

DEFAULT_REQUESTS: Final = ("sheets", "invoices", "statements")
DEFAULT_FORMATS: Final = ("xlsx", "pdf")
#: The slots a run pays, in the order it calls them.
SLOTS: Final = ("document_extraction", "interactive_page", "document_generation")
#: A figure a document writes with decimals: what a writer copying the data would type.
_FIGURE: Final = re.compile(r"(?<![0-9A-Za-z])\d+[.,]\d+(?![0-9A-Za-z])")
_LANGUAGE: Final = "fr"
#: What a person asks of a page it already has, a turn later.
_REVISION: Final = "passe la page sur un fond sombre, sans rien changer d'autre"


def _figures(data: Sequence[Mapping[str, Any]]) -> set[str]:
    """The distinct decimal figures the records of the data write."""
    return {
        figure
        for entry in data
        for record in entry["records"]
        for value in record.values()
        for figure in _FIGURE.findall(str(value))
    }


def judge_page(source: str, data: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What a page built on a dataset is, as written.

    Args:
        source: The page, its data in its data element when it has one.
        data: What it was to be built on.

    Returns:
        Whether it carries the data, whether its script reads the data element, how many
        of the data's decimal figures its CODE writes, and what its code weighs.
    """
    code, held = without_data(source)
    figures = _figures(data)
    # The element names its id once; a script that reads it names it once more.
    reads = code.count(DATA_ELEMENT_ID) >= 2
    return {
        "carries_the_data": held is not None and json.loads(held) == list(data),
        "reads_the_element": reads,
        "figures": len(figures),
        "figures_copied": sum(1 for figure in figures if figure in code),
        "code_bytes": len(code.encode("utf-8")),
    }


def judge_tables(tables: TablesFilled, data: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What the tables of a document took from the dataset it was built on.

    Args:
        tables: What became of the document's patterns.
        data: What it was to be built on.

    Returns:
        The records and remarks the data holds, those a table shows, how many patterns
        the writer wrote and the fields they named that the data does not have.
    """
    shown = tables.shown
    return {
        "records": sum(len(entry["records"]) for entry in data),
        "records_in_tables": shown.get(RECORDS, 0),
        "remarks": sum(len(entry["remarks"]) for entry in data),
        "remarks_in_tables": shown.get(REMARKS, 0),
        "patterns": len(tables.tables),
        "unknown_fields": sorted({name for table in tables.tables for name in table.unknown}),
    }


def _slots() -> dict[str, dict[str, Any]]:
    """The slots the measurement ran on: a measurement is read with its configuration."""
    described: dict[str, dict[str, Any]] = {}
    for name in SLOTS:
        config = get_llm_config_for_agent(settings, name)
        described[name] = {
            "provider": config.provider,
            "model": config.model,
            "reasoning": getattr(config.reasoning_effort, "level", None),
            "max_tokens": config.max_tokens,
            "timeout_seconds": config.timeout_seconds,
        }
    return described


async def _dataset(
    request: BenchRequest, documents: Sequence[FictionalDocument], user_id: UUID
) -> tuple[Dataset, dict[str, Any]]:
    """The dataset of a request, transcribed as the tool transcribes it."""
    sources = [
        Source(document.key, document.filename, document.space, document.text)
        for document in documents
    ]
    started = perf_counter()
    record_type = await decide_record_type(
        request.words, [source.text for source in sources], user_id=user_id, config=None
    )
    results = await transcribe_documents(
        sources, record_type, request.words, user_id=user_id, config=None
    )
    dataset = Dataset(
        reference=new_reference(), purpose=request.words, record_type=record_type
    ).with_documents([document_data(result) for result in results if result.left is None])
    return dataset, {
        "documents": len(dataset.documents),
        "left": sum(1 for result in results if result.left is not None),
        "records": dataset.record_count,
        "remarks": dataset.remark_count,
        "unresolved": sum(len(document.unresolved) for document in dataset.documents),
        "seconds": round(perf_counter() - started, 1),
    }


async def _page(
    request: BenchRequest,
    record_type: RecordType,
    data: Sequence[Mapping[str, Any]],
    user_id: UUID,
    *,
    revise: bool,
) -> dict[str, Any]:
    """One page written on the dataset by the page writer, judged as written."""
    asked = page_service.PageRequest(
        mode=PageMode.CREATE,
        user_id=user_id,
        conversation_id="",
        delivery_runtime_id=None,
        instructions=request.words,
        source_data="",
        base=None,
        requested_filename="",
        language=_LANGUAGE,
        config=None,
        data=page_service.PageData(text=encoded(data), told=writer_told(record_type, data)),
    )
    started = perf_counter()
    try:
        written = await page_service._call_page_llm(asked)
    except Exception as failure:  # noqa: BLE001 — a measurement names what stopped it
        return {"failure": type(failure).__name__, "seconds": round(perf_counter() - started, 1)}
    seconds = round(perf_counter() - started, 1)
    source, refusal = await asyncio.to_thread(
        page_service._composed, clean_source(written.html), written.title, asked
    )
    run: dict[str, Any] | None = None
    if refusal is None:
        # The product's own path from here: the page is run, and goes back to its writer
        # once when the run finds it at fault.
        started = perf_counter()
        shown = await page_service._run_and_corrected(asked, written, source)
        source, written = shown.source, shown.written
        run = {
            **shown.run.facts(),
            "run_seconds": round(shown.run.seconds, 2),
            "declared": declared(source),
            "corrected": shown.corrected,
            "first_defects": (
                [defect.value for defect in shown.found_first.defects]
                if shown.found_first is not None
                else None
            ),
            "first_run_seconds": (
                round(shown.found_first.seconds, 2) if shown.found_first is not None else None
            ),
            "run_and_correction_seconds": round(perf_counter() - started, 1),
        }
    row = {
        "seconds": seconds,
        "refusal": refusal.value if refusal else None,
        "page_bytes": len(source.encode("utf-8")),
        "run": run,
        **judge_page(source, data),
    }
    if revise and refusal is None:
        row["revision"] = await _revision(source, written.title, data, user_id)
    return row


async def _revision(
    source: str, title: str, data: Sequence[Mapping[str, Any]], user_id: UUID
) -> dict[str, Any]:
    """A page revised with no dataset named: the data is read back from the page itself.

    What a later turn does, an hour after the dataset is gone: the product's own decision
    (``page_built_on``) finds the data in the page, the writer reads the page WITHOUT it,
    and the host puts it back.
    """
    base = PageSource(html=source, title=title)
    built = await page_built_on(user_id, "", PageMode.REVISE, base)
    if not isinstance(built, PageBuiltOn):
        return {"failure": "no data was read back from the page"}
    asked = page_service.PageRequest(
        mode=PageMode.REVISE,
        user_id=user_id,
        conversation_id="",
        delivery_runtime_id=None,
        instructions=_REVISION,
        source_data="",
        base=base,
        requested_filename="",
        language=_LANGUAGE,
        config=None,
        data=built.data,
    )
    started = perf_counter()
    try:
        written = await page_service._call_page_llm(asked)
    except Exception as failure:  # noqa: BLE001 — a measurement names what stopped it
        return {"failure": type(failure).__name__, "seconds": round(perf_counter() - started, 1)}
    seconds = round(perf_counter() - started, 1)
    revised, refusal = await asyncio.to_thread(
        page_service._composed, clean_source(written.html), written.title, asked
    )
    return {
        "seconds": seconds,
        "refusal": refusal.value if refusal else None,
        "page_chars": len(source),
        "writer_read_chars": len(str(page_service.prompt_values(asked)["current_page"])),
        "code_changed": without_data(revised)[0] != without_data(source)[0],
        **judge_page(revised, data),
    }


async def _document(
    request: BenchRequest,
    record_type: RecordType,
    data: Sequence[Mapping[str, Any]],
    doc_type: DocumentType,
    user_id: UUID,
) -> dict[str, Any]:
    """One document written on the dataset by the document writer, its rows written, rendered."""
    started = perf_counter()
    try:
        content = await document_service._call_document_llm(
            doc_type=doc_type,
            instructions=request.words,
            source_data="",
            language=_LANGUAGE,
            config=None,
            user_id=user_id,
            data_told=writer_told(record_type, data),
        )
    except Exception as failure:  # noqa: BLE001 — a measurement names what stopped it
        return {"failure": type(failure).__name__, "seconds": round(perf_counter() - started, 1)}
    written = round(perf_counter() - started, 1)
    filled, tables = with_dataset_rows(content, data)
    context = build_render_context(
        language=_LANGUAGE,
        timezone=DEFAULT_USER_DISPLAY_TIMEZONE,
        generated_at=datetime.now(UTC),
    )
    started = perf_counter()
    rendered = await asyncio.to_thread(
        render_document, doc_type, normalize_content(filled, context), context
    )
    return {
        "seconds": written,
        "render_seconds": round(perf_counter() - started, 2),
        "file_bytes": len(rendered),
        **judge_tables(tables, data),
        "tables": [_table_row(table) for table in _tables_of(filled)],
    }


def _tables_of(content: Any) -> list[TableSheet]:
    """Every table a document holds, wherever its family keeps them."""
    held = getattr(content, "sheets", None)
    if held is not None:
        return list(held)
    holders = getattr(content, "blocks", None) or getattr(content, "slides", [])
    return [holder.table for holder in holders if holder.table is not None]


def _table_row(table: TableSheet) -> dict[str, Any]:
    """One table of a written document: its columns, and which read as numbers."""
    types = infer_column_types(table.headers, table.rows)
    return {
        "name": table.name,
        "headers": table.headers,
        "rows": len(table.rows),
        "numeric": [
            header for header, kind in zip(table.headers, types, strict=False) if kind.numeric
        ],
        "summary": table.summary is not None,
        "chart": table.chart is not None,
    }


async def _play(
    request: BenchRequest,
    documents: Sequence[FictionalDocument],
    formats: Sequence[DocumentType],
    user_id: UUID,
    *,
    revise: bool,
) -> dict[str, Any]:
    """One request: its dataset, the page and the documents written on it."""
    dataset, transcribed = await _dataset(request, documents, user_id)
    data = artefact_data(dataset)
    row: dict[str, Any] = {
        "request": request.key,
        "dataset": {**transcribed, "data_bytes": carried_bytes(data) if data else 0},
    }
    if not data:
        return row
    row["page"] = await _page(request, dataset.record_type, data, user_id, revise=revise)
    row["documents"] = {
        doc_type.value: await _document(request, dataset.record_type, data, doc_type, user_id)
        for doc_type in formats
    }
    return row


def _line(row: Mapping[str, Any]) -> str:
    """One request, in one line of counts."""
    dataset, page = row["dataset"], row.get("page", {})
    documents = " ".join(
        f"{name}: {told.get('records_in_tables')}/{told.get('records')} records "
        f"{told.get('remarks_in_tables')}/{told.get('remarks')} remarks "
        f"unknown {told.get('unknown_fields')} {told.get('seconds')}s"
        f"+{told.get('render_seconds')}s {told.get('failure', '')}"
        for name, told in row.get("documents", {}).items()
    )
    return (
        f"{row['request']:<12} data {dataset['documents']} docs {dataset['records']} records "
        f"{dataset['data_bytes']}b {dataset['seconds']}s | page: refusal {page.get('refusal')} "
        f"carries {page.get('carries_the_data')} reads {page.get('reads_the_element')} "
        f"copied {page.get('figures_copied')}/{page.get('figures')} "
        f"code {page.get('code_bytes')}b {page.get('seconds')}s {page.get('failure', '')}"
        f"{_run_said(page.get('run'))}{_revision_said(page.get('revision'))} | {documents}"
    )


def _run_said(run: Mapping[str, Any] | None) -> str:
    """What the run of a page established, in a few counts; nothing for a page not run."""
    if run is None:
        return ""
    if not run.get("ran"):
        return f" | run: NOT RUN ({run.get('why_not')})"
    return (
        f" | run: {run.get('run_seconds')}s defects {run.get('defects')} "
        f"declared {run.get('declared')!r} shows {run.get('shows')} "
        f"values {run.get('values_shown')}/{run.get('values')} "
        f"whole {run.get('documents_whole')} in part {run.get('documents_in_part')} "
        f"absent {run.get('documents_absent')}/{run.get('documents')} "
        f"controls {run.get('controls')} pressed {run.get('pressed')} "
        f"settled {run.get('settled')} | first {run.get('first_defects')} "
        f"({run.get('first_run_seconds')}s) corrected {run.get('corrected')} "
        f"in {run.get('run_and_correction_seconds')}s"
    )


def _revision_said(revised: Mapping[str, Any] | None) -> str:
    """What became of a page's revision, in a few counts; nothing when none was played."""
    if revised is None:
        return ""
    return (
        f" | revised: refusal {revised.get('refusal')} carries {revised.get('carries_the_data')} "
        f"changed {revised.get('code_changed')} writer read {revised.get('writer_read_chars')}"
        f"/{revised.get('page_chars')} chars {revised.get('seconds')}s "
        f"{revised.get('failure', '')}"
    )


async def main(
    out: Path,
    requests: Sequence[str],
    formats: Sequence[DocumentType],
    *,
    limit: int | None,
    revise: bool = False,
) -> None:
    """Play each request's artefacts, judge them, write the rows and print one line each.

    Args:
        out: Where the rows are written.
        requests: The request keys played.
        formats: The document formats written on each dataset.
        limit: At most this many documents of each request; None for all.
        revise: Whether each page is then revised with no dataset named, its data read
            back from the page itself.
    """
    documents = corpus()
    rows: list[dict[str, Any]] = []
    async with _runtime():
        async with get_db_context() as db:
            user_id = (await proof_user(db)).id
        slots = _slots()
        print(f"slots: {slots}", flush=True)
        try:
            for key in requests:
                about = documents_of(REQUESTS[key], documents)[:limit]
                row = await _play(REQUESTS[key], about, formats, user_id, revise=revise)
                rows.append(row)
                print(_line(row), flush=True)
        finally:
            await asyncio.to_thread(
                out.write_text,
                json.dumps({"slots": slots, "requests": rows}, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
    print(f"written: {out} ({len(rows)} requests)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Where to write the rows.")
    parser.add_argument(
        "--requests", default=",".join(DEFAULT_REQUESTS), help="Comma-separated request keys."
    )
    parser.add_argument(
        "--formats", default=",".join(DEFAULT_FORMATS), help="Comma-separated document formats."
    )
    parser.add_argument("--limit", type=int, help="At most this many documents per request.")
    parser.add_argument(
        "--revise",
        action="store_true",
        help="Revise each page with no dataset named: its data is read back from the page.",
    )
    args = parser.parse_args()
    asked = [key for key in args.requests.split(",") if key]
    unknown = [key for key in asked if key not in REQUESTS]
    if unknown or not asked:
        raise SystemExit(f"unknown requests: {unknown}; known: {sorted(REQUESTS)}")
    wanted = [DocumentType(name) for name in args.formats.split(",") if name and name != "none"]
    asyncio.run(main(args.out, asked, wanted, limit=args.limit, revise=args.revise))
