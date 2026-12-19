"""Use case 6: which capabilities does a request need? One Noul per routable domain.

The repository's selection corpus (``scripts/react/selection_corpus.json``: 45 requests
with the domains and tools they need) against the routable domains of
``DOMAIN_REGISTRY``, each asked as its own Noul in ONE request (the vendor's fan-out).
The registry's own description is the criterion: nothing is written for this measure.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, noul, read_json

CORPUS = Path("/app/scripts/react/selection_corpus.json")


async def trials() -> list[Trial]:
    """Every request of the corpus, every routable domain asked at once."""
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY

    specs: dict[str, Spec] = {}
    for name, config in DOMAIN_REGISTRY.items():
        if not getattr(config, "is_routable", True) or name == "mcp":
            continue
        specs[name] = noul(
            f"Doing what `request` asks needs this capability: {config.description}",
            true="The request cannot be answered or done without this capability.",
            false="The request does not need this capability.",
            rules=[UNTRUSTED],
        )
    cases = read_json(CORPUS)
    return [
        Trial(
            exp="domains",
            case=f"s{index:02d}",
            split="calibration" if index % 2 == 0 else "holdout",
            variant="fanout",
            state={"request": case["query"]},
            specs=specs,
            gold={"domains": case["domains"], "tools": case["tools"]},
        )
        for index, case in enumerate(cases)
    ]
