"""A DIRECT session's agent is prepared while its mandate renders (latency lot, 2026-12-16).

Measured in dev on the two agent-bound vendors: the agent's preparation took 1.5 to
2.2 seconds and the direct mandate 0.6 second (the context, its agenda first), one
after the other. The preparation reads the model, the tools and the expression —
never the instruction — so it runs on the opening's tools, derived ONCE, while the
mandate renders from the same tools; the claim and the credential still wait for
both, so the agent is ready before anything is claimed or minted.

The two branches share no database session: the person's personality is read
before they start, the preparation touches the request's session only once the
vendor answered, and the mandate's readers open their own.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from src.domains.live import direct_mandate
from src.domains.live.direct_mandate import direct_inputs, direct_tool_specs
from src.domains.live.opening_clock import OpeningClock, agent_phase_name
from src.domains.live.providers import AgentSyncing, AudioTransport
from src.domains.live.setup_render import render_setup_inputs
from src.domains.voice.expressive_cues import CueDialect

if TYPE_CHECKING:
    from src.domains.connectors.models import Connector
    from src.domains.live.providers import LiveProvider, LiveSetupInputs
    from src.domains.live.schemas import LiveConnectorSettings, LiveSessionMode
    from src.domains.live.service import LiveService
    from src.domains.users.models import User


async def render_beside_agent(
    service: LiveService,
    provider: LiveProvider,
    connector: Connector,
    api_key: str,
    clock: OpeningClock,
    *,
    agent_inputs: LiveSetupInputs,
    render: Coroutine[Any, Any, LiveSetupInputs],
    language: str,
) -> LiveSetupInputs:
    """Render the mandate while the agent is prepared; answer the rendered setup.

    A refused preparation cancels the render — its words would serve nothing. A
    failed render never cuts the preparation mid-write: it is awaited, its holding
    kept on the connector, then the render's failure is raised. A cancelled request
    cancels and joins both.

    Args:
        service: The Live service (its ``_sync_agent`` is the one preparation door).
        provider: The session's agent-bound provider.
        connector: The person's connector of that provider.
        api_key: The person's key.
        clock: The opening's clock (``render`` and ``agent_sync`` run side by side).
        agent_inputs: The setup the agent is prepared on: the opening's tools, an
            empty mandate.
        render: The mandate's rendering, on the same tools.
        language: The refusals' language.

    Returns:
        The rendered setup.

    Raises:
        LiveRefusedError: The preparation's refusal, before the render's failure.
    """
    rendering = asyncio.create_task(clock.timed("render", render))
    preparing = asyncio.create_task(
        clock.timed(
            agent_phase_name(provider),
            service._sync_agent(provider, connector, api_key, agent_inputs, language=language),
        )
    )
    try:
        done, _ = await asyncio.wait({rendering, preparing}, return_when=asyncio.FIRST_EXCEPTION)
        if preparing in done and preparing.exception() is not None:
            rendering.cancel()
        await asyncio.wait({preparing})
    finally:
        for task in (rendering, preparing):
            if not task.done():
                task.cancel()
        await asyncio.gather(rendering, preparing, return_exceptions=True)
    preparing.result()
    return rendering.result()


@dataclass(frozen=True)
class SetupRequest:
    """What an opening's setup is rendered for: the session's mode, its person's clock, its wire."""

    mode: LiveSessionMode
    language: str
    timezone: str
    display_name: str
    now: datetime
    cue_dialect: CueDialect
    audio_transport: AudioTransport
    #: A DIRECT session's context block, read from the opening's first instant
    #: (:func:`context_read_ahead`), or None to read it while rendering.
    context: asyncio.Task[str] | None = None


@asynccontextmanager
async def context_read_ahead(
    user_id: UUID, mode: LiveSessionMode, *, language: str, timezone: str
) -> AsyncIterator[asyncio.Task[str] | None]:
    """A DIRECT session's context block, read from the opening's first instant.

    The block — memories, agenda, reminders, the exchanges — is the mandate's
    longest read (the agenda alone 0.42 to 0.54 s, measured 2026-12-17) and needs
    nothing the opening reads first: neither the key, nor the engine's expression
    (an agent read on ElevenLabs, 0.2 s), nor the personality. Read beside them,
    it no longer waits for them. Its readers open their own sessions. A read the
    opening never awaits — it failed or was cancelled first — is cancelled and
    joined when the block closes.

    Yields:
        The read, or None for a delegated session (its mandate has no such block).
    """
    if mode != "direct":
        yield None
        return
    # Through its module: the one seam the tests replace it at.
    read = asyncio.ensure_future(
        direct_mandate.direct_context(user_id, language=language, timezone=timezone)
    )
    try:
        yield read
    finally:
        read.cancel()
        await asyncio.gather(read, return_exceptions=True)


async def prepared_setup(
    service: LiveService,
    user: User,
    connector: Connector,
    provider: LiveProvider,
    chosen: LiveConnectorSettings,
    api_key: str,
    clock: OpeningClock,
    request: SetupRequest,
) -> LiveSetupInputs:
    """The opening's setup, rendered, with the person's agent prepared for it.

    A DIRECT session on an agent-bound provider renders its mandate while the agent
    is prepared on the same tools (:func:`render_beside_agent`); any other renders
    first — its mandate is cheap — then prepares (a no-op off an agent).

    Returns:
        The setup the session claims and mints with.
    """
    with clock.phase("render"):
        personality = await service._personality_of(user.id)
        psyche_block = await service._inner_state_of(user.id, request.timezone)
        specs = (
            await direct_tool_specs(frozenset(user.phone_disabled_domains or ()), user.id)
            if request.mode == "direct" and isinstance(provider, AgentSyncing)
            else None
        )
        # Every read above ends before a vendor is asked (ADR-304).
        await service.db.commit()

    async def render() -> LiveSetupInputs:
        rendered = await render_setup_inputs(
            service.connectors,
            provider,
            user,
            chosen,
            mode=request.mode,
            language=request.language,
            timezone=request.timezone,
            display_name=request.display_name,
            now=request.now,
            personality=personality,
            psyche_block=psyche_block,
            cue_dialect=request.cue_dialect,
            direct_specs=specs,
            direct_context_text=None if request.context is None else await request.context,
        )
        return replace(rendered, audio_transport=request.audio_transport)

    if specs is not None:
        agent_inputs = direct_inputs(
            model=chosen.model,
            voice=chosen.voice,
            thinking_level=chosen.thinking_level,
            preferences=service.connectors.preferences(user),
            specs=specs,
            mandate="",
            cue_dialect=request.cue_dialect,
        )
        return await render_beside_agent(
            service,
            provider,
            connector,
            api_key,
            clock,
            agent_inputs=replace(agent_inputs, audio_transport=request.audio_transport),
            render=render(),
            language=request.language,
        )
    inputs = await clock.timed("render", render())
    await clock.timed(
        agent_phase_name(provider),
        service._sync_agent(provider, connector, api_key, inputs, language=request.language),
    )
    return inputs


__all__ = ["SetupRequest", "prepared_setup", "render_beside_agent"]
