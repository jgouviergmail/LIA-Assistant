"""
Prometheus metrics for Voice feature (TTS and STT).

Implements RED metrics (Rate, Errors, Duration) for:
- TTS: multi-provider synthesis (Edge / OpenAI / ElevenLabs, ADR-081)
- TTS: Voice comment LLM generation
- TTS: Audio streaming performance (sentence streaming, ADR-082)
- STT: Sherpa-onnx local transcription + ElevenLabs Scribe remote (ADR-080)
- WebSocket: Audio streaming connections and throughput

Phase: Voice Feature Implementation (2025-12-24)
Updated: 2025-12-29 - Migrated from Google Cloud TTS to Edge TTS
Updated: 2026-02-01 - Added STT and WebSocket metrics (Sherpa-onnx)
Updated: 2026-05-07 - Multi-provider TTS catalogue (ADR-081); STT remote (ADR-080)

Provider attribution: the ``voice_name`` label is provider-implicit — Edge
voices use Microsoft naming (``fr-FR-RemyMultilingualNeural``…), OpenAI
voices are short tokens (``alloy``/``echo``/``nova``…), and ElevenLabs
voices are UUIDs from the account-scoped catalogue. Adding an explicit
``provider`` label is intentionally avoided: ``prometheus_client`` raises
``Incorrect label names`` if extra labels are appended after the first
metric instantiation, and silently breaks every downstream synthesise
call. Provider can be derived from voice naming pattern at query time.
"""

from prometheus_client import Counter, Gauge, Histogram

# ============================================================================
# TTS API METRICS (every provider of the voice families)
# ============================================================================

voice_tts_requests_total = Counter(
    "voice_tts_requests_total",
    "Total TTS API requests across providers",
    ["status", "voice_name"],
    # status: success/error
    # voice_name: provider-specific (Edge voice id, OpenAI voice token,
    # ElevenLabs UUID, Fish Audio model id). Tracks usage patterns per voice.
)

voice_tts_latency_seconds = Histogram(
    "voice_tts_latency_seconds",
    "TTS API call latency across providers",
    ["voice_name"],
    # A sentence takes 0.1-2 s on most engines; a Fish Audio socket session
    # measured 2.6-2.7 s and a dialogue take is one call for several lines
    # (ADR-345). The upper buckets keep their p95 readable instead of reading
    # 3 s for anything slower.
    buckets=[0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 20.0, 30.0, 60.0],
)

voice_tts_errors_total = Counter(
    "voice_tts_errors_total",
    "Total TTS API errors by type across providers",
    ["error_type", "voice_name"],
    # error_type: network_error / synthesis_error / empty_response
    # / invalid_response / encoding_error / timeout / http / http_<code>
    # / rate_limit / auth_error.
    # Tracks error patterns for reliability monitoring.
)

voice_tts_transport_fallbacks_total = Counter(
    "voice_tts_transport_fallbacks_total",
    "Syntheses a voice slot asked to send over a WebSocket, answered over HTTP (ADR-345)",
    ["provider", "reason"],
    # provider: the TTS provider (fishaudio)
    # reason: the socket's failure code (provider_network_error / provider_timeout
    #         / provider_invalid_response) — a quota or a refusal is never retried.
)

# ============================================================================
# VOICE COMMENT LLM METRICS
# ============================================================================

voice_comment_generation_duration_seconds = Histogram(
    "voice_comment_generation_duration_seconds",
    "Duration of voice comment LLM generation",
    ["model"],
    # Buckets optimized for fast LLM generation
    # Expected: 0.5-3s for voice comments (max 6 sentences)
    buckets=[0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0],
)

voice_comment_sentences_total = Counter(
    "voice_comment_sentences_total",
    "Total sentences generated in voice comments",
    # Tracks content density of voice comments
    # Expected: 1-6 sentences per comment
)

# ============================================================================
# AUDIO STREAMING METRICS
# ============================================================================

voice_audio_bytes_total = Counter(
    "voice_audio_bytes_total",
    "Total audio bytes generated and streamed",
    ["voice_name", "encoding", "sample_rate"],
    # voice_name: provider-specific (Edge / OpenAI / ElevenLabs).
    # encoding: MP3 (Edge & OpenAI default), or provider-specific (OPUS,
    # AAC, FLAC, WAV, PCM, ULAW depending on the active config).
    # sample_rate: provider-specific (24000 for Edge, configurable for
    # OpenAI / ElevenLabs).
    # Tracks audio payload sizes for bandwidth analysis.
)

voice_audio_chunks_total = Counter(
    "voice_audio_chunks_total",
    "Total audio chunks streamed to clients",
    # Tracks streaming granularity
    # Higher count = more sentence-level chunks
)

voice_streaming_duration_seconds = Histogram(
    "voice_streaming_duration_seconds",
    "Total voice streaming duration (LLM + TTS)",
    # Buckets for end-to-end voice feature latency
    # Expected: 2-10s for complete voice comment
    buckets=[0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0],
)

voice_time_to_first_audio_seconds = Histogram(
    "voice_time_to_first_audio_seconds",
    "Time to first audio chunk (perceived latency)",
    # Critical UX metric: first audio chunk triggers playback start
    # Target: P95 < 2s
    buckets=[0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0],
)

# ============================================================================
# USER PREFERENCE METRICS
# ============================================================================

voice_preference_toggles_total = Counter(
    "voice_preference_toggles_total",
    "Total voice preference toggle operations",
    ["action"],
    # action: enabled/disabled
    # Tracks feature adoption and opt-out rates
)

voice_sessions_total = Counter(
    "voice_sessions_total",
    "Total chat sessions with voice enabled",
    ["lia_gender"],
    # lia_gender: male/female
    # Tracks voice usage by LIA avatar preference
)

# ============================================================================
# ERROR & FALLBACK METRICS
# ============================================================================

voice_fallback_total = Counter(
    "voice_fallback_total",
    "Total voice feature fallbacks (graceful degradation)",
    ["reason"],
    # reason: tts_error (a voice-comment sentence failed) / llm_error / direct_tts_error
    # / timeout (a turn's parallel or progressive voice ran past its window: voiced
    # again directly unless its engine is down).
    # Tracks graceful degradation when voice fails
    # High rate indicates reliability issues
)

voice_interruptions_total = Counter(
    "voice_interruptions_total",
    "Total voice playback interruptions",
    ["trigger"],
    # trigger: user_click/new_message/visibility_change
    # Tracks user interruption patterns
    # High rate may indicate voice comments too long
)


# ============================================================================
# STT (SPEECH-TO-TEXT) METRICS - Sherpa-onnx
# ============================================================================
# Offline STT using Sherpa-onnx Whisper Small model.
# No API costs - metrics focus on performance and reliability.
# Reference: domains/voice/stt/sherpa_stt.py
# ============================================================================

stt_transcriptions_total = Counter(
    "voice_stt_transcriptions_total",
    "Total STT transcription attempts",
    ["status"],
    # status: success/error/timeout
    # Tracks transcription reliability
)

stt_transcription_duration_seconds = Histogram(
    "voice_stt_transcription_duration_seconds",
    "STT processing time (CPU time, not audio duration)",
    # Buckets optimized for CPU-bound transcription
    # Expected: 0.1-2s for short phrases, up to 5s for long audio
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0],
)

stt_audio_duration_seconds = Histogram(
    "voice_stt_audio_duration_seconds",
    "Audio duration received for transcription",
    # Buckets for typical voice commands (short) to max allowed (60s)
    buckets=[1, 2, 5, 10, 15, 30, 45, 60],
)

stt_errors_total = Counter(
    "voice_stt_errors_total",
    "Total STT errors by type",
    ["error_type"],
    # error_type: model_not_found/decode_error/timeout/audio_too_long
    # Tracks error patterns for reliability monitoring
)

stt_recognizers_loaded = Gauge(
    "voice_stt_recognizers_loaded",
    "Whisper recognizers resident in this worker process (one ONNX session per language)",
    # Each resident recognizer is ~0.8 GB on arm64 and lives once PER uvicorn
    # worker: two languages on two workers took the API container from 4.2 to
    # 7.0 GB (2026-09-12). One series per live worker so the panel shows WHICH
    # process holds a model, not a sum that hides it.
    multiprocess_mode="liveall",
)

# ============================================================================
# WEBSOCKET AUDIO STREAMING METRICS
# ============================================================================
# WebSocket /ws/audio endpoint metrics for real-time audio transcription.
# Reference: domains/voice/websocket.py
# ============================================================================

websocket_connections_active = Gauge(
    "voice_websocket_connections_active",
    "Current active WebSocket audio connections",
    # Tracks concurrent load on transcription service
    multiprocess_mode="livesum",
)

websocket_connections_total = Counter(
    "voice_websocket_connections_total",
    "Total WebSocket audio connections",
    ["status"],
    # status: connected/rejected_auth/rejected_rate_limit/error
    # Tracks connection patterns and rejection reasons
)

websocket_audio_bytes_received = Counter(
    "voice_websocket_audio_bytes_received_total",
    "Total audio bytes received via WebSocket",
    # Tracks bandwidth usage for STT
)

websocket_connection_duration_seconds = Histogram(
    "voice_websocket_connection_duration_seconds",
    "WebSocket connection duration from open to close",
    # Buckets for typical voice sessions (seconds)
    buckets=[1, 5, 10, 30, 60, 120, 300],
)

websocket_tickets_issued_total = Counter(
    "voice_websocket_tickets_issued_total",
    "Total WebSocket auth tickets issued",
    # Tracks ticket generation for BFF pattern auth
)

websocket_tickets_validated_total = Counter(
    "voice_websocket_tickets_validated_total",
    "Total WebSocket auth tickets validated",
    ["status"],
    # status: valid/invalid/expired
    # Tracks auth success rate and attack attempts
)
