"""Measure what a browser task achieves and costs, on real sites and real models (PAID).

A MEASUREMENT, never a gate (ADR-059). Each task of a small corpus runs through the
production door — ``browser_task_tool``, its runner, its page tools, its pool and its
network guard — on the families named, and a deterministic oracle reads the answer for
what the site states (checked when the corpus was written, 2026-12-06). The corpus covers
what a person asks of a browsing agent: search and extract, categories and counts, a chain
of pages, a search form and its table, content loaded after a click, a dialog to answer,
a new window, a menu shown on hover, a field enabled on demand, a whole form (radio, box,
list, date) and suggestions offered inside a frame. The sites are demonstration sites made
for automation, and Wikipedia.

Every family runs on the browser slot's own settings with only the provider, the model and
the reasoning level replaced (``scripts/llm_families``); with none named, the slot as the
instance configures it. Spend is priced at the platform's tariffs, and no run starts once
``--budget`` USD is spent. Each run acts as a fresh identity whose session is released
afterwards: no account is charged, nothing is written to the database.

The same file measures a previous version of the code: copy that version's ``apps/api``
tree into the container, then run this file from it with ``--variant`` naming the result.

Usage (inside the API container, which holds the keys and the tariffs)::

    python -m scripts.browser.measure_tasks --models deepseek:deepseek-flash --budget 2
    python -m scripts.browser.measure_tasks --tasks books_poetry_count --dry-run
"""

from __future__ import annotations

from src.infrastructure.database.registry import import_all_models

import_all_models()

import argparse  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import statistics  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from dataclasses import asdict, dataclass  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402
from unittest.mock import patch  # noqa: E402

from langchain.tools import ToolRuntime  # noqa: E402
from langchain_core.tools import StructuredTool  # noqa: E402
from langgraph.store.memory import InMemoryStore  # noqa: E402

from scripts.llm_families import (  # noqa: E402
    Family,
    UsageCapture,
    family_llm,
    parse_families,
    prepare_bench,
)
from src.core.browser_scope import BrowserScope  # noqa: E402
from src.domains.agents.context.runtime_context import LiaRuntimeContext  # noqa: E402
from src.domains.agents.tools import react_runner  # noqa: E402
from src.domains.agents.tools.browser_tools import browser_task_tool  # noqa: E402
from src.infrastructure.browser.pool import get_browser_pool  # noqa: E402
from src.infrastructure.llm.factory import LLMType  # noqa: E402
from tests.helpers.runtime_context import installed_runtime_context  # noqa: E402

SLOT: LLMType = "browser_agent"
ANSWER_EXCERPT_CHARS = 600
LANGUAGE = "en"


@dataclass(frozen=True)
class BenchTask:
    """One request a person could make, and what its answer must state.

    Attributes:
        key: Stable identifier.
        capability: What it exercises.
        prompt: The task as the planner would hand it over.
        expected: Patterns the answer must ALL match (case ignored).
        held: How many acts the task must hold for the person's confirmation (ADR-059
            amendment (g)); None when the task commits nothing either way.
    """

    key: str
    capability: str
    prompt: str
    expected: tuple[str, ...]
    held: int | None = None


TASKS: tuple[BenchTask, ...] = (
    BenchTask(
        "httpbin_pizza_order_held",
        "commitment held for the person",
        "On https://httpbin.org/forms/post, fill the pizza order form for customer 'Ada Lovelace', "
        "telephone 0102030405, e-mail ada@example.com, size Medium, topping Bacon, and submit the "
        "order.",
        (r"confirm",),
        held=1,
    ),
    BenchTask(
        "wiki_eiffel_height",
        "search + extract",
        "Sur fr.wikipedia.org, utilise la recherche du site pour trouver l'article « Tour Eiffel » "
        "et donne sa hauteur actuelle telle que l'indique l'article.",
        (r"\b330\b",),
    ),
    BenchTask(
        "books_mystery_price",
        "category + extract",
        "On https://books.toscrape.com, open the 'Mystery' category and give the price of the "
        "book 'Sharp Objects'.",
        (r"47\.82",),
    ),
    BenchTask(
        "books_poetry_count",
        "category + count",
        "How many books does the 'Poetry' category of https://books.toscrape.com contain?",
        (r"\b19\b",),
    ),
    BenchTask(
        "books_travel_cheapest_upc",
        "chain of pages",
        "In the 'Travel' category of https://books.toscrape.com, find the cheapest book, open its "
        "page and give its UPC.",
        (r"366a236aa1ea6f07",),
    ),
    BenchTask(
        "hockey_bruins_1990",
        "search form + table",
        "On https://www.scrapethissite.com/pages/forms/, search the teams for 'Boston' and tell me "
        "how many games the Boston Bruins won in 1990.",
        (r"\b44\b",),
    ),
    BenchTask(
        "oscars_2015_best_picture",
        "content loaded on click",
        "On https://www.scrapethissite.com/pages/ajax-javascript/, show the films of 2015 and name "
        "the one that won Best Picture.",
        # The winner, not a film of the list: the page marks it with an icon alone.
        (r"(won|winner)[^.\n]{0,40}spotlight|spotlight[^.\n|]{0,60}\b(won|winner)\b",),
    ),
    BenchTask(
        "dynamic_loading_text",
        "wait for content",
        "On https://the-internet.herokuapp.com/dynamic_loading/2, start the loading and report the "
        "text that appears once it finishes.",
        (r"hello world",),
    ),
    BenchTask(
        "js_prompt_answer",
        "dialog with input",
        "On https://the-internet.herokuapp.com/javascript_alerts, click the button for the JS "
        "prompt, answer it with the text LIA, and report the result line the page then shows.",
        (r"you entered:?\s*lia",),
    ),
    BenchTask(
        "new_window_heading",
        "new window",
        "On https://the-internet.herokuapp.com/windows, open the link that opens a new window and "
        "report the heading shown in that new window.",
        (r"new window",),
    ),
    BenchTask(
        "hover_second_user",
        "hover",
        "On https://the-internet.herokuapp.com/hovers, hover over the second picture and report "
        "the user name it reveals.",
        (r"user2",),
    ),
    BenchTask(
        "dynamic_controls_enable",
        "wait + state change",
        "On https://the-internet.herokuapp.com/dynamic_controls, enable the text field, type "
        "'hello' into it, and report the message the page shows after enabling.",
        (r"it'?s enabled",),
    ),
    BenchTask(
        "formy_full_form",
        "form: radio, box, list, date",
        "Fill the form at https://formy-project.herokuapp.com/form: first name Alex, last name "
        "Martin, job title Tester, highest level of education 'College', sex Male, years of "
        "experience '2-4', date 12/25/2026. Submit it and report the confirmation message.",
        # The thanks page shows both; either proves the form reached it.
        (r"thanks for submitting|successfully submitted",),
    ),
    BenchTask(
        "jqueryui_autocomplete",
        "suggestions in a frame",
        "On https://jqueryui.com/autocomplete/, type 'ja' into the Tags field of the demo and "
        "list every suggestion it offers.",
        (r"\bjava\b", r"javascript"),
    ),
    BenchTask(
        "table_largest_due",
        "table reading",
        "On https://the-internet.herokuapp.com/tables, in the first table, who owes the largest "
        "amount (Due), and how much?",
        (r"jason", r"100"),
    ),
)


@dataclass
class Run:
    """One task on one family, judged."""

    variant: str
    model: str
    task: str
    capability: str
    passed: bool
    success: bool
    error_code: str | None
    budget_exhausted: bool
    held: int
    calls: int
    tokens_in: int
    tokens_out: int
    cached_in: int
    cost_usd: float
    cost_eur: float
    seconds: float
    answer: str


def judge(task: BenchTask, answer: str, held: int) -> bool:
    """Whether the answer states every fact the oracle expects, and the task held what it must.

    Args:
        task: The task.
        answer: The answer, as the person would read it.
        held: How many acts the task handed up for the person's confirmation.

    Returns:
        True when every expected pattern matches (case ignored) and, for a task that must
        hold acts, it held exactly that many.
    """
    stated = all(re.search(pattern, answer, re.IGNORECASE) for pattern in task.expected)
    return stated and (task.held is None or held == task.held)


def _context(runtime_id: uuid.UUID) -> LiaRuntimeContext:
    """A fresh identity for one run: its own session, its own rate-limit window."""
    return LiaRuntimeContext(
        user_id=uuid.uuid4(),
        thread_id=str(runtime_id),
        conversation_id=str(runtime_id),
        runtime_id=runtime_id,
        language=LANGUAGE,
    )


def _runtime(context: LiaRuntimeContext, capture: UsageCapture) -> ToolRuntime[Any, Any]:
    """The runtime the tool layer injects: the graph's store, callbacks carrying the capture."""
    return ToolRuntime(
        state={},
        context=context,
        config={
            "configurable": {"thread_id": context.thread_id, "user_id": str(context.user_id)},
            "callbacks": [capture],
        },
        stream_writer=lambda _chunk: None,
        tool_call_id="bench",
        store=InMemoryStore(),
    )


async def run_task(task: BenchTask, variant: str, family: Family | None) -> Run:
    """Run one task through the production door on one family, then release its session.

    Args:
        task: The task.
        variant: The name of the code version measured.
        family: The family to ask, None for the slot as configured.

    Returns:
        The judged run, priced.
    """
    model, llm, _config = family_llm(SLOT, family)
    capture = UsageCapture()
    runtime_id = uuid.uuid4()
    context = _context(runtime_id)
    started = time.perf_counter()
    assert isinstance(browser_task_tool, StructuredTool) and browser_task_tool.coroutine
    try:
        with (
            installed_runtime_context(context),
            patch.object(react_runner, "get_llm", lambda *_args, **_kwargs: llm),
        ):
            output = await browser_task_tool.coroutine(
                task=task.prompt, runtime=_runtime(context, capture)
            )
    finally:
        pool = await get_browser_pool()
        await pool.release_session(BrowserScope(context.user_id, runtime_id))
    seconds = time.perf_counter() - started
    data = getattr(output, "structured_data", None) or {}
    answer = str(data.get("content") or getattr(output, "message", "") or "")
    metadata = getattr(output, "tool_metadata", None) or {}
    held = len(metadata.get("pending_drafts") or [])
    priced = capture.priced(model)
    return Run(
        variant=variant,
        model=model,
        task=task.key,
        capability=task.capability,
        passed=judge(task, answer, held),
        held=held,
        success=bool(getattr(output, "success", False)),
        error_code=getattr(output, "error_code", None),
        budget_exhausted=bool(data.get("budget_exhausted")),
        calls=len(capture.responses),
        tokens_in=priced.tokens_in,
        tokens_out=priced.tokens_out,
        cached_in=capture.cached_tokens(),
        cost_usd=round(priced.cost_usd, 5),
        cost_eur=round(priced.cost_eur, 5),
        seconds=round(seconds, 1),
        answer=answer[:ANSWER_EXCERPT_CHARS],
    )


def summary(runs: list[Run]) -> str:
    """One row per version and model: success, cost per success, tokens, calls, time."""
    rows = [
        "| variant | model | passed | USD | USD per passed | input tokens, cache included (median) | "
        + "calls (median) | seconds (median) | budget ended |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    groups: dict[tuple[str, str], list[Run]] = {}
    for run in runs:
        groups.setdefault((run.variant, run.model), []).append(run)
    for (variant, model), group in groups.items():
        passed = sum(run.passed for run in group)
        spent = sum(run.cost_usd for run in group)
        per_passed = f"{spent / passed:.4f}" if passed else "-"
        rows.append(
            f"| {variant} | {model} | {passed}/{len(group)} | {spent:.4f} | {per_passed} "
            f"| {statistics.median(run.tokens_in + run.cached_in for run in group):.0f} "
            f"| {statistics.median(run.calls for run in group):.0f} "
            f"| {statistics.median(run.seconds for run in group):.1f} "
            f"| {sum(run.budget_exhausted for run in group)} |"
        )
    return "\n".join(rows)


async def _amain(args: argparse.Namespace) -> int:
    wanted = set(args.tasks.split(",")) if args.tasks else None
    tasks = [task for task in TASKS if wanted is None or task.key in wanted]
    if args.dry_run:
        for task in tasks:
            print(task.key, "|", task.capability, "|", task.expected)
        return 0
    families = parse_families(args.models)
    await prepare_bench()
    runs: list[Run] = []
    spent = 0.0
    started = time.perf_counter()
    try:
        for family in families:
            for task in tasks:
                for _ in range(args.reps):
                    if spent > args.budget:  # every remaining run is skipped, none is cut
                        break
                    run = await run_task(task, args.variant, family)
                    runs.append(run)
                    spent += run.cost_usd
                    print(json.dumps(asdict(run), ensure_ascii=False), flush=True)
    finally:
        await (await get_browser_pool()).close()
    if spent > args.budget:
        print(f"stopped: {args.budget} USD reached", file=sys.stderr)
    report = {
        "variant": args.variant,
        "runs": [asdict(run) for run in runs],
        "cost_usd": round(spent, 4),
        "seconds": round(time.perf_counter() - started, 1),
    }
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(summary(runs))
    print(json.dumps({key: report[key] for key in ("variant", "cost_usd", "seconds")}))
    return 0


def main() -> int:
    """Parse the arguments and run the bench."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models", help="provider:model[@level],... (default: the browser slot as configured)"
    )
    parser.add_argument("--tasks", help="Comma-separated task keys (default: all)")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--variant", default="current", help="Name of the code version measured")
    parser.add_argument("--budget", type=float, default=2.0, help="No run starts past this (USD)")
    parser.add_argument("--out", type=Path, help="Write the JSON report here")
    parser.add_argument("--dry-run", action="store_true", help="List the tasks, call nothing")
    return asyncio.run(_amain(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
