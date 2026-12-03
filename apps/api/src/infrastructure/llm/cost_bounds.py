"""Pure tariff arithmetic; callers own the tariff choice and admission policy."""

from decimal import Decimal


def token_cost_bound(
    *,
    input_rate: Decimal,
    output_rate: Decimal,
    input_tokens: int,
    output_tokens: int,
    cache_write_multiplier: Decimal,
    margin: Decimal,
) -> Decimal:
    """Bound a token-priced call in the currency of its per-million-token tariff.

    Args:
        input_rate: Highest applicable input tariff per million tokens.
        output_rate: Highest applicable output tariff per million tokens.
        input_tokens: Whole measured request, including framing.
        output_tokens: The output priced, reasoning included: the full configured allowance
            for a ceiling, or the size a caller declares it holds for.
        cache_write_multiplier: Highest applicable cache-write multiplier.
        margin: Explicit framing/tokenizer safety factor, at least one.

    Returns:
        Exact decimal upper bound, without currency conversion or rounding down.

    Raises:
        ValueError: A rate is nonfinite, negative, or would discount the bound.
    """
    rates = (input_rate, output_rate, cache_write_multiplier, margin)
    if not all(rate.is_finite() and rate >= 0 for rate in rates):
        raise ValueError("invalid_cost_bound_rate")
    if input_tokens < 0 or output_tokens < 0 or cache_write_multiplier < 1 or margin < 1:
        raise ValueError("invalid_cost_bound_input")
    return (
        (input_rate * input_tokens * cache_write_multiplier + output_rate * output_tokens)
        / Decimal(1_000_000)
        * margin
    )
