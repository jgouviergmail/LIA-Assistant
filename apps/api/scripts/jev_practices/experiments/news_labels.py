"""News categories and the advertising judgement: the shipped request, replayed.

Every article of ``scripts/news/labels_corpus/`` — ``calibration``, where the conditions
and the two margins were chosen, and ``holdout``, read once they were frozen — asked
exactly as a labelling pass asks it: one article per request, the versioned conditions,
the state the usage builds (``domains/news/labels/conditions.py``).

The production-door instrument is ``scripts/news/measure_labels.py`` (one draw, the
verdict at the stored margins). This experiment keeps the RAW probabilities of several
draws instead, so the same states answer under two model versions (``run.py --model``)
and a margin is read against the movement between draws.
"""

from __future__ import annotations

from scripts.jev_practices.trial import Trial


async def trials() -> list[Trial]:
    """Every corpus article, under the conditions a pass asks."""
    from scripts.news.measure_labels import SPLITS, load
    from src.domains.news.labels.conditions import NEWS_CONDITIONS, article_state

    specs = {key: question.model_dump() for key, question in NEWS_CONDITIONS.items()}
    return [
        Trial(
            exp="news_labels",
            case=f"{split}:{article.id}",
            split=split,
            variant="current",
            state=article_state(article.title, article.lead, article.language),
            specs=specs,
            gold={
                "expected": sorted(article.expected),
                "accepted": sorted(article.accepted),
                "advertising": article.advertising,
            },
            meta={"lang": article.language},
        )
        for split in SPLITS
        for article in load(split)
    ]
