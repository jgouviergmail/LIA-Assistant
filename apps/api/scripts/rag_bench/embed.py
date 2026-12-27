"""Paid step: embed a bench corpus and its questions with the spaces' own client.

The passages go through ``aembed_documents`` (``RETRIEVAL_DOCUMENT``), the questions
through ``aembed_query`` (``RETRIEVAL_QUERY``), as the spaces embed a person's message;
the model and the width are the deployment's (``get_rag_embeddings``). Resumable: the
passages' vectors land in a memory-mapped ``emb_<corpus>.npy`` batch by batch and a
progress file says where to resume. Every call is priced at the tariff in base BEFORE it
is sent and refused past ``--ceiling-usd``; the instance's daily ceiling stops the run;
each call's cost goes to the bench's ledger (the client also charges the instance's
own, as any embedding without an account). Runs in a one-off container of the dev API
image (``task rag:bench:embed``).

    python -m scripts.rag_bench.embed main --ceiling-usd 1.5

The 2026-12-18 vectors are kept outside the repository; copying ``emb_*.npy``,
``qvec_*.npy`` and ``qids_*.json`` into the data directory replays the bench for free.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any, Final, TypeVar

import numpy as np
import structlog

from scripts.rag_bench.common import CORPORA, DATA, SpendLedger, questions_of, read_jsonl

logger = structlog.get_logger(__name__)

#: Passages per call: the spaces' own batch (``processing.EMBEDDING_BATCH_SIZE``).
BATCH: Final = 100
#: Questions embedded at once.
QUESTION_CONCURRENCY: Final = 4
#: A failed call is tried again this many times, waiting longer each time.
ATTEMPTS: Final = 6
RETRY_PAUSE_SECONDS: Final = 20.0

T = TypeVar("T")


class CeilingReached(Exception):
    """The next call would cross this run's ceiling or the instance's daily one."""


async def _with_retries(call: Callable[[], Awaitable[T]], what: str) -> T:
    """A paid call tried again on failure: bulk measurement work waits and resumes."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return await call()
        except Exception as error:  # a provider hiccup on a long run; the last one is raised
            if attempt == ATTEMPTS:
                raise
            logger.warning(
                "rag_bench_embed_retry", what=what, attempt=attempt, error_type=type(error).__name__
            )
            await asyncio.sleep(RETRY_PAUSE_SECONDS * attempt)
    raise AssertionError("unreachable")


async def _priced(ledger: SpendLedger, model: str, texts: list[str]) -> float:
    """The call's cost in US dollars, refused when it would cross a ceiling."""
    from src.domains.usage_limits.instance_spend import is_instance_spend_blocked
    from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur
    from src.infrastructure.llm.gemini_embeddings import billed_embedding_usage

    tokens, _eur = billed_embedding_usage(model, texts)
    usd = float(get_cached_cost_usd_eur(model, tokens, 0, cache_write_tokens=0)[0])
    if not ledger.allows(usd):
        raise CeilingReached(f"this run's ceiling of {ledger.ceiling_usd} USD")
    if await is_instance_spend_blocked():
        raise CeilingReached("the instance's daily ceiling")
    return usd


async def embed_passages(corpus: str, client: Any, ledger: SpendLedger, pause: float) -> int:
    """Embed a corpus's passages from where the last run stopped; how many this run did."""
    texts = [str(row["text"]) for row in read_jsonl(DATA / f"corpus_{corpus}.jsonl")]
    width = int(client.output_dimensionality)
    target, progress = DATA / f"emb_{corpus}.npy", DATA / f"emb_{corpus}.progress"
    done = int(progress.read_text()) if progress.exists() and target.exists() else 0
    mode = "r+" if done else "w+"
    vectors = np.lib.format.open_memmap(
        target, mode=mode, dtype=np.float32, shape=(len(texts), width)
    )
    if vectors.shape != (len(texts), width):
        raise ValueError(f"{target.name} holds {vectors.shape}, the corpus needs {len(texts)}")
    embedded = 0
    for start in range(done, len(texts), BATCH):
        batch = texts[start : start + BATCH]
        usd = await _priced(ledger, client.model_name, batch)
        got = await _with_retries(partial(client.aembed_documents, batch), f"passages {start}")
        vectors[start : start + len(batch)] = np.asarray(got, dtype=np.float32)
        vectors.flush()
        progress.write_text(str(start + len(batch)))
        ledger.record(f"embed_{corpus}", usd)
        embedded += len(batch)
        await asyncio.sleep(pause)
    return embedded


async def embed_questions(corpus: str, client: Any, ledger: SpendLedger) -> int:
    """Embed a corpus's frozen questions, in their frozen order; how many were embedded."""
    questions = questions_of(corpus)
    texts = [str(question["question"]) for question in questions]
    usd = await _priced(ledger, client.model_name, texts)
    gate = asyncio.Semaphore(QUESTION_CONCURRENCY)

    async def one(text: str) -> list[float]:
        async with gate:
            vector: list[float] = await _with_retries(
                partial(client.aembed_query, text), "a question"
            )
            return vector

    vectors = await asyncio.gather(*(one(text) for text in texts))
    np.save(DATA / f"qvec_{corpus}.npy", np.asarray(vectors, dtype=np.float32))
    (DATA / f"qids_{corpus}.json").write_text(json.dumps([q["qid"] for q in questions]))
    ledger.record(f"embed_questions_{corpus}", usd)
    return len(vectors)


async def _run(corpus: str, ceiling_usd: float, pause: float) -> int:
    """Boot what a paid call needs, embed, report, and close every client."""
    from src.domains.rag_spaces.embedding import get_rag_embeddings
    from src.infrastructure.cache.redis import close_redis
    from src.infrastructure.database.registry import import_all_models
    from src.infrastructure.database.session import engine
    from src.infrastructure.llm.embedding_patience import patient_embeddings
    from src.infrastructure.startup.caches import (
        init_config_caches,
        init_pricing_caches,
        init_redis,
    )

    import_all_models()
    ledger = SpendLedger(ceiling_usd)
    try:
        await init_redis()
        await init_pricing_caches()
        await init_config_caches()
        client = get_rag_embeddings()
        with patient_embeddings():
            passages = await embed_passages(corpus, client, ledger, pause)
            questions = await embed_questions(corpus, client, ledger)
    except CeilingReached as reason:
        logger.warning(
            "rag_bench_embed_stopped", corpus=corpus, reason=str(reason), spent=ledger.spent_usd
        )
        return 1
    finally:
        await close_redis()
        await engine.dispose()
    logger.info(
        "rag_bench_embedded",
        corpus=corpus,
        model=client.model_name,
        passages=passages,
        questions=questions,
        spent_usd=round(ledger.spent_usd, 4),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Embed one corpus within the ceiling given.

    Args:
        argv: The arguments, the process's own when None.

    Returns:
        The exit status: 1 when a ceiling stopped the run (run again to resume).
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("corpus", choices=CORPORA)
    parser.add_argument("--ceiling-usd", type=float, required=True, help="this run's most")
    parser.add_argument("--pause", type=float, default=0.6, help="seconds between two batches")
    args = parser.parse_args(argv)
    return asyncio.run(_run(args.corpus, args.ceiling_usd, args.pause))


if __name__ == "__main__":
    sys.exit(main())
