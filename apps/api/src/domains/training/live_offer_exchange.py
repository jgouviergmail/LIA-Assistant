"""Private WebRTC exchange: reread authorized encrypted context instead of caching its words."""

import asyncio
from dataclasses import replace
from uuid import UUID

from src.core.conversation_execution import ExecutionRevoked, TrainingLiveTarget
from src.domains.connectors.models import ConnectorType
from src.domains.live.binding import session_work
from src.domains.live.offer_exchange import exchange_owned_offer
from src.domains.live.providers import live_provider_of
from src.domains.live.schemas import LiveOfferRequest, LiveOfferResponse
from src.domains.live.service import LiveService
from src.domains.training.active_context import read_active_context
from src.domains.training.live_inputs import input_digest, private_inputs
from src.domains.training.live_voice import spoken_setup
from src.domains.users.models import User


async def exchange_private_offer(
    service: LiveService,
    user: User,
    session: UUID,
    request: LiveOfferRequest,
    *,
    language: str,
) -> LiveOfferResponse:
    """The private route cannot spend an ordinary nonce or read ordinary context."""
    async with session_work(
        service, user, session.hex, language=language, purpose="training"
    ) as work:
        target = work.admission.destination
        if not isinstance(target, TrainingLiveTarget):
            raise ExecutionRevoked()
        record = await service._owned_record(
            user, session.hex, language=language, purpose="training"
        )
        connector = await service.connectors.connector_of(user, record.provider, language=language)
        chosen = service.connectors.connector_settings(connector)
        # An intervening model preference cannot change what the opening authorized.
        if chosen.model != record.model:
            raise ExecutionRevoked()
        _, _, _, content = await read_active_context(
            service.db, user.id, target.attempt_id, live=True
        )
        inputs = replace(
            await asyncio.to_thread(
                private_inputs,
                chosen,
                service.connectors.preferences(user),
                content,
                target.feature,
                language,
            ),
            audio_transport="webrtc",
        )
        provider = live_provider_of(ConnectorType(connector.connector_type), chosen.model)
        key = await service.connectors.api_key_of(user.id, ConnectorType(connector.connector_type))
        # The voice the opening chose is chosen again by the same door: the
        # digest then covers it, and no transaction is held while it is read.
        await service.db.commit()
        inputs, _ = await spoken_setup(provider, key, inputs, content)
        if input_digest(inputs) != record.training_setup_digest:
            raise ExecutionRevoked()
        return await exchange_owned_offer(
            service.db,
            await service._store(),
            record,
            provider,
            key,
            inputs,
            request,
            language=language,
        )
