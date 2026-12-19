"""How many requests at once does the deployment's key take? A bounded probe.

One small state asked ``--requests`` times at each concurrency level. The engine
retries a 429 as the vendor's client does, so the answer is counted in throttled
responses, attempts and wall time, never in lost rows. Nothing is kept but the counts.

    python -m scripts.jev_practices.probe_rate --levels 4,8,16,32 --requests 100
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
from pathlib import Path
from time import perf_counter

from scripts.jev_practices.engine import Engine
from scripts.jev_practices.run import OUT, say
from scripts.jev_practices.trial import noul
from scripts.jev_semantic.engines import SpendLedger

STATE = {"fact": "The person moved to Lyon in 2019 and works as a nurse."}
SPECS = {
    "lasting": noul(
        "`fact` describes something that will still hold in a year.",
        true="A lasting trait, situation or preference.",
        false="Something passing or already over.",
    )
}


async def main(args: argparse.Namespace) -> None:
    """Ask the same small request at each level and print what the key answered."""
    ledger = SpendLedger(Path(OUT) / "spend.json", args.ceiling_eur)
    for level in [int(value) for value in args.levels.split(",")]:
        async with Engine(ledger, level) as engine:
            started = perf_counter()
            replies = await asyncio.gather(
                *(engine.ask(STATE, SPECS) for _ in range(args.requests))
            )
            wall = perf_counter() - started
        ok = [reply for reply in replies if not reply.error]
        latencies = sorted(reply.latency_ms for reply in ok)
        say(
            f"concurrency {level:>3}: ok {len(ok)}/{len(replies)}, "
            f"throttled answers {sum(reply.throttled for reply in replies)}, "
            f"requests retried {sum(1 for reply in replies if reply.attempts > 1)}, "
            f"wall {wall:.1f}s ({len(ok) / wall:.1f} req/s), "
            f"latency median {int(statistics.median(latencies)) if latencies else 0} ms, "
            f"p95 {latencies[int(len(latencies) * 0.95) - 1] if latencies else 0} ms, "
            f"errors {sorted({reply.error for reply in replies if reply.error})}"
        )
        await asyncio.sleep(args.pause)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", default="4,8,16,32")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--pause", type=float, default=5.0)
    parser.add_argument("--ceiling-eur", type=float, default=10.0)
    asyncio.run(main(parser.parse_args()))
