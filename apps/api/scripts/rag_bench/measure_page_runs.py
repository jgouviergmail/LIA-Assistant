"""Play fictional pages through the run of a written page, on the instance's own browser.

The run of a page (``interactive_pages.page_run``) is proved here on a REAL browser: every
page of the table (``page_run_corpus``) carries one known fault, and the bench says whether
the run established exactly what the table says, and how long it took. The same table is
asserted by the real-browser test in CI.

Nothing is written anywhere: the pages are fictional, a run opens one context with no
network and closes it. No model is called.

Usage, inside the API container::

    python -m scripts.rag_bench.measure_page_runs                 # the table, once
    python -m scripts.rag_bench.measure_page_runs --repeat 3      # durations over 3 runs
    python -m scripts.rag_bench.measure_page_runs --sizes 13x40,50x60
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from scripts.rag_bench.page_run_corpus import CASES, PageCase, mismatches, sheets
from src.domains.interactive_pages.page_run import run_page
from src.domains.interactive_pages.verdict import PageVerdict
from src.infrastructure.browser.pool import close_browser_pool

#: How many of the table's first pages are sound whatever the size of their data: the ones
#: whose duration is measured on larger data.
SOUND_PAGES: Final = 4


def sizes_of(written: str) -> list[tuple[int, int]]:
    """The data sizes a run of the bench is asked for.

    Args:
        written: ``<documents>x<records>`` pairs, comma-separated (``13x40,50x60``).

    Returns:
        The pairs, in the order written.

    Raises:
        ValueError: A pair that is not two positive numbers around an ``x``.
    """
    sizes: list[tuple[int, int]] = []
    for pair in filter(None, (piece.strip() for piece in written.split(","))):
        documents, _, records = pair.partition("x")
        if not (documents.isdigit() and records.isdigit() and int(documents) and int(records)):
            raise ValueError(f"a size is <documents>x<records>, got {pair!r}")
        sizes.append((int(documents), int(records)))
    return sizes


def row_of(case: PageCase, verdicts: Sequence[PageVerdict]) -> dict[str, Any]:
    """What the runs of one page established, against what the table says.

    Args:
        case: The page.
        verdicts: The verdict of each run of it.

    Returns:
        The page's name, every fact that differs from the table in any run, and its
        durations.
    """
    differing = sorted({line for verdict in verdicts for line in mismatches(case, verdict)})
    seconds = [round(verdict.seconds, 2) for verdict in verdicts if verdict.ran]
    last = verdicts[-1]
    return {
        "page": case.name,
        "as_the_table_says": not differing,
        "differing": differing,
        "seconds": seconds,
        "seconds_median": round(statistics.median(seconds), 2) if seconds else None,
        "controls": last.controls,
        "pressed": last.pressed,
    }


def sized_row(documents: int, records: int, name: str, verdict: PageVerdict) -> dict[str, Any]:
    """What the run of a sound page established on larger data."""
    return {
        "page": name,
        "documents": documents,
        "records": records,
        "ran": verdict.ran,
        "defects": [defect.value for defect in verdict.defects],
        "shown": verdict.values_shown,
        "held": verdict.values,
        "settled": verdict.settled,
        "pressed": verdict.pressed,
        "seconds": round(verdict.seconds, 2),
    }


def said(row: dict[str, Any]) -> str:
    """One row of the table's verdict, in one line."""
    mark = (
        "as the table says"
        if row["as_the_table_says"]
        else "DIFFERS: " + "; ".join(row["differing"])
    )
    return (
        f"{row['page']:<46} {mark} | {row['seconds']} s | controls {row['controls']} "
        f"pressed {row['pressed']}"
    )


async def _play(repeat: int, sizes: Sequence[tuple[int, int]]) -> dict[str, Any]:
    data = sheets()
    table: list[dict[str, Any]] = []
    for case in CASES:
        page = case.page(data)
        verdicts = [await run_page(page, data) for _ in range(repeat)]
        table.append(row_of(case, verdicts))
        print(said(table[-1]), flush=True)
    sized: list[dict[str, Any]] = []
    for documents, records in sizes:
        larger = sheets(documents, records)
        for case in CASES[:SOUND_PAGES]:
            verdict = await run_page(case.page(larger), larger)
            sized.append(sized_row(documents, records, case.name, verdict))
            print(json.dumps(sized[-1], ensure_ascii=False), flush=True)
    return {"table": table, "sized": sized}


async def _main(repeat: int, sizes: Sequence[tuple[int, int]], out: Path | None) -> int:
    try:
        played = await _play(repeat, sizes)
    finally:
        await close_browser_pool()
    differing = [row["page"] for row in played["table"] if not row["as_the_table_says"]]
    print(f"pages {len(played['table'])} | differing from the table: {len(differing)}", flush=True)
    if out is not None:
        await asyncio.to_thread(out.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(
            out.write_text, json.dumps(played, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 1 if differing else 0


def main() -> None:
    """Parse the command line and play the table."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeat", type=int, default=1, help="Runs of each page of the table.")
    parser.add_argument(
        "--sizes", default="", help="Larger data to time the sound pages on, as 13x40,50x60."
    )
    parser.add_argument("--out", type=Path, default=None, help="Where to write the rows as JSON.")
    arguments = parser.parse_args()
    raise SystemExit(
        asyncio.run(_main(max(1, arguments.repeat), sizes_of(arguments.sizes), arguments.out))
    )


if __name__ == "__main__":
    main()
