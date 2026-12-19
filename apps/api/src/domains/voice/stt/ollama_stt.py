"""Ollama speech-to-text service — the instance's own server listens (ADR-267 amendment).

Fourth remote engine of the voice mode and the meetings (ADR-345), on the door
Ollama documents for transcription, ``POST /v1/audio/transcriptions``: a
multipart ``file`` and a ``model`` that accepts audio (capability ``audio``).
Read in the vendor's documentation and public source, its route and error
envelope measured on a 0.40.16 server (2026-12-04):

- the file is a **WAV** (nothing else is taken) — the voice mode's raw PCM is
  wrapped in one, a meeting's recording is decoded to PCM by ffmpeg;
- ``response_format=verbose_json`` answers ``text``, ``duration`` and one
  ``segment`` per piece of audio the model took at once (thirty seconds for
  current models, cut at pauses by the server) — no speaker is ever named;
- ``language`` is an ISO 639-1 hint (one of LIA's six, through the one door
  that reads a stored language as two letters); left out, the model detects it.

A recording is sent in BLOCKS (``OLLAMA_STT_BLOCK_SECONDS``): a whole meeting as
one WAV is hundreds of megabytes a worker would hold, and a block is what the
local engine already decodes at a time. Nothing is billed — the server is the
instance's — and no key is sent: its address is kept where a key would be.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import structlog

from src.core.constants import OLLAMA_STT_BLOCK_SECONDS, OLLAMA_TRANSCRIPTIONS_PATH
from src.core.i18n_types import iso_639_1_hint
from src.domains.voice.stt.exceptions import STTProviderError
from src.domains.voice.stt.protocol import STTFileResult, STTResult, TranscriptWord
from src.domains.voice.vendor_refusal import OLLAMA_CODE_PATHS, payload_shape, refusal_from_body
from src.infrastructure.llm.providers.ollama_urls import ollama_native_root
from src.infrastructure.media.ffmpeg import FfmpegError, probe_duration, run_ffmpeg
from src.infrastructure.media.wav import wav_bytes
from src.infrastructure.multipart_upload import FormFile, multipart_upload
from src.infrastructure.utils.tls_context import shared_http1_tls_context

logger = structlog.get_logger(__name__)

#: The rate a recording is decoded at before it is sent: speech needs no more.
_BLOCK_SAMPLE_RATE = 16000


@dataclass(frozen=True, slots=True)
class _Heard:
    """What the server answered for one WAV."""

    text: str
    segments: tuple[TranscriptWord, ...]
    duration_seconds: float
    language: str | None


class OllamaSttService:
    """Speech-To-Text by a model of the instance's Ollama server."""

    def __init__(self, address: str, model: str, timeout_seconds: float = 60.0) -> None:
        """Bind the service to the configured server.

        Args:
            address: The server's address, in any shape an operator typed.
            model: A model that accepts audio, as the server names it.
            timeout_seconds: The bound of one voice-mode request.

        Raises:
            STTProviderError: ``ollama_address_missing`` when no address is set.
        """
        if not address or not address.strip():
            raise STTProviderError(
                code="ollama_address_missing",
                message="The Ollama server address is not configured",
            )
        self._url = f"{ollama_native_root(address)}{OLLAMA_TRANSCRIPTIONS_PATH}"
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def transcribe_pcm_int16_async(
        self,
        pcm_int16_bytes: bytes,
        sample_rate: int = 16000,
        language: str | None = None,
    ) -> STTResult:
        """The voice mode's clip: raw PCM wrapped in the WAV the server takes."""
        if not pcm_int16_bytes:
            return STTResult(text="", audio_duration_seconds=0.0, language_code=language)
        heard = await self._post(
            wav_bytes(pcm_int16_bytes, sample_rate),
            language=language,
            timeout_seconds=self._timeout_seconds,
        )
        return STTResult(
            text=heard.text,
            audio_duration_seconds=heard.duration_seconds
            or len(pcm_int16_bytes) / (sample_rate * 2),
            language_code=heard.language or language,
        )

    async def transcribe_file_async(
        self,
        path: str,
        mime_type: str,
        *,
        diarize: bool,
        language: str | None,
        timeout_seconds: float,
    ) -> STTFileResult:
        """Transcribe a whole recording, block after block.

        Args:
            path: The recording on the API's filesystem, in any container ffmpeg reads.
            mime_type: Its MIME type (unused: every block is decoded to a WAV).
            diarize: Ignored — the server names no speaker, and the result says so.
            language: ISO-639-1 hint, ``None`` = the model detects it.
            timeout_seconds: The bound of each block's decode and request.

        Returns:
            The text, one timed entry per piece the model took, the seconds heard.

        Raises:
            STTProviderError: When the recording cannot be decoded, or the server
                fails; ``code`` classifies it.
        """
        source = Path(path)
        try:
            duration = await probe_duration(source, timeout_s=timeout_seconds)
        except FfmpegError as exc:
            raise _unreadable(exc) from exc
        texts: list[str] = []
        segments: list[TranscriptWord] = []
        heard_seconds = 0.0
        detected: str | None = None
        # At least one block: a recording whose length rounds to nothing still gets one decode.
        for index in range(max(1, math.ceil(max(duration, 0.0) / OLLAMA_STT_BLOCK_SECONDS))):
            offset = float(index * OLLAMA_STT_BLOCK_SECONDS)
            pcm = await self._decode_block(source, offset, timeout_seconds=timeout_seconds)
            if not pcm:
                break
            heard = await self._post(
                wav_bytes(pcm, _BLOCK_SAMPLE_RATE),
                language=language,
                timeout_seconds=timeout_seconds,
            )
            block_seconds = len(pcm) / (_BLOCK_SAMPLE_RATE * 2)
            heard_seconds += block_seconds
            detected = detected or heard.language
            said = heard.text.strip()
            if said:
                texts.append(said)
            # Words with no timed piece still belong to the transcript: a reader
            # of the timed entries alone would lose the block (the turns are
            # built from them as soon as one block carries any).
            pieces = heard.segments or (
                (TranscriptWord(text=said, start=0.0, end=block_seconds),) if said else ()
            )
            segments.extend(
                TranscriptWord(text=piece.text, start=piece.start + offset, end=piece.end + offset)
                for piece in pieces
            )
        logger.info(
            "ollama_stt_file_completed",
            model=self._model,
            audio_duration_seconds=round(heard_seconds, 2),
            segments=len(segments),
        )
        return STTFileResult(
            text=" ".join(texts),
            words=segments,
            audio_duration_seconds=heard_seconds,
            language_code=language or detected,
            diarized=False,
        )

    @staticmethod
    async def _decode_block(source: Path, offset: float, *, timeout_seconds: float) -> bytes:
        """One block of the recording as raw mono 16-bit PCM (ffmpeg on stdout)."""
        try:
            return await run_ffmpeg(
                [
                    "-ss",
                    f"{offset:.3f}",
                    "-t",
                    f"{OLLAMA_STT_BLOCK_SECONDS:.3f}",
                    "-i",
                    str(source),
                    "-f",
                    "s16le",
                    "-ac",
                    "1",
                    "-ar",
                    str(_BLOCK_SAMPLE_RATE),
                    "pipe:1",
                ],
                timeout_s=timeout_seconds,
            )
        except FfmpegError as exc:
            raise _unreadable(exc) from exc

    async def _post(self, wav: bytes, *, language: str | None, timeout_seconds: float) -> _Heard:
        """One WAV to the server; its answer, read."""
        data = {"model": self._model, "response_format": "verbose_json"}
        hint = iso_639_1_hint(language)
        if hint:
            data["language"] = hint
        upload = multipart_upload(data, FormFile("file", "audio.wav", "audio/wav"), wav)
        try:
            async with httpx.AsyncClient(
                verify=shared_http1_tls_context(), timeout=timeout_seconds
            ) as client:
                response = await client.post(
                    self._url, headers=upload.headers, content=upload.content
                )
        except httpx.TimeoutException as exc:
            raise STTProviderError(
                code="provider_timeout",
                message=f"Ollama transcription timed out after {timeout_seconds}s",
            ) from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            # ``InvalidURL`` is no ``HTTPError``: an address an operator mistyped
            # (a port that is no number) must fail as a classified refusal too.
            raise STTProviderError(
                code="provider_http_error",
                message=f"The Ollama server could not be reached ({type(exc).__name__})",
            ) from exc
        self._raise_for_status(response)
        return self._read(response)

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        """A refusal by its facts alone: its body may quote what was said (ADR-317)."""
        if response.status_code < 400:
            return
        refusal = refusal_from_body(response, *OLLAMA_CODE_PATHS)
        logger.warning(
            "ollama_stt_http_error", status_code=refusal.status, vendor_code=refusal.vendor_code
        )
        if refusal.status == 413:
            raise STTProviderError(
                code="provider_file_too_large",
                message="Ollama refused the size of the audio",
                details=refusal.details(),
            )
        raise STTProviderError(
            code="provider_http_error",
            message=f"Ollama returned HTTP {refusal.status}",
            details=refusal.details(),
        )

    @staticmethod
    def _read(response: httpx.Response) -> _Heard:
        """The transcription of a 2xx answer, or ``provider_invalid_response``."""
        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise STTProviderError(
                code="provider_invalid_response", message="Ollama response is not valid JSON"
            ) from exc
        text = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(text, str):
            # The answer is the person's words: it travels by its keys alone (ADR-317).
            raise STTProviderError(
                code="provider_invalid_response",
                message="Ollama response missing 'text'",
                details=payload_shape(payload),
            )
        duration = payload.get("duration")
        language = payload.get("language")
        listed = payload.get("segments")
        return _Heard(
            text=text,
            segments=tuple(
                TranscriptWord(
                    text=str(segment.get("text", "")).strip(),
                    start=_seconds(segment.get("start")),
                    end=_seconds(segment.get("end")),
                )
                for segment in (listed if isinstance(listed, list) else [])
                if isinstance(segment, dict)
            ),
            duration_seconds=_seconds(duration),
            language=language if isinstance(language, str) and language else None,
        )


def _seconds(value: object) -> float:
    """A non-negative number of seconds; anything else reads as none."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value) if value > 0 else 0.0


def _unreadable(error: FfmpegError) -> STTProviderError:
    """A recording ffmpeg could not decode — its kind, never the tool's words."""
    return STTProviderError(
        code="provider_http_error", message=f"Audio file unreadable ({error.kind})"
    )


__all__ = ["OllamaSttService"]
