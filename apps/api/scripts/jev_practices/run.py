"""Run one experiment of the campaign, keeping every raw answer as a line of facts.

Inside a one-off container of the dev API image (PAID once ``--dry-run`` is dropped)::

    python -m scripts.jev_practices.run --exp memory_pin --dry-run
    python -m scripts.jev_practices.run --exp memory_pin --draws 5

Rows land in ``/app/.tmp/jev-practices/rows/<exp>.jsonl``, one per request, appended as
they arrive: an interrupted run resumes where it stopped. A row without error is never
asked again WHILE what it asked stands: each row keeps a digest of its state and
questions, so a reworded question is asked afresh instead of answering under an old row.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib
import json
import statistics
from collections import Counter
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.jev_practices.engine import Engine, Reply
from scripts.jev_practices.trial import Trial
from scripts.jev_semantic.engines import SpendLedger

OUT = Path("/app/.tmp/jev-practices")
ROWS = OUT / "rows"


def say(text: object = "") -> None:
    """Print one line of the campaign, marked so it is told from the application's logs."""
    for line in str(text).splitlines() or [""]:
        print(f"JP| {line}", flush=True)  # noqa: T201 - a measurement script's own output


def rows_path(exp: str) -> Path:
    """Where an experiment's rows are kept."""
    return ROWS / f"{exp}.jsonl"


def load_rows(exp: str) -> list[dict[str, Any]]:
    """Every row of an experiment, in the order they landed."""
    path = rows_path(exp)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


_Key = tuple[str, str, int, str | None]


def asked(trial: Trial) -> str:
    """A short digest of what a trial sends: another state or wording is another row."""
    sent = json.dumps(
        {"state": trial.state, "questions": trial.specs}, sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(sent.encode("utf-8")).hexdigest()[:12]


def _key(row: dict[str, Any]) -> _Key:
    return row["case"], row["variant"], int(row["draw"]), row.get("asked")


def pending(trials: list[Trial], draws: int, kept: list[dict[str, Any]]) -> list[tuple[Trial, int]]:
    """Every (trial, draw) no kept row answers.

    A row answers a trial when it asked the same thing. A row kept before rows carried
    their digest is trusted as it stands: what it asked can no longer be told.

    Args:
        trials: What the experiment asks now.
        draws: How many answers each trial needs.
        kept: The rows already on disk.

    Returns:
        The requests still to send.
    """
    done = {_key(row) for row in kept if not row.get("error")}
    return [
        (trial, draw)
        for draw in range(draws)
        for trial in trials
        if (trial.case, trial.variant, draw, asked(trial)) not in done
        and (trial.case, trial.variant, draw, None) not in done
    ]


def _row(trial: Trial, draw: int, reply: Reply) -> dict[str, Any]:
    return {
        "exp": trial.exp,
        "case": trial.case,
        "split": trial.split,
        "variant": trial.variant,
        "draw": draw,
        "asked": asked(trial),
        "gold": trial.gold,
        "meta": trial.meta,
        "at": datetime.now(UTC).isoformat(),
        **asdict(reply),
    }


def _dry_run(trials: list[Trial], draws: int) -> None:
    by = Counter((t.split, t.variant) for t in trials)
    for (split, variant), count in sorted(by.items()):
        say(f"  {split:<12} {variant:<26} {count:>5} states x {draws} draws")
    sizes = [
        len(json.dumps({"state": t.state, "questions": t.specs}, ensure_ascii=False).encode())
        for t in trials
    ]
    questions = sum(len(t.specs) for t in trials)
    say(
        f"requests: {len(trials) * draws}, questions per pass: {questions}, "
        f"bytes per pass: {sum(sizes)} (median {int(statistics.median(sizes))}, max {max(sizes)})"
    )
    sample = trials[0]
    say("sample request:")
    say(json.dumps({"state": sample.state, "questions": sample.specs}, ensure_ascii=False)[:2400])


async def main(args: argparse.Namespace) -> None:
    """Ask every pending (state, variant, draw) and append its row."""
    module = importlib.import_module(f"scripts.jev_practices.experiments.{args.exp}")
    trials: list[Trial] = await module.trials()
    if args.variants:
        wanted = set(args.variants.split(","))
        trials = [t for t in trials if t.variant in wanted]
    if args.split:
        splits = set(args.split.split(","))
        trials = [t for t in trials if t.split in splits]
    if args.limit:
        trials = trials[: args.limit]
    if args.model:
        # Another version's answers are other rows: the variant says which model gave them.
        trials = [replace(t, variant=f"{t.variant}@{args.model}") for t in trials]
    say(f"{args.exp}: {len(trials)} states")
    if not trials:
        return
    if args.dry_run:
        _dry_run(trials, args.draws)
        return
    kept = load_rows(args.exp)
    to_ask = pending(trials, args.draws, kept)
    say(f"pending requests: {len(to_ask)} (rows already kept: {len(kept)})")
    ROWS.mkdir(parents=True, exist_ok=True)
    ledger = SpendLedger(OUT / "spend.json", args.ceiling_eur)
    spent_before = ledger.spent
    replies: list[Reply] = []
    write_lock = asyncio.Lock()
    async with Engine(ledger, args.concurrency, args.model or None) as engine:
        say(f"engine: {engine.describe()}")
        with rows_path(args.exp).open("a", encoding="utf-8") as sink:

            async def one(trial: Trial, draw: int) -> None:
                reply = await engine.ask(trial.state, trial.specs)
                replies.append(reply)
                async with write_lock:
                    sink.write(json.dumps(_row(trial, draw, reply), ensure_ascii=False) + "\n")
                    sink.flush()

            await asyncio.gather(*(one(trial, draw) for trial, draw in to_ask))
    errors = Counter(reply.error for reply in replies if reply.error)
    latencies = sorted(reply.latency_ms for reply in replies if not reply.error)
    say(
        f"done: {len(replies)} requests, errors {dict(errors) or 'none'}, "
        f"throttled answers {sum(r.throttled for r in replies)}, "
        f"retried requests {sum(1 for r in replies if r.attempts > 1)}"
    )
    if latencies:
        p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))]
        say(
            f"latency ms: median {statistics.median(latencies):.0f}, p95 {p95:.0f}, "
            f"max {latencies[-1]:.0f}; input tokens {sum(r.tokens_in for r in replies)}"
        )
    say(f"spend: {ledger.spent - spent_before:.4f} EUR this run, {ledger.spent:.4f} EUR campaign")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exp", required=True)
    parser.add_argument("--draws", type=int, default=1)
    parser.add_argument("--variants", default="", help="comma-separated variants to ask")
    parser.add_argument("--split", default="", help="comma-separated splits to ask")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--model", default="", help="ask this model instead of the deployment's")
    parser.add_argument("--ceiling-eur", type=float, default=10.0)
    parser.add_argument("--dry-run", action="store_true")
    asyncio.run(main(parser.parse_args()))
