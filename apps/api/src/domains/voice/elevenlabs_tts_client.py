"""ElevenLabs Text-to-Speech client.

Implements the :class:`TTSClient` protocol for ElevenLabs voices.
Endpoint: ``POST /v1/text-to-speech/{voice_id}`` with the text payload
and an optional ``voice_settings`` block. Returns the audio bytes for
the requested format (MP3 by default).

API key permissions required:
- ``text_to_speech`` to call the TTS endpoint.
- ``voices_read`` to populate the admin voice picker (handled separately
  by ``voices_catalog.get_elevenlabs_voices``).
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Any, NoReturn

import httpx
import structlog

from src.core.constants import DEFAULT_ELEVENLABS_BASE_URL
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.voice.exceptions import TTSProviderError
from src.domains.voice.protocol import RawAudioSpec
from src.domains.voice.provider_capacity import ProviderCapacityUnavailable, provider_slot
from src.domains.voice.vendor_refusal import (
    ELEVENLABS_CODE_PATHS,
    refusal_from_body,
    retry_after_of,
)
from src.infrastructure.observability.metrics_voice import (
    voice_tts_errors_total,
    voice_tts_latency_seconds,
    voice_tts_requests_total,
)
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

# The configured format is sent to the provider unchanged. Raw formats carry
# their decoding metadata separately, for consumers which probe containers.
_DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"
# Output formats whose decoding shape isn't MP3 (kept for future-proofing).
_NON_MP3_FORMATS = frozenset({"pcm_16000", "pcm_22050", "pcm_24000", "pcm_44100", "ulaw_8000"})


class ElevenLabsTTSClient:
    """ElevenLabs TTS client.

    Constructed by the factory with the active provider config. The
    ``model_id`` (one of ``eleven_multilingual_v2`` / ``eleven_turbo_v2_5``
    / ``eleven_flash_v2_5``) drives both the synthesis quality and the
    pricing row used by the cost tracker downstream.
    """

    def __init__(
        self,
        model: str = "eleven_turbo_v2_5",
        base_url: str | None = None,
        timeout_seconds: float = 60.0,
        output_format: str = _DEFAULT_OUTPUT_FORMAT,
        voice_settings: dict[str, Any] | None = None,
    ) -> None:
        api_key = LLMConfigOverrideCache.get_api_key("elevenlabs")
        if not api_key:
            raise TTSProviderError(
                code="api_key_missing",
                message=(
                    "ElevenLabs API key is not configured — TTS cannot synthesise. "
                    "Add the key under Settings → Administration → LLM Configuration → "
                    "Provider API Keys."
                ),
            )
        self._api_key = api_key
        self.model = model
        self._base_url = (base_url or DEFAULT_ELEVENLABS_BASE_URL).rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._output_format = output_format
        self._voice_settings = voice_settings or {}

        # Persistent HTTP client — one per TTSClient instance. Reusing the
        # same connection across calls saves ~100–300 ms per synthesis (TLS
        # handshake + DNS + TCP setup); critical when synthesising several
        # short sentences in a row (sentence streaming flow).
        self._http_client: httpx.AsyncClient = httpx.AsyncClient(
            verify=shared_http1_tls_context(),
            timeout=self._timeout_seconds,
            limits=httpx.Limits(
                max_keepalive_connections=10,
                max_connections=20,
                keepalive_expiry=60.0,
            ),
            headers={
                "xi-api-key": self._api_key,
                "Accept": "audio/mpeg",
                "Content-Type": "application/json",
            },
        )

    # ------------------------------------------------------------------
    # TTSClient protocol surface
    # ------------------------------------------------------------------

    @property
    def provider_name(self) -> str:
        return "elevenlabs"

    @property
    def audio_format(self) -> str:
        # The TTSClient protocol expects a short MIME-like extension token.
        if self._output_format in _NON_MP3_FORMATS:
            return self._output_format.split("_", 1)[0]  # "pcm" / "ulaw"
        return "mp3"

    @property
    def raw_audio_spec(self) -> RawAudioSpec | None:
        """The rate in the configured PCM/u-law format, never a guessed rate."""
        if self._output_format not in _NON_MP3_FORMATS:
            return None
        encoding, rate = self._output_format.split("_", 1)
        return RawAudioSpec(int(rate), "ulaw" if encoding == "ulaw" else "pcm_s16le")

    async def synthesize(
        self,
        text: str,
        voice_name: str | None = None,
        **kwargs: Any,
    ) -> bytes:
        """Synthesise ``text`` to audio bytes using ``voice_name`` (= voice_id).

        Returns the raw bytes; format is given by :attr:`audio_format`.
        """
        if not voice_name:
            raise ValueError("ElevenLabs TTS requires an explicit voice_id (voice_name).")

        voice_id = voice_name
        url = f"{self._base_url}/text-to-speech/{voice_id}"
        params = {"output_format": self._output_format}
        body: dict[str, Any] = {
            "text": text,
            "model_id": self.model,
        }
        # ADR-237: a per-call override (mood-bent settings) wins over the
        # constructor block; both absent = provider defaults, as before.
        effective_settings = kwargs.get("voice_settings") or self._voice_settings
        if effective_settings:
            body["voice_settings"] = effective_settings

        # Align with the shared voice_tts_* Prometheus counters which carry
        # ["voice_name"] (latency / requests) and ["error_type", "voice_name"]
        # (errors). Using extra labels (e.g. ``provider``) raises
        # ``Incorrect label names`` at the prometheus_client library level and
        # silently breaks every TTS request — provider is implicit via
        # voice_id pattern (UUID = ElevenLabs, short = OpenAI).
        start = time.perf_counter()
        try:
            # Reuse the persistent client (default headers already set).
            # The quota belongs to the account, across sentences, clients and workers.
            # Bound queueing + HTTP together so a lease always outlives its request.
            async with asyncio.timeout(self._timeout_seconds):
                async with provider_slot(
                    self.provider_name, self._api_key, timeout_seconds=self._timeout_seconds
                ):
                    response = await self._http_client.post(url, params=params, json=body)
        except ProviderCapacityUnavailable as exc:
            raise TTSProviderError(
                code="provider_network_error",
                message="ElevenLabs TTS capacity could not be reserved.",
                details={"stage": "capacity_reservation"},
            ) from exc
        except (TimeoutError, httpx.TimeoutException) as exc:
            voice_tts_errors_total.labels(error_type="timeout", voice_name=voice_id).inc()
            voice_tts_requests_total.labels(status="error", voice_name=voice_id).inc()
            raise TTSProviderError(
                code="provider_timeout",
                message=f"ElevenLabs TTS timed out after {self._timeout_seconds}s",
            ) from exc
        except httpx.HTTPError as exc:
            voice_tts_errors_total.labels(error_type="http", voice_name=voice_id).inc()
            voice_tts_requests_total.labels(status="error", voice_name=voice_id).inc()
            raise TTSProviderError(
                code="provider_network_error",
                message=f"ElevenLabs TTS HTTP error: {exc}",
                details={"exception_type": type(exc).__name__},
            ) from exc

        latency = time.perf_counter() - start
        voice_tts_latency_seconds.labels(voice_name=voice_id).observe(latency)

        if response.status_code >= 400:
            self._raise_refusal(response, voice_id)

        voice_tts_requests_total.labels(status="success", voice_name=voice_id).inc()
        logger.debug(
            "elevenlabs_tts_synthesised",
            model=self.model,
            voice_id=voice_id,
            audio_bytes=len(response.content),
            latency_s=round(latency, 3),
        )
        return response.content

    def _raise_refusal(self, response: httpx.Response, voice_id: str) -> NoReturn:
        """A refusal by its facts — status and bounded vendor code, never its body.

        The vendor validates a request the way FastAPI does: a 422 echoes the
        field it refused, the line being voiced included (ADR-317). A 429 is
        told apart so the streamer waits out the ``Retry-After`` it states.
        """
        refusal = refusal_from_body(response, *ELEVENLABS_CODE_PATHS)
        voice_tts_errors_total.labels(
            error_type=f"http_{refusal.status}", voice_name=voice_id
        ).inc()
        voice_tts_requests_total.labels(status="error", voice_name=voice_id).inc()
        logger.warning(
            "elevenlabs_tts_http_error",
            model=self.model,
            status_code=refusal.status,
            vendor_code=refusal.vendor_code,
        )
        if refusal.status == 429:
            raise TTSProviderError(
                code="provider_rate_limited",
                message=f"ElevenLabs TTS rate limited ({refusal.vendor_code})",
                retry_after_seconds=retry_after_of(response),
                details=refusal.details(),
            )
        raise TTSProviderError(
            code="provider_http_error",
            message=f"ElevenLabs TTS returned HTTP {refusal.status} ({refusal.vendor_code})",
            details=refusal.details(),
        )

    async def close(self) -> None:
        """Close the persistent httpx client and release pooled connections."""
        # Already closed or never opened; non-fatal.
        with suppress(Exception):
            await self._http_client.aclose()
