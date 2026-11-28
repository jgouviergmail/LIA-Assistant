"""One nonce consumption and provider exchange for ordinary and private Live owners."""

import asyncio
import hmac
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.domains.live.binding import quarantine_uncertain
from src.domains.live.errors import (
    raise_live_credential_invalid,
    raise_live_provider_refused,
    raise_live_session_not_found,
)
from src.domains.live.providers import LiveProvider, LiveSetupInputs, OfferExchanging
from src.domains.live.schemas import LiveOfferRequest, LiveOfferResponse
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.infrastructure.observability.metrics_live import live_offer_exchanges_total
from src.infrastructure.streaming.reservation_work import require_live_work

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


async def exchange_owned_offer(
    db: AsyncSession,
    store: LiveSessionStore,
    record: LiveSessionRecord,
    provider: LiveProvider,
    api_key: str,
    inputs: LiveSetupInputs,
    payload: LiveOfferRequest,
    *,
    language: str,
) -> LiveOfferResponse:
    """Consume once before sending; a lost answer never authorizes a second paid connection."""
    if provider.connection != "offer" or not isinstance(provider, OfferExchanging):
        live_offer_exchanges_total.labels(provider=record.provider, outcome="refused").inc()
        raise_live_provider_refused(language, "not an offer connection")
    now = datetime.now(UTC)
    if (
        record.nonce is None
        or not hmac.compare_digest(record.nonce, payload.credential)
        or record.nonce_until is None
        or now >= record.nonce_until
    ):
        live_offer_exchanges_total.labels(provider=record.provider, outcome="refused").inc()
        raise_live_credential_invalid(language)
    await db.commit()
    if not await store.rewrite(replace(record, nonce=None, nonce_until=None), now=now):
        raise_live_session_not_found(language)
    await require_live_work()
    try:
        answer = await provider.exchange_offer(
            api_key, inputs, payload.sdp, timeout=settings.live_probe_timeout_seconds
        )
    except asyncio.CancelledError as exc:
        await quarantine_uncertain(exc)
        raise
    except Exception as exc:
        await quarantine_uncertain(exc)
        live_offer_exchanges_total.labels(provider=record.provider, outcome="provider_error").inc()
        logger.warning("live_offer_exchange_failed", error_type=type(exc).__name__)
        raise_live_provider_refused(language, type(exc).__name__)
    await require_live_work()
    live_offer_exchanges_total.labels(provider=record.provider, outcome="ok").inc()
    logger.info("live_offer_exchanged", session_id=record.session_id, provider=record.provider)
    return LiveOfferResponse(sdp=answer)
