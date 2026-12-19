"""Meeting template selection: the shipped request, replayed on its nineteen cases.

The candidates are the built-in templates automatic selection may choose from, read as
the product reads them for the proof account; the question is captured from
``select_template_with_jev`` itself. Switched off in production until this review.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import patch

from scripts.jev_practices.trial import Trial


async def trials() -> list[Trial]:
    """Every fixture transcript, under the shipped Choice (``none`` last)."""
    from scripts.jev_alignment import compare
    from scripts.proof_account import proof_user
    from src.domains.meetings import jev_selection
    from src.domains.meetings.template_service import MeetingTemplateService
    from src.infrastructure.database import get_db_context
    from src.infrastructure.database.registry import import_all_models

    # The ORM is read before the engine opens: every mapper must be known first.
    import_all_models()
    cases = compare._load(compare.FIXTURES / "jev_meeting_cases.json")
    by_language: dict[str, list[Any]] = {}
    async with get_db_context() as db:
        owner = (await proof_user(db)).id
        service = MeetingTemplateService(db)
        for language in sorted({case["language"] for case in cases}):
            by_language[language] = await service.candidates(owner, language)
    out: list[Trial] = []
    for case in cases:
        candidates = by_language[case["language"]]
        capture = compare.Capture()
        with (
            patch.object(jev_selection, "choose_with_jev", capture.one),
            patch.object(jev_selection, "count_jev_outcome", lambda *args, **kwargs: None),
            patch.object(jev_selection, "record_action", compare._noop),
        ):
            await jev_selection.select_template_with_jev(
                meeting_id=uuid.uuid4(),
                user_id=owner,
                run_id="jev-practices",
                candidates=candidates,
                excerpt=case["transcript"],
                calendar_title=case.get("calendar_title"),
            )
        if not capture.calls:
            continue
        call = capture.calls[0]
        out.append(
            Trial(
                exp="meeting",
                case=case["id"],
                split="all",
                variant="current",
                state=call["state"],
                specs={"selection": compare._dump(call["questions"]["selection"])},
                gold={
                    "expected": case["expected"],
                    "keys": {f"c{i}": str(item.ref) for i, item in enumerate(candidates)},
                },
                meta={"lang": case["language"]},
            )
        )
    return out
