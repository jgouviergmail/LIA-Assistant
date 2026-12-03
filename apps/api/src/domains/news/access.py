"""Fresh database authority at every external-work boundary; records remain independently readable."""

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability


async def news_enabled(db: AsyncSession, *, enrichment: bool = False) -> bool:
    """Use the operator's current SQL value, with no Redis/network wait inside a transaction."""
    try:
        await require_capability_fresh(db, PlatformCapability.NEWS)
        if enrichment:
            await require_capability_fresh(db, PlatformCapability.NEWS_AI)
    except CapabilityAdmissionError as exc:
        if exc.reason == "CAPABILITY_DISABLED":
            return False
        raise
    return True
