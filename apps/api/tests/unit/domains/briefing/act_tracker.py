"""The weather act's accounting, stood in for: a tracker whose summary the door reads.

A weather door reads what its act cost from the tracker it opened (``RunCost.from_meter`` over the
chat meter's own consolidation) before the act closes; a stand-in tracker must answer that summary
as the real one does, a ``TokenSummaryDTO``, so the consolidation under test is the real one.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from src.domains.chat.schemas import TokenSummaryDTO


def enter_act(
    spend: MagicMock, *, google_requests: int = 0, google_cost_eur: float = 0.0
) -> MagicMock:
    """Make a patched ``out_of_turn_spend`` open an act whose tracker billed what is given.

    Args:
        spend: The patch of ``out_of_turn_spend``.
        google_requests: The billed Google requests the act made.
        google_cost_eur: What they cost, in euros.

    Returns:
        The tracker the act yields.
    """
    tracker = MagicMock()
    tracker.get_summary_dto.return_value = TokenSummaryDTO(
        tokens_in=0,
        tokens_out=0,
        tokens_cache=0,
        cost_eur=0.0,
        message_count=0,
        google_api_requests=google_requests,
        google_api_cost_eur=google_cost_eur,
    )
    spend.return_value.__aenter__ = AsyncMock(return_value=tracker)
    spend.return_value.__aexit__ = AsyncMock(return_value=False)
    return tracker
