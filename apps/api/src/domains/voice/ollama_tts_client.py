"""Ollama text-to-speech client — the instance's own server, read aloud (ADR-267 amendment).

Implements the :class:`TTSClient` protocol on the door Ollama documents for speech,
``POST /v1/audio/speech`` (0.40.8): it lives under the server's OpenAI-compatible
root because that is its only spelling, and LIA speaks to it directly — its own
request, Ollama's own error envelope — never through another vendor's client.

What the server takes, read in its documentation and measured on 0.40.16
(2026-12-04):

- ``model``, ``input`` (4,096 characters at most) and an optional ``voice`` — one of
  the names ``/api/show`` lists for the model, or none for the checkpoint's own.
  An unknown voice answers 400: a voice is the MODEL's, so a name chosen on
  another model is never sent (:meth:`OllamaTTSClient._named_voice`);
- ``response_format``: ``wav`` or ``pcm``, nothing else (``mp3`` answers 400). Raw
  PCM is asked for: the WAV it streams is headed before its length is known, so
  its size fields hold a maximum — LIA writes the container itself, once the
  samples are all there (:mod:`~src.domains.voice.audio_output`);
- anything it does not support answers 400 instead of being ignored, so no
  delivery control is sent (the family declares none).

A text longer than one request takes is cut at sentence ends and spoken piece by
piece; raw samples join end to end. Nothing is billed: the server is the
instance's, and its address is kept where a provider's key would be.
"""

from __future__ import annotations

import time
from contextlib import suppress
from typing import Final, NoReturn

import httpx
import structlog

from src.core.config import settings
from src.core.constants import (
    OLLAMA_PROVIDER_NAME,
    OLLAMA_SPEECH_PATH,
    OLLAMA_TTS_DEFAULT_VOICE,
    OLLAMA_TTS_MAX_INPUT_CHARS,
    OLLAMA_TTS_SAMPLE_RATE,
)
from src.domains.voice.exceptions import TTSProviderError
from src.domains.voice.protocol import RawAudioSpec
from src.domains.voice.vendor_refusal import OLLAMA_CODE_PATHS, refusal_from_body
from src.domains.voice.voices_catalog import OllamaVoicesError, get_cached_ollama_voices
from src.infrastructure.llm.providers.ollama_urls import ollama_native_root, resolve_ollama_url
from src.infrastructure.observability.metrics_voice import (
    voice_tts_errors_total,
    voice_tts_latency_seconds,
    voice_tts_requests_total,
)
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

#: The bound of one request when the slot states none.
_DEFAULT_TIMEOUT_SECONDS: Final[float] = 60.0
#: Where a text may be cut, best first: a sentence end, then any blank.
_SENTENCE_ENDS = (". ", "! ", "? ", "… ", "。", "！", "？", "\n")


def ollama_server_root() -> str | None:
    """The root the instance's Ollama server answers at, or ``None`` when none is set.

    The one reading of the configured address (:mod:`ollama_urls`): the admin's
    value first, the environment's after, the ``/v1`` suffix an operator may have
    typed removed.
    """
    raw = resolve_ollama_url()
    return ollama_native_root(raw) if raw else None


def spoken_pieces(text: str, limit: int = OLLAMA_TTS_MAX_INPUT_CHARS) -> list[str]:
    """``text`` in pieces one request takes, cut where a reader would breathe.

    Args:
        text: What to say.
        limit: The most characters of one request.

    Returns:
        The pieces, in order, none longer than ``limit`` and none empty: cut after
        the last sentence end that fits, else at the last blank, else at the limit.
    """
    pieces: list[str] = []
    rest = text.strip()
    while len(rest) > limit:
        window = rest[:limit]
        cut = max(
            (window.rfind(mark) + len(mark) for mark in _SENTENCE_ENDS if mark in window),
            default=0,
        )
        if cut <= 0:
            cut = window.rfind(" ") + 1 or limit
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return [piece for piece in pieces if piece]


class OllamaTTSClient:
    """Speech from a model of the instance's Ollama server.

    Constructed by the factory with the slot's model. One persistent HTTP client
    per instance, closed by :meth:`close` (its owner is whoever built it).
    """

    def __init__(self, model: str, timeout_seconds: float | None = None) -> None:
        """Bind the client to the configured server.

        Args:
            model: The speech model, as the server names it.
            timeout_seconds: The bound of one request — the slot's own, which the
                administrator sets beside the model (a server the instance runs is
                as fast as its hardware); ``None`` leaves the default.

        Raises:
            TTSProviderError: ``address_missing`` when no server address is set.
        """
        root = ollama_server_root()
        if not root:
            raise TTSProviderError(
                code="address_missing",
                message=(
                    "The Ollama server address is not configured — it cannot speak. "
                    "Add it under Settings → Administration → LLM Configuration → "
                    "Provider API Keys."
                ),
            )
        self.model = model
        self._root = root
        self._url = f"{root}{OLLAMA_SPEECH_PATH}"
        self._timeout_seconds = timeout_seconds or _DEFAULT_TIMEOUT_SECONDS
        self._http_client = httpx.AsyncClient(
            verify=shared_http1_tls_context(), timeout=self._timeout_seconds
        )
        # What the MODEL names, read once for this client's life (a turn, a
        # programme): facts of the model, never of a request or a person.
        self._voices: frozenset[str] | None = None
        self._voices_read = False
        self._unlisted: set[str] = set()

    @property
    def provider_name(self) -> str:
        """The provider, for logging, metrics and billing (nothing is billed)."""
        return OLLAMA_PROVIDER_NAME

    @property
    def audio_format(self) -> str:
        """Raw samples: a consumer wraps them with :attr:`raw_audio_spec`."""
        return "pcm"

    @property
    def raw_audio_spec(self) -> RawAudioSpec | None:
        """Mono signed 16-bit little-endian, at the rate every speech model returns."""
        return RawAudioSpec(OLLAMA_TTS_SAMPLE_RATE)

    async def synthesize(
        self,
        text: str,
        voice_name: str | None = None,
        **kwargs: object,
    ) -> bytes:
        """Speak ``text`` with ``voice_name``, or with the checkpoint's own voice.

        Args:
            text: What to say; cut into requests when longer than one takes.
            voice_name: A voice the model names; none, or ``default``, is the
                checkpoint's own.
            **kwargs: Delivery controls of other engines — none is sent: the
                server refuses what it does not support.

        Returns:
            The raw samples of the whole text, piece after piece.

        Raises:
            TTSProviderError: When the server cannot be reached, refuses the
                request, or answers no audio. Carries a stable ``code``.
        """
        voice = await self._named_voice(voice_name)
        label = voice or OLLAMA_TTS_DEFAULT_VOICE
        started = time.perf_counter()
        samples = bytearray()
        for piece in spoken_pieces(text):
            samples += await self._speak(piece, voice, label)
        latency = time.perf_counter() - started
        voice_tts_latency_seconds.labels(voice_name=label).observe(latency)
        if not samples:
            voice_tts_errors_total.labels(error_type="empty_response", voice_name=label).inc()
            voice_tts_requests_total.labels(status="error", voice_name=label).inc()
            raise TTSProviderError(
                code="provider_invalid_response",
                message="Ollama returned no audio samples.",
            )
        voice_tts_requests_total.labels(status="success", voice_name=label).inc()
        logger.debug(
            "ollama_tts_synthesised",
            model=self.model,
            text_length=len(text),
            audio_bytes=len(samples),
            latency_s=round(latency, 3),
        )
        return bytes(samples)

    async def _named_voice(self, voice_name: str | None) -> str | None:
        """The voice the request names — ``None`` for the checkpoint's own.

        A voice is the MODEL's: a name chosen on another model (the slot's model
        changed, a model was pulled again) is refused by the server, and that 400
        would silence every line of whoever kept it. The model's voices are read
        once per client, through the cache the voice pages fill; a name it does
        not list is spoken with the checkpoint's own voice, and said in the log.
        When the list cannot be read the name is sent as it is: the server decides.

        Args:
            voice_name: The voice a caller chose, or none.

        Returns:
            The name to send, or ``None`` when the checkpoint's own voice speaks.
        """
        if not voice_name or voice_name == OLLAMA_TTS_DEFAULT_VOICE:
            return None
        if not self._voices_read:
            self._voices_read = True
            # A list nobody could read proves nothing about the name; its reader
            # logged why.
            with suppress(OllamaVoicesError):
                listed = await get_cached_ollama_voices(
                    self._root,
                    self.model,
                    timeout_seconds=settings.ollama_discovery_timeout_seconds,
                )
                self._voices = frozenset(option.voice_id for option in listed)
        if self._voices is None or voice_name in self._voices:
            return voice_name
        if voice_name not in self._unlisted:
            self._unlisted.add(voice_name)
            logger.warning(
                "ollama_tts_voice_not_of_model", model=self.model, model_voices=len(self._voices)
            )
        return None

    async def _speak(self, piece: str, voice: str | None, label: str) -> bytes:
        """One request: the samples of ``piece``."""
        body: dict[str, str] = {"model": self.model, "input": piece, "response_format": "pcm"}
        if voice is not None:
            body["voice"] = voice
        try:
            response = await self._http_client.post(self._url, json=body)
        except httpx.TimeoutException as exc:
            self._count_failure("timeout", label)
            raise TTSProviderError(
                code="provider_timeout",
                message=f"Ollama speech timed out after {self._timeout_seconds}s",
            ) from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            # ``InvalidURL`` is no ``HTTPError``: an address an operator mistyped
            # (a port that is no number) must fail as a classified error too.
            self._count_failure("http", label)
            raise TTSProviderError(
                code="provider_network_error",
                message="The Ollama server could not be reached.",
                details={"exception_type": type(exc).__name__},
            ) from exc
        if response.status_code >= 400:
            self._raise_refusal(response, label)
        samples = response.content
        # Whole 16-bit samples only: pieces join end to end, and one stray byte
        # would shift every sample after it into noise.
        return samples[: len(samples) - len(samples) % 2]

    @staticmethod
    def _count_failure(error_type: str, label: str) -> None:
        voice_tts_errors_total.labels(error_type=error_type, voice_name=label).inc()
        voice_tts_requests_total.labels(status="error", voice_name=label).inc()

    def _raise_refusal(self, response: httpx.Response, label: str) -> NoReturn:
        """A refusal by its facts — status and bounded cause, never its words.

        The server's message quotes what it refused (a model's name, a voice's,
        the list of those it has): it stays in the answer (ADR-317). A model
        that was never pulled is a 404; a model that cannot speak, an unknown
        voice or an unsupported option is a 400.
        """
        refusal = refusal_from_body(response, *OLLAMA_CODE_PATHS)
        self._count_failure(f"http_{refusal.status}", label)
        logger.warning(
            "ollama_tts_http_error",
            model=self.model,
            status_code=refusal.status,
            vendor_code=refusal.vendor_code,
        )
        raise TTSProviderError(
            code="provider_http_error",
            message=f"Ollama speech returned HTTP {refusal.status} ({refusal.vendor_code})",
            details=refusal.details(),
        )

    async def close(self) -> None:
        """Close the persistent HTTP client."""
        # Already closed or never opened; non-fatal.
        with suppress(Exception):
            await self._http_client.aclose()


__all__ = ["OllamaTTSClient", "ollama_server_root", "spoken_pieces"]
