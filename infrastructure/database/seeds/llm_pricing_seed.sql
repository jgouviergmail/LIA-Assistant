-- LLM Model Pricing Seed Data
-- Generated: 2026-11-06
-- Source: Production database extraction (read again on 2026-11-11: the two
-- tables held what this file held, row for row; that day claude-fable-5-2 was
-- added and applying the bundle retired four models it prices only in the past;
-- on 2026-11-18 GPT-6.2 Astra and Sol, Gemini 4 Carbon and Hydrogen and the
-- Gemini Nano Banana 2.1 image model joined, read on their vendors' pages, and the
-- tariff an administrator had saved again that night was carried; on 2026-12-02
-- GPT-Live-1.1, Gemini 4 Neon and Fish Audio S3 Pro joined, read on their
-- vendors' pages; on 2026-12-04 Gemini 4 Live, Qwen4 Max and Qwen4 35B-A3B
-- joined, read on theirs; on 2026-12-17 Gemini Live 1, Gemini Live Duplex 1
-- and Fish Audio Realtime1-Mini joined, read on theirs, and Gemini 4 Neon's
-- page was read again: its row stands unchanged. The same day, at the owner's
-- request, the bundle took over the retirements the operator made in production
-- through the admin screen (journal `llm_model_deactivated`): twenty-two OpenAI
-- models on 2026-12-11 -- gpt-4.1, gpt-4.1-mini, gpt-4o, gpt-4o-mini, their
-- audio, realtime and search previews, gpt-4o-mini-transcribe,
-- gpt-4o-transcribe-diarize, gpt-5, gpt-5.1, gpt-5-mini, gpt-5-nano, gpt-5-pro,
-- gpt-5-search-api, gpt-audio, gpt-audio-mini, gpt-realtime, gpt-realtime-mini --
-- and gemini-4-argon on 2026-12-13: each catalogue row inactive, each tariff kept
-- as history, inactive, so applying the bundle re-activates none of them; and the
-- rename of s2.1-pro-free to s3-pro-free made there on 2026-12-15, with
-- gpt-transcribe, OpenAI's current transcription model, added the same day; on
-- 2026-12-18 Jev 1.16 joined, read on its vendor's pages, and GPT-Live-1.2, read
-- on OpenAI's; on 2026-12-19 six live models that take images were marked as
-- seeing: the live camera reads ``supports_vision`` since ADR-299's amendment of
-- 2026-12-18; on 2026-12-21 Claude Opus 5.6 and Claude Sonnet 5.6 joined, read on
-- their vendor's pages)
--
-- A model joining this bundle states whether it takes images (``supports_vision``,
-- read on its vendor's page), and a live one (kind ``realtime``) its camera rate in
-- its tariff's unit, 0 when it takes no camera: a guard test holds the two together
-- (a positive rate on a row that sees, 0 on one that does not).
-- Prices in USD per the unit each row declares (per_1m_tokens for text
-- models, per_audio_hour for speech models — the unit travels with the row
-- since 2026-08-15; the previous generation hardcoded per_1m_tokens and
-- silently dropped the scribe audio-hour rows).
--
-- Since 2026-08-17 the table also carries a nullable ``time_slots`` JSONB
-- column (ADR-223, UTC windowed tariffs — DeepSeek peak/off-peak). The
-- INSERT below omits it (NULL = flat pricing, the state of the last
-- extraction); a dedicated UPDATE block at the end of this file sets the
-- official DeepSeek v4 windows — the demo database is rebuilt from this
-- bundle at every boot, so the windowed tariff must live HERE, not in an
-- admin-UI entry. The NEXT production extraction MUST include the column,
-- or every windowed tariff set through the admin UI silently reverts to
-- flat on fresh installs — the exact defect class the pricing_unit note
-- above records.
--
-- Two tables, both idempotent:
--   llm_models        — the capabilities catalogue (ON CONFLICT DO NOTHING:
--                       a row a migration already curated keeps its values)
--   llm_model_pricing — prices resolved by model NAME, price history kept
--                       (superseded rows ship is_active=false); the tariffs
--                       this bundle supersedes are retired, then upserted

-- Disable triggers for faster bulk insert
SET session_replication_role = replica;

-- Only rows this execution actually inserts may acquire curated provenance.
DROP TABLE IF EXISTS _lia_inserted_models;
CREATE TEMP TABLE _lia_inserted_models (model_name text);
WITH inserted_models AS (
INSERT INTO llm_models (
    provider,
    model_name,
    max_input_tokens,
    max_output_tokens,
    supports_tools,
    supports_structured_output,
    supports_strict_mode,
    supports_streaming,
    supports_vision,
    is_reasoning_model,
    supports_temperature,
    supports_top_p,
    supports_frequency_penalty,
    supports_presence_penalty,
    kind,
    reasoning_enum_values,
    reasoning_doc_i18n_key,
    is_active
) VALUES
    ('openai', 'chatgpt-image-latest', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'image', NULL, NULL, false),
    ('openai', 'computer-use-preview', 8192, 4096, true, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('openai', 'gpt-4.1', 1047576, 32768, true, true, true, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4.1-mini', 1047576, 32768, true, true, true, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4.1-nano', 1047576, 32768, true, true, true, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4o', 128000, 16384, true, true, true, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4o-2024-05-13', 128000, 4096, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4o-audio-preview', 128000, 16384, true, true, false, true, false, false, true, true, true, true, 'audio', NULL, NULL, false),
    ('openai', 'gpt-4o-mini', 128000, 16384, true, true, true, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4o-mini-audio-preview', 128000, 16384, true, true, false, true, false, false, true, true, true, true, 'audio', NULL, NULL, false),
    ('openai', 'gpt-4o-mini-realtime-preview', 128000, 4096, true, true, false, true, false, false, true, true, true, true, 'realtime', NULL, NULL, false),
    ('openai', 'gpt-4o-mini-search-preview', 128000, 16384, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-4o-realtime-preview', 128000, 4096, true, true, false, true, false, false, true, true, true, true, 'realtime', NULL, NULL, false),
    ('openai', 'gpt-4o-search-preview', 128000, 16384, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-5', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, 'openai_gpt5', false),
    ('openai', 'gpt-5.1', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high"]'::jsonb, 'openai_gpt5_1', false),
    ('openai', 'gpt-5.1-chat-latest', 128000, 16384, false, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-5.1-codex', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_gpt5_1_codex', false),
    ('openai', 'gpt-5.1-codex-max', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_1_codex_max', false),
    ('openai', 'gpt-5.1-codex-mini', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_gpt5_1_codex', false),
    ('openai', 'gpt-5.2', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_2', true),
    ('openai', 'gpt-5.2-chat-latest', 128000, 16384, true, true, false, true, true, true, true, true, true, true, 'chat', '["medium"]'::jsonb, 'openai_gpt5_2_chat_latest', false),
    ('openai', 'gpt-5.2-codex', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_2_codex', false),
    ('openai', 'gpt-5.2-pro', 272000, 128000, true, false, false, true, true, true, false, false, false, false, 'chat', '["medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_2_pro', true),
    ('openai', 'gpt-5.3-chat-latest', 128000, 16384, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-5.3-codex', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_3_codex', true),
    ('openai', 'gpt-5.4', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_4', true),
    ('openai', 'gpt-5.4-mini', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_4_mini', true),
    ('openai', 'gpt-5.5', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_5', true),
    ('openai', 'gpt-5.6-luna', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_6_luna', true),
    ('openai', 'gpt-5.6-sol', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_6_sol', true),
    ('openai', 'gpt-5.6-terra', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh"]'::jsonb, 'openai_gpt5_6_terra', true),
    -- GPT-6, from developers.openai.com/api/docs/models/gpt-6-* (2026-09-23):
    -- 1 050 000-token window and 128 000 output, so 922 000 of input (the
    -- registries' convention: gpt-5 is 400K - 128K = 272K); text and image in,
    -- streaming, function calling and structured outputs. Astra reasons
    -- low..max with no off switch; Sol and Luna add `none`. They leave through
    -- the Responses API: Chat Completions takes function calling only at
    -- reasoning none.
    ('openai', 'gpt-6-astra', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    ('openai', 'gpt-6-luna', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    ('openai', 'gpt-6-sol', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    -- GPT-6.1 Sol, from developers.openai.com/api/docs/models/gpt-6.1-sol
    -- (2026-09-30): the same 1 050 000 / 128 000 limits and features as Sol,
    -- but « the none and minimal reasoning efforts are not supported » (a 400
    -- on `none`, measured), and Chat Completions takes no tool call at all.
    ('openai', 'gpt-6.1-sol', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    -- GPT-6.1 Terra, from developers.openai.com/api/docs/models/gpt-6.1-terra
    -- (2026-11-06): a 1 050 000-token window, 922 000 of input and 128 000 of
    -- output, none to max with medium by default, and « Tool calling requires
    -- the Responses API ». Text and image in, text out.
    ('openai', 'gpt-6.1-terra', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    -- GPT-6.2 Astra and Sol (released 2026-11-17), from
    -- developers.openai.com/api/docs/models/gpt-6.2-astra and /gpt-6.2-sol
    -- (2026-11-18): a 1 050 000-token window, 922 000 of input and 128 000 of
    -- output; text and image in, text out; streaming, function calling and
    -- structured outputs, tools through the Responses API (« Use it with the
    -- Responses API to call tools »), which every GPT-6 call of LIA takes.
    -- « The API rejects requests that set reasoning effort to none » on both,
    -- and neither page lists `minimal`, so the ladder is Astra's: low to max.
    ('openai', 'gpt-6.2-astra', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    ('openai', 'gpt-6.2-sol', 922000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, NULL, true),
    ('openai', 'gpt-5-chat-latest', 128000, 16384, false, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-5-codex', 272000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_gpt5_codex', false),
    ('openai', 'gpt-5-mini', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, 'openai_gpt5', false),
    ('openai', 'gpt-5-nano', 272000, 128000, true, true, true, true, true, true, false, false, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, 'openai_gpt5', false),
    ('openai', 'gpt-5-pro', 272000, 272000, true, true, false, true, true, true, false, false, false, false, 'chat', '["high"]'::jsonb, 'openai_gpt5_pro', false),
    ('openai', 'gpt-5-search-api', 272000, 128000, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('openai', 'gpt-audio', 128000, 16384, true, false, false, true, false, false, true, true, true, true, 'audio', NULL, NULL, false),
    ('openai', 'gpt-audio-1.5', 128000, 16384, true, false, false, true, false, false, true, true, true, true, 'audio', NULL, NULL, true),
    ('openai', 'gpt-audio-mini', 128000, 16384, true, false, false, true, false, false, true, true, true, true, 'audio', NULL, NULL, false),
    ('openai', 'gpt-image-1', 8192, 4096, true, true, false, true, false, false, true, true, true, true, 'image', NULL, NULL, false),
    ('openai', 'gpt-image-1.5', 8192, 4096, true, true, false, true, false, false, true, true, true, true, 'image', NULL, NULL, false),
    ('openai', 'gpt-image-1-mini', 8192, 4096, true, true, false, true, false, false, true, true, true, true, 'image', NULL, NULL, false),
    ('openai', 'gpt-image-2', 8192, 4096, false, true, false, true, true, false, true, true, true, true, 'image', NULL, NULL, true),
    -- The model production's image slot names (llm_config_seed.sql): priced in
    -- image_generation_pricing_seed.sql and served by its image family, it had
    -- no row here, so the slot resolved to the conservative default profile and
    -- verify_reference_seeds.sql refused the bundle. The shape is gpt-image-2's:
    -- placeholders no reader consults for an image model. Migration 45cf916cc02f
    -- carries it to upgraded instances.
    ('openai', 'gpt-image-2.6-flare', 8192, 4096, false, true, false, true, true, false, true, true, true, true, 'image', NULL, NULL, true),
    ('openai', 'gpt-realtime', 32000, 4096, true, true, false, true, false, false, true, true, true, true, 'realtime', NULL, NULL, false),
    ('openai', 'gpt-realtime-1.5', 32000, 4096, true, true, false, true, true, false, true, true, true, true, 'realtime', NULL, NULL, true),
    ('openai', 'gpt-realtime-mini', 128000, 4096, true, true, false, true, false, false, true, true, true, true, 'realtime', NULL, NULL, false),
    ('openai', 'gpt-live-1', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'realtime', NULL, NULL, true),
    -- GPT-Live-1.1, read 2026-12-02 on developers.openai.com/api/docs/models/gpt-live-1.1:
    -- audio and text in and out, no image, streaming and function calling, no
    -- structured outputs. The page states no token limit, so the window keeps the
    -- catalogue's defaults and the row stays `declared`, like gpt-live-1's.
    -- Mirrored by migration 3cb8a9b75bd0.
    ('openai', 'gpt-live-1.1', 8192, 4096, true, false, false, true, false, false, false, false, false, false, 'realtime', NULL, NULL, true),
    -- GPT-Live-1.2 (released 2026-12-18), read that day on its model page: audio,
    -- text and video in (« Send microphone audio and video over the same WebRTC
    -- connection »), audio and text out, streaming and function calling, served by
    -- /v1/live/sessions. The page states no token limit (the conversations guide
    -- gives a session 128 000 tokens, no output limit anywhere), so the window
    -- keeps the catalogue's defaults and the row stays `declared`, like 1.1's.
    -- Mirrored by migration def90e92e5b5.
    ('openai', 'gpt-live-1.2', 8192, 4096, true, false, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, true),
    ('openai', 'o1', 200000, 100000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', false),
    ('openai', 'o1-mini', 128000, 65536, true, true, true, true, true, false, false, false, false, false, 'chat', NULL, NULL, true),
    ('openai', 'o1-pro', 200000, 100000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', false),
    ('openai', 'o3', 200000, 100000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', true),
    ('openai', 'o3-deep-research', 200000, 100000, true, true, false, true, true, false, false, false, false, false, 'chat', NULL, NULL, false),
    ('openai', 'o3-mini', 200000, 100000, true, true, true, true, false, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', false),
    ('openai', 'o3-pro', 200000, 100000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', true),
    ('openai', 'o4-mini', 200000, 100000, true, true, true, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'openai_o_series', false),
    ('openai', 'o4-mini-deep-research', 200000, 100000, true, true, false, true, true, false, false, false, false, false, 'chat', NULL, NULL, false),
    ('openai', 'text-embedding-3-large', 8191, 0, false, false, false, false, false, false, false, false, false, false, 'embedding', NULL, NULL, true),
    ('openai', 'text-embedding-3-small', 8191, 0, false, false, false, false, false, false, false, false, false, false, 'embedding', NULL, NULL, true),
    ('openai', 'text-embedding-ada-002', 8191, 0, false, false, false, false, false, false, false, false, false, false, 'embedding', NULL, NULL, true),
    ('openai', 'tts-1', 4096, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('openai', 'tts-1-hd', 4096, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('anthropic', 'claude-3-5-haiku-20241022', 200000, 8192, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('anthropic', 'claude-3-5-sonnet-20241022', 200000, 8192, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('anthropic', 'claude-haiku-4-5', 200000, 64000, true, true, false, true, true, true, true, false, false, false, 'chat', NULL, 'anthropic_haiku_4_5', false),
    ('anthropic', 'claude-opus-4-5', 200000, 64000, true, true, false, true, true, true, true, false, false, false, 'chat', NULL, 'anthropic_4_5', false),
    ('anthropic', 'claude-opus-4-6', 1000000, 128000, true, true, false, true, true, true, true, false, false, false, 'chat', '["none", "low", "medium", "high", "max"]'::jsonb, 'anthropic_4_6', true),
    ('anthropic', 'claude-sonnet-4-6', 1000000, 128000, true, true, false, true, true, true, true, false, false, false, 'chat', '["none", "low", "medium", "high", "max"]'::jsonb, 'anthropic_sonnet_4_6', true),
    -- Every Claude model the Claude API serves that the catalogue lacked, read on
    -- 2026-09-23 (ADR-306): windows and effort ladders from the Models API, the
    -- rest from validation requests on the API itself. 1M in / 128K out from Opus
    -- 4.6 on; Sonnet 4.5 keeps 200K / 64K (the context-windows documentation,
    -- where the Models API reports 1M). A non-default temperature is refused
    -- from Opus 4.7 on, and top_p never reaches a Claude model (the adapter
    -- drops it).
    -- Fable 5, 5.1, 5.2, Opus 5.5, Opus 5.6 and Sonnet 5.6 cannot switch thinking
    -- off: no `none` on their ladder. The Mythos models are Project Glasswing only
    -- (absent from the Models API of an ordinary organisation), so not offered here.
    -- Fable 5.2 (released 2026-11-09), read 2026-11-11 on its overview page
    -- (platform.claude.com/docs/en/models/fable-5-2/overview) and measured the
    -- same day on the Models API and by validation requests: 1M in / 128K out,
    -- text and images in, adaptive thinking always on (no `none`), five effort
    -- levels (`high` unasked, the vendor's page), sampling and a forced tool
    -- call refused.
    ('anthropic', 'claude-fable-5-2', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    ('anthropic', 'claude-fable-5-1', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    ('anthropic', 'claude-fable-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    -- Opus 5.6 and Sonnet 5.6, read 2026-12-21 on the models overview, their
    -- migration guides and the thinking and effort references: 1M in
    -- / 128K out, text and images in, adaptive thinking always on (`between_tools`,
    -- Sonnet 5.5's lowest setting, is refused by Sonnet 5.6 too), five effort levels
    -- with `medium` unasked, sampling and a forced tool call refused. Mirrored by
    -- migration 35eb3a80c073.
    ('anthropic', 'claude-opus-5-6', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    ('anthropic', 'claude-sonnet-5-6', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    ('anthropic', 'claude-opus-5-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_always_on', true),
    ('anthropic', 'claude-opus-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_5', true),
    ('anthropic', 'claude-sonnet-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_5', true),
    -- Sonnet 5.5, read 2026-09-30 on the Models API (1M in / 128K out, effort
    -- low..max) and the vendor's migration guide: `disabled` is refused, and
    -- `none` is rendered as `between_tools`, its lowest setting.
    ('anthropic', 'claude-sonnet-5-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_between_tools', true),
    -- Haiku 5.5 (released 2026-10-07), read 2026-10-08 on its overview, migration
    -- guide and the effort and thinking references -- not on the Models API (no
    -- spend on the Anthropic account): 1M in / 128K out, text and images in,
    -- thinking on unless `disabled` (accepted at `high` effort or below), five
    -- effort levels with `medium` unasked, non-default sampling refused.
    ('anthropic', 'claude-haiku-5-5', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_5', true),
    ('anthropic', 'claude-opus-4-8', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_4_7', true),
    ('anthropic', 'claude-opus-4-7', 1000000, 128000, true, true, false, true, true, true, false, false, false, false, 'chat', '["none", "low", "medium", "high", "xhigh", "max"]'::jsonb, 'anthropic_4_7', true),
    ('anthropic', 'claude-sonnet-4-5', 200000, 64000, true, true, false, true, true, true, true, false, false, false, 'chat', NULL, 'anthropic_4_5', false),
    ('deepseek', 'deepseek-chat', 128000, 8192, true, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('deepseek', 'deepseek-reasoner', 128000, 64000, false, false, false, true, false, true, false, false, false, false, 'chat', NULL, NULL, false),
    -- deepseek-flash is the vendor's CURRENT name (DeepSeek-V4.1-Flash, vision
    -- capable); deepseek-v4-flash is the retired alias the API still accepts.
    -- The ladder is the documented low/high/max plus the off switch
    -- (api-docs.deepseek.com/guides/thinking_mode, read 2026-09-12).
    ('deepseek', 'deepseek-flash', 1000000, 384000, true, true, false, true, true, true, true, true, true, true, 'chat', '["none", "low", "high", "max"]'::jsonb, 'deepseek_v4', true),
    ('deepseek', 'deepseek-v4-flash', 1000000, 384000, true, true, false, true, false, true, true, true, true, true, 'chat', '["none", "low", "high", "max"]'::jsonb, 'deepseek_v4', true),
    ('deepseek', 'deepseek-v4-pro', 1000000, 384000, true, true, false, true, false, true, true, true, true, true, 'chat', '["none", "low", "high", "max"]'::jsonb, 'deepseek_v4', true),
    ('perplexity', 'llama-3.1-sonar-large-128k-online', 127000, 4096, false, false, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('perplexity', 'llama-3.1-sonar-small-128k-online', 127000, 4096, false, false, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('perplexity', 'sonar', 123904, 4096, false, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('perplexity', 'sonar-deep-research', 128000, 32768, false, true, false, true, false, true, true, true, true, true, 'chat', '["low", "medium", "high"]'::jsonb, 'perplexity_deep', true),
    ('perplexity', 'sonar-pro', 200000, 8192, false, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('perplexity', 'sonar-reasoning', 128000, 4096, true, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('perplexity', 'sonar-reasoning-pro', 128000, 4096, false, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, true),
    -- llama3.2, mistral, qwen2.5 and sonar-reasoning (above) left the catalogue on
    -- 2026-11-11: this bundle prices them only in the past and no slot names them,
    -- so its retirement block takes them out wherever it is applied -- production
    -- included, that day, on the owner's decision.
    ('ollama', 'llama3.1', 8192, 8192, true, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, true),
    ('ollama', 'llama3.2', 131072, 4096, true, true, false, true, true, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('ollama', 'mistral', 8192, 8192, true, true, false, true, false, false, true, true, true, true, 'chat', NULL, NULL, false),
    ('ollama', 'qwen2.5', 131072, 8192, true, true, false, true, false, false, true, true, false, true, 'chat', NULL, NULL, false),
    -- An inactive Gemini row is a model the Gemini API no longer serves: absent
    -- from its own model list (GET /v1beta/models, 2026-09-26) and, but for
    -- the experimental gemini-2.0-flash-exp, past the shutdown its deprecations
    -- page announced. Migration 70fd39bf9e8d retires them on upgraded instances.
    ('gemini', 'gemini-2.0-flash', 1048576, 8192, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-001', 1048576, 8192, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-exp', 8192, 4096, true, true, false, true, false, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-lite', 1048576, 8192, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-lite-001', 1048576, 8192, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-live-001', 8192, 4096, true, true, false, true, false, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.0-flash-preview-image-generation', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'image', NULL, NULL, false),
    -- The rows of the sixteen models the Gemini pricing page lists carry the
    -- limits and capabilities their model page states
    -- (ai.google.dev/gemini-api/docs/models/<name>, read 2026-09-26) and the
    -- levels the thinking guide lists; migration 70fd39bf9e8d carries them to
    -- upgraded instances (a guard holds both equal). The other Gemini rows were
    -- not read against a page.
    ('gemini', 'gemini-2.5-flash', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'gemini_2_5', true),
    ('gemini', 'gemini-2.5-flash-image', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'image', NULL, NULL, false),
    ('gemini', 'gemini-2.5-flash-image-preview', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'image', NULL, NULL, false),
    ('gemini', 'gemini-2.5-flash-lite', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'gemini_2_5_lite', true),
    ('gemini', 'gemini-2.5-flash-lite-preview-09-2025', 1048576, 65535, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    -- The live (speech-to-speech) models, ADR-300 wave 3: kind `realtime`, required
    -- by no slot, so a live model is never offered to a chat or STT slot. The
    -- native-audio name used to carry `audio`, which offered a bidi model to the
    -- voice_transcription slot -- and a row that already existed kept it until
    -- migration 43891b5db14c. Token limits are the catalogue's defaults.
    ('gemini', 'gemini-2.5-flash-native-audio-latest', 8192, 4096, true, true, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, true),
    ('gemini', 'gemini-2.5-flash-native-audio-preview-09-2025', 8192, 4096, true, true, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, true),
    ('gemini', 'gemini-2.5-flash-native-audio-preview-12-2025', 8192, 4096, true, true, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, false),
    ('gemini', 'gemini-2.5-flash-preview-09-2025', 1048576, 65535, true, true, false, true, true, false, true, true, false, false, 'chat', NULL, NULL, false),
    ('gemini', 'gemini-2.5-flash-preview-tts', 8192, 16384, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, false),
    ('gemini', 'gemini-2.5-pro', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'gemini_2_5_pro', true),
    ('gemini', 'gemini-2.5-pro-preview-tts', 8192, 16384, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, false),
    ('gemini', 'gemini-3.1-flash-lite-preview', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, 'gemini_3_x_flash', false),
    ('gemini', 'gemini-3.1-flash-live-preview', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'realtime', NULL, NULL, false),
    ('gemini', 'gemini-3.1-pro-preview', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'gemini_3_x_pro', true),
    ('gemini', 'gemini-3.8-live', 8192, 4096, true, true, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, true),
    ('gemini', 'gemini-3.8-live-extended-thinking', 8192, 4096, true, true, false, true, true, false, false, false, false, false, 'realtime', NULL, NULL, true),
    -- Gemini 4 Live (released 2026-12-02), read 2026-12-04 on its model page
    -- (aistudio.google.com/docs/models/gemini-4-live) and the Live API's model
    -- comparison: text, image, audio and video in, text and audio out, 131 072
    -- tokens in and 65 536 out, function calling, no structured outputs, thinking
    -- configurable. It replaces both 3.8 Live models. LIA runs its fast default
    -- mode alone (no level sent: domains/live/providers/gemini.py says why).
    -- Mirrored by migration d4f7a2c9e1b3.
    ('gemini', 'gemini-4-live', 131072, 65536, true, false, false, true, true, true, false, false, false, false, 'realtime', NULL, NULL, true),
    -- Gemini Live 1 (stable, released 2026-12-16), read 2026-12-17 on its model page
    -- (aistudio.google.com/docs/models/gemini-live-1), « Thinking in the Live API »
    -- and the Live API's capabilities: Gemini 4 Live's shape -- text, image, audio
    -- and video in, text and audio out, 131 072 tokens in and 65 536 out, function
    -- calling, no structured outputs, implicit caching only, thinking configurable
    -- with the same two tool lifecycles. Served by BidiGenerateContent, the wire LIA
    -- speaks; the vendor's recommended upgrade from Gemini 4 Live and both 3.8 Live
    -- models. LIA runs its fast default mode alone (no level sent).
    ('gemini', 'gemini-live-1', 131072, 65536, true, false, false, true, true, true, false, false, false, false, 'realtime', NULL, NULL, true),
    -- Gemini Live Duplex 1 (v1beta, released 2026-12-16), read 2026-12-17 on its
    -- model page, its duplex guide and its model card: full-duplex, audio and 1 FPS
    -- video in, audio and transcripts out, asynchronous function calling, no
    -- structured outputs, thinking low/medium/high. « 64K » in and out on the model
    -- card, read in thousands so the row never claims more. Served by the Live
    -- Interactions API ALONE -- not by BidiGenerateContent, the wire LIA speaks --
    -- so no key lists it as a live model LIA can open, and no session offers it.
    ('gemini', 'gemini-live-duplex-1', 64000, 64000, true, false, false, true, true, true, false, false, false, false, 'realtime', NULL, NULL, true),
    ('gemini', 'gemini-3.5-flash', 1048576, 65536, true, true, false, true, true, true, true, true, true, true, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, NULL, false),
    ('gemini', 'gemini-3.5-flash-lite', 1048576, 65536, true, true, false, true, true, true, true, true, true, true, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, NULL, false),
    ('gemini', 'gemini-3.6-flash', 1048576, 65536, true, true, false, true, true, true, true, true, true, true, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, NULL, true),
    ('gemini', 'gemini-3.7-flash', 1048576, 65536, true, true, false, true, true, true, true, true, true, true, 'chat', '["low", "medium", "high"]'::jsonb, NULL, false),
    -- gemini-3.8-flash, from ai.google.dev/gemini-api/docs/models/gemini-3.8-flash
    -- (2026-09-23): input 1 048 576 / output 65 536 tokens, text + image + video
    -- + audio + PDF in, function calling and structured outputs; thinking
    -- levels low/medium/high only — `minimal` "returns an error", so the
    -- ladder narrowing below is what keeps a slot from sending it.
    ('gemini', 'gemini-3.8-flash', 1048576, 65536, true, true, false, true, true, true, true, true, true, true, 'chat', '["low", "medium", "high"]'::jsonb, NULL, true),
    -- Official model card and migration guide, checked 2026-10-25:
    -- ai.google.dev/gemini-api/docs/models/gemini-4-argon and /latest-model.
    -- Shared 1M context, 64K synchronous output; sampling is ignored.
    ('gemini', 'gemini-4-argon', 1048576, 65536, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, NULL, false),
    -- Gemini 4 Carbon (released 2026-11-10) and Hydrogen (2026-11-12), read
    -- 2026-11-18 on their model pages, « What's new » pages and the thinking
    -- guide: Argon's shape -- one 1 048 576-token window shared by input,
    -- thinking and output (the API caps the output when they overflow it), 64K
    -- synchronous output, text, image, video, audio and PDF in, function calling,
    -- structured outputs, implicit caching only, temperature/top_p/top_k ignored
    -- (out of range, a 400 on Hydrogen), no off switch and no `minimal`. Carbon
    -- thinks low/medium/high, medium unasked. Hydrogen adds `xhigh`, high
    -- unasked, but the pinned Gemini SDK types thinking_level as minimal..high
    -- and refuses `xhigh` at construction: the row offers what LIA can send.
    ('gemini', 'gemini-4-carbon', 1048576, 65536, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, NULL, true),
    ('gemini', 'gemini-4-hydrogen', 1048576, 65536, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, NULL, true),
    -- Gemini 4 Neon, read 2026-12-02 on its model page and its « What's new » page
    -- (aistudio.google.com/docs/models/gemini-4-neon): Hydrogen's shape -- the
    -- shared 1 048 576-token window, 64K synchronous output, text, image, video,
    -- audio and PDF in, function calling, structured outputs, implicit caching
    -- only, temperature/top_p/top_k ignored (a 400 out of range), no off switch,
    -- `minimal` refused, `high` unasked, and `xhigh`, which the pinned SDK cannot
    -- send. Paid tier only. Mirrored by migration 3cb8a9b75bd0.
    ('gemini', 'gemini-4-neon', 1048576, 65536, true, true, false, true, true, true, false, false, false, false, 'chat', '["low", "medium", "high"]'::jsonb, NULL, true),
    -- Four Gemini models added 2026-09-26, each read on its page under
    -- ai.google.dev/gemini-api/docs/models/<name>. gemini-3.1-flash-lite (the
    -- stable release of the preview above): input 1 048 576 / output 65 536,
    -- text + image + video + audio + PDF in, function calling, structured
    -- outputs, thinking; no penalty, like every Gemini 3.1 row. The three
    -- speech models: text in, audio out, input 8 192 / output 16 384, no tool,
    -- no structured output, no thinking.
    ('gemini', 'gemini-3.1-flash-lite', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, NULL, false),
    ('gemini', 'gemini-3.8-flash-tts', 8192, 16384, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('gemini', 'gemini-3.8-flash-lite-tts', 8192, 16384, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('gemini', 'gemini-3.1-flash-tts-preview', 8192, 16384, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, false),
    ('gemini', 'gemini-3-flash-preview', 1048576, 65536, true, true, false, true, true, true, true, true, false, false, 'chat', '["minimal", "low", "medium", "high"]'::jsonb, 'gemini_3_x_flash', true),
    ('gemini', 'gemini-3-pro-image-preview', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'image', NULL, NULL, false),
    -- Gemini Nano Banana 2.1 (ADR-305), so the image slot can name it (ADR-244).
    -- kind 'image': the window and sampling columns are the placeholders no reader
    -- consults for an image model -- what it accepts is its family's
    -- (image_generation/families.py). Google bills it in two parts: each image at
    -- its per-image price (image_generation_pricing_seed.sql), and TOKENS beside it
    -- at the tariff below -- the prompt and a reference image in, the thinking and
    -- any text out. Mirrored by migration f2b8d4e6a1c9.
    ('gemini', 'gemini-nano-banana-2.1', 8192, 4096, false, false, false, false, true, false, false, false, false, false, 'image', NULL, NULL, true),
    ('gemini', 'gemini-3-pro-preview', 1048576, 65535, true, true, false, true, true, true, true, true, false, false, 'chat', '["low", "medium", "high"]'::jsonb, 'gemini_3_x_pro', false),
    -- Google's first embedding models, once filed under openai; shut down, and
    -- absent from the Gemini API's own model list (2026-09-26).
    ('gemini', 'embedding-001', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'embedding', NULL, NULL, false),
    ('gemini', 'text-embedding-004', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'embedding', NULL, NULL, false),
    ('gemini', 'gemini-embedding-001', 2048, 4096, false, true, false, true, false, false, false, false, false, false, 'embedding', NULL, NULL, true),
    ('qwen', 'qwen3.5-flash', 934464, 65536, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, 'qwen3_5', false),
    ('qwen', 'qwen3.5-plus', 991808, 65536, true, true, false, true, false, true, true, true, false, true, 'chat', NULL, 'qwen3_5', false),
    -- Four Qwen models added 2026-09-23 from their Model Studio model pages
    -- (alibabacloud.com/help/en/model-studio/qwen3-8-flash and siblings): max
    -- input 991 808, max output 131 072 (65 536 for qwen3.6-flash), thinking,
    -- function calling and structured output on all four; image and video
    -- input on the three flash models, text only on the qwen3.7-max alias
    -- (its 2026-05-20 snapshot — vision arrived with 2026-06-08).
    ('qwen', 'qwen3.6-flash', 991808, 65536, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, 'qwen3_6', true),
    ('qwen', 'qwen3.6-plus', 934464, 65536, true, true, false, true, false, true, true, true, false, true, 'chat', NULL, 'qwen3_6', true),
    ('qwen', 'qwen3.7-flash', 991808, 131072, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, 'qwen3_7', true),
    ('qwen', 'qwen3.7-max', 991808, 131072, true, true, false, true, false, true, true, true, false, true, 'chat', NULL, 'qwen3_7', true),
    ('qwen', 'qwen3.7-plus', 991808, 65536, true, true, false, true, false, true, true, true, false, true, 'chat', NULL, 'qwen3_7', true),
    ('qwen', 'qwen3.8-flash', 991808, 131072, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, 'qwen3_8', true),
    ('qwen', 'qwen3.8-max', 991808, 131072, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, 'qwen3.8_max', true),
    ('qwen', 'qwen3-max', 258048, 65536, true, true, false, true, false, true, true, true, false, true, 'chat', NULL, 'qwen3_max', true),
    -- Qwen4, read 2026-12-04 on the Model Studio model pages
    -- (alibabacloud.com/help/en/model-studio/qwen4-max and /qwen4-35b-a3b), the
    -- Germany (Frankfurt) region, Global scope: text, image and video in, text out,
    -- streaming, function calling, structured output, hybrid thinking, implicit and
    -- explicit cache, a 1 000 000-token context. qwen4-max states its limits
    -- exactly (991 808 in, 131 072 out without thinking) and its sampling defaults
    -- (temperature, top_p, presence_penalty). qwen4-35b-a3b states « 991K » and
    -- « 128K », read here in thousands: the row never claims more than the page;
    -- its sampling flags are the family's. Mirrored by migration d4f7a2c9e1b3.
    ('qwen', 'qwen4-max', 991808, 131072, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, NULL, true),
    ('qwen', 'qwen4-35b-a3b', 991000, 128000, true, true, false, true, true, true, true, true, false, true, 'chat', NULL, NULL, true),
    -- Qwen Image 3.0 (ADR-305), so the image slot can name them (ADR-244's
    -- referential rule). kind 'image': the window and sampling columns are the
    -- placeholders no reader consults for an image model — what the model
    -- accepts is declared in image_generation/families.py, what it costs in
    -- image_generation_pricing_seed.sql. Mirrored by migration a9d3f1c7e5b2.
    ('qwen', 'qwen-image-3.0', 8192, 4096, false, false, false, false, true, false, false, false, false, false, 'image', NULL, NULL, true),
    ('qwen', 'qwen-image-3.0-pro', 8192, 4096, false, false, false, false, true, false, false, false, false, false, 'image', NULL, NULL, true),
    ('elevenlabs', 'elevenlabs-agents', 8192, 4096, true, true, false, true, false, false, false, false, false, false, 'realtime', NULL, NULL, false),
    ('elevenlabs', 'eleven_v3_conversational', 5000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'eleven_v4', 10000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'eleven_v4_turbo', 5000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'eleven_flash_v2_5', 40000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'eleven_multilingual_v2', 5000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'eleven_turbo_v2_5', 40000, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('elevenlabs', 'scribe_v1', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, true),
    ('elevenlabs', 'scribe_v2', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, true),
    -- OpenAI transcription models (ADR-258): the meetings fallback engine when no
    -- ElevenLabs key exists. Audio-billed per minute; `-diarize` returns speakers.
    ('openai', 'gpt-4o-transcribe-diarize', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, false),
    ('openai', 'gpt-4o-mini-transcribe', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, false),
    -- gpt-transcribe, read 2026-12-17 on its model page, the transcription guide and
    -- the deprecations page: « the recommended model for transcribing recorded
    -- speech », the replacement of the four models OpenAI shuts down on 2027-02-26
    -- (the two above among them). It labels no speaker. Migration 5c1d8e3a7b29.
    ('openai', 'gpt-transcribe', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, true),
    -- Fish Audio speech synthesis (ADR-345): billed per million UTF-8 BYTES of
    -- text, carried on the input axis as tokens. The vendor states no request
    -- length, so the window keeps the column default (provenance 'declared').
    -- Mirrored by migration a9326a120b55.
    ('fishaudio', 's2.1-pro', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    -- s3-pro-free, the row s2.1-pro-free became: Fish Audio's « S3 Pro Free »
    -- (changelog 2026-12-02) is S3 Pro at no cost under fair-use limits and « replaces
    -- s2.1-pro-free ». Production renamed the row on 2026-12-15 (its tariffs follow
    -- it) and moved its two speech slots; migration 5c1d8e3a7b29 does the same on an
    -- upgraded instance. `latency: "low"` is not available on it.
    ('fishaudio', 's3-pro-free', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('fishaudio', 's2-pro', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('fishaudio', 's1', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    ('fishaudio', 'drama-3', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    -- Fish Audio S3 Pro, read 2026-12-02 on the vendor's pricing page and API
    -- reference (docs.fish.audio): the model id is `s3-pro`, billed like the S2
    -- models; no request length is stated, so the window keeps the column default
    -- (provenance 'declared'). No free S3 model exists: a name the API does not
    -- know is served and billed as s2.1-pro. Mirrored by migration c7b3ae4fe3ed.
    ('fishaudio', 's3-pro', 8192, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    -- Fish Audio Realtime1-Mini (released 2026-12-14), read 2026-12-17 on its product
    -- page, the Fish Realtime and agents' realtime-mode guides: the API id is
    -- `realtime-1-mini`, a full-duplex speech-to-speech model, audio in and out,
    -- function tools. Its launch post states a 262K context and no output limit, so
    -- the window keeps the catalogue's defaults, which no reader consults for a
    -- live model, and the row stays `declared`. An agent runs it in `mode:
    -- realtime` (domains/live/providers/fishaudio_live.py).
    ('fishaudio', 'realtime-1-mini', 8192, 4096, true, false, false, true, false, false, false, false, false, false, 'realtime', NULL, NULL, true),
    -- Fish Audio speech-to-text (ADR-345), the shape of every remote transcription row.
    ('fishaudio', 'transcribe-1', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, true),
    ('fishaudio', 'transcribe-1-pro', 1, 1, false, false, false, false, false, false, false, false, false, false, 'audio', NULL, NULL, true),
    ('edge', 'edge-tts', 1, 1, false, false, false, true, false, false, false, false, false, false, 'tts', NULL, NULL, true),
    -- Native decision API; the output placeholder is never sent as an output budget.
    ('typesafe', 'jev-1.13.0', 32000, 1, false, false, false, false, false, false, false, false, false, false, 'decision', NULL, NULL, true),
    -- docs.typesafe.ai/models, checked 2026-10-25: 32K per question;
    -- the native single-question client does not opt into long context/images.
    ('typesafe', 'jev-1.14.0', 32000, 1, false, false, false, false, false, false, false, false, false, false, 'decision', NULL, NULL, true),
    -- Jev 1.16 (released 2026-12-16), read 2026-12-18 on docs.typesafe.ai/models and
    -- its changelog: the same 64K per request and 32K per question, the same request
    -- and answers (Choice, Noul, Score; Box is not asked). Images and the 262K long
    -- context stay behind opt-in « Danger Zone » headers the native client never
    -- sends, so no vision is declared. The vendor's first « LTSafe » model: a
    -- lifespan guaranteed through 2028-12-16, twelve months' notice before any
    -- retirement. Mirrored by migration 511082d5b06a.
    ('typesafe', 'jev-1.16.0', 32000, 1, false, false, false, false, false, false, false, false, false, false, 'decision', NULL, NULL, true)
ON CONFLICT (model_name) DO NOTHING
RETURNING model_name
)
INSERT INTO _lia_inserted_models SELECT model_name FROM inserted_models;

-- The matching migration curates these rows before an install replays this
-- bundle. Keep the same provenance when the bundle alone creates them, while
-- preserving every pre-existing row, including its provenance.
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name IN ('jev-1.14.0', 'gemini-4-argon')
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on its vendor's pages on 2026-11-06, like the two above.
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name = 'gpt-6.1-terra'
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on its vendor's pages on 2026-11-11.
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name = 'claude-fable-5-2'
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on their vendors' pages on 2026-11-18 (migration c4e19a7b2d60 carries them).
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name IN ('gpt-6.2-astra', 'gpt-6.2-sol', 'gemini-4-carbon', 'gemini-4-hydrogen')
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on its vendor's pages on 2026-12-02 (migration 3cb8a9b75bd0 carries it).
-- GPT-Live-1.1, added the same day, is not vouched for: its page states no window.
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name = 'gemini-4-neon'
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on their vendors' pages on 2026-12-04 (migration d4f7a2c9e1b3 carries them).
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name IN ('gemini-4-live', 'qwen4-max', 'qwen4-35b-a3b')
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on their vendor's pages on 2026-12-17 (migration 7f3e2b9c5d14 carries them).
-- Realtime1-Mini, added the same day, is not vouched for: no output limit is stated.
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name IN ('gemini-live-1', 'gemini-live-duplex-1')
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on its vendor's pages on 2026-12-18 (migration 511082d5b06a carries it).
UPDATE llm_models
SET capability_provenance = 'verified'
WHERE model_name = 'jev-1.16.0'
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- Read on their vendor's pages on 2026-12-21 (migration 35eb3a80c073 carries them).
-- The tool search tool names both, and both found their tool through it on 2026-12-22
-- (ADR-404), so their tools are declared deferred here: the lists below are held equal to
-- the migration of 2026-12-07.
UPDATE llm_models
SET capability_provenance = 'verified',
    supports_deferred_tools = true
WHERE model_name IN ('claude-opus-5-6', 'claude-sonnet-5-6')
  AND model_name IN (SELECT model_name FROM _lia_inserted_models)
  AND capability_provenance = 'declared';

-- How many tools each model takes (ADR-404), read on the vendors' pages and
-- measured with paid calls on 2026-12-07 (migration fe468ff245d8 carries it to
-- upgraded instances; a guard test holds the two lists equal). Deferred tool
-- loading: OpenAI's Responses API from gpt-5.4, Anthropic's tool search from
-- Claude 4.5. Eager ceiling: refused the whole ReAct catalogue, accepted 128.
UPDATE llm_models
SET supports_deferred_tools = true
WHERE model_name IN (
    'gpt-5.4', 'gpt-5.4-mini', 'gpt-5.5', 'gpt-5.6-luna', 'gpt-5.6-sol', 'gpt-5.6-terra',
    'gpt-6-astra', 'gpt-6-luna', 'gpt-6-sol', 'gpt-6.1-sol', 'gpt-6.1-terra', 'gpt-6.2-astra',
    'gpt-6.2-sol', 'claude-fable-5', 'claude-fable-5-1', 'claude-fable-5-2', 'claude-haiku-4-5',
    'claude-haiku-5-5', 'claude-opus-4-5', 'claude-opus-4-6', 'claude-opus-4-7', 'claude-opus-4-8',
    'claude-opus-5', 'claude-opus-5-5', 'claude-sonnet-4-5', 'claude-sonnet-4-6', 'claude-sonnet-5',
    'claude-sonnet-5-5'
)
  AND model_name IN (SELECT model_name FROM _lia_inserted_models);

UPDATE llm_models
SET max_tools = 128
WHERE model_name IN (
    'gpt-4.1', 'gpt-4.1-mini', 'gpt-4o', 'gpt-4o-mini', 'gpt-5-mini', 'gpt-5-nano', 'gpt-5-pro',
    'gpt-5.2-pro', 'gpt-5.3-codex', 'gpt-5.4-mini', 'gpt-5.6-sol', 'gpt-6-astra', 'gpt-6-luna',
    'gpt-6-sol', 'gpt-6.1-sol', 'gpt-6.1-terra', 'gpt-6.2-astra', 'gpt-6.2-sol', 'o3', 'o3-pro'
)
  AND model_name IN (SELECT model_name FROM _lia_inserted_models);

-- The bundle is materialised once: the model set below is read TWICE (to retire
-- the tariffs this bundle supersedes, then to insert its own), and duplicating
-- its rows to read them twice is how the two copies drift apart.
DROP TABLE IF EXISTS _lia_pricing_bundle;
CREATE TEMP TABLE _lia_pricing_bundle (
    model_name      text,
    input           numeric,
    cached          numeric,
    output          numeric,
    unit            text,
    effective_from  text,
    is_active       boolean
);

-- Price audit, 2026-09-23 (migration d5f8b2a6c9e3 carries it to upgraded
-- instances; a guard test holds both equal). Every active row was read against
-- its vendor's page; the rows dated 2026-09-23 below correct eleven of them:
-- gpt-5.6-sol (it carried gpt-5.5's price), deepseek-v4-flash (a retired name
-- billed at the Flash price), gemini-3.7-flash (it carried the Batch price)
-- and gemini-3.6-flash (the 2027 price), the two Gemini speech models (text
-- in, AUDIO out), and five Qwen cache rates (on the Frankfurt Global scope an
-- implicit hit costs 20 % of the input price -- qwen3.7-plus, qwen3-max -- and
-- qwen3.5-flash, qwen3.5-plus and qwen3.6-plus have no implicit cache there,
-- only the explicit one, whose hit costs 10 %). gemini-3.6/3.7/3.8
-- Flash double on 2027-01-01 (1.50 / 0.15 / 7.50): nothing switches them, the
-- tariffs must be edited on that date. Long-context tiers are not expressed.
INSERT INTO _lia_pricing_bundle VALUES
    ('jev-1.13.0', 0.042000, NULL, 0.000000, 'per_1m_tokens', '2026-09-28T00:00:00+00:00', true),
    ('jev-1.14.0', 0.042000, NULL, 0.000000, 'per_1m_tokens', '2026-10-25T00:00:00+00:00', true),
    -- Jev 1.16, read 2026-12-18 on typesafe.ai/pricing and docs.typesafe.ai/models:
    -- the standard rate of every Jev model, 0.042 USD per million input tokens, output
    -- free. Its launch rate (half of it, « through Dec 31, 2026 (UTC) ») is
    -- deliberately not applied, at the owner's request: until that date the vendor
    -- bills half of what this row records. The US-only endpoint's 1.1x is not
    -- expressed either: no request of LIA goes through it.
    ('jev-1.16.0', 0.042000, NULL, 0.000000, 'per_1m_tokens', '2026-12-18T00:00:00+00:00', true),
    -- Standard definitive rates, deliberately applied now at the owner's
    -- request, rather than the promotion through 2026-11-30. Google pricing:
    -- ai.google.dev/gemini-api/docs/pricing#gemini-4-argon (2026-10-25).
    -- Implicit cache only; output includes thinking, with no context tiers.
    ('gemini-4-argon', 4.000000, 0.200000, 20.000000, 'per_1m_tokens', '2026-10-25T00:00:00+00:00', false),
    -- Gemini 4 Carbon: its regular Standard rates, 4 / 0.20 / 20 « starting
    -- December 1, 2026 », applied now like Argon's rather than the introductory
    -- 2 / 0.10 / 10 « through November 30, 2026 ». Gemini 4 Hydrogen publishes
    -- no introductory rate. Read 2026-11-18 on ai.google.dev/gemini-api/docs/pricing:
    -- output includes thinking, implicit cache only, no context tier.
    ('gemini-4-carbon', 4.000000, 0.200000, 20.000000, 'per_1m_tokens', '2026-11-18T00:00:00+00:00', true),
    ('gemini-4-hydrogen', 1.500000, 0.075000, 7.500000, 'per_1m_tokens', '2026-11-18T00:00:00+00:00', true),
    -- Gemini 4 Neon, read 2026-12-02 on its model page and the pricing page: the
    -- paid Standard tier (no free tier, no introductory rate), output includes
    -- thinking, implicit cache only (a 95 % discount on a hit), no context tier.
    ('gemini-4-neon', 3.000000, 0.150000, 15.000000, 'per_1m_tokens', '2026-12-02T00:00:00+00:00', true),
    -- Gemini Nano Banana 2.1, the TOKEN part of its bill (the images are priced per
    -- image in image_generation_pricing_seed.sql): input, text and image, 1.50, and
    -- output text and thinking, 7.50 -- the Standard tier of
    -- ai.google.dev/gemini-api/docs/pricing, read 2026-11-18, no introductory rate.
    -- No context caching on this model: no cached price.
    ('gemini-nano-banana-2.1', 1.500000, NULL, 7.500000, 'per_1m_tokens', '2026-11-18T00:00:00+00:00', true),
    ('chatgpt-image-latest', 5.000000, 1.250000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('claude-haiku-4-5', 1.000000, 0.100000, 5.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('claude-opus-4-5', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('claude-opus-4-6', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('claude-opus-4-6', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-10-19T10:31:36.815488+00:00', true),
    ('claude-sonnet-4-6', 3.000000, 0.300000, 15.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('claude-sonnet-4-6', 3.000000, 0.300000, 15.000000, 'per_1m_tokens', '2026-10-19T10:31:42.378712+00:00', true),
    -- Claude, read 2026-09-23 on platform.claude.com/docs/en/about-claude/pricing
    -- (ADR-306). `cached` is « cache hits and refreshes »: 0.1x input, except
    -- Fable 5.1 and 5.2 (0.025x) and the Opus and Sonnet of 5.5 and 5.6 (0.05x). A cache WRITE is billed 1.25x
    -- input on the 5-minute TTL (the only one LIA writes) and 2x on the 1-hour
    -- one: a multiplier of the input price for every Claude model, so it is
    -- applied by the cost computation to the written token count the API
    -- reports, never stored as a price here. Fast mode is not used.
    -- Fable 5.2, read 2026-11-11 on the same page: the list price (no
    -- introductory rate is published), its cache read at 0.025x like Fable 5.1,
    -- the whole 1M window at this one rate.
    ('claude-fable-5-2', 8.000000, 0.200000, 40.000000, 'per_1m_tokens', '2026-11-11T00:00:00+00:00', true),
    ('claude-fable-5-1', 10.000000, 0.250000, 50.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('claude-fable-5', 10.000000, 1.000000, 50.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    -- Opus 5.6 and Sonnet 5.6, read 2026-12-21 on the same page: the list prices of
    -- the 5.5 pair (no introductory rate is published), cache reads at 0.05x, the
    -- whole 1M window at this one rate.
    ('claude-opus-5-6', 4.000000, 0.200000, 20.000000, 'per_1m_tokens', '2026-12-21T00:00:00+00:00', true),
    ('claude-sonnet-5-6', 2.000000, 0.100000, 10.000000, 'per_1m_tokens', '2026-12-21T00:00:00+00:00', true),
    ('claude-opus-5-5', 4.000000, 0.200000, 20.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('claude-opus-5-5', 4.000000, 0.200000, 20.000000, 'per_1m_tokens', '2026-09-25T00:29:00.182063+00:00', false),
    ('claude-opus-5', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('claude-opus-4-8', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('claude-opus-4-7', 5.000000, 0.500000, 25.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('claude-sonnet-5', 2.000000, 0.200000, 10.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    -- Sonnet 5.5, read 2026-09-30 on the same page: Sonnet 5's prices. Its cache
    -- read fell to 0.10 (0.05x) on 2026-10-07 (release notes; migration
    -- 36ecac9a51ea carries it), every other price unchanged.
    ('claude-sonnet-5-5', 2.000000, 0.200000, 10.000000, 'per_1m_tokens', '2026-09-30T00:00:00+00:00', false),
    ('claude-sonnet-5-5', 2.000000, 0.100000, 10.000000, 'per_1m_tokens', '2026-10-07T00:00:00+00:00', true),
    -- Haiku 5.5, read 2026-10-08 on the same page. It is priced by PROMPT LENGTH
    -- and this row is its first tier, « for prompts up to 100,000 tokens »: a
    -- longer prompt pays 0.50 / 0.05 / 2.50 (5x) -- a rule LIA does not express,
    -- so above that size the real bill is HIGHER than the one LIA records. The
    -- page states neither whether cached tokens count toward the threshold nor
    -- whether the higher tier covers the whole request.
    ('claude-haiku-5-5', 0.100000, 0.010000, 0.500000, 'per_1m_tokens', '2026-10-07T00:00:00+00:00', true),
    ('claude-sonnet-4-5', 3.000000, 0.300000, 15.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    ('computer-use-preview', 3.000000, NULL, 12.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('computer-use-preview', 3.000000, NULL, 12.000000, 'per_1m_tokens', '2026-10-19T10:25:08.177454+00:00', true),
    ('deepseek-chat', 0.280000, 0.028000, 0.420000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('deepseek-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-11T11:47:09.496008+00:00', false),
    ('deepseek-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-11T12:22:31.434642+00:00', false),
    ('deepseek-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-11T22:38:29.752524+00:00', false),
    ('deepseek-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-11T22:40:59.271589+00:00', false),
    ('deepseek-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-11T22:42:59.784553+00:00', true),
    ('deepseek-reasoner', 0.280000, 0.028000, 0.420000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('deepseek-v4-flash', 0.140000, 0.028000, 0.280000, 'per_1m_tokens', '2026-05-05T19:09:22.02098+00:00', false),
    ('deepseek-v4-flash', 0.440000, 0.014000, 1.320000, 'per_1m_tokens', '2026-08-14T10:02:47.659078+00:00', false),
    ('deepseek-v4-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    ('deepseek-v4-flash', 0.150000, 0.003000, 0.600000, 'per_1m_tokens', '2026-10-19T10:31:47.055145+00:00', true),
    ('deepseek-v4-pro', 0.435000, 0.003625, 0.870000, 'per_1m_tokens', '2026-05-05T19:09:58.575173+00:00', false),
    ('deepseek-v4-pro', 1.740000, 0.014500, 3.480000, 'per_1m_tokens', '2026-05-31T20:52:46.764413+00:00', false),
    ('deepseek-v4-pro', 0.435000, 0.014500, 0.870000, 'per_1m_tokens', '2026-05-31T21:13:23.740669+00:00', false),
    ('deepseek-v4-pro', 0.660000, 0.022000, 1.980000, 'per_1m_tokens', '2026-08-14T10:03:25.395615+00:00', false),
    ('deepseek-v4-pro', 0.660000, 0.022000, 1.980000, 'per_1m_tokens', '2026-10-19T10:31:50.957012+00:00', true),
    ('edge-tts', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:27:05.762899+00:00', false),
    ('edge-tts', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:25:30.836918+00:00', true),
    ('eleven_flash_v2_5', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:20:35.367367+00:00', false),
    ('eleven_flash_v2_5', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:30:05.53372+00:00', false),
    ('eleven_flash_v2_5', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:25:46.373268+00:00', true),
    ('eleven_multilingual_v2', 100.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:21:36.066849+00:00', false),
    ('eleven_multilingual_v2', 100.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:25:52.682683+00:00', true),
    ('eleven_turbo_v2_5', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:22:01.375346+00:00', false),
    ('eleven_turbo_v2_5', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:25:56.991066+00:00', true),
    ('embedding-001', 0.150000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash', 0.100000, 0.025000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-001', 0.100000, 0.025000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-exp', 0.100000, 0.025000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-lite', 0.075000, NULL, 0.300000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-lite-001', 0.075000, NULL, 0.300000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-live-001', 0.350000, NULL, 1.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.0-flash-preview-image-generation', 0.100000, 0.025000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gemini-2.5-flash-image', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-image-preview', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-lite', 0.100000, 0.010000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gemini-2.5-flash-lite-preview-09-2025', 0.100000, 0.010000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-native-audio-latest', 0.500000, NULL, 2.000000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-2.5-flash-native-audio-latest', 0.500000, NULL, 2.000000, 'per_1m_tokens', '2026-10-19T10:26:32.819369+00:00', true),
    ('gemini-2.5-flash-native-audio-preview-09-2025', 1.000000, NULL, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-native-audio-preview-09-2025', 0.500000, NULL, 2.000000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-2.5-flash-native-audio-preview-09-2025', 0.500000, NULL, 2.000000, 'per_1m_tokens', '2026-10-19T10:31:58.243532+00:00', true),
    ('gemini-2.5-flash-native-audio-preview-12-2025', 0.500000, NULL, 2.000000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-2.5-flash-preview-09-2025', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-preview-tts', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-flash-preview-tts', 0.500000, NULL, 10.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    ('gemini-2.5-pro', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gemini-2.5-pro-preview-tts', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-2.5-pro-preview-tts', 1.000000, NULL, 20.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    ('gemini-3.1-flash-lite-preview', 0.250000, 0.025000, 1.500000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-3.1-flash-live-preview', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-3.1-pro-preview', 2.000000, 0.200000, 12.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gemini-3.8-live', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-3.8-live', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-10-19T10:26:52.499878+00:00', true),
    ('gemini-3.8-live-extended-thinking', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-09-19T14:00:00+00:00', false),
    ('gemini-3.8-live-extended-thinking', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-10-19T10:26:58.02004+00:00', true),
    -- Gemini 4 Live, read 2026-12-04 on its model page and the pricing page: the
    -- paid tier, 3.8 Live's token prices (« Token pricing stays the same »), text
    -- 0.75 in and 4.50 out, thinking included; no context caching, so no cached
    -- price. Its audio and image rates are set by the blocks at the end of this file.
    ('gemini-4-live', 0.750000, NULL, 4.500000, 'per_1m_tokens', '2026-12-04T00:00:00+00:00', true),
    -- Gemini Live 1, read 2026-12-17 on its model page and the pricing page: the
    -- paid tier, Gemini 4 Live's list prices (text 0.75 in, 4.50 out, thinking
    -- included), and a cache read Gemini 4 Live did not have: implicit caching
    -- only, a 95 % discount -- 0.0375 on text (0.15 on audio and 0.05 on image and
    -- video, which no column carries). Audio pair and image rate: the two blocks
    -- below. No free-tier, introductory or batch rate is expressed.
    ('gemini-live-1', 0.750000, 0.037500, 4.500000, 'per_1m_tokens', '2026-12-17T00:00:00+00:00', true),
    -- Gemini Live Duplex 1, read 2026-12-17 on its model page and the pricing page:
    -- billed by the session's time, per second, 0.09 USD a minute with audio alone.
    -- Not expressed by this row: the camera's 0.015 a minute on top (0.105 with
    -- video), the thinking tokens (1.50 in, 7.50 out, 0.075 on a cache read, per
    -- 1M) and the 0.02 standby minute (« coming soon »).
    ('gemini-live-duplex-1', 0.090000, NULL, 0.000000, 'per_audio_minute', '2026-12-17T00:00:00+00:00', true),
    ('gemini-3.5-flash', 1.500000, 1.000000, 9.000000, 'per_1m_tokens', '2026-05-21T17:57:32.004506+00:00', false),
    ('gemini-3.5-flash', 1.500000, 0.150000, 9.000000, 'per_1m_tokens', '2026-05-21T19:34:39.408402+00:00', false),
    ('gemini-3.5-flash-lite', 0.300000, 0.030000, 2.500000, 'per_1m_tokens', '2026-08-05T19:29:06.78327+00:00', false),
    ('gemini-3.6-flash', 1.500000, 0.150000, 7.500000, 'per_1m_tokens', '2026-08-05T19:23:31.163569+00:00', false),
    ('gemini-3.6-flash', 0.750000, 0.075000, 3.750000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('gemini-3.7-flash', 0.375000, 0.037500, 1.875000, 'per_1m_tokens', '2026-08-14T09:47:36.063139+00:00', false),
    ('gemini-3.7-flash', 0.375000, 0.037500, 1.875000, 'per_1m_tokens', '2026-08-14T10:50:02.711915+00:00', false),
    ('gemini-3.7-flash', 0.375000, 0.037500, 1.875000, 'per_1m_tokens', '2026-08-14T10:51:38.112846+00:00', false),
    ('gemini-3.7-flash', 0.750000, 0.075000, 3.750000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    -- gemini-3.8-flash, Standard paid tier, read 2026-09-23 on
    -- ai.google.dev/gemini-api/docs/pricing: the prices valid THROUGH
    -- 2026-12-31. On 2027-01-01 they double (1.50 / 0.15 cached / 7.50) and
    -- nothing switches them: one row is active per model and a row dated in
    -- the future would retire this one at once — the tariff must be edited
    -- on that date.
    ('gemini-3.8-flash', 0.750000, 0.075000, 3.750000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    -- Standard paid tier, read 2026-09-26 on ai.google.dev/gemini-api/docs/pricing
    -- (migration 7b3e9d1f5c2a carries these four to upgraded instances; a guard
    -- test holds both equal). A speech model bills TEXT in on the input axis and
    -- AUDIO out on the output axis, as the vendor's usage report counts them.
    -- The two 3.8 speech models double on 2027-01-01 (1.00 in, 0.25 cached,
    -- 18.00 / 12.00 out) and, like gemini-3.8-flash above, nothing switches them.
    ('gemini-3.1-flash-lite', 0.250000, 0.025000, 1.500000, 'per_1m_tokens', '2026-09-26T00:00:00+00:00', false),
    ('gemini-3.8-flash-tts', 0.500000, 0.125000, 9.000000, 'per_1m_tokens', '2026-09-26T00:00:00+00:00', true),
    ('gemini-3.8-flash-lite-tts', 0.500000, 0.125000, 6.000000, 'per_1m_tokens', '2026-09-26T00:00:00+00:00', true),
    ('gemini-3.1-flash-tts-preview', 1.000000, NULL, 20.000000, 'per_1m_tokens', '2026-09-26T00:00:00+00:00', false),
    ('gemini-3-flash-preview', 0.500000, 0.050000, 3.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gemini-3-pro-image-preview', 2.000000, 0.200000, 12.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-3-pro-preview', 2.000000, 0.200000, 12.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gemini-embedding-001', 0.150000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    -- Saved again through the administration screen on 2026-11-18 at 00:48 UTC, at
    -- the same price: the bundle carries production's active row, so applying it
    -- never undoes the operator's write.
    ('gemini-embedding-001', 0.150000, NULL, 0.000000, 'per_1m_tokens', '2026-11-18T00:48:57.482225+00:00', true),
    ('gpt-4.1', 2.000000, 0.500000, 8.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4.1-mini', 0.400000, 0.100000, 1.600000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4.1-nano', 0.100000, 0.025000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o', 2.500000, 1.250000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-2024-05-13', 5.000000, NULL, 15.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-audio-preview', 2.500000, NULL, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-mini', 0.150000, 0.075000, 0.600000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-mini-audio-preview', 0.150000, NULL, 0.600000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-mini-realtime-preview', 0.600000, 0.300000, 2.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-mini-search-preview', 0.150000, NULL, 0.600000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-realtime-preview', 5.000000, 2.500000, 20.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-4o-search-preview', 2.500000, NULL, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.1', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.1-chat-latest', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.1-codex', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.1-codex-max', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.1-codex-mini', 0.250000, 0.025000, 2.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.2', 1.750000, 0.175000, 14.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gpt-5.2-chat-latest', 1.750000, 0.175000, 14.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.2-codex', 1.750000, 0.175000, 14.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.2-pro', 21.000000, NULL, 168.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gpt-5.3-chat-latest', 1.750000, 0.175000, 14.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5.3-codex', 1.750000, 0.175000, 14.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gpt-5.4', 2.500000, 0.250000, 15.000000, 'per_1m_tokens', '2026-03-23T21:49:49.339932+00:00', true),
    ('gpt-5.4-mini', 0.750000, 0.075000, 4.500000, 'per_1m_tokens', '2026-03-23T21:49:49.339932+00:00', true),
    ('gpt-5.5', 5.000000, 0.500000, 30.000000, 'per_1m_tokens', '2026-07-28T17:00:14.043038+00:00', true),
    ('gpt-5.6-luna', 1.000000, 0.100000, 6.000000, 'per_1m_tokens', '2026-07-28T17:02:17.52499+00:00', false),
    ('gpt-5.6-luna', 0.200000, 0.020000, 1.200000, 'per_1m_tokens', '2026-07-31T08:02:10.83562+00:00', true),
    ('gpt-5.6-sol', 5.000000, 0.500000, 30.000000, 'per_1m_tokens', '2026-07-28T17:05:49.595885+00:00', false),
    ('gpt-5.6-sol', 4.000000, 0.400000, 20.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('gpt-5.6-terra', 2.500000, 0.250000, 15.000000, 'per_1m_tokens', '2026-07-28T17:03:53.303736+00:00', false),
    ('gpt-5.6-terra', 2.000000, 0.200000, 12.000000, 'per_1m_tokens', '2026-07-31T08:02:50.950786+00:00', true),
    -- GPT-6, Standard processing, short context, read 2026-09-23 on
    -- developers.openai.com/api/docs/pricing. Two vendor rules LIA cannot
    -- express, both making the real bill HIGHER: a prompt above 272K input
    -- tokens is billed 2x input/cache and 1.5x output for the whole request,
    -- and cache writes cost 1.25x input (counted here as plain input).
    ('gpt-6-astra', 10.000000, 1.000000, 50.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('gpt-6-luna', 0.100000, 0.010000, 0.500000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('gpt-6-sol', 2.000000, 0.200000, 10.000000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    -- GPT-6.1 Sol, read 2026-09-30 on the model page and the pricing page: Sol's
    -- input and output, a cached input at 5% (not 10%), the same 272K rule.
    ('gpt-6.1-sol', 2.000000, 0.100000, 10.000000, 'per_1m_tokens', '2026-09-30T00:00:00+00:00', true),
    -- GPT-6.1 Terra: developers.openai.com/api/docs/pricing, Standard tier and
    -- short context (2026-11-06). The cache write (1.25) is the family's 1.25x and
    -- beyond 272K input tokens the whole request costs 2x in, 1.5x out: not expressed.
    ('gpt-6.1-terra', 1.000000, 0.050000, 5.000000, 'per_1m_tokens', '2026-11-06T00:00:00+00:00', true),
    -- GPT-6.2 Astra and Sol: developers.openai.com/api/docs/pricing, Standard
    -- tier and short context, read 2026-11-18 -- list prices, nothing there is
    -- introductory for these two. The cache read is 0.05x the input (the
    -- prompt-caching guide), the cache write the family's 1.25x (2.50 / 10.00);
    -- beyond 272K input tokens the whole request costs 2x in and cache, 1.5x
    -- out: not expressed.
    ('gpt-6.2-astra', 8.000000, 0.400000, 40.000000, 'per_1m_tokens', '2026-11-18T00:00:00+00:00', true),
    ('gpt-6.2-sol', 2.000000, 0.100000, 10.000000, 'per_1m_tokens', '2026-11-18T00:00:00+00:00', true),
    ('gpt-5-chat-latest', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5-codex', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5-mini', 0.250000, 0.025000, 2.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5-nano', 0.050000, 0.005000, 0.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5-pro', 15.000000, NULL, 120.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-5-search-api', 1.250000, 0.125000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-audio', 2.500000, NULL, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-audio-1.5', 2.500000, NULL, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gpt-audio-mini', 0.600000, NULL, 2.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-image-1', 5.000000, 1.250000, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-image-1', 5.000000, 1.250000, 0.000000, 'per_1m_tokens', '2026-05-07T07:43:45.511924+00:00', false),
    ('gpt-image-1.5', 5.000000, 1.250000, 10.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-image-1.5', 5.000000, 1.250000, 10.000000, 'per_1m_tokens', '2026-05-07T07:43:51.76427+00:00', false),
    ('gpt-image-1-mini', 2.000000, 0.200000, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-image-1-mini', 2.000000, 0.200000, 0.000000, 'per_1m_tokens', '2026-05-07T07:44:05.018511+00:00', false),
    ('gpt-realtime', 4.000000, 0.400000, 16.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('gpt-realtime-1.5', 4.000000, 0.400000, 16.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('gpt-realtime-mini', 0.600000, 0.060000, 2.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('llama3.2', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('mistral', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o1', 15.000000, 7.500000, 60.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o1-mini', 1.100000, 0.550000, 4.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o1-mini', 1.100000, 0.550000, 4.400000, 'per_1m_tokens', '2026-10-19T10:27:32.908143+00:00', true),
    ('o1-pro', 150.000000, NULL, 600.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o3', 2.000000, 0.500000, 8.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('o3-deep-research', 10.000000, 2.500000, 40.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o3-mini', 1.100000, 0.550000, 4.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o3-pro', 20.000000, NULL, 80.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('o4-mini', 1.100000, 0.275000, 4.400000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('o4-mini-deep-research', 2.000000, 0.500000, 8.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('qwen2.5', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('qwen3.5-flash', 0.029000, 0.020000, 0.287000, 'per_1m_tokens', '2026-04-03T19:48:04.02293+00:00', false),
    ('qwen3.5-flash', 0.029000, 0.002900, 0.287000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    ('qwen3.5-plus', 0.115000, 0.075000, 0.688000, 'per_1m_tokens', '2026-04-03T19:49:08.410572+00:00', false),
    ('qwen3.5-plus', 0.115000, 0.011500, 0.688000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', false),
    -- Qwen, Germany (Frankfurt) region, deployment scope Global, read
    -- 2026-09-23 on alibabacloud.com/help/en/model-studio/model-pricing. A
    -- tiered model carries its FIRST tier, like its neighbours (qwen3.6-flash:
    -- up to 256K input tokens per request; qwen3.7-flash: up to 32K — beyond,
    -- the vendor bills 3x). Cached input: the implicit cache bills 20% of the
    -- input price (context-cache page), except the qwen3.8 family whose rate is
    -- published in the console only — qwen3.8-flash carries 10%, the owner's
    -- figure. qwen3.6-flash has NO implicit cache in any region (the same page's
    -- model table): its one cached rate is the explicit hit LIA marks, 10%
    -- (ADR-309).
    ('qwen3.6-flash', 0.165000, 0.016500, 0.990000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.6-plus', 0.276000, 0.180000, 1.651000, 'per_1m_tokens', '2026-04-03T20:01:03.074715+00:00', false),
    ('qwen3.6-plus', 0.276000, 0.180000, 1.651000, 'per_1m_tokens', '2026-07-03T18:10:50.321102+00:00', false),
    ('qwen3.6-plus', 0.276000, 0.027600, 1.651000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.7-flash', 0.028000, 0.005600, 0.110000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.7-max', 1.650000, 0.330000, 4.951000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.7-plus', 0.276000, 0.056000, 1.101000, 'per_1m_tokens', '2026-07-03T18:08:11.598986+00:00', false),
    ('qwen3.7-plus', 0.276000, 0.056000, 1.101000, 'per_1m_tokens', '2026-07-03T18:10:18.975537+00:00', false),
    ('qwen3.7-plus', 0.276000, 0.056000, 1.101000, 'per_1m_tokens', '2026-07-03T18:11:03.440022+00:00', false),
    ('qwen3.7-plus', 0.276000, 0.056000, 1.101000, 'per_1m_tokens', '2026-08-03T16:36:49.954274+00:00', false),
    ('qwen3.7-plus', 0.276000, 0.055200, 1.101000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.8-flash', 0.113000, 0.011300, 0.382000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    ('qwen3.8-max', 1.650000, 0.206000, 4.951000, 'per_1m_tokens', '2026-08-03T16:34:15.77022+00:00', false),
    ('qwen3.8-max', 1.650000, 0.206000, 4.951000, 'per_1m_tokens', '2026-08-15T07:27:33.89626+00:00', true),
    ('qwen3-max', 0.359000, 0.240000, 1.434000, 'per_1m_tokens', '2026-04-03T20:03:46.404402+00:00', false),
    ('qwen3-max', 0.359000, 0.071800, 1.434000, 'per_1m_tokens', '2026-09-23T00:00:00+00:00', true),
    -- Qwen4, Germany (Frankfurt) region, Global scope, read 2026-12-04 on the model
    -- pages and alibabacloud.com/help/en/model-studio/model-pricing (« only the
    -- Original prices », no promotion): one tier up to 1M input tokens, thinking
    -- and non-thinking alike, output including the chain of thought. Both models
    -- have an implicit cache, so LIA marks nothing (providers/qwen_chat.py) and a
    -- cached token is an implicit hit: 0.003 on qwen4-35b-a3b (its page), 0.071 on
    -- qwen4-max -- a rate its pages leave to the Model Studio console (« do not
    -- follow the generic ratios »), read there the same day at the Global scope's
    -- 1.413 / 4.24 grid, where an explicit read costs the same 0.071.
    ('qwen4-max', 1.413000, 0.071000, 4.240000, 'per_1m_tokens', '2026-12-04T00:00:00+00:00', true),
    ('qwen4-35b-a3b', 0.057000, 0.003000, 0.339000, 'per_1m_tokens', '2026-12-04T00:00:00+00:00', true),
    ('gpt-4o-mini-transcribe', 0.003000, NULL, 0.000000, 'per_audio_minute', '2026-09-02T12:00:00+00:00', false),
    ('gpt-4o-mini-transcribe', 0.003000, NULL, 0.000000, 'per_audio_minute', '2026-10-19T10:27:07.358335+00:00', false),
    ('gpt-4o-transcribe-diarize', 0.006000, NULL, 0.000000, 'per_audio_minute', '2026-09-02T12:00:00+00:00', false),
    ('gpt-4o-transcribe-diarize', 0.006000, NULL, 0.000000, 'per_audio_minute', '2026-10-19T10:27:13.621046+00:00', false),
    -- gpt-transcribe: 0.0045 USD per minute (model page and pricing page, 2026-12-17).
    ('gpt-transcribe', 0.004500, NULL, 0.000000, 'per_audio_minute', '2026-12-17T00:00:00+00:00', true),
    ('elevenlabs-agents', 0.100000, NULL, 0.000000, 'per_audio_minute', '2026-09-19T20:00:00+00:00', false),
    ('eleven_v3_conversational', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-09-20T12:00:00+00:00', false),
    ('eleven_v3_conversational', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:26:07.095491+00:00', true),
    -- ElevenLabs API pricing, after the 72% offer ending 2026-10-12:
    -- USD 0.08 / 0.04 per 1,000 characters = USD 80 / 40 per million.
    ('eleven_v4', 80.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('eleven_v4', 80.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:26:20.108515+00:00', true),
    ('eleven_v4_turbo', 40.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('eleven_v4_turbo', 40.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:26:26.337453+00:00', true),
    -- Fish Audio, per million UTF-8 bytes (pricing page read 2026-10-13); drama-3
    -- has no published price (owner decision 2026-10-14). Migration a9326a120b55.
    ('s2.1-pro', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('s2.1-pro', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:27:45.184288+00:00', true),
    -- s3-pro-free: the free model's history under its new name, and the row the
    -- administration screen wrote when production renamed it (2026-12-15), as
    -- production holds them. 0 USD per million UTF-8 bytes (pricing page, 2026-12-17).
    ('s3-pro-free', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('s3-pro-free', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:27:48.58411+00:00', false),
    ('s3-pro-free', 0.000000, NULL, 0.000000, 'per_1m_tokens', '2026-12-15T10:26:07.885016+00:00', true),
    ('s2-pro', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('s2-pro', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:27:52.058067+00:00', true),
    ('s1', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('s1', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:27:41.529328+00:00', true),
    ('drama-3', 10.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-13T00:00:00+00:00', false),
    ('drama-3', 10.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:25:17.632972+00:00', false),
    ('drama-3', 50.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-31T20:13:27.469366+00:00', true),
    -- Fish Audio S3 Pro, read 2026-12-02 on the pricing page: 15 USD per million
    -- UTF-8 bytes, the S2 models' price. Migration c7b3ae4fe3ed.
    ('s3-pro', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-12-02T00:00:00+00:00', true),
    -- Fish Audio Realtime1-Mini, read 2026-12-17 on the pricing and rate-limits page:
    -- 1.20 USD per session hour on the Realtime API, billed per second. An AGENT in
    -- realtime mode is billed at the agents' conversation rate instead (0.07 USD a
    -- minute, read on the agents' pricing page), which the vendor's own record
    -- states: LIA reads that record and never prices an agent session.
    ('realtime-1-mini', 1.200000, NULL, 0.000000, 'per_audio_hour', '2026-12-17T00:00:00+00:00', true),
    -- Fish Audio speech-to-text, per audio hour rounded up to the second (pricing page).
    ('transcribe-1', 0.360000, NULL, 0.000000, 'per_audio_hour', '2026-10-13T00:00:00+00:00', false),
    ('transcribe-1', 0.360000, NULL, 0.000000, 'per_audio_hour', '2026-10-19T10:28:08.382368+00:00', true),
    ('transcribe-1-pro', 0.360000, NULL, 0.000000, 'per_audio_hour', '2026-10-13T00:00:00+00:00', false),
    ('transcribe-1-pro', 0.360000, NULL, 0.000000, 'per_audio_hour', '2026-10-19T10:28:11.53458+00:00', true),
    ('gpt-live-1', 0.050000, NULL, 0.000000, 'per_audio_minute', '2026-09-19T14:00:00+00:00', false),
    ('gpt-live-1', 0.050000, NULL, 0.000000, 'per_audio_minute', '2026-10-19T10:27:24.092953+00:00', true),
    -- GPT-Live-1.1, read 2026-12-02 on its model page and the pricing page: 0.05
    -- per ACTIVE minute, billed per second; backend model and tool usage are
    -- billed apart. The 0.02 standby rate (a WebRTC session whose inference is
    -- paused) is not expressed: LIA's standby holds no connection (ADR-329).
    ('gpt-live-1.1', 0.050000, NULL, 0.000000, 'per_audio_minute', '2026-12-02T00:00:00+00:00', true),
    -- GPT-Live-1.2, read 2026-12-18 on its model page and the pricing page: the same
    -- 0.05 per ACTIVE minute, billed per second; 0.07 while the caller shares video,
    -- whose 0.02 is set by the image and video block at the end of this file. The
    -- 0.02 standby rate is not expressed (ADR-329). Migration def90e92e5b5.
    ('gpt-live-1.2', 0.050000, NULL, 0.000000, 'per_audio_minute', '2026-12-18T00:00:00+00:00', true),
    ('scribe_v1', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-05-07T23:19:14.990416+00:00', false),
    ('scribe_v1', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-05-07T23:20:54.056007+00:00', false),
    ('scribe_v1', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-10-19T10:27:55.57525+00:00', true),
    ('scribe_v2', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-05-07T23:19:49.791524+00:00', false),
    ('scribe_v2', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-05-07T23:21:01.040056+00:00', false),
    ('scribe_v2', 0.220000, NULL, 0.000000, 'per_audio_hour', '2026-10-19T10:27:59.625186+00:00', true),
    ('sonar', 1.000000, NULL, 1.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('sonar-deep-research', 2.000000, NULL, 8.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('sonar-pro', 3.000000, NULL, 15.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('sonar-reasoning', 1.000000, NULL, 5.000000, 'per_1m_tokens', '2025-12-11T00:21:29.172878+00:00', false),
    ('sonar-reasoning-pro', 2.000000, NULL, 8.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('text-embedding-004', 0.150000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', false),
    ('text-embedding-3-large', 0.130000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('text-embedding-3-small', 0.020000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('text-embedding-ada-002', 0.100000, NULL, 0.000000, 'per_1m_tokens', '2026-03-19T00:08:59.327299+00:00', true),
    ('tts-1', 30.000000, NULL, 0.000001, 'per_1m_tokens', '2026-01-16T15:31:29.94563+00:00', false),
    ('tts-1', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:26:05.210606+00:00', false),
    ('tts-1', 15.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:28:14.74579+00:00', true),
    ('tts-1-hd', 30.000000, NULL, 0.000000, 'per_1m_tokens', '2026-05-07T23:26:33.641328+00:00', false),
    ('tts-1-hd', 30.000000, NULL, 0.000000, 'per_1m_tokens', '2026-10-19T10:28:17.981522+00:00', true)
;

-- Retire the ACTIVE tariff this bundle supersedes, BEFORE inserting its own.
-- `alembic upgrade head` runs migration `seed_openai_pricing`, which already
-- leaves one active row per model; inserting the bundle's row on top used to
-- leave BOTH active (silently, until ADR-228 added the partial unique index —
-- and that is exactly how 96 of 114 models ended up with two or three active
-- tariffs, with the read paths disagreeing on the price). Superseded rows stay
-- in the table: this retires history, it never deletes it.
UPDATE llm_model_pricing p
   SET is_active = false,
       updated_at = NOW()
  FROM llm_models m
 WHERE m.id = p.model_id
   AND p.is_active
   AND m.model_name IN (SELECT b.model_name FROM _lia_pricing_bundle b);

INSERT INTO llm_model_pricing (
    id,
    model_id,
    input_unit_price,
    cached_input_unit_price,
    output_unit_price,
    pricing_unit,
    effective_from,
    is_active,
    created_at,
    updated_at
)
SELECT gen_random_uuid(), m.id, p.input, p.cached, p.output,
       p.unit::pricing_unit_enum, p.effective_from::timestamptz, p.is_active, NOW(), NOW()
FROM _lia_pricing_bundle p
JOIN llm_models m ON m.model_name = p.model_name
-- DO UPDATE, never DO NOTHING: a row already standing at the SAME
-- effective_from was just deactivated above, so skipping it would leave the
-- model with NO active tariff — billed zero in silence, the defect ADR-228
-- makes the workbook state in words.
ON CONFLICT (model_id, effective_from) DO UPDATE
   SET input_unit_price        = EXCLUDED.input_unit_price,
       cached_input_unit_price = EXCLUDED.cached_input_unit_price,
       output_unit_price       = EXCLUDED.output_unit_price,
       pricing_unit            = EXCLUDED.pricing_unit,
       is_active               = EXCLUDED.is_active,
       updated_at              = NOW();

-- A model this bundle prices only in the past is retired from the catalogue too.
-- The catalogue block above never touches a row that exists, and a migration may
-- have created this one active: left so, it would be offered with no tariff and
-- cost nothing in every ledger. A row a slot names stays (the trap ADR-244 names).
UPDATE llm_models m
   SET is_active = false,
       updated_at = NOW()
 WHERE m.is_active
   AND m.model_name IN (SELECT b.model_name FROM _lia_pricing_bundle b)
   AND NOT EXISTS (
       SELECT 1 FROM llm_model_pricing p WHERE p.model_id = m.id AND p.is_active
   )
   AND NOT EXISTS (
       SELECT 1 FROM llm_config_overrides o WHERE o.model = m.model_name
   );

DROP TABLE _lia_pricing_bundle;

-- Enforce "exactly one active tariff per model" (partial unique index added by
-- migration 6e7f8a9b0c1d). ON CONFLICT above keys on (model_id, effective_from)
-- only, so re-running this seed against a database that already holds an
-- admin-entered row used to leave BOTH active — that is how 96 of 114 models
-- ended up with two or three active tariffs, with the read paths disagreeing on
-- the price. Retiring everything but the most recent row is safe: superseded
-- rows stay in the table as the cost history.
UPDATE llm_model_pricing p
SET is_active = false
WHERE p.is_active
  AND p.id <> (
      SELECT p2.id
      FROM llm_model_pricing p2
      WHERE p2.model_id = p.model_id AND p2.is_active
      ORDER BY p2.effective_from DESC, p2.id DESC
      LIMIT 1
  );

-- ============================================================================
-- Time-slot tariffs (ADR-223) — DeepSeek v4 official peak/off-peak windows
-- (verified 2026-08-17 on api-docs.deepseek.com: peak 01:00-04:00 and
-- 06:00-10:00 UTC, all other hours at exactly 50%). Re-read 2026-09-23: the
-- peak windows apply MONDAY THROUGH FRIDAY only (« All other hours are
-- off-peak, including weekends »), so every window carries
-- "weekdays": [1, 2, 3, 4, 5] — the UTC day a window starts on, ISO numbered
-- (ADR-223 amendment). Chinese public holidays are not expressed (owner
-- decision 2026-09-23). Migration e4a7c2f9b1d6 brings upgraded instances to
-- the same windows; a guard test holds the two equal.
--
-- The demo instance's database lives in tmpfs and is rebuilt from THIS
-- bundle at every boot, so the windowed tariff must ship here — an
-- admin-UI entry would not survive a restart. Base columns become the
-- OFF-PEAK tariff (the default outside every window); the two peak windows
-- override all three prices. Idempotent by construction (absolute values).
-- ============================================================================
-- deepseek-flash (DeepSeek-V4.1-Flash): the vendor's current tariff, read on
-- 2026-09-12 from api-docs.deepseek.com/quick_start/pricing — off-peak is half
-- of peak; peak is 01:00-04:00 and 06:00-10:00 UTC on weekdays.
UPDATE llm_model_pricing p
SET input_unit_price = 0.150000,
    cached_input_unit_price = 0.003000,
    output_unit_price = 0.600000,
    time_slots = '[
      {"start_utc": "01:00", "end_utc": "04:00", "input_unit_price": 0.3, "cached_input_unit_price": 0.006, "output_unit_price": 1.2, "weekdays": [1, 2, 3, 4, 5]},
      {"start_utc": "06:00", "end_utc": "10:00", "input_unit_price": 0.3, "cached_input_unit_price": 0.006, "output_unit_price": 1.2, "weekdays": [1, 2, 3, 4, 5]}
    ]'::jsonb
FROM llm_models m
WHERE m.id = p.model_id AND m.model_name = 'deepseek-flash' AND p.is_active;

-- deepseek-v4-flash: a legacy name DeepSeek still accepts, served by
-- DeepSeek-V4.1-Flash « and billed at the Flash price » (pricing page, read
-- 2026-09-23) -- the same tariff as deepseek-flash above.
UPDATE llm_model_pricing p
SET input_unit_price = 0.150000,
    cached_input_unit_price = 0.003000,
    output_unit_price = 0.600000,
    time_slots = '[
      {"start_utc": "01:00", "end_utc": "04:00", "input_unit_price": 0.3, "cached_input_unit_price": 0.006, "output_unit_price": 1.2, "weekdays": [1, 2, 3, 4, 5]},
      {"start_utc": "06:00", "end_utc": "10:00", "input_unit_price": 0.3, "cached_input_unit_price": 0.006, "output_unit_price": 1.2, "weekdays": [1, 2, 3, 4, 5]}
    ]'::jsonb
FROM llm_models m
WHERE m.id = p.model_id AND m.model_name = 'deepseek-v4-flash' AND p.is_active;

UPDATE llm_model_pricing p
SET input_unit_price = 0.660000,
    cached_input_unit_price = 0.022000,
    output_unit_price = 1.980000,
    time_slots = '[
      {"start_utc": "01:00", "end_utc": "04:00", "input_unit_price": 1.32, "cached_input_unit_price": 0.044, "output_unit_price": 3.96, "weekdays": [1, 2, 3, 4, 5]},
      {"start_utc": "06:00", "end_utc": "10:00", "input_unit_price": 1.32, "cached_input_unit_price": 0.044, "output_unit_price": 3.96, "weekdays": [1, 2, 3, 4, 5]}
    ]'::jsonb
FROM llm_models m
WHERE m.id = p.model_id AND m.model_name = 'deepseek-v4-pro' AND p.is_active;

-- ============================================================================
-- Audio rates (ADR-300 wave 3) — a speech-to-speech model bills its audio at
-- a rate of its own, per million tokens, next to its text rate. The bundle's
-- temp table carries the three text columns only, so the audio pair is set
-- HERE, on the active row, by absolute values (idempotent). Read on
-- 2026-09-19 from ai.google.dev/gemini-api/docs/pricing: every Gemini live
-- tier bills audio at 3.00 in / 12.00 out. GPT-Live is billed by the minute
-- (per_audio_minute above) and declares no audio pair. Migration
-- f1a3c5e7b9d2 writes the same values; a guard test holds the two equal.
-- Gemini 4 Live (read 2026-12-04, the same pair) by migration d4f7a2c9e1b3,
-- Gemini Live 1 (read 2026-12-17, the same pair) by migration 7f3e2b9c5d14.
-- ============================================================================
UPDATE llm_model_pricing p
SET audio_input_unit_price = 3.000000,
    audio_output_unit_price = 12.000000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gemini-live-1',
    'gemini-4-live',
    'gemini-3.8-live',
    'gemini-3.8-live-extended-thinking',
    'gemini-3.1-flash-live-preview',
    'gemini-2.5-flash-native-audio-preview-09-2025',
    'gemini-2.5-flash-native-audio-preview-12-2025',
    'gemini-2.5-flash-native-audio-latest'
);

-- ============================================================================
-- Image and video input rates (ADR-299 amendment 2026-12-04) — a live model
-- that sees bills the person's camera at a rate of its own, in the row's unit:
-- per million tokens here, per minute shared on a time-billed row (amendment
-- 2026-12-18, the last block). Set HERE, on the active row, by absolute values
-- (idempotent). Read
-- on 2026-12-04 from ai.google.dev/gemini-api/docs/pricing: 1.00 on the 3.8
-- live tier, 3.00 on 2.5 Flash native audio (« audio / video »); the retired
-- 3.1 Flash Live preview is left without. Migration c63f9e1ad2b8 writes the
-- same values; a guard test holds the two equal. Gemini 4 Live (1.00, read the
-- same day on its model page) by migration d4f7a2c9e1b3; Gemini Live 1 (1.00,
-- « image/video at 1 FPS », read 2026-12-17) by migration 7f3e2b9c5d14.
-- ============================================================================
UPDATE llm_model_pricing p
SET video_input_unit_price = 1.000000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gemini-live-1',
    'gemini-4-live',
    'gemini-3.8-live',
    'gemini-3.8-live-extended-thinking'
);
UPDATE llm_model_pricing p
SET video_input_unit_price = 3.000000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gemini-2.5-flash-native-audio-preview-09-2025',
    'gemini-2.5-flash-native-audio-preview-12-2025',
    'gemini-2.5-flash-native-audio-latest'
);
-- The rate follows the tariff's unit (ADR-299 amendment 2026-12-18): on a
-- time-billed row it prices each minute the person shares their camera.
-- GPT-Live-1.2, read 2026-12-18 on the pricing page: « the $0.07 per minute video
-- rate includes $0.05 for audio and $0.02 for video. The extra $0.02 applies only
-- while the caller shares video ». Migration def90e92e5b5 writes the same value.
UPDATE llm_model_pricing p
SET video_input_unit_price = 0.020000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gpt-live-1.2'
);
-- Every live tariff states its camera rate, 0 where the model takes no camera (owner
-- request 2026-12-18: « il faut généraliser ce coût vidéo/image […] quitte à mettre 0
-- pour les modèles qui ne le proposent pas »); the row's ``supports_vision`` agrees with
-- it, since the live camera reads that column (migration d8f3d6a7cb97). GPT-Live-1 and 1.1 take audio and text
-- alone, Fish Audio's Realtime1-Mini audio alone. Gemini Live Duplex 1, read 2026-12-18
-- on the pricing page: « $0.105 per minute […] ($0.09 audio + $0.015 video) ». The
-- OpenAI Realtime API's gpt-realtime-1.5, read the same day: « Image » $5.00 per 1M.
-- Migration d2e10cbe3dd4 writes the same values.
UPDATE llm_model_pricing p
SET video_input_unit_price = 0.000000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gpt-live-1',
    'gpt-live-1.1',
    'realtime-1-mini'
);
UPDATE llm_model_pricing p
SET video_input_unit_price = 0.015000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gemini-live-duplex-1'
);
UPDATE llm_model_pricing p
SET video_input_unit_price = 5.000000
FROM llm_models m
WHERE m.id = p.model_id AND p.is_active AND m.model_name IN (
    'gpt-realtime-1.5'
);

-- ============================================================================
-- Shutdown dates (2026-09-26, re-read 2026-10-17) — what Google's deprecations
-- page announces (ai.google.dev/gemini-api/docs/deprecations), NULL where it
-- lists a model with no shutdown announced. The vendor outranks the registries
-- that copied it: LiteLLM had dated the three Gemini 2.5 chat models
-- 2026-10-20, which Google serves until further notice. Absolute values,
-- idempotent; migration 70fd39bf9e8d writes the 2026-09-26 dates, migration
-- 754351d42c74 the six re-dated since (the speech and live previews on
-- 2026-11-17, gemini-2.5-flash-image moved to 2027-03-15), and a guard test
-- holds them all equal to this block.
-- ============================================================================
UPDATE llm_models m
SET deprecation_date = CAST(v.shutdown AS date)
FROM (VALUES
    ('gemini-3.8-flash', NULL),
    ('gemini-3.8-flash-tts', NULL),
    ('gemini-3.8-flash-lite-tts', NULL),
    ('gemini-3.8-live', NULL),
    ('gemini-3.8-live-extended-thinking', NULL),
    ('gemini-3.7-flash', NULL),
    ('gemini-3.6-flash', NULL),
    ('gemini-3.5-flash', NULL),
    ('gemini-3.5-flash-lite', NULL),
    ('gemini-3.1-flash-lite', '2027-05-07'),
    ('gemini-3.1-flash-lite-preview', '2026-05-25'),
    ('gemini-3.1-flash-tts-preview', '2026-11-17'),
    ('gemini-3.1-flash-live-preview', '2026-11-17'),
    ('gemini-3.1-pro-preview', NULL),
    ('gemini-3-flash-preview', NULL),
    ('gemini-3-pro-preview', '2026-03-09'),
    ('gemini-3-pro-image-preview', '2026-06-25'),
    ('gemini-2.5-pro', NULL),
    ('gemini-2.5-pro-preview-tts', '2026-11-17'),
    ('gemini-2.5-flash', NULL),
    ('gemini-2.5-flash-preview-tts', '2026-11-17'),
    ('gemini-2.5-flash-preview-09-2025', '2026-02-17'),
    ('gemini-2.5-flash-image', '2027-03-15'),
    ('gemini-2.5-flash-image-preview', '2026-01-15'),
    ('gemini-2.5-flash-lite', NULL),
    ('gemini-2.5-flash-lite-preview-09-2025', '2026-03-31'),
    ('gemini-2.5-flash-native-audio-preview-12-2025', '2026-11-17'),
    ('gemini-2.0-flash', '2026-06-01'),
    ('gemini-2.0-flash-001', '2026-06-01'),
    ('gemini-2.0-flash-lite', '2026-06-01'),
    ('gemini-2.0-flash-lite-001', '2026-06-01'),
    ('gemini-2.0-flash-live-001', '2025-12-09'),
    ('gemini-2.0-flash-preview-image-generation', '2025-11-14'),
    ('gemini-embedding-2', NULL),
    ('gemini-embedding-2-preview', '2026-08-10'),
    ('gemini-embedding-001', '2028-05-14'),
    ('text-embedding-004', '2026-01-14'),
    ('embedding-001', '2025-10-30')
) AS v(model_name, shutdown)
WHERE m.model_name = v.model_name
  AND m.deprecation_date IS DISTINCT FROM CAST(v.shutdown AS date);

-- ============================================================================
-- Fish Audio retirement date (ADR-345) — what the vendor's deprecations page
-- announces (read 2026-10-14): s1 retires on 2026-12-31, served and billed as
-- s2.1-pro afterwards. The free model's no-cost window (« through November 30,
-- 2026 », its changelog) is a price, not a retirement, and dates nothing here.
-- Absolute values, idempotent; migration a9326a120b55 writes the same, and
-- guard tests hold both to VENDOR_SHUTDOWNS.
-- ============================================================================
UPDATE llm_models m
SET deprecation_date = CAST(v.shutdown AS date)
FROM (VALUES
    ('s1', '2026-12-31')
) AS v(model_name, shutdown)
WHERE m.model_name = v.model_name
  AND m.deprecation_date IS DISTINCT FROM CAST(v.shutdown AS date);

SET session_replication_role = DEFAULT;
