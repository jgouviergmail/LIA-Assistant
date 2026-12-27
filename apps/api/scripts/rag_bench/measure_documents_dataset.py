"""Is a set of documents transcribed WHOLE into records, and does the check say so?

A MEASUREMENT, never a gate: real calls of the ``document_extraction`` slot of the instance
it runs on, under the ceilings of the PROOF account alone (``scripts/proof_account.py``).
No turn is open, so the spend is filed in no register of LIA: it does not show in its cost
screens. Nothing is written: the fictional corpus (``whole_documents_corpus``) is read from
memory and handed to the service as the texts of documents.

For each request of the bench, on the documents it is about: ONE record type is decided
from the request's own words, each document is transcribed into it and held to its text
(``rag_spaces/datasets``), then the transcription is judged against what the corpus KNOWS
the document holds — every record with every value as the document writes it, every
remark whole. The two verdicts are printed side by side: what the transcription holds
(the bench's knowledge), and what the check said of it (the product's own, which has no
such knowledge): a check that says « whole » of a transcription short of a record is the
defect this bench exists to find.

Every call is timed with the size of what it read: how long a full window takes is what
bounds the window (a call that outlasts its slot's time is lost).

Run inside the dev API container::

    python -m scripts.rag_bench.measure_documents_dataset --out /app/.tmp/whole-documents/ds.json
    python -m scripts.rag_bench.measure_documents_dataset --requests statements --window 12000 ...
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Final
from unittest.mock import patch
from uuid import UUID

from scripts.agents.measure_answer_media import _runtime
from scripts.proof_account import proof_user
from scripts.rag_bench.whole_documents_corpus import (
    REQUESTS,
    BenchRequest,
    FictionalDocument,
    corpus,
    documents_of,
    flat,
    statement,
)
from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.rag_spaces.datasets import transcription
from src.domains.rag_spaces.datasets.dataset import DocumentData, document_data
from src.domains.rag_spaces.datasets.transcription import (
    LLM_TYPE,
    Source,
    Transcription,
    decide_record_type,
    transcribe_documents,
    window_chars,
)
from src.domains.rag_spaces.datasets.windows import wrapped_lines
from src.infrastructure.database import get_db_context

#: The requests played when none is named: every family, and one that names ONE subject
#: (a transcription narrowed to it would lose the other records).
DEFAULT_REQUESTS: Final = (
    "sheets",
    "one_discipline",
    "invoices",
    "minutes",
    "statements",
    "compare",
)
#: The shortest text a transcribed value may hold as a PART of itself (two cells merged
#: into one): a shorter one must be the value, or a figure would be found in any other.
_PART_MIN_CHARS: Final = 8


@dataclass(frozen=True)
class Judgement:
    """What a transcription holds of what its document is known to hold.

    Attributes:
        records: The document's records.
        records_held: Those ONE transcribed record holds with every value.
        values: The values of those records.
        values_held: Those the transcription writes somewhere, whole.
        values_in_part: Those it does not write whole, of which it writes a part word for
            word (a sentence without its opening): there, and not as the document has it.
        remarks: The document's sentences that belong to no record.
        remarks_held: Those the transcription writes whole.
    """

    records: int = 0
    records_held: int = 0
    values: int = 0
    values_held: int = 0
    values_in_part: int = 0
    remarks: int = 0
    remarks_held: int = 0


def _holds(value: str, expected: str) -> bool:
    """Whether a transcribed value is the expected one, or holds it whole."""
    given, wanted = flat(value), flat(expected)
    return given == wanted or (len(wanted) >= _PART_MIN_CHARS and wanted in given)


def _within(values: Sequence[str], expected: str) -> bool:
    return any(_holds(value, expected) for value in values)


def _in_part(values: Sequence[str], expected: str) -> bool:
    """Whether a value, absent whole, is there by a part of its own words."""
    wanted = flat(expected)
    return not _within(values, expected) and any(
        len(flat(value)) >= _PART_MIN_CHARS and flat(value) in wanted for value in values
    )


def judge_document(document: FictionalDocument, data: DocumentData | None) -> Judgement:
    """Judge one document's transcription against what the corpus knows it holds.

    Args:
        document: The document, with its records and remarks as its text writes them.
        data: Its transcription; None when it was left untranscribed.

    Returns:
        How many of its records, values and remarks the transcription holds.
    """
    expected = [[value for value in record.values() if value] for record in document.records]
    rows = [list(record.values()) for record in data.records] if data else []
    said = [remark.text for remark in data.remarks] if data else []
    everything = [
        *(value for row in rows for value in row),
        *said,
        *(data.document.values() if data else ()),
    ]
    return Judgement(
        records=len(expected),
        records_held=sum(
            1
            for wanted in expected
            if any(all(_within(row, value) for value in wanted) for row in rows)
        ),
        values=sum(len(wanted) for wanted in expected),
        values_held=sum(1 for wanted in expected for value in wanted if _within(everything, value)),
        values_in_part=sum(
            1 for wanted in expected for value in wanted if _in_part(everything, value)
        ),
        remarks=len(document.remarks),
        remarks_held=sum(1 for remark in document.remarks if _within(everything, remark)),
    )


@dataclass(frozen=True)
class _Call:
    """One call of the slot, as the bench timed it."""

    read_chars: int
    seconds: float
    repair: bool
    answered: bool


def _timed(calls: list[_Call]) -> Any:
    """The service's door, timed: what each call read, how long it took, how it ended."""
    door = transcription.get_structured_output_with_retry

    async def relay(**kwargs: Any) -> Any:
        question = str(kwargs["messages"][-1].content)
        started = perf_counter()
        answered = False
        try:
            answer = await door(**kwargs)
            answered = True
            return answer
        finally:
            calls.append(
                _Call(
                    read_chars=len(question),
                    seconds=round(perf_counter() - started, 1),
                    repair="Lines your answer does not hold:" in question,
                    answered=answered,
                )
            )

    return relay


def _slot() -> dict[str, Any]:
    """The slot the measurement ran on: a measurement is read with its configuration."""
    config = get_llm_config_for_agent(settings, LLM_TYPE)
    reasoning = config.reasoning_effort
    return {
        "provider": config.provider,
        "model": config.model,
        "reasoning": getattr(reasoning, "level", None),
        "max_tokens": config.max_tokens,
        "timeout_seconds": config.timeout_seconds,
        "window_chars": window_chars(),
        "concurrency": settings.rag_dataset_concurrency,
    }


def _missing_lines(document: FictionalDocument, result: Transcription) -> list[str]:
    """The lines of a document its transcription does not hold, as the check numbered them.

    The corpus is fictional: its lines may be written out, which a real document's never are.
    """
    if result.check is None:
        return []
    lines = wrapped_lines(document.text, window_chars())
    return [lines[number] for number in result.check.missing]


def _document_row(document: FictionalDocument, result: Transcription) -> dict[str, Any]:
    data = document_data(result) if result.left is None else None
    return {
        "key": document.key,
        "chars": len(document.text),
        "left": result.left.value if result.left else None,
        "repaired": result.repaired,
        "judgement": asdict(judge_document(document, data)),
        "missing_lines": _missing_lines(document, result),
        "remarks_written": [remark.text for remark in data.remarks] if data else [],
        "records_written": [dict(record) for record in data.records] if data else [],
        "check": (
            None
            if data is None
            else {
                "lines_checked": data.lines_checked,
                "lines_held": data.lines_held,
                "furniture": data.furniture,
                "unresolved": len(data.unresolved),
                "unwritten": len(data.unwritten),
                "records": len(data.records),
                "remarks": len(data.remarks),
            }
        ),
    }


async def _play(
    request: BenchRequest, documents: Sequence[FictionalDocument], user_id: UUID
) -> dict[str, Any]:
    """One request: its record type, its transcriptions, their judgement and their calls."""
    sources = [
        Source(document.key, document.filename, document.space, document.text)
        for document in documents
    ]
    calls: list[_Call] = []
    started = perf_counter()
    with patch.object(transcription, "get_structured_output_with_retry", new=_timed(calls)):
        record_type = await decide_record_type(
            request.words, [source.text for source in sources], user_id=user_id, config=None
        )
        decided = perf_counter()
        results = await transcribe_documents(
            sources, record_type, request.words, user_id=user_id, config=None
        )
    rows = [
        _document_row(document, result) for document, result in zip(documents, results, strict=True)
    ]
    total: Counter[str] = Counter()
    for row in rows:
        total.update(row["judgement"])
        total.update({f"check_{name}": value for name, value in (row["check"] or {}).items()})
    return {
        "request": request.key,
        "documents": len(documents),
        "record_type": {
            "record_is": record_type.record_is,
            "document_fields": [field.name for field in record_type.document_fields],
            "record_fields": [field.name for field in record_type.record_fields],
        },
        "type_seconds": round(decided - started, 1),
        "seconds": round(perf_counter() - started, 1),
        "left": dict(Counter(row["left"] for row in rows if row["left"])),
        "repaired": sum(1 for row in rows if row["repaired"]),
        "total": dict(total),
        "calls": [asdict(call) for call in calls],
        "rows": rows,
    }


def _line(row: Mapping[str, Any]) -> str:
    """One request, in one line of counts."""
    total = row["total"]
    slowest = max((call["seconds"] for call in row["calls"]), default=0.0)
    largest = max((call["read_chars"] for call in row["calls"]), default=0)
    return (
        f"{row['request']:<15} docs {row['documents']:>2} left {row['left'] or '-'} | "
        f"records {total.get('records_held', 0)}/{total.get('records', 0)} "
        f"values {total.get('values_held', 0)}/{total.get('values', 0)} "
        f"(+{total.get('values_in_part', 0)} in part) "
        f"remarks {total.get('remarks_held', 0)}/{total.get('remarks', 0)} | "
        f"check: lines {total.get('check_lines_held', 0)}/{total.get('check_lines_checked', 0)} "
        f"furniture {total.get('check_furniture', 0)} "
        f"unresolved {total.get('check_unresolved', 0)} "
        f"unwritten {total.get('check_unwritten', 0)} | "
        f"calls {len(row['calls'])} repaired {row['repaired']} "
        f"slowest {slowest}s largest {largest}c | {row['seconds']}s"
    )


async def main(
    out: Path, requests: Sequence[str], *, limit: int | None, long_movements: Sequence[int] = ()
) -> None:
    """Play each request's transcription, judge it, write the rows and print one line each.

    Args:
        out: Where the rows are written.
        requests: The request keys played.
        limit: At most this many documents of each request; None for all.
        long_movements: For each count, ONE statement of that many movements is played
            too: a document as long as a window, or several, which the corpus has none of.
    """
    documents = corpus()
    rows: list[dict[str, Any]] = []
    async with _runtime():
        async with get_db_context() as db:
            user_id = (await proof_user(db)).id
        slot = _slot()
        print(f"slot {LLM_TYPE}: {slot}", flush=True)
        try:
            for key in requests:
                about = documents_of(REQUESTS[key], documents)[:limit]
                row = await _play(REQUESTS[key], about, user_id)
                rows.append(row)
                print(_line(row), flush=True)
            for movements in long_movements:
                long = statement(1, movements=movements)
                row = await _play(REQUESTS["statements"], [long], user_id)
                row["request"] = f"long-{movements}"
                rows.append(row)
                print(f"{_line(row)} | document {len(long.text)}c", flush=True)
        finally:
            await asyncio.to_thread(
                out.write_text,
                json.dumps({"slot": slot, "requests": rows}, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
    print(f"written: {out} ({len(rows)} requests)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Where to write the rows.")
    parser.add_argument(
        "--requests", default=",".join(DEFAULT_REQUESTS), help="Comma-separated request keys."
    )
    parser.add_argument("--limit", type=int, help="At most this many documents per request.")
    parser.add_argument(
        "--window", type=int, help="Characters of one transcription call, for this run."
    )
    parser.add_argument(
        "--long",
        default="",
        help="Comma-separated movement counts: one long statement of each is played too.",
    )
    args = parser.parse_args()
    asked = [key for key in args.requests.split(",") if key and key != "none"]
    unknown = [key for key in asked if key not in REQUESTS]
    lengths = [int(count) for count in args.long.split(",") if count]
    if unknown or not (asked or lengths):
        raise SystemExit(f"unknown requests: {unknown}; known: {sorted(REQUESTS)}")
    if args.window:
        settings.rag_dataset_window_chars = args.window
    asyncio.run(main(args.out, asked, limit=args.limit, long_movements=lengths))
