"""Finite workload scheduling experiment, with explicit synthetic prices."""

import json
from collections import Counter
from decimal import Decimal


def run(order: list[int]) -> dict[str, object]:
    spent = Decimal(0)
    counts: Counter[int] = Counter()
    bound, invoice = Decimal("0.0296"), Decimal("0.0212")
    for owner in order:
        if spent + bound > Decimal("2.5"):
            break
        spent += invoice
        counts[owner] += 1
    return {"accounts_with_first_page": len(counts), "admitted_batches": sum(counts.values()),
        "notices_ready": sum(counts.values()) * 20, "min_batches_per_active_account": min(counts.get(owner,0) for owner in range(100)),
        "spent_eur": str(spent)}


def main() -> None:
    fifo = run([owner for owner in range(100) for _ in range(10)])
    fair = run([owner for _ in range(10) for owner in range(100)])
    assert fifo["accounts_with_first_page"] == 12
    assert fair["accounts_with_first_page"] == 100
    assert fifo["spent_eur"] == fair["spent_eur"]
    assert Decimal(str(fair["spent_eur"])) + 100 * Decimal("0.0125") + Decimal("0.028725") <= 5
    print(json.dumps({"scope":"100 accounts waiting together; ten metadata batches each; no other feature spend", "fifo":fifo,"round_robin":fair,
        "additional_capacity":"one sequential body per account fits the remaining five-euro News envelope in this synthetic workload",
        "limit":"no latency or availability guarantee under arbitrary arrivals, higher prices, provider failures or an exhausted global platform quota"},indent=2))


if __name__ == "__main__":
    main()
