"""Use case 2: is each sentence of a written text supported by the facts it cites?

The radio verifier already asks it line by line (one Noul per line, a doubt band). Its
shipped request is replayed on jev-1.14.0 over the two radio fixtures: the measure of
what the same pattern would give any text LIA writes unattended from a fact pack.
"""

from __future__ import annotations

from scripts.jev_practices.trial import Trial


async def trials() -> list[Trial]:
    """Every radio script of the fixtures, under the shipped per-line Nouls."""
    from scripts.jev_alignment import compare

    return [
        Trial(
            exp="verification",
            case=item.id,
            split=item.split,
            variant="current",
            state=item.state,
            specs=item.current,
            gold=item.gold,
        )
        for item in compare.radio()
    ]
