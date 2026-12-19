"""What a live session's model costs, read from the tariff table (ADR-300 wave 3).

The live mode runs on the PERSON's own key, so the platform records, accounts
and bills nothing of it (`cost_bearers`) — but a person watching a session
still deserves to see what it is costing THEM. The browser counts the
provider's own usage reports and multiplies them by the rates published here:
the tariff the administrator declared under « LLM pricing », the one authority
the platform has on what a model costs. Indicative by construction, never
persisted.

Two consequences, both the owner's rule (2026-09-19): the models a person may
pick in the Live settings are those DECLARED in the tariff table (a discovered
name with no tariff is named as such, never offered in silence), and a session
on an undeclared model is refused with the same word. « Declared » means the
tariff can price a live session: a time-billed unit, or a token-billed tariff
WITH its audio pair — the text rates alone would leave every turn's cost
unavailable and a spend ceiling unenforceable.

A token the provider reads from its cache costs less (Gemini Live 1, read
2026-12-17: « Implicit caching only (95% discount) »). The vendor states ONE
discount for every modality — its 0.0375 text, 0.15 audio and 0.05 image cache
prices are each 5 % of the input price — so the tariff's text pair carries it:
:func:`cache_ratio`, read by the browser's meter and the Theatre's mirror alike.
A vendor whose cache discount differed by modality would need a price per
modality; none LIA offers in the live mode does.
"""

from __future__ import annotations

from collections.abc import Iterable

from src.domains.live.schemas import LiveRates
from src.infrastructure.cache.pricing_cache import (
    CachedModelPrice,
    get_cached_model_price,
    get_cached_usd_eur_rate,
)

__all__ = ["cache_ratio", "is_priced", "rates_for", "split_priced"]


def cache_ratio(rates: LiveRates) -> float:
    """What a cached input token costs, as a share of its modality's input rate.

    Args:
        rates: The session's published rates.

    Returns:
        ``cached_input_unit_price / input_unit_price`` when both are stated and
        the cache costs less; 1.0 otherwise — no cache price, a free input, or
        an older server: a cached token is then billed at its full rate, an
        over-report, never an under-report.
    """
    cached = rates.cached_input_unit_price
    if cached is None or rates.input_unit_price <= 0 or cached >= rates.input_unit_price:
        return 1.0
    return cached / rates.input_unit_price


def _prices_a_live_session(price: CachedModelPrice) -> bool:
    """Whether a tariff can price a live session: audio is billed, or the unit is time.

    A token-billed tariff without its audio pair could only price the text
    half of a speech-to-speech session — a meter fed by it would under-report
    or say « unavailable » on every turn, and a ceiling set on it could never
    be enforced. Such a model is not DECLARED for the live mode; the
    administrator adds the pair under LLM pricing.
    """
    if price.pricing_unit != "per_1m_tokens":
        return True
    return price.audio_input_unit_price is not None and price.audio_output_unit_price is not None


def rates_for(model: str) -> LiveRates | None:
    """The published rates of a live model, or None when it has no live tariff.

    Args:
        model: The provider model id the session opens on.

    Returns:
        The tariff's rates with the cached USD→EUR rate, or None when the
        pricing cache is cold, the model undeclared, or its tariff unable to
        price a live session (a token-billed tariff without its audio pair).
    """
    price = get_cached_model_price(model)
    if price is None or not _prices_a_live_session(price):
        return None
    return LiveRates(
        pricing_unit=price.pricing_unit,
        input_unit_price=price.input_unit_price,
        output_unit_price=price.output_unit_price,
        audio_input_unit_price=price.audio_input_unit_price,
        audio_output_unit_price=price.audio_output_unit_price,
        video_input_unit_price=price.video_input_unit_price,
        # The cache's effective text rate: the input rate when none is declared.
        cached_input_unit_price=price.cached_input_unit_price,
        usd_eur_rate=get_cached_usd_eur_rate(),
    )


def is_priced(model: str) -> bool:
    """Whether the tariff table declares this model FOR THE LIVE MODE (exact name, else normalised)."""
    return rates_for(model) is not None


def split_priced(names: Iterable[str]) -> tuple[list[str], list[str]]:
    """Partition discovered model names into the declared and the undeclared.

    Args:
        names: What the person's key discovers.

    Returns:
        ``(priced, unpriced)``, each in the input's order.
    """
    priced: list[str] = []
    unpriced: list[str] = []
    for name in names:
        (priced if is_priced(name) else unpriced).append(name)
    return priced, unpriced
