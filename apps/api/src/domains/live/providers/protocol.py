"""What a live provider must offer LIA (ADR-299, spec A2): a session, not a wire.

The two providers the design names share a shape — a session opened by the
browser on a short-lived credential LIA mints, a mandate, ONE delegation
function, a transcription, interruptions — and nothing of the wire protocol
(JSON over a raw WebSocket for Gemini; WebRTC and a data channel for OpenAI).
This protocol therefore describes the SESSION and leaves the wire to the
browser transport of each provider.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Final, Literal, Protocol, runtime_checkable

from src.core.i18n_types import Language
from src.core.training import VoiceGender
from src.domains.connectors.models import ConnectorType
from src.domains.live.preferences import LivePreferences, read_live_preferences
from src.domains.live.schemas import LiveModel, LiveVendorBill, LiveVoicesResponse
from src.domains.voice.expressive_cues import NO_CUES, CueDialect

#: The audio wire a session runs on, as the browser names it: frames over a
#: socket the controller feeds and plays, or tracks the transport carries itself.
AudioTransport = Literal["websocket", "webrtc"]
#: Why an agent-bound provider cannot prepare the person's agent — each one a
#: state THEY settle on the provider's portal: an agent never published, or a
#: draft carrying edits of their own that a publication would ship.
LiveAgentNotReadyReason = Literal["unpublished", "draft_pending"]


class LiveAgentNotReady(Exception):
    """The person's agent cannot be prepared, for a reason they settle on the provider's portal.

    A KNOWN refusal: nothing was left behind at the vendor, and the start says
    in the person's language what to do — never the generic « provider refused ».
    """

    def __init__(self, reason: LiveAgentNotReadyReason) -> None:
        super().__init__(f"live agent not ready: {reason}")
        self.reason: LiveAgentNotReadyReason = reason


class LiveAgentGone(Exception):
    """The empty agent LIA built for private sessions is no longer held by the vendor.

    Removed on the provider's portal: the record naming it points at nothing.
    Neither « changed » (an agent the portal edited is refused, never repaired)
    nor a vendor failure (which says nothing of the agent): nothing of the
    person's lived there, so the caller builds another.
    """


@dataclass(frozen=True, slots=True)
class LiveCredential:
    """The short-lived secret the browser opens ONE connection with."""

    name: str
    expires_at: datetime
    connect_deadline_at: datetime


@dataclass(frozen=True, slots=True)
class LiveModelCapabilities:
    """What ONE model of a provider can do — read by the browser, never a provider id.

    Attributes:
        async_delegation: The model keeps talking while a delegated request
            runs (documented 2026-09-19: unsupported on Gemini 3.1 Flash Live,
            which waits for the tool response).
        delivery_scheduling: The provider accepts a delivery mode on a result
            (Gemini ``scheduling`` — refused on Extended Thinking).
        reports_idle: The provider says when the task is done
            (``interactionStatus``): a ``turnComplete`` per utterance is then
            not the end of anything.
        cancels_on_interruption: The provider cancels pending delegations when
            the person interrupts the model (Gemini); the client cancels alone
            otherwise (GPT-Live).
        configurable_vad: The setup carries the person's end-of-speech and
            interruption reflexes.
        resumes: A dropped connection can resume with a handle.
        thinking: A thinking level is REQUIRED (the ADR-245 ladder is non-empty).
        direct_tools: The model can hold LIA's read-only tools itself — a
            function-calling wire with declarations (Gemini, ElevenLabs);
            false where the wire carries no tool schema (GPT-Live's native
            delegation). Gates the DIRECT session (ADR-300 wave 4).
    """

    async_delegation: bool
    delivery_scheduling: bool
    reports_idle: bool
    cancels_on_interruption: bool
    configurable_vad: bool
    resumes: bool
    thinking: bool
    #: The wire carries a tool schema: a DIRECT session can declare LIA's
    #: read-only tools on it (ADR-300 wave 4).
    direct_tools: bool = False
    #: The voice — and every reflex — is administered on the provider's portal,
    #: for the agent: the form offers no voice and no sample (ADR-300 wave 4).
    portal_voice: bool = False
    #: The platform prices nothing of a session on this model (the provider's
    #: ``billing`` is ``vendor``): the meter shows the clock alone, no spend
    #: ceiling can be set, and the vendor's own bill comes with the end.
    vendor_billed: bool = False
    #: The model reads images sent while it listens: a session may offer the
    #: person's camera (ADR-299 amendment 2026-12-04) — where its tariff prices
    #: them and the deployment allows it (``live.video``).
    video_input: bool = False


@dataclass(frozen=True, slots=True)
class LiveSetupInputs:
    """Everything a provider renders into its session setup.

    Attributes:
        tool_declaration: The delegation function (``send_to_lia``), or None
            on a DIRECT session, which delegates nothing.
        direct_tools: The read-only tools a DIRECT session declares (ADR-300
            wave 4), provider-neutral declarations; empty on a delegated one.
        cue_dialect: The NAME of the dialect the session's engine performs
            (ADR-373): decided at the start, frozen for the session's life —
            a wake re-renders the mandate with it, never with a fresh read.
        language: The backend language the session speaks (its mandate's), or
            None where none was rendered (a record written before the field):
            a provider that reads it (Fish Audio's Realtime API) then guesses.
    """

    model: str
    voice: str
    thinking_level: str | None
    system_instruction: str
    tool_declaration: dict[str, Any] | None
    preferences: LivePreferences
    trigger_tokens: int
    target_tokens: int
    direct_tools: tuple[dict[str, Any], ...] = ()
    audio_transport: AudioTransport = "websocket"
    cue_dialect: str = NO_CUES.name
    resumable: bool = True
    language: str | None = None


def setup_inputs_to_dict(inputs: LiveSetupInputs) -> dict[str, Any]:
    """The setup inputs as the session record stores them (JSON-safe)."""
    payload = asdict(inputs)
    payload["preferences"] = inputs.preferences.model_dump()
    return payload


def setup_inputs_from_dict(record_inputs: dict[str, Any]) -> LiveSetupInputs:
    """Rebuild the setup inputs a session record kept (for a reconnection).

    The pair with :func:`setup_inputs_to_dict` is pinned by a round-trip
    equality test over every field: a DIRECT session keeps no delegation
    declaration and its tools instead.
    """
    declaration = record_inputs.get("tool_declaration")
    return LiveSetupInputs(
        model=str(record_inputs["model"]),
        voice=str(record_inputs["voice"]),
        thinking_level=record_inputs.get("thinking_level"),
        system_instruction=str(record_inputs["system_instruction"]),
        tool_declaration=dict(declaration) if declaration is not None else None,
        preferences=read_live_preferences(record_inputs.get("preferences")),
        trigger_tokens=int(record_inputs["trigger_tokens"]),
        target_tokens=int(record_inputs["target_tokens"]),
        direct_tools=tuple(dict(tool) for tool in record_inputs.get("direct_tools") or ()),
        audio_transport=record_inputs.get("audio_transport", "websocket"),
        # A record written before the wire existed is words alone.
        cue_dialect=str(record_inputs.get("cue_dialect") or NO_CUES.name),
        resumable=record_inputs.get("resumable", True),
        language=record_inputs.get("language"),
    )


#: How the browser opens the connection: with the provider's own credential
#: (``token`` — Gemini's ephemeral token), or by handing LIA an SDP offer that
#: the API exchanges on the person's key (``offer`` — GPT-Live over WebRTC).
LiveConnection = Literal["token", "offer"]
#: Who holds a credential once minted (design 2026-12-17 § 3.5): a LIA ``page``, whose origin
#: a vendor may bind it to, or a person's ``device`` (an Audio Direct key's session), whose
#: socket carries no page origin. Read from the session's record (``credential_holder``).
CredentialHolder = Literal["page", "device"]
#: How a provider's voices relate to a language. ``free``: any voice speaks any
#: language as its own, the accent follows the words (a native-audio model whose
#: vendor names no language per voice). ``bound``: a voice carries the accent of
#: the language it was made in — said by three vendors in their own words, and
#: heard on 2026-11-25 (a French voice told to speak Spanish spoke Spanish with a
#: French accent, whatever the language tag). Every provider names the voice of
#: a session in a practised language (:class:`LanguageVoices`): a ``bound`` one
#: on the language and the played character's gender, a ``free`` one on the
#: gender alone.
VoiceLanguageBinding = Literal["free", "bound"]
#: Who prices a session's meter: the platform's tariff table, or the vendor alone.
LiveBilling = Literal["tariff", "vendor"]
#: How the model delegates: through a declared function the browser answers
#: (``tool`` — Gemini's ``send_to_lia``), or by its own act the browser is
#: told of (``native`` — GPT-Live's ``session.delegation.created``).
LiveDelegationWire = Literal["tool", "native"]


class LiveProvider(Protocol):
    """One provider of live sessions."""

    provider_id: str
    connector_type: ConnectorType
    connection: LiveConnection
    delegation_wire: LiveDelegationWire
    #: The preselection of the connector form — a default, not a claim.
    default_model: str
    #: Who prices the session's meter. ``tariff``: the platform's tariff table
    #: names the model (Gemini, GPT-Live) and the banner's indicative meter
    #: multiplies the provider's usage reports by it — a model with no row never
    #: starts. ``vendor``: the platform prices NOTHING of it (ElevenLabs Agents:
    #: the agents API on the person's own key, its own price grid), the meter
    #: shows the clock alone and the vendor's own bill is read at the end
    #: (``VendorBilling``) — owner rule 2026-09-20: what runs on the person's
    #: key is displayed from the vendor and never priced by us.
    billing: LiveBilling
    #: The audio wires a session of this provider may run on, its own choice
    #: first: the browser asks for one (``served_audio_transport``), and is
    #: served it only where the provider speaks it.
    audio_transports: tuple[AudioTransport, ...]
    #: The stable name of the wire each transport above is (design 2026-12-17): what a
    #: device declares its firmware speaks, and what the device door answers it opened.
    #: Declared, never inferred from (provider, transport): a connector opens its models on
    #: several wires (``MODEL_PROVIDERS``), and a name is a contract with firmware in the field.
    wires: Mapping[AudioTransport, str]
    #: Whether a voice carries a language of its own (:data:`VoiceLanguageBinding`).
    #: DECLARED by every provider, never inferred: a session in a practised
    #: language otherwise inherits the person's everyday voice, and its accent.
    voice_language: VoiceLanguageBinding

    async def list_models(self, api_key: str) -> list[LiveModel]:
        """The conversational live models the key may open, with their ladders."""
        ...

    async def list_voices(self, api_key: str) -> LiveVoicesResponse:
        """The voices, with where the list comes from."""
        ...

    def knows_voice(self, name: str) -> bool:
        """Whether ``name`` is one of the voices the provider is known to serve."""
        ...

    def thinking_levels_of(self, model: str) -> tuple[str, ...]:
        """The thinking ladder the model offers (empty: the model reasons on its own terms)."""
        ...

    def capabilities_of(self, model: str) -> LiveModelCapabilities:
        """What the model can do, from the provider's documented rules."""
        ...

    def build_setup(self, inputs: LiveSetupInputs) -> dict[str, Any]:
        """The setup message the browser sends first, as documented JSON."""
        ...

    async def expression_dialect(self, api_key: str, model: str) -> CueDialect:
        """How the model's engine expresses itself (ADR-373): the cues it performs.

        A native-audio model says its delivery in words (:data:`NO_CUES`); an
        agent whose engine performs audio tags is offered LIA's cues. Read once,
        at the start; the session keeps the answer for its life.
        """
        ...

    async def mint(
        self,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        expires_at: datetime,
        connect_deadline_at: datetime,
        holder: CredentialHolder = "page",
    ) -> LiveCredential:
        """A single-use credential for one connection, locked to the model, for ``holder``."""
        ...

    async def sample_voice(self, api_key: str, voice: str, text: str) -> bytes:
        """A short utterance in ``voice``, as 16-bit mono PCM at ``sample_rate``, on the person's key."""
        ...

    @property
    def sample_rate(self) -> int:
        """The sample rate of what ``sample_voice`` returns."""
        ...

    async def probe(
        self, api_key: str, inputs: LiveSetupInputs, *, timeout: float
    ) -> tuple[bool, str]:
        """Open a session on the REAL setup and close it: (accepted, the provider's words).

        The probe replays what a session would send — model, thinking level,
        the delegation tool — because the provider judges the pair, not the
        model alone (measured 2026-09-18: Extended Thinking refuses a setup
        without a thinking level).
        """
        ...


def served_audio_transport(provider: LiveProvider, requested: AudioTransport) -> AudioTransport:
    """The audio wire a session of ``provider`` runs on, given what the browser asked for.

    The browser's wish is served where the provider speaks that wire; anywhere
    else the session runs on the provider's own (its first declared one) — a
    provider with one wire is never asked to speak another.

    Args:
        provider: The session's provider.
        requested: The wire the browser asked for.

    Returns:
        The wire the session's setup, credential and record all name.
    """
    offered = provider.audio_transports
    return requested if requested in offered else offered[0]


@runtime_checkable
class VendorBilling(Protocol):
    """A provider that states, once a conversation ended, what IT billed the person for it.

    Read on the person's key and SHOWN to them — never recorded: the platform
    bills nothing of a session on their own key (``cost_bearers``), and a
    figure it re-bills nobody for belongs in no ledger. A ``vendor``-billed
    provider owes this: it is the only figure the person will ever see.
    """

    async def conversation_bill(
        self,
        api_key: str,
        conversation_id: str,
        *,
        timeout: float,
        expected_model: str | None = None,
    ) -> LiveVendorBill | None:
        """The vendor's bill of one conversation, or None when it cannot be read."""
        ...


@runtime_checkable
class AgentSyncing(Protocol):
    """A provider whose sessions run on an AGENT of the person's that LIA must prepare.

    The tools a session declares are attached to the agent, never named per
    session (measured on the phone, ADR-290: the vendor refuses ``tool_ids``
    inside an override), and a per-session prompt needs the agent's
    permission. What LIA holds on the agent is kept on the connector's
    metadata, so the sync is idempotent and the metadata a NEW dict.
    """

    async def sync_agent(
        self, api_key: str, metadata: dict[str, Any], inputs: LiveSetupInputs
    ) -> dict[str, Any]:
        """Prepare the agent for THIS session's setup; returns the metadata to store."""
        ...


@dataclass(frozen=True, slots=True)
class LanguageVoice:
    """The voice a session in a practised language speaks with.

    Attributes:
        voice: The provider's own id of a voice to speak with INSTEAD of the
            session's ordinary one, or None to keep the ordinary one: the voice
            of the practised language, and of the played character's gender.
        native: Whether the provider declares the voice the session will speak
            with for that language. False is said to the person: the words will
            be in the practised language, the accent the voice's own.
    """

    voice: str | None
    native: bool


#: What a session outside a practised language speaks with.
ORDINARY_VOICE: Final = LanguageVoice(voice=None, native=True)


@runtime_checkable
class LanguageVoices(Protocol):
    """A provider names the voice a session in a practised language speaks with.

    Every provider owes this (a startup assert). Two things a voice carries
    decide it: the LANGUAGE it was made in, where the provider declares
    ``voice_language = "bound"``, and its GENDER, on every provider — a session
    plays a character, and a woman heard in a man's voice is as wrong as
    Spanish heard with a French accent. Both are read from what the VENDOR
    declares of its voices — a language, a regional variant, a gender — never
    from a list LIA maintains by ear.
    """

    async def language_voice(
        self, api_key: str, inputs: LiveSetupInputs, variant: str, gender: VoiceGender | None
    ) -> LanguageVoice:
        """The voice a session in ``variant`` speaks with, playing a character of ``gender``.

        The session's ordinary voice is kept wherever the vendor declares it
        for the variant's language and nothing it declares speaks against it.
        Another is named when it is not of that language; when the vendor
        declares it of the OTHER gender and names a voice of the character's;
        or when the vendor declares it of ANOTHER region and names a voice of
        the practised one. The gender goes before the region: a region is a
        nuance of the accent, a gender is who speaks. A voice whose gender or
        region the vendor does not say is not presumed wrong.

        Args:
            api_key: The person's key.
            inputs: The session's setup: its ordinary voice, and for an
                agent-bound provider the person's agent as its model.
            variant: The practised regional variant (``es-MX``, ``en-GB``).
            gender: The gender of the character the session plays; None when
                nobody declared one, and then only the language decides.

        Returns:
            The voice to speak with, and whether the vendor declares it for the
            language. A vendor whose voices cannot be read answers the ordinary
            voice as not native: a voice lookup never refuses a session.
        """
        ...


@runtime_checkable
class IsolatedAgents(Protocol):
    """An agent-bound provider able to run a PRIVATE session on an empty agent of LIA's own.

    A private session (a Theatre rehearsal) never runs on the person's agent:
    its tools, knowledge, webhooks, analysis or memory would receive words
    meant for nobody else. The provider builds an agent carrying the person's
    SOUND and MODEL settings alone, every capability-bearing field constructed
    empty, and proves it so before any credential is issued. Every
    :class:`AgentSyncing` provider owes this (a startup assert): a private
    session is offered on every provider, never on a list of them.
    """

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
        """Create the empty agent from the person's agent's sound and model; returns its id.

        ``description`` says, in the person's language, what this agent is to
        whoever finds it on the provider's portal — written where the vendor's
        agent carries one. ``language`` is the language the rehearsal speaks
        (a language session's practised one); None keeps the person's agent's.
        ``voice`` is the voice it speaks that language with
        (:class:`LanguageVoices`); None keeps the person's agent's.
        """
        ...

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
        """Copy the person's CURRENT sound and model onto an existing empty agent.

        An agent built before it was described receives ``description`` here.
        The language and the voice are written each time (``language``,
        ``voice``, as on a creation): the one empty agent serves every
        rehearsal in turn.
        """
        ...

    async def checked_isolated_agent(
        self,
        api_key: str,
        agent_id: str,
        *,
        target: Language | None = None,
        voice: str | None = None,
    ) -> CueDialect | None:
        """The dialect its engine performs when the agent is still empty; None when it is not.

        With ``target``, the agent must also speak that language; with
        ``voice``, in that voice.

        Raises:
            LiveAgentGone: The vendor no longer holds the agent.
        """
        ...


@runtime_checkable
class OfferExchanging(Protocol):
    """A provider whose ``connection`` is ``offer``: it exchanges the browser's SDP."""

    async def exchange_offer(
        self, api_key: str, inputs: LiveSetupInputs, offer_sdp: str, *, timeout: float
    ) -> str:
        """The provider's SDP answer for the browser's offer, on the person's key."""
        ...
