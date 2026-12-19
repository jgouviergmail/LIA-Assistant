"""Fish Audio's Realtime API: ``realtime-1-mini`` opened by the browser, with no agent.

The Fish Audio Live connector's second wire (owner decision 2026-12-17, ADR-300
amendment): the connector's AGENTS keep theirs (``fishaudio_live``, LiveKit, billed by
the vendor), while the Realtime API's own model is opened the way Gemini Live is — the
API mints a single-use ``ek-fish-`` token on the person's key, bound to LIA's origins
and to the session's length; the browser connects with it as the WebSocket's
``bearer`` subprotocol and sends the ``session.update`` rendered here (the OpenAI
Realtime GA protocol, the vendor's own). The tariff table prices it at its session
hour, from ``session.created`` to the close.

Measured 2026-12-17 in a real Chromium at the dev origin, on the owner's key:
the token is accepted as the ``bearer`` subprotocol and bound to the page's origin;
the setup's voice, 48 kHz input and semantic turn detection are taken; the first
sound comes 0.23 s after the person stops speaking; ONE response says a short line
and calls the function, and once its ``function_call_output`` is sent the model goes
on by itself (« À Lyon, il fait 11 degrés… »). A Classic key cannot mint
(``classic_key_cannot_mint``): the key needs ``tokens:mint`` and ``realtime:write``,
which the vendor states for any key at ``GET /apikey/self``.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Final, get_args

import aiohttp
import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    DEFAULT_FISHAUDIO_BASE_URL,
    FISHAUDIO_AGENT_REALTIME_MODEL,
    FISHAUDIO_KEY_SELF_PATH,
    FISHAUDIO_OFFICIAL_AUTHOR_ID,
    FISHAUDIO_REALTIME_KEY_SCOPES,
    FISHAUDIO_REALTIME_MODELS,
    FISHAUDIO_REALTIME_OWN_VOICES_MAX,
    FISHAUDIO_REALTIME_SAMPLE_RATE,
    FISHAUDIO_REALTIME_SAMPLE_TTS_MODEL,
    FISHAUDIO_REALTIME_SCOPE,
    FISHAUDIO_REALTIME_WS_URL,
    FISHAUDIO_TOKEN_MINT_PATH,
    FISHAUDIO_TOKEN_SESSION_SECONDS_MAX,
    FISHAUDIO_TOKEN_TTL_SECONDS_MAX,
    FISHAUDIO_TOKEN_TTL_SECONDS_MIN,
)
from src.core.i18n import normalize_language
from src.core.i18n_types import Language, iso_639_1_code
from src.core.training import VoiceGender
from src.domains.connectors.models import ConnectorType
from src.domains.live.providers import fishaudio_voices
from src.domains.live.providers.protocol import (
    AudioTransport,
    CredentialHolder,
    LanguageVoice,
    LiveBilling,
    LiveConnection,
    LiveCredential,
    LiveDelegationWire,
    LiveModelCapabilities,
    LiveSetupInputs,
    VoiceLanguageBinding,
)
from src.domains.live.schemas import (
    LiveModel,
    LiveModelCapabilitiesResponse,
    LiveVoice,
    LiveVoicesResponse,
)
from src.domains.voice.egress import configured_proxy
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice.fishaudio.voices import FishVoicesError, fish_request, voice_option
from src.domains.voice.fishaudio.wire import auth_headers
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

#: A voice of the vendor's library, by the id its sockets take (« 32 lowercase
#: hexadecimal characters; any other value is ignored and the current voice stays »).
_VOICE_ID: Final = re.compile(r"[0-9a-f]{32}")
#: The model's row: ONE speech-to-speech model, its responses strictly sequential.
_CAPABILITIES: Final = LiveModelCapabilities(
    # A call is answered before the model speaks again: no talking over a delegation.
    async_delegation=False,
    delivery_scheduling=False,
    reports_idle=False,
    cancels_on_interruption=False,
    # The vendor's semantic turn detection takes no threshold or silence length.
    configurable_vad=False,
    # « One conversation per connection »: nothing resumes.
    resumes=False,
    thinking=False,
    # JSON-schema function tools: LIA's read-only tools fit a direct session.
    direct_tools=True,
)
_READ_FAILURES: Final = (httpx.HTTPError, ValueError, FishVoicesError)
#: The languages LIA speaks, as a voice of the library declares its own.
_LIA_VOICE_LANGUAGES: Final = frozenset(iso_639_1_code(code) for code in get_args(Language))


class FishAudioRealtimeRefused(RuntimeError):
    """The vendor refused a token or a socket (its code, never its prose)."""

    def __init__(self, status: int, code: str | None) -> None:
        self.status = status
        self.code = code
        super().__init__(f"Fish Audio Realtime refused: {status} ({code or 'no code'})")


def _function(declaration: dict[str, Any]) -> dict[str, Any]:
    """One provider-neutral declaration as a Realtime function tool."""
    return {
        "type": "function",
        "name": declaration["name"],
        "description": declaration["description"],
        "parameters": declaration["parameters"],
    }


def _declarations(inputs: LiveSetupInputs) -> list[dict[str, Any]]:
    """The functions of a setup: the delegation one, or the direct tools."""
    if inputs.tool_declaration is not None:
        return [inputs.tool_declaration]
    return list(inputs.direct_tools)


def _bounded(seconds: float, low: int, high: int) -> int:
    """A whole number of seconds within the vendor's published bounds."""
    return max(low, min(high, math.ceil(seconds)))


def _code_of(response: httpx.Response) -> str | None:
    """The vendor's structured refusal code, when its body names one."""
    try:
        payload = response.json()
    except ValueError:
        return None
    code = payload.get("code") if isinstance(payload, dict) else None
    return code if isinstance(code, str) else None


def _client(api_key: str, *, timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        verify=shared_http1_tls_context(),
        base_url=DEFAULT_FISHAUDIO_BASE_URL,
        timeout=timeout,
        headers=auth_headers(api_key),
    )


async def key_scopes(api_key: str, *, timeout: float) -> frozenset[str]:
    """The scopes the vendor states for the key (``GET /apikey/self``, no scope needed).

    Raises:
        httpx.HTTPError: The key could not be read.
    """
    async with _client(api_key, timeout=timeout) as client:
        response = await client.get(FISHAUDIO_KEY_SELF_PATH)
        response.raise_for_status()
        payload = response.json()
    scopes = payload.get("effective_scopes") if isinstance(payload, dict) else None
    return frozenset(str(s) for s in scopes or [] if isinstance(s, str))


def missing_scopes(scopes: frozenset[str]) -> tuple[str, ...]:
    """What a key lacks for the browser to open the Realtime API, in a stable order."""
    return tuple(scope for scope in FISHAUDIO_REALTIME_KEY_SCOPES if scope not in scopes)


def _origins() -> list[str]:
    """The origins LIA's pages are served from: the only ones a token opens a socket at."""
    return [
        origin for origin in settings.cors_origins if origin.startswith(("https://", "http://"))
    ]


def _language_code(inputs: LiveSetupInputs) -> str | None:
    """The session's language as the vendor reads one (ISO 639-1), or None when unknown."""
    return iso_639_1_code(normalize_language(inputs.language)) if inputs.language else None


def session_config(inputs: LiveSetupInputs) -> dict[str, Any]:
    """The ``session`` of the ``session.update`` the browser sends first (OpenAI Realtime GA).

    The session's language is named to the model and to the recognition: left to
    the vendor's ``auto``, the lines the model says while a call is pending came in
    English under a French mandate (measured 2026-12-17); named, they did not.
    """
    declarations = _declarations(inputs)
    pcm = {"type": "audio/pcm", "rate": FISHAUDIO_REALTIME_SAMPLE_RATE}
    code = _language_code(inputs)
    return {
        "type": "realtime",
        "instructions": inputs.system_instruction,
        "output_modalities": ["audio"],
        "audio": {
            "input": {
                "format": pcm,
                "transcription": {"language": code} if code else {},
                "turn_detection": {
                    "type": "semantic_vad",
                    "eagerness": "auto",
                    "create_response": True,
                    "interrupt_response": True,
                },
            },
            "output": {"format": pcm, "voice": inputs.voice},
        },
        "tools": [_function(d) for d in declarations],
        "tool_choice": "auto" if declarations else "none",
        **({"fish": {"language": code}} if code else {}),
    }


class FishAudioRealtimeProvider:
    """``realtime-1-mini`` on the Realtime API, through single-use browser tokens."""

    provider_id = "fishaudio"
    connector_type = ConnectorType.FISHAUDIO_LIVE
    connection: LiveConnection = "token"
    delegation_wire: LiveDelegationWire = "tool"
    default_model = FISHAUDIO_AGENT_REALTIME_MODEL
    #: The tariff table prices the model at its session hour.
    billing: LiveBilling = "tariff"
    audio_transports: tuple[AudioTransport, ...] = ("websocket",)
    wires: Mapping[AudioTransport, str] = MappingProxyType({"websocket": "fishaudio-realtime"})
    #: A library voice carries the accent of the language it was made in (ADR-345).
    voice_language: VoiceLanguageBinding = "bound"

    async def list_models(self, api_key: str) -> list[LiveModel]:
        """The Realtime models, when the key can open them from a browser; none otherwise.

        A key without ``tokens:mint`` and ``realtime:write`` (a Classic key, measured
        2026-12-17) cannot: its models are not offered rather than refused at the
        start, and what it lacks is logged.
        """
        try:
            lacking = missing_scopes(
                await key_scopes(api_key, timeout=settings.live_probe_timeout_seconds)
            )
        except _READ_FAILURES as exc:
            logger.warning("fishaudio_realtime_scopes_unread", error_type=type(exc).__name__)
            return []
        if lacking:
            logger.info("fishaudio_realtime_key_lacks_scopes", missing=list(lacking))
            return []
        return [
            LiveModel(
                provider=self.provider_id,
                name=name,
                voice_model=name,
                capabilities=LiveModelCapabilitiesResponse(**asdict(self.capabilities_of(name))),
            )
            for name in FISHAUDIO_REALTIME_MODELS
        ]

    async def list_voices(self, api_key: str) -> LiveVoicesResponse:
        """The person's own voices, then the vendor's own voices of LIA's languages.

        Read on the person's key (``models:read``); a library that cannot be read
        lists nothing, said by the provenance staying « discovered » with no voice.
        """
        voices: list[LiveVoice] = []
        if api_key:
            try:
                voices = await self._library_voices(api_key)
            except _READ_FAILURES as exc:
                logger.warning("fishaudio_realtime_voices_unread", error_type=type(exc).__name__)
        return LiveVoicesResponse(provider=self.provider_id, voices=voices, provenance="discovered")

    async def _library_voices(self, api_key: str) -> list[LiveVoice]:
        """Two library reads on the account's allowance (ADR-345), the person's voices first."""
        timeout = settings.live_probe_timeout_seconds
        async with _client(api_key, timeout=timeout) as client:
            own = await fish_request(
                client,
                api_key,
                "GET",
                "/model",
                bound_s=timeout,
                params={"self": True, "page_size": FISHAUDIO_REALTIME_OWN_VOICES_MAX},
            )
            official = await fish_request(
                client,
                api_key,
                "GET",
                "/model",
                bound_s=timeout,
                params={
                    "author_id": FISHAUDIO_OFFICIAL_AUTHOR_ID,
                    "sort_by": "task_count",
                    "page_size": FISHAUDIO_REALTIME_OWN_VOICES_MAX,
                },
            )
        seen: set[str] = set()
        voices: list[LiveVoice] = []
        for source, payload, own_voice in (
            ("own", own.json(), True),
            ("official", official.json(), False),
        ):
            items = payload.get("items") if isinstance(payload, dict) else None
            for item in items if isinstance(items, list) else []:
                option = voice_option(item, source) if isinstance(item, dict) else None
                if option is None or option.voice_id in seen:
                    continue
                # The vendor's own voices are read for the languages LIA speaks alone.
                if not own_voice and option.language not in _LIA_VOICE_LANGUAGES:
                    continue
                seen.add(option.voice_id)
                voices.append(
                    LiveVoice(
                        name=option.voice_id,
                        label=option.label,
                        characteristic=option.language or "",
                    )
                )
        return voices

    def knows_voice(self, name: str) -> bool:
        """A library voice id: the vendor ignores any other value in silence."""
        return _VOICE_ID.fullmatch(name) is not None

    @property
    def sample_rate(self) -> int:
        """The rate of a sample and of the session's sound."""
        return FISHAUDIO_REALTIME_SAMPLE_RATE

    async def sample_voice(self, api_key: str, voice: str, text: str) -> bytes:
        """One sentence in ``voice`` through the vendor's speech API, on the person's key.

        The Realtime model speaks the voice itself; the sample is the speech model's
        rendering of the same library voice, on the account's allowance (ADR-345).

        Raises:
            FishVoicesError: The vendor refused or did not answer.
        """
        timeout = settings.live_probe_timeout_seconds
        async with _client(api_key, timeout=timeout) as client:
            response = await fish_request(
                client,
                api_key,
                "POST",
                "/v1/tts",
                bound_s=timeout,
                json={
                    "text": text,
                    "reference_id": voice,
                    "format": "pcm",
                    "sample_rate": FISHAUDIO_REALTIME_SAMPLE_RATE,
                },
                headers={"model": FISHAUDIO_REALTIME_SAMPLE_TTS_MODEL},
            )
        return response.content

    def thinking_levels_of(self, model: str) -> tuple[str, ...]:
        """The model reasons on its own terms: no ladder."""
        return ()

    def capabilities_of(self, model: str) -> LiveModelCapabilities:
        """The model's one row."""
        return replace(_CAPABILITIES)

    async def expression_dialect(self, api_key: str, model: str) -> CueDialect:
        """A speech-to-speech model says its delivery in words: no cue (ADR-373)."""
        return NO_CUES

    def build_setup(self, inputs: LiveSetupInputs) -> dict[str, Any]:
        """The model the browser's socket names, and the ``session`` of its first ``session.update``."""
        return {"model": inputs.model, "session": session_config(inputs)}

    async def mint(
        self,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        expires_at: datetime,
        connect_deadline_at: datetime,
        holder: CredentialHolder = "page",
    ) -> LiveCredential:
        """A single-use token for ONE socket, bound to LIA's origins and its connection window.

        A token a DEVICE holds (an Audio Direct key's session) names no origin: its socket
        carries none to match (design 2026-12-17 § 3.5); it stays single-use, short-lived and
        scoped to the realtime API.

        The token lives for the connection window alone. The session it opens is
        given the vendor's longest: « one conversation per connection », so a cap
        the vendor enforced would end a session the person extended — LIA's own
        clock ends it (the session's cap, its standby, its end), never the token.

        Raises:
            FishAudioRealtimeRefused: The vendor refused the mint (its code kept).
            httpx.HTTPError: The vendor did not answer.
        """
        now = datetime.now(UTC)
        body: dict[str, Any] = {
            "scopes": [FISHAUDIO_REALTIME_SCOPE],
            "ttl_seconds": _bounded(
                (connect_deadline_at - now).total_seconds(),
                FISHAUDIO_TOKEN_TTL_SECONDS_MIN,
                FISHAUDIO_TOKEN_TTL_SECONDS_MAX,
            ),
            "max_session_duration_seconds": FISHAUDIO_TOKEN_SESSION_SECONDS_MAX,
        }
        if holder == "page" and (origins := _origins()):
            body["allowed_origins"] = origins
        async with _client(api_key, timeout=settings.live_probe_timeout_seconds) as client:
            response = await client.post(FISHAUDIO_TOKEN_MINT_PATH, json=body)
        if response.status_code >= 400:
            raise FishAudioRealtimeRefused(response.status_code, _code_of(response))
        token = response.json().get("token")
        if not isinstance(token, str) or not token:
            raise FishAudioRealtimeRefused(response.status_code, "invalid_response")
        return LiveCredential(
            name=token, expires_at=expires_at, connect_deadline_at=connect_deadline_at
        )

    async def probe(
        self, api_key: str, inputs: LiveSetupInputs, *, timeout: float
    ) -> tuple[bool, str]:
        """Open a socket on the REAL setup and close it once the vendor took it.

        The key's scopes first (free): a key that cannot mint is told so in words.
        Then the session the vendor bills by the second from ``session.created``:
        about one second, the price of a judged setup.
        """
        try:
            lacking = missing_scopes(await key_scopes(api_key, timeout=timeout))
        except _READ_FAILURES as exc:
            return False, f"the key could not be read ({type(exc).__name__})"
        if lacking:
            return False, f"the key lacks the scopes {', '.join(lacking)}"
        try:
            async with asyncio.timeout(timeout):
                return await _open_and_close(api_key, inputs)
        except TimeoutError:
            return False, "the provider did not answer in time"
        except aiohttp.ClientError as exc:
            return False, f"the provider did not answer ({type(exc).__name__})"

    async def language_voice(
        self, api_key: str, inputs: LiveSetupInputs, variant: str, gender: VoiceGender | None
    ) -> LanguageVoice:
        """The session's voice in ``variant``: kept when declared for it, else the vendor's own."""
        try:
            return await fishaudio_voices.language_voice(
                api_key,
                inputs.voice,
                variant,
                gender,
                timeout_seconds=settings.live_probe_timeout_seconds,
            )
        except _READ_FAILURES as exc:
            logger.warning(
                "fishaudio_realtime_language_voice_unread", error_type=type(exc).__name__
            )
            return LanguageVoice(voice=None, native=False)


async def _open_and_close(api_key: str, inputs: LiveSetupInputs) -> tuple[bool, str]:
    """One socket: ``session.created``, the setup, ``session.updated`` or the vendor's error."""
    url = f"{FISHAUDIO_REALTIME_WS_URL}?model={inputs.model}"
    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(url, headers=auth_headers(api_key), proxy=configured_proxy()) as socket,
    ):
        sent = False
        async for message in socket:
            if message.type is not aiohttp.WSMsgType.TEXT:
                return False, "the provider closed the socket"
            event = json.loads(message.data)
            kind = event.get("type")
            if kind == "session.created" and not sent:
                await socket.send_str(
                    json.dumps({"type": "session.update", "session": session_config(inputs)})
                )
                sent = True
            elif kind == "session.updated":
                return True, "ok"
            elif kind == "error":
                error = event.get("error") or {}
                return False, f"the provider refused the setup ({error.get('code') or 'error'})"
    return False, "the provider closed the socket"


__all__ = [
    "FishAudioRealtimeProvider",
    "FishAudioRealtimeRefused",
    "key_scopes",
    "missing_scopes",
    "session_config",
]
