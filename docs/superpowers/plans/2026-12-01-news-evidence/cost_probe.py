"""Compare a proposed arithmetic seam with the existing cost-bound function.

No model/client is constructed. Tariffs are explicit synthetic test inputs.
"""

import json
from decimal import Decimal
from itertools import product

from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.proactive_discussions import finance_permit
from src.infrastructure.cache.pricing_cache import CachedModelPrice


def bound(incoming: Decimal, outgoing: Decimal, inputs: int, outputs: int, write: Decimal) -> Decimal:
    return (incoming*inputs*write + outgoing*outputs)/Decimal(1_000_000)*Decimal("1.25")


def main() -> None:
    original = finance_permit.get_cached_model_price
    cases = 0
    try:
        for inp, out, write, tokens, cap, slot in product((0.1,1.0),(0.4,5.0),(1.0,1.25,2.0),(0,100,10000),(1,4096),(False,True)):
            price=CachedModelPrice(inp,out,inp,cache_write_multiplier=write,
                time_slots=[{"input_unit_price":inp*2,"output_unit_price":out*3}] if slot else None)
            finance_permit.get_cached_model_price = lambda model: price
            config=LLM_DEFAULTS["discussion_decision"].model_copy(update={"max_tokens":cap})
            actual=finance_permit.upper_model_cost(config,tokens)
            expected=bound(Decimal(str(inp*(2 if slot else 1))),Decimal(str(out*(3 if slot else 1))),tokens,cap,Decimal(str(write)))
            assert actual == expected, (actual, expected)
            cases += 1
        price=CachedModelPrice(1.0,0.0,1.0,cache_write_multiplier=1.25,cache_write_extended_multiplier=2.0)
        finance_permit.get_cached_model_price = lambda model: price
        config=LLM_DEFAULTS["discussion_decision"].model_copy(update={"max_tokens":1})
        existing=finance_permit.upper_model_cost(config,100000)
        extended_invoice=Decimal("0.2")
        proposed=bound(Decimal(1),Decimal(0),100000,1,Decimal(2))
        assert existing < extended_invoice <= proposed
        print(json.dumps({"existing_function_equivalence_cases":cases,
            "extended_cache_counterexample":{"existing_short_bound_usd":str(existing),"extended_invoice_usd":str(extended_invoice),"news_conservative_bound_usd":str(proposed)},
            "interpretation":"The existing short-cache policy is preserved by extraction; News must explicitly select the greatest applicable cache-write multiplier. This does not prove a current Discussions call requests an extended cache."},indent=2))
    finally:
        finance_permit.get_cached_model_price=original


if __name__ == "__main__":
    main()
