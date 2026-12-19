"""HITL exclusion (« all of them except … »): the shipped request, replayed.

The two fixtures of the usage (sixteen calibration and sixteen held-out lists), asked
exactly as ``jev_item_filter.try_filter_items`` asks them: one Choice per item and one
on the scope of the reference. Switched off in production until this review.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from scripts.jev_practices.trial import Trial


async def trials() -> list[Trial]:
    """Every fixture list, under the shipped questions."""
    from scripts.jev_alignment import compare
    from src.domains.agents.services.hitl import jev_item_filter as module

    out: list[Trial] = []
    for split, name in (
        ("calibration", "jev_hitl_cases.json"),
        ("holdout", "jev_hitl_holdout.json"),
    ):
        for case in compare._load(compare.FIXTURES / name):
            capture = compare.Capture()
            with (
                patch.object(
                    module,
                    "runtime_context_if_running",
                    return_value=SimpleNamespace(user_id=compare.OWNER),
                ),
                patch.object(module, "choose_many_with_jev", capture.many),
                patch.object(module, "_record_result", compare._noop),
            ):
                await module.try_filter_items(case["items"], case["criterion"], "practices")
            if not capture.calls:
                continue
            call = capture.calls[0]
            out.append(
                Trial(
                    exp="exclusion",
                    case=f"{name}:{case['id']}",
                    split=split,
                    variant="current",
                    state=call["state"],
                    specs={key: compare._dump(q) for key, q in call["questions"].items()},
                    gold={"keep": case.get("keep"), "count": len(case["items"])},
                    meta={"criterion": case["criterion"]},
                )
            )
    return out
