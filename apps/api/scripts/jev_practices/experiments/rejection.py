"""Does a reply refuse every proposed action? Shipped Choice against a Noul, on 1.14.

The 2026-10-25 audit corpora (26 calibration and 24 held-out fictional replies, six
languages), copied beside the rows because the container does not mount ``docs/``. The
Noul is the 2026-10-11 candidate, measured then on jev-1.13.0 and not since.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.jev_practices.trial import Trial, read_json

CORPUS = Path("/app/.tmp/jev-practices/corpora/rejection_corpora.json")


async def trials() -> list[Trial]:
    """Every reply, under the shipped Choice and the candidate Noul."""
    from scripts.jev_alignment import candidates
    from src.domains.agents.prompts.prompt_loader import load_prompt

    shipped = json.loads(load_prompt("jev_hitl_rejection_question", version="v1"))
    corpora = read_json(CORPUS)
    out: list[Trial] = []
    for split in ("calibration", "holdout"):
        for index, case in enumerate(corpora[split]):
            common: dict[str, Any] = {
                "exp": "rejection",
                "case": f"{split[0]}{index:02d}",
                "split": split,
                "state": {"user_reply": case["reply"], "pending_actions": case["pending_actions"]},
                "gold": {"reject": case["gold"] == "reject_all", "label": case["gold"]},
            }
            out.append(Trial(variant="current", specs={"selection": shipped}, **common))
            out.append(Trial(variant="noul", specs=candidates.hitl_rejection(), **common))
    return out
