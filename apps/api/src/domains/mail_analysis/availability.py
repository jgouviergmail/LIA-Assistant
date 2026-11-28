"""Whether the instance offers the inbox analysis now, and whether a person turned theirs on.

Two bounds of the instance, the smallest wins (``feature_switches``): the deployment's ceiling
(``MAIL_ANALYSIS_ENABLED``) and the operator's switch inside it
(``PlatformCapability.MAIL_ANALYSIS``). The sweep asks it at every tick and before every
person, the panel at every reading; a person's own switch is theirs, read beside it — by the
turn that decides whether the assistant is offered the analysis' rows (``switched_on_by``).
"""

from __future__ import annotations

from uuid import UUID

from src.core.config import settings
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.infrastructure.database.session import get_db_context


async def analysis_available() -> bool:
    """Whether the analysis may read a mailbox or ask a model now."""
    return settings.mail_analysis_enabled and await is_capability_enabled(
        PlatformCapability.MAIL_ANALYSIS
    )


async def switched_on_by(owner: UUID) -> bool:
    """Whether the person turned their analysis on — never asked is off.

    Args:
        owner: The account.

    Returns:
        True when their preferences row says the analysis is on.
    """
    async with get_db_context() as db:
        preferences = await MailAnalysisPreferencesRepository(db).of(owner)
    return bool(preferences and preferences.enabled)


__all__ = ["analysis_available", "switched_on_by"]
