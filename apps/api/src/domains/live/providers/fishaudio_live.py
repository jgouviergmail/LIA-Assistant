"""Fish Audio Agents as a live provider (ADR-393): the person's own agent, LIA's prompt.

The fourth provider of ADR-299/ADR-300 and the second whose « model » is an
AGENT of the person's: they pick one agent of their Fish Audio workspace, and
everything but the prompt and LIA's tools stays on the Fish Audio
portal — the model behind the agent, the voice, the language, the turn-taking,
the opening (owner decision 2026-12-17: its first-message prompt, interruptible).
What differs from the first agent-bound provider is the vendor's, MEASURED on
the real API (2026-11-18):

- **an agent runs its last PUBLISHED version.** The tools LIA attaches are
  written by ONE atomic publication, only when the version that runs lacks
  them, and never over the person's own unpublished edits (``voice_sessions/fishaudio_workspace``) — a start refused for that
  says so in the person's language (:class:`LiveAgentNotReady`);
- **the session is created by the API, not by the browser.** ``mint`` posts
  the prompt override on the person's key and hands the browser the vendor's
  session token whole (a LiveKit room and its join token, good for one
  connection within five minutes); the browser replays no setup frame, and a
  session nobody joined is not billed, so the activation probe creates one and
  ends it;
- **the model delegates by a blocking CLIENT tool** the browser answers
  (``client_tool.call`` → ``client_tool.result``): the agent waits for the
  result in silence, within the vendor's bound — the ``tool`` delegation wire,
  ``async_delegation`` false;
- no resumption, no VAD setting, no delivery scheduling, no idle signal, one
  audio wire (WebRTC).

The platform prices NOTHING of it (owner rule 2026-09-20): the session is on
the person's own key. ``billing = "vendor"``: the meter shows the clock alone,
and at the end the vendor's record of the session is read
(``GET /v1/agent/sessions/{id}``). It states a duration and the models that
answered; it states NO total — the per-minute charge appears in no field — so
the bill shown names the duration and never an amount the vendor did not give.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, Final
from urllib.parse import urlsplit

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    FISHAUDIO_AGENT_REALTIME_MODE,
    FISHAUDIO_AGENT_REALTIME_MODEL,
    FISHAUDIO_AGENT_SESSION_OVERRIDES,
    FISHAUDIO_AGENT_TOOL_WAIT_MARGIN_SECONDS,
    FISHAUDIO_AGENTS_LIVEKIT_HOST,
    FISHAUDIO_AGENTS_TRANSPORT,
    FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY,
    FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY,
    FISHAUDIO_LIVE_TOOL_STAMPS_TRUST_SECONDS,
    FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY,
    FISHAUDIO_LIVE_TOOLS_METADATA_KEY,
    LIVE_PORTAL_VOICE,
)
from src.core.i18n_types import Language
from src.core.training import VoiceGender
from src.domains.connectors.models import ConnectorType
from src.domains.live.providers import fishaudio_isolated, fishaudio_voices
from src.domains.live.providers.agent_tool_sets import (
    declarations_of,
    held_sets,
    lia_tool_names,
    recorded_tool_ids,
    retire_previous,
    set_kind_of,
    tools_fingerprint,
)
from src.domains.live.providers.protocol import (
    AudioTransport,
    CredentialHolder,
    LanguageVoice,
    LiveAgentNotReady,
    LiveBilling,
    LiveConnection,
    LiveCredential,
    LiveDelegationWire,
    LiveModelCapabilities,
    LiveSetupInputs,
    VoiceLanguageBinding,
)
from src.domains.live.providers.vendor_llm_usage import fishaudio_llm_usage
from src.domains.live.schemas import (
    LiveModel,
    LiveModelCapabilitiesResponse,
    LiveVendorBill,
    LiveVoicesResponse,
)
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice.fishaudio.voices import FishVoicesError
from src.domains.voice_sessions import tool_sets
from src.domains.voice_sessions.fishaudio_workspace import (
    FishAudioAgentNotReady,
    adopted_set,
    grant_overrides,
    hold_set,
    kept_stamps,
    publish_requirements,
    read_opening,
    read_published,
    release_left,
    repaired_set,
    require_settled_draft,
    session_requirements,
)
from src.domains.voice_sessions.mandate import neutralise_vendor_syntax
from src.infrastructure.llm.providers.fishaudio_agents import (
    FISHAUDIO_AGENTS_FAILURES,
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from src.infrastructure.observability.metrics_live import live_agent_tools_swept_total

logger = structlog.get_logger(__name__)

#: The publication state of an agent that has a version to run.
_PUBLISHED: Final = "live"
#: The engine whose voice is its own, whatever the TTS model beside it.
_SPEECH_ENGINE: Final = "live3"
#: The statuses of a session the vendor has finished with.
_SETTLED_STATUSES: Final = frozenset({"completed", "failed"})
#: What the settings show for an agent that has no version to run.
_UNPUBLISHED_WORDS: Final = (
    "the agent has no published version; publish it on the Fish Audio portal"
)
#: What the browser is told beside the credential: how long a tool may take.
SETUP_TOOL_TIMEOUT_KEY: Final = "client_tool_timeout_seconds"
#: What reading the voice of a practised language may fail with: the person's
#: agent (never published, refused, unanswered) or the vendor's voice library.
_VOICE_READ_FAILURES: Final[tuple[type[Exception], ...]] = (
    FishAudioAgentNotReady,
    FishVoicesError,
    *FISHAUDIO_AGENTS_FAILURES,
)
#: The sample rate of the WebRTC audio tracks a session carries (Opus).
_TRACK_SAMPLE_RATE: Final = 48_000
#: One row for the whole provider (measured 2026-11-18): a blocking client tool,
#: the agent's own reflexes, no resumption, no thinking level.
_CAPABILITIES: Final = LiveModelCapabilities(
    async_delegation=False,
    delivery_scheduling=False,
    reports_idle=False,
    cancels_on_interruption=False,
    configurable_vad=False,
    resumes=False,
    thinking=False,
    direct_tools=True,
    portal_voice=True,
    vendor_billed=True,
)


class FishAudioLiveRefused(Exception):
    """The provider cannot serve a session: a code and LIA's own words, never the key."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def _mapping(value: object) -> dict[str, Any]:
    """The value as a mapping, or an empty one."""
    return value if isinstance(value, dict) else {}


def _recorded_stamps(metadata: dict[str, Any]) -> dict[str, str]:
    """The tool stamps the connector recorded at its last openings (``read_recorded``)."""
    stamps = _mapping(metadata.get(FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY))
    return {tool_id: stamp for tool_id, stamp in stamps.items() if isinstance(stamp, str)}


def _trusted_stamps(metadata: dict[str, Any], fingerprint: str, now: datetime) -> dict[str, str]:
    """The stamps an opening of this set may trust: none once its last full read is a day old.

    A stamp moves with every write the vendor was measured to make; a change it
    would make without moving one would otherwise never be seen. So at least one
    opening a day reads every tool of THIS set in full, as every opening did
    before (``FISHAUDIO_LIVE_TOOL_STAMPS_TRUST_SECONDS``) — the date is the set's,
    never the connector's: a direct session's full read vouches nothing for the
    delegated set.
    """
    read_at = _instant(
        _mapping(metadata.get(FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY)).get(fingerprint)
    )
    if read_at is None or now - read_at > timedelta(
        seconds=FISHAUDIO_LIVE_TOOL_STAMPS_TRUST_SECONDS
    ):
        return {}
    return _recorded_stamps(metadata)


def _stamped(
    metadata: dict[str, Any],
    fingerprint: str,
    trusted: dict[str, str],
    seen: dict[str, str],
    rewritten: Iterable[str],
    now: datetime,
) -> dict[str, Any]:
    """The connector's stamps after an opening, and when each held set was last read in full.

    Read once the opening stored its held sets: only their tools keep a stamp,
    only their fingerprints a date.
    """
    held = _mapping(metadata.get(FISHAUDIO_LIVE_TOOLS_METADATA_KEY))
    read_at = {
        key: value
        for key, value in _mapping(
            metadata.get(FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY)
        ).items()
        if key in held and isinstance(value, str)
    }
    if not trusted:
        read_at[fingerprint] = now.isoformat()
    recorded = recorded_tool_ids(metadata, tools_key=FISHAUDIO_LIVE_TOOLS_METADATA_KEY)
    return {
        FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY: kept_stamps(
            _recorded_stamps(metadata), seen, recorded, rewritten
        ),
        FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY: read_at,
    }


def _text(value: object) -> str | None:
    """A non-empty string, or None."""
    return value if isinstance(value, str) and value else None


def tool_timeout_seconds(inputs: LiveSetupInputs) -> int:
    """How long the agent waits for a tool of this setup, within the vendor's bound.

    A little past the wire's own deadline — the delegation's is a whole chat
    turn (``LIVE_DELEGATION_TIMEOUT_SECONDS``), a direct lookup's one tool
    (``TELEPHONY_LIVE_TOOL_TIMEOUT_SECONDS``): LIA answers at that deadline in
    its own words, and the agent must still be waiting then. Never past the
    vendor's bound for a blocking tool: a deadline set beyond it is cut there,
    and the agent gives up first. ONE reader for the tool body the workspace
    holds AND the wait the browser is told: the two cannot disagree.
    """
    own_deadline = (
        settings.live_delegation_timeout_seconds
        if inputs.tool_declaration is not None
        else settings.telephony_live_tool_timeout_seconds
    )
    return min(
        own_deadline + FISHAUDIO_AGENT_TOOL_WAIT_MARGIN_SECONDS,
        FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    )


def client_tool_body(declaration: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
    """One provider-neutral declaration as a workspace CLIENT tool body.

    The browser answers it (``client_tool.result``) — the tool door on a direct
    session, the delegation bridge on a delegated one — so the agent expects a
    response and waits for it, bounded.
    """
    return {
        "name": declaration["name"],
        "description": declaration["description"],
        "tool_type": "client",
        "parameters": declaration["parameters"],
        "expects_response": True,
        "timeout_seconds": min(timeout_seconds, FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS),
    }


def set_bodies(inputs: LiveSetupInputs) -> list[dict[str, Any]]:
    """The workspace bodies of a setup's set, in the declarations' order."""
    timeout = tool_timeout_seconds(inputs)
    return [client_tool_body(d, timeout_seconds=timeout) for d in declarations_of(inputs)]


def _runs_realtime(config: dict[str, Any]) -> bool:
    """Whether the agent runs its calls on ONE speech-to-speech model (``mode: realtime``).

    Its ``llm``, ``asr`` and speech engine are then « kept, not used » (the
    vendor's realtime-mode guide, read 2026-12-17): naming them would tell the
    person of models their sessions never hear.
    """
    return config.get("mode") == FISHAUDIO_AGENT_REALTIME_MODE


def voice_model_of(config: dict[str, Any]) -> str | None:
    """What an agent speaks with: its realtime model, its speech engine, or its voice's TTS model."""
    if _runs_realtime(config):
        return FISHAUDIO_AGENT_REALTIME_MODEL
    voice = _mapping(config.get("voice"))
    if voice.get("engine") == _SPEECH_ENGINE:
        return _SPEECH_ENGINE
    return _text(voice.get("tts_model"))


def llm_of(config: dict[str, Any]) -> str | None:
    """The model behind an agent's words: its realtime model, the platform LLM, or the person's own."""
    if _runs_realtime(config):
        return FISHAUDIO_AGENT_REALTIME_MODEL
    llm = _mapping(config.get("llm"))
    return _text(llm.get("model")) or _text(_mapping(llm.get("custom")).get("model"))


def session_request(inputs: LiveSetupInputs) -> dict[str, Any]:
    """The session LIA asks the vendor to create for this setup.

    LIA's prompt over the agent's. The vendor reads ``{{name}}`` in a prompt as
    a variable it must be given: LIA renders the whole prompt itself, so a
    doubled brace in it can only come from a value (a personality, a memory,
    the context) and is neutralised. The vendor's own clock is withheld — the
    mandate states the instant, in the person's zone, and one conversation hears
    one clock. The tools' payloads stay off the wire: the browser reads the
    call it must answer, nothing else.
    """
    return {
        "agent_id": inputs.model,
        "overrides": {"system_prompt": neutralise_vendor_syntax(inputs.system_instruction)},
        "context": {"current_time": False},
        "tool_events": False,
    }


def unserved_token(token: dict[str, Any]) -> FishAudioLiveRefused | None:
    """Why the browser cannot open a session token, or None when it can.

    ONE judge for the mint and the probe. A transport LIA's browser does not
    speak is refused; so is a media host other than the one the page's content
    policy names — said here, in words, rather than blocked there in silence.

    Args:
        token: The vendor's answer to a session creation.
    """
    if token.get("transport") != FISHAUDIO_AGENTS_TRANSPORT:
        return FishAudioLiveRefused(
            "unsupported_transport", "the provider named a transport LIA does not speak"
        )
    url = token.get("livekit_url")
    try:
        parsed = urlsplit(url) if isinstance(url, str) else None
    except ValueError:
        parsed = None
    try:
        # The page's policy names the host on its default port alone.
        served = parsed is not None and (parsed.scheme, parsed.hostname, parsed.port or 443) == (
            "wss",
            FISHAUDIO_AGENTS_LIVEKIT_HOST,
            443,
        )
    except ValueError:  # a port that is not a number
        served = False
    if not served:
        return FishAudioLiveRefused(
            "media_host_unknown", "the provider named a media host LIA does not know"
        )
    return None


def _instant(value: object) -> datetime | None:
    """An ISO 8601 instant the vendor stated, or None when it is not one."""
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else None


def vendor_bill_of(record: dict[str, Any], *, provider_id: str) -> LiveVendorBill | None:
    """What the vendor's record states of a finished session; None while it settles it.

    The record carries a duration and, message by message, the model that
    answered, its tokens and what was billed for them (``vendor_llm_usage``).
    It carries no total — the voice's share is not in it: none is shown, the
    LLM's share is named as such.

    Args:
        record: The session as ``GET /v1/agent/sessions/{id}`` returns it.
        provider_id: The provider the bill is named under.
    """
    duration = record.get("duration_seconds")
    if record.get("status") not in _SETTLED_STATUSES or isinstance(duration, bool):
        return None
    if not isinstance(duration, int | float):
        return None
    models = dict.fromkeys(
        model
        for item in record.get("items") or []
        for row in _mapping(_mapping(item).get("llm_usage")).get("tokens") or []
        if (model := _text(_mapping(row).get("model")))
    )
    usage = fishaudio_llm_usage(record)
    return LiveVendorBill(
        provider=provider_id,
        llm_model=", ".join(models) or None,
        llm_tokens=None if usage is None else usage.tokens,
        llm_cost_usd=None if usage is None else usage.cost_usd,
        duration_seconds=int(duration),
    )


class FishAudioLiveProvider:
    """Fish Audio Agents over the vendor's session token, the agent prepared by LIA."""

    provider_id = "fishaudio"
    connector_type = ConnectorType.FISHAUDIO_LIVE
    connection: LiveConnection = "token"
    delegation_wire: LiveDelegationWire = "tool"
    #: No default: an agent is the person's own, there is none to preselect.
    default_model = ""
    billing: LiveBilling = "vendor"
    audio_transports: tuple[AudioTransport, ...] = ("webrtc",)
    wires: Mapping[AudioTransport, str] = MappingProxyType({"webrtc": "fishaudio-agent"})
    #: A voice model declares the languages it was made in, and carries their accent.
    voice_language: VoiceLanguageBinding = "bound"

    # -- the thin doors the tests replace ------------------------------------------------

    def _client(self, api_key: str) -> FishAudioAgentsClient:
        return FishAudioAgentsClient(api_key, timeout_seconds=settings.live_probe_timeout_seconds)

    def _voice_library_transport(self) -> httpx.AsyncBaseTransport | None:
        """The transport the voice library is read through (the tests' seam)."""
        return None

    # -- the voice of a practised language (LanguageVoices) ------------------------------

    async def language_voice(
        self, api_key: str, inputs: LiveSetupInputs, variant: str, gender: VoiceGender | None
    ) -> LanguageVoice:
        """The voice a rehearsal in ``variant`` speaks with: the person's, or the vendor's own.

        The person's agent's voice stays when the vendor declares it for the
        language and not of the other gender than the played character's; else
        the vendor's own voice of the variant and of that gender
        (``fishaudio_voices``). A library or an agent that cannot be read names
        nothing: the person's voice stays, said as not native — the start
        itself decides, on its own reads, whether the session can open.
        """
        try:
            published = await read_published(self._client(api_key), inputs.model)
            return await fishaudio_voices.language_voice(
                api_key,
                _text(_mapping(published.config.get("voice")).get("voice_id")),
                variant,
                gender,
                timeout_seconds=settings.live_probe_timeout_seconds,
                transport=self._voice_library_transport(),
            )
        except _VOICE_READ_FAILURES as error:
            logger.warning("fishaudio_language_voice_unread", error_type=type(error).__name__)
            return LanguageVoice(voice=None, native=False)

    # -- a private session's empty agent (IsolatedAgents) --------------------------------

    async def create_isolated_agent(
        self,
        api_key: str,
        source_agent_id: str,
        name: str,
        description: str,
        *,
        language: Language | None = None,
        voice: str | None = None,
    ) -> str:
        """Create and publish an empty agent from the person's agent's sound and model."""
        return await fishaudio_isolated.create_isolated_agent(
            self._client(api_key),
            source_agent_id,
            name,
            description,
            language=language,
            voice=voice,
        )

    async def refresh_isolated_agent(
        self,
        api_key: str,
        source_agent_id: str,
        agent_id: str,
        description: str,
        *,
        language: Language | None = None,
        voice: str | None = None,
    ) -> None:
        """Publish the person's current sound and model on the empty agent, in ``language``."""
        await fishaudio_isolated.refresh_isolated_agent(
            self._client(api_key),
            source_agent_id,
            agent_id,
            description,
            language=language,
            voice=voice,
        )

    async def checked_isolated_agent(
        self,
        api_key: str,
        agent_id: str,
        *,
        target: Language | None = None,
        voice: str | None = None,
    ) -> CueDialect | None:
        """Words alone while the version the agent runs is empty; None once it is not."""
        return await fishaudio_isolated.checked_isolated_agent(
            self._client(api_key), agent_id, target=target, voice=voice
        )

    # -- the seam --------------------------------------------------------------------------

    async def list_models(self, api_key: str) -> list[LiveModel]:
        """The PUBLISHED agents of the workspace: each one a « model », named after itself.

        An agent with no published version can open no session and is not LIA's
        to publish: it is not offered. Each agent's running configuration is
        read too, for information — what the portal configured, named to the
        person; nothing here prices anything.
        """
        client = self._client(api_key)
        agents = [
            agent
            for agent in await client.list_agents()
            if agent.get("publication_state") == _PUBLISHED and _text(agent.get("agent_id"))
        ]
        configs: dict[str, dict[str, Any]] = {}

        def _read(agent_id: str) -> Any:
            async def _call() -> None:
                live = await client.live_version(agent_id)
                configs[agent_id] = _mapping(_mapping(live).get("config"))

            return _call

        await tool_sets.bounded_all(
            [_read(str(agent["agent_id"])) for agent in agents], failures=FISHAUDIO_AGENTS_FAILURES
        )
        return [
            LiveModel(
                provider=self.provider_id,
                name=str(agent["agent_id"]),
                label=_text(agent.get("name")) or str(agent["agent_id"]),
                voice_model=voice_model_of(configs[str(agent["agent_id"])]),
                llm=llm_of(configs[str(agent["agent_id"])]),
                thinking_levels=[],
                capabilities=LiveModelCapabilitiesResponse(**asdict(_CAPABILITIES)),
            )
            for agent in agents
        ]

    async def list_voices(self, _api_key: str) -> LiveVoicesResponse:
        """No list: the voice is the agent's own, on the portal (``provenance = portal``)."""
        return LiveVoicesResponse(provider=self.provider_id, voices=[], provenance="portal")

    def knows_voice(self, name: str) -> bool:
        """Only the sentinel: the form never offers a voice for an agent."""
        return name == LIVE_PORTAL_VOICE

    @property
    def sample_rate(self) -> int:
        """The rate of the tracks a session carries; no sample is offered for a portal voice."""
        return _TRACK_SAMPLE_RATE

    def thinking_levels_of(self, model: str) -> tuple[str, ...]:
        """The agent's model reasons as the portal configured it: no ladder here."""
        return ()

    def capabilities_of(self, model: str) -> LiveModelCapabilities:
        """The one measured row of the provider."""
        return replace(_CAPABILITIES)

    async def expression_dialect(self, api_key: str, model: str) -> CueDialect:
        """Words alone: the agent's engine adds its own delivery (the portal's « expressive »).

        The vendor documents no cue an agent's text may carry, and LIA offers
        none it has not heard performed (ADR-373): the personality governs the
        voice through the mandate's words.
        """
        return NO_CUES

    def build_setup(self, inputs: LiveSetupInputs) -> dict[str, Any]:
        """What the browser is told beside the credential: how long a tool may take.

        Nothing is replayed to the vendor — the session, its prompt included,
        was created by :meth:`mint`. Measured 2026-11-18: the wire's tool call
        names no wait, and the vendor's SDK then gives a handler 15 seconds;
        the browser is handed the wait the workspace tool was created with.
        """
        return {SETUP_TOOL_TIMEOUT_KEY: tool_timeout_seconds(inputs)}

    async def mint(
        self,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        expires_at: datetime,
        connect_deadline_at: datetime,
        holder: CredentialHolder = "page",
    ) -> LiveCredential:
        """Create ONE conversation on the agent and hand its session token over, whole.

        The token is the vendor's own answer (a LiveKit room, its join token,
        the session's id), serialised as it came: the browser hands it to the
        vendor's SDK unmodified. The connect deadline is the shorter of LIA's
        window and the vendor's join deadline.

        Raises:
            FishAudioLiveRefused: The vendor named a transport the browser does
                not speak, or a media host its content policy does not know
                (:func:`unserved_token`) — the session it just created is
                ended, not left to wait for nobody.
        """
        client = self._client(api_key)
        token = await client.create_session(session_request(inputs))
        refusal = unserved_token(token)
        if refusal is not None:
            await _end_quietly(client, token.get("session_id"))
            raise refusal
        vendor_deadline = _instant(token.get("expires_at"))
        return LiveCredential(
            name=json.dumps(token),
            expires_at=expires_at,
            connect_deadline_at=(
                min(connect_deadline_at, vendor_deadline)
                if vendor_deadline is not None
                else connect_deadline_at
            ),
        )

    async def sync_agent(
        self, api_key: str, metadata: dict[str, Any], inputs: LiveSetupInputs
    ) -> dict[str, Any]:
        """Prepare the person's agent for this session: the permission, the tools, the opening.

        Idempotent by what the agent RUNS, read once: the prompt override is
        allowed when it is not — added to the person's own permissions, the
        vendor replacing the list it is sent. The agent's tools are LIA's
        referential (ADR-373): the version sessions run must name EXACTLY this
        session's set — recorded once per fingerprint of the bodies LIA sends,
        held against what the workspace serves before it is handed over; the
        opening is the portal's (2026-12-17). The person's own tools and LIA's other set are
        detached, never deleted. One atomic publication writes what that
        version lacks; nothing is published when it lacks nothing.

        A set the version already carries is ADOPTED when it holds the very
        bodies this session would create — two connectors on one workspace,
        two accounts on one agent: both then record the same tools, and
        neither creates, publishes nor releases anything for the other
        (measured in production 2026-11-18: each kept its own copy, and every
        start of one republished the agent and deleted the other's).

        A new fingerprint of a KIND retires the set that kind held before, so
        at most one set per kind lives in the workspace; once detached, what
        LIA left on the agent is released (a tool another agent still names is
        kept by the vendor). A refusal removes the tools this call created —
        the metadata naming them is stored by the caller once this returns.

        Args:
            api_key: The person's key.
            metadata: The connector's metadata as stored.
            inputs: The session's setup inputs (the agent id, the declarations).

        Returns:
            The metadata to store — a NEW dict (the JSONB rule).

        Raises:
            LiveAgentNotReady: The agent was never published, or its draft
                carries the person's own unpublished edits.
        """
        client = self._client(api_key)
        agent_id = inputs.model
        updated: dict[str, Any] = dict(metadata)
        now = datetime.now(UTC)
        bodies = set_bodies(inputs)
        fingerprint = tools_fingerprint(bodies)
        trusted = _trusted_stamps(updated, fingerprint, now)
        held, kinds = held_sets(
            updated,
            tools_key=FISHAUDIO_LIVE_TOOLS_METADATA_KEY,
            kinds_key=FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY,
        )
        recorded = held.get(fingerprint)
        # A set recorded under another shape is replaced whole: its old ids are
        # released below like a retired set's.
        reshaped = recorded if recorded is not None and len(recorded) != len(bodies) else []
        created: list[str] = []
        try:
            # The version, the overrides and the recorded tools — the set the
            # holding below verifies — read side by side (latency lot 2026-12-16).
            # A tool untouched since it was last read in full is vouched for by
            # its stamp: one listing instead of a read per tool (2026-12-17).
            reads = await read_opening(
                client,
                agent_id,
                repaired_set(recorded, bodies),
                bodies=bodies,
                stamps=trusted,
            )
            published = reads.published
            # The set the agent already runs, when a sibling connector on the
            # same workspace published the very bodies this one would create.
            adopted = await adopted_set(
                client, published.tool_ids, recorded, bodies, surface="live"
            )
            if adopted is None and (recorded is None or reshaped):
                # A set about to be created names ids no version carries: a
                # publication is certain, and a draft that would refuse it
                # refuses here, before a tool is created for nothing.
                await require_settled_draft(client, agent_id, published)
            await grant_overrides(client, agent_id, reads.agent, FISHAUDIO_AGENT_SESSION_OVERRIDES)
            kept = adopted or await hold_set(
                client, recorded, bodies, surface="live", served=reads.served
            )
            created = kept.created
            await publish_requirements(
                client,
                agent_id,
                published,
                # The opening is the portal's: its mode, its first-message prompt,
                # whether it may be interrupted (owner decision 2026-12-17).
                session_requirements(kept.ids, first_message_mode=None),
            )
        except FishAudioAgentNotReady as refusal:
            await _remove(client, created)
            raise LiveAgentNotReady(refusal.reason) from refusal
        except FISHAUDIO_AGENTS_FAILURES:
            # The caller stores the metadata only once this returns: a tool
            # created by THIS call would be named by nothing, and the next
            # start would create it again — one orphan per attempt.
            await _remove(client, created)
            raise
        held[fingerprint] = kept.ids
        # What this kind held before, and the copy an adopted or reshaped set
        # replaces: released below, once the agent no longer names them.
        retired = [
            *retire_previous(held, kinds, set_kind_of(inputs), fingerprint),
            *tool_sets.superseded(recorded, kept.ids),
        ]
        updated[FISHAUDIO_LIVE_TOOLS_METADATA_KEY] = held
        updated[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY] = kinds
        current = recorded_tool_ids(updated, tools_key=FISHAUDIO_LIVE_TOOLS_METADATA_KEY)
        updated.update(_stamped(updated, fingerprint, trusted, reads.stamps, kept.rewritten, now))
        outcomes = await release_left(
            client,
            [
                tool_id
                for tool_id in dict.fromkeys([*published.tool_ids, *retired])
                if tool_id not in current
            ],
            recorded=set(retired),
            lia_names=lia_tool_names(),
        )
        for outcome in outcomes:
            live_agent_tools_swept_total.labels(outcome=outcome).inc()
        if outcomes:
            logger.info(
                "fishaudio_live_tools_swept",
                freed=outcomes.count("freed"),
                in_use=outcomes.count("in_use"),
                refused=outcomes.count("refused"),
            )
        return updated

    async def sample_voice(self, api_key: str, voice: str, text: str) -> bytes:
        """No sample: the voice is the agent's own (``portal_voice`` hides the button)."""
        raise FishAudioLiveRefused("portal_voice", "the voice is the agent's, on the portal")

    async def probe(
        self, api_key: str, inputs: LiveSetupInputs, *, timeout: float
    ) -> tuple[bool, str]:
        """Create a session on the REAL request and end it: (accepted, the words to show).

        An agent with no published version is told so from the agent itself.
        Otherwise the vendor judges the account (in credit, within its
        concurrency) and the prompt override, which is allowed first — as the
        first session will. Measured 2026-11-18: a session nobody joins is not
        billed. The agent's tools are not touched: the first session prepares
        them.
        """
        client = self._client(api_key)
        try:
            async with asyncio.timeout(timeout):
                agent = await client.get_agent(inputs.model)
                if agent.get("publication_state") != _PUBLISHED:
                    # Read on the agent itself: a conflict the vendor answers a
                    # session with may mean something else, and is not guessed.
                    return False, _UNPUBLISHED_WORDS
                await grant_overrides(
                    client, inputs.model, agent, FISHAUDIO_AGENT_SESSION_OVERRIDES
                )
                token = await client.create_session(session_request(inputs))
        except FishAudioAgentsError as refusal:
            return False, _refusal_words(refusal)
        except Exception as exc:  # noqa: BLE001 - the refusal is the answer we report
            return False, f"the provider did not answer ({type(exc).__name__})"
        await _end_quietly(client, token.get("session_id"))
        unserved = unserved_token(token)
        return (True, "ok") if unserved is None else (False, unserved.message)

    async def conversation_bill(
        self,
        api_key: str,
        conversation_id: str,
        *,
        timeout: float,
        expected_model: str | None = None,
    ) -> LiveVendorBill | None:
        """What the vendor's record states of one session, on the person's key.

        Best effort: a session the vendor has not settled yet, another agent's,
        or one it refuses reads as None — the person keeps the clock, never a
        wrong figure.
        """
        try:
            record = await self._client(api_key).get_session(conversation_id)
        except Exception as exc:  # noqa: BLE001 - a bill that cannot be read is shown as none
            logger.info("fishaudio_live_bill_unavailable", error_type=type(exc).__name__)
            return None
        if expected_model is not None and record.get("agent_id") != expected_model:
            return None
        return vendor_bill_of(record, provider_id=self.provider_id)


async def _remove(client: FishAudioAgentsClient, tool_ids: list[str]) -> None:
    """Remove the tools a refused preparation created (best effort, never raising)."""
    for tool_id in tool_ids:
        await client.delete_tool(tool_id)


async def _end_quietly(client: FishAudioAgentsClient, session_id: object) -> None:
    """End a session nobody will join; a failure here costs nothing (it expires unjoined)."""
    if not isinstance(session_id, str) or not session_id:
        return
    try:
        await client.end_session(session_id)
    except FISHAUDIO_AGENTS_FAILURES as exc:
        logger.info("fishaudio_live_session_end_failed", error_type=type(exc).__name__)


def _refusal_words(refusal: FishAudioAgentsError) -> str:
    """A vendor refusal of a session, in words the settings can show."""
    if refusal.status_code == HTTPStatus.PAYMENT_REQUIRED:
        return "the Fish Audio account has no credit left for a conversation"
    if refusal.is_auth_error:
        return "Fish Audio refused the key"
    return f"http_{refusal.status_code}"


__all__ = [
    "SETUP_TOOL_TIMEOUT_KEY",
    "FishAudioLiveProvider",
    "FishAudioLiveRefused",
    "client_tool_body",
    "session_request",
    "set_bodies",
    "tool_timeout_seconds",
    "unserved_token",
    "vendor_bill_of",
]
