"""What a run of the two benches is asked, refused rather than read short.

A name nobody knows would make a run silently smaller than the one asked, and a model
without a tariff a budget that bounds nothing: both stop a run before its first call.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import Final

from scripts.llm_families import Family
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur

#: The one provider whose models run on the host: an answer of theirs costs nothing.
_LOCAL_PROVIDER: Final = "ollama"
#: Enough tokens for any tariff to show.
_A_MILLION: Final = 1_000_000


def chosen(told: str | None, known: Collection[str], *, what: str) -> list[str]:
    """The names a run is asked for, in the order told and each once.

    Args:
        told: The comma-separated names of an option, or None for every known one.
        known: The names that exist.
        what: What the names are, for the refusal.

    Returns:
        The names.

    Raises:
        SystemExit: A name nobody knows.
    """
    if told is None:
        return list(known)
    names = list(dict.fromkeys(name.strip() for name in told.split(",")))
    unknown = [name for name in names if name not in known]
    if unknown:
        raise SystemExit(f"unknown {what} {unknown} (one of {', '.join(known)})")
    return names


def refuse_unpriced(families: Iterable[Family]) -> None:
    """Refuse a run one of whose models has no tariff: its budget would bound nothing.

    Args:
        families: The families the run would ask (the pricing cache must be loaded).

    Raises:
        SystemExit: A model that costs nothing as far as LIA knows.
    """
    unpriced = sorted(
        {
            f"{provider}:{model}"
            for provider, model, _ in families
            if provider != _LOCAL_PROVIDER
            and get_cached_cost_usd_eur(model, _A_MILLION, _A_MILLION)[1] == 0
        }
    )
    if unpriced:
        raise SystemExit(f"no tariff for {', '.join(unpriced)}: the budget would bound nothing")
