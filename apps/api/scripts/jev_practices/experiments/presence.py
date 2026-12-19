"""Does a request need a personal reference resolved? Shipped Choice against a Noul, on 1.14.

The 2026-10-25 audit corpus (52 fictional requests, six languages), copied beside the
rows because the container does not mount ``docs/``. It carries no split: even ranks
calibrate, odd ranks are held out. The Noul is the 2026-10-11 candidate, measured then
on jev-1.13.0 and not since.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.jev_practices.trial import Trial, read_json

CORPUS = Path("/app/.tmp/jev-practices/corpora/presence_corpus.json")


async def trials() -> list[Trial]:
    """Every request, under the shipped Choice and the candidate Noul."""
    from scripts.jev_alignment import candidates
    from src.domains.agents.prompts.prompt_loader import load_prompt

    shipped = json.loads(load_prompt("jev_memory_reference_presence_question", version="v1"))
    out: list[Trial] = []
    cases = read_json(CORPUS)["cases"]
    for index, case in enumerate(cases):
        common: dict[str, Any] = {
            "exp": "presence",
            "case": f"p{index:02d}",
            "split": "calibration" if index % 2 == 0 else "holdout",
            "state": {"query": case["query"], "account_owner_identity_known": True},
            "gold": {"absent": case["gold"] == "absent"},
            "meta": {"lang": case["language"]},
        }
        out.append(Trial(variant="current", specs={"selection": shipped}, **common))
        out.append(Trial(variant="noul", specs=candidates.memory_presence(), **common))
    return out
