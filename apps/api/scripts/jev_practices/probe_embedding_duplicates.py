"""The baseline the duplicate measure owed: the embeddings LIA already pays for.

The same 48 headline pairs as ``experiments/duplicates.py``, each headline embedded once
through the interests' own embedding door, a pair scored by cosine. Prints what a
threshold on the cosine would do, beside the decision provider's figures.

    python -m scripts.jev_practices.probe_embedding_duplicates
"""

from __future__ import annotations

import asyncio
import math

from scripts.jev_practices.experiments.duplicates import PAIRS
from scripts.jev_practices.run import say
from scripts.jev_practices.stats import auc


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


async def main() -> None:
    """Embed every headline once and print the separation a cosine gives."""
    from src.domains.interests.embedding import get_interest_embeddings

    headlines = sorted({text for first, second, _ in PAIRS for text in (first, second)})
    vectors = await get_interest_embeddings().aembed_documents(headlines)
    by_text = dict(zip(headlines, vectors, strict=True))
    scored = [(_cosine(by_text[a], by_text[b]), same, a, b) for a, b, same in PAIRS]
    same = [score for score, is_same, _, _ in scored if is_same]
    other = [score for score, is_same, _, _ in scored if not is_same]
    say(f"headlines embedded: {len(headlines)}, dimensions {len(vectors[0])}")
    say(
        f"same event: min {min(same):.3f} mean {sum(same) / len(same):.3f} | "
        f"other event: max {max(other):.3f} mean {sum(other) / len(other):.3f} | "
        f"AUC {auc(same, other):.3f}"
    )
    for threshold in (0.70, 0.75, 0.80, 0.85, 0.90):
        say(
            f"  cosine >= {threshold}: duplicates found "
            f"{sum(1 for s in same if s >= threshold)}/{len(same)}, new stories taken "
            f"for duplicates {sum(1 for s in other if s >= threshold)}/{len(other)}"
        )
    floor = min(same)
    for score, is_same, a, b in sorted(scored, reverse=True):
        if not is_same and score >= floor:
            say(f"  other event above the lowest duplicate: {score:.3f} | {a[:44]} || {b[:44]}")
    for score, is_same, a, b in sorted(scored):
        if is_same and score <= max(other):
            say(f"  duplicate below the highest other event: {score:.3f} | {a[:44]} || {b[:44]}")


if __name__ == "__main__":
    asyncio.run(main())
