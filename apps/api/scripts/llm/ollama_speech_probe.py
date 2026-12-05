"""Hear and transcribe with the instance's Ollama server, through LIA's own clients (NETWORK).

A MEASUREMENT, never a gate (ADR-155): it needs a server that RUNS a speech
model and a model that takes audio, which no build machine has. It costs
nothing — the server is the instance's — and it says, on real models, what the
unit suites hold against a transport answering as the documentation says
(ADR-267 amendment 2026-12-04). Run it where the application's settings load —
inside the API container, which reaches the server at the address it is given::

    docker exec lia-api-dev python -m scripts.llm.ollama_speech_probe \
        --address http://host.docker.internal:11434 --speech-model phonon \
        --listening-model <a model whose capabilities include "audio"> --out /tmp/probe.wav

Left without ``--address``, it reads ``OLLAMA_BASE_URL`` — never the address an
administrator saved, which only a booted application has loaded.

What it plays, each step reported by its facts:

1. the voices the speech model names (``POST /api/show``);
2. a sentence spoken with ``--voice`` (the checkpoint's own when left out), the
   samples written to ``--out`` as a WAV a player opens;
3. the same sentence asked with a voice the model does not name: LIA never
   sends that name, the checkpoint's own voice speaks;
4. the audio of step 2 transcribed by the listening model — a round trip whose
   two ends are printed side by side.

A step that fails is reported with the code LIA's client classified it under
and the run goes on; the exit status is 1 when any step failed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from src.core.constants import OLLAMA_BASE_URL_ENV, OLLAMA_TTS_SAMPLE_RATE
from src.domains.voice.exceptions import TTSProviderError
from src.domains.voice.ollama_tts_client import OllamaTTSClient, ollama_server_root
from src.domains.voice.stt.exceptions import STTProviderError
from src.domains.voice.stt.ollama_stt import OllamaSttService
from src.domains.voice.voices_catalog import OllamaVoicesError, get_ollama_voices
from src.infrastructure.media.wav import wav_bytes

SENTENCE = "Hello, this is LIA speaking through the instance's own server."
#: A name no model lists: what LIA does with a voice kept from another model.
FOREIGN_VOICE = "a-voice-of-another-model"


async def _voices(root: str, model: str) -> dict[str, Any]:
    try:
        voices = await get_ollama_voices(root, model, timeout_seconds=30.0)
    except OllamaVoicesError as error:
        return {"ok": False, **error.details}
    return {"ok": True, "voices": [voice.voice_id for voice in voices]}


async def _speech(model: str, voice: str | None, timeout: float) -> tuple[dict[str, Any], bytes]:
    client = OllamaTTSClient(model=model, timeout_seconds=timeout)
    try:
        samples = await client.synthesize(SENTENCE, voice)
    except TTSProviderError as error:
        return {"ok": False, "asked": voice, "code": error.code, **(error.details or {})}, b""
    finally:
        await client.close()
    seconds = len(samples) / (OLLAMA_TTS_SAMPLE_RATE * 2)
    return {"ok": True, "asked": voice, "audio_seconds": round(seconds, 2)}, samples


async def _transcription(
    address: str, model: str, samples: bytes, timeout: float
) -> dict[str, Any]:
    service = OllamaSttService(address=address, model=model, timeout_seconds=timeout)
    try:
        heard = await service.transcribe_pcm_int16_async(
            samples, sample_rate=OLLAMA_TTS_SAMPLE_RATE, language="en"
        )
    except STTProviderError as error:
        return {"ok": False, "code": error.code, **(error.details or {})}
    return {
        "ok": True,
        "said": SENTENCE,
        "heard": heard.text,
        "audio_seconds": round(heard.audio_duration_seconds, 2),
        "language": heard.language_code,
    }


async def main() -> int:
    """Play the four steps and print their report."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--address", help=f"the server's address (default: ${OLLAMA_BASE_URL_ENV})")
    parser.add_argument("--speech-model", required=True, help="a model whose capability is speech")
    parser.add_argument("--listening-model", help="a model that takes audio in (step 4)")
    parser.add_argument("--voice", help="one of the speech model's voices (default: its own)")
    parser.add_argument("--out", type=Path, help="where to write the spoken sentence, as a WAV")
    parser.add_argument("--timeout", type=float, default=120.0, help="seconds, per request")
    args = parser.parse_args()

    if args.address:
        # The clients read the address as the application does: one resolution.
        os.environ[OLLAMA_BASE_URL_ENV] = args.address
    root = ollama_server_root()
    if not root:
        parser.error(f"no address: pass --address or set {OLLAMA_BASE_URL_ENV}")

    report: dict[str, Any] = {"server": root, "speech_model": args.speech_model}
    report["voices"] = await _voices(root, args.speech_model)
    report["speech"], samples = await _speech(args.speech_model, args.voice, args.timeout)
    report["voice_of_another_model"], _ = await _speech(
        args.speech_model, FOREIGN_VOICE, args.timeout
    )
    if samples and args.out:
        args.out.write_bytes(wav_bytes(samples, OLLAMA_TTS_SAMPLE_RATE))
        report["speech"]["written_to"] = str(args.out)
    if args.listening_model and samples:
        report["transcription"] = await _transcription(
            root, args.listening_model, samples, args.timeout
        )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return (
        0 if all(step.get("ok", True) for step in report.values() if isinstance(step, dict)) else 1
    )


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
