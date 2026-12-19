-- Image Generation Pricing Seed Data
-- Generated: 2026-08-05 (OpenAI rows: production database extraction)
-- Amended: 2026-09-23 (Qwen Image 3.0 rows, ADR-305)
-- Amended: 2026-09-23 (price audit, migration d5f8b2a6c9e3): gpt-image-2 carried
-- gpt-image-1's nine prices; they are now the output cost table of
-- developers.openai.com/api/docs/guides/image-generation (read 2026-09-23).
-- Amended: 2026-11-06 (production database extraction: gpt-image-2.5-flare and the
-- superseded gpt-image-2 rows; gpt-image-2.6-flare, read in the calculator of
-- developers.openai.com/api/docs/guides/image-generation#calculating-costs: its
-- output tokens at the published $30 per million, the input tokens not counted,
-- like every OpenAI row here. It offers xhigh and max as well: no row, the
-- family publishes low, medium and high).
-- Amended: 2026-11-18 (Gemini Nano Banana 2.1, ADR-305, migration f2b8d4e6a1c9):
-- the image tokens at the published 30 USD per million
-- (ai.google.dev/gemini-api/docs/pricing, Standard tier, no introductory rate) --
-- 1,120 tokens at 1K and 3,780 at 4K measured on the API that day (the size
-- table's 2,520 at 4K is not what the API bills), 1,680 at 2K. Three
-- orientations at each resolution; the family accepts every size of the vendor's
-- table. Its reference images and its thinking are billed as TOKENS, at the
-- model's tariff in llm_pricing_seed.sql, so no reference-image price here.
-- Amended: 2026-12-17 (at the owner's request, the retirements the operator made
-- in production through the admin screen on 2026-12-11, journal
-- `image_pricing_deactivated`): every price of gpt-image-1, gpt-image-1-mini,
-- gpt-image-1.5 and gpt-image-2 is inactive, kept as history -- applying the
-- bundle re-activates none of them.
-- Prices in USD per generated image, plus, for a family that bills them per
-- image, per reference image sent to an edit (cost_per_input_image_usd).
--
-- A row is valid only when its model's family (apps/api/src/domains/
-- image_generation/families.py) accepts its quality and size, and requires or
-- refuses the reference-image price: OpenAI bills an edit's input as tokens
-- (NULL here), Qwen bills each reference image at the output's tier.
--
-- Qwen Image 3.0: Alibaba Model Studio, Germany (Frankfurt) grid, deployment
-- scope Global. The tier follows the OUTPUT area (<= 2,250,000 px is 1K); the
-- 1K sizes are OpenAI's own three, so a stored preference survives a switch.
-- Migration a9d3f1c7e5b2 carries these rows to instances that never replay
-- this bundle; a guard test holds the two equal.

-- Disable triggers for faster bulk insert
SET session_replication_role = replica;

-- Clear existing pricing data and re-seed
DELETE FROM image_generation_pricing;

-- Insert Image Generation Pricing
INSERT INTO image_generation_pricing (
    id,
    provider,
    model,
    quality,
    size,
    cost_per_image_usd,
    cost_per_input_image_usd,
    effective_from,
    is_active,
    created_at,
    updated_at
) VALUES
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'high', '1024x1024', 0.167000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'high', '1024x1536', 0.250000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'high', '1536x1024', 0.250000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'low', '1024x1024', 0.011000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'low', '1024x1536', 0.016000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'low', '1536x1024', 0.016000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'medium', '1024x1024', 0.042000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'medium', '1024x1536', 0.063000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1', 'medium', '1536x1024', 0.063000, NULL, '2026-03-25T17:27:54.776359+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'high', '1024x1024', 0.133000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'high', '1024x1536', 0.200000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'high', '1536x1024', 0.200000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'low', '1024x1024', 0.009000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'low', '1024x1536', 0.013000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'low', '1536x1024', 0.013000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'medium', '1024x1024', 0.034000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'medium', '1024x1536', 0.050000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1.5', 'medium', '1536x1024', 0.050000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'high', '1024x1024', 0.036000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'high', '1024x1536', 0.052000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'high', '1536x1024', 0.052000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'low', '1024x1024', 0.005000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'low', '1024x1536', 0.006000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'low', '1536x1024', 0.006000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'medium', '1024x1024', 0.011000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'medium', '1024x1536', 0.015000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-1-mini', 'medium', '1536x1024', 0.015000, NULL, '2026-03-31T21:51:12.299426+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1024x1024', 0.211000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1024x1536', 0.165000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1536x1024', 0.165000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1024x1024', 0.006000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1024x1536', 0.005000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1536x1024', 0.005000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1024x1024', 0.053000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1024x1536', 0.041000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1536x1024', 0.041000, NULL, '2026-09-23T00:00:00+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1024x1024', 0.011000, NULL, '2026-05-22T19:37:01.124949+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1536x1024', 0.016000, NULL, '2026-05-22T19:37:22.558577+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'low', '1024x1536', 0.016000, NULL, '2026-05-22T19:37:49.572851+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1024x1024', 0.042000, NULL, '2026-05-22T19:38:06.655116+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1536x1024', 0.063000, NULL, '2026-05-22T19:38:28.458306+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'medium', '1024x1536', 0.063000, NULL, '2026-05-22T19:38:44.16244+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1024x1024', 0.167000, NULL, '2026-05-22T19:39:10.243168+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1536x1024', 0.250000, NULL, '2026-05-22T19:39:31.475096+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2', 'high', '1024x1536', 0.250000, NULL, '2026-05-22T19:39:44.877598+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1024x1024', 0.011000, NULL, '2026-09-09T09:02:19.422049+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1536x1024', 0.016000, NULL, '2026-09-09T09:02:40.202587+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1536x1024', 0.016000, NULL, '2026-09-09T09:04:22.42408+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1024x1536', 0.016000, NULL, '2026-09-09T09:04:54.404482+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1024x1024', 0.042000, NULL, '2026-09-09T09:05:12.107744+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1536x1024', 0.063000, NULL, '2026-09-09T09:05:26.669912+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1024x1536', 0.063000, NULL, '2026-09-09T09:05:55.783719+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1024x1024', 0.167000, NULL, '2026-09-09T09:06:09.823222+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1536x1024', 0.250000, NULL, '2026-09-09T09:06:24.51845+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1024x1536', 0.250000, NULL, '2026-09-09T09:06:37.418439+00:00', false, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1024x1024', 0.005880, NULL, '2026-09-14T20:14:06.942981+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1024x1024', 0.013170, NULL, '2026-09-14T20:14:31.802063+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1024x1024', 0.052000, NULL, '2026-09-14T20:15:08.031681+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1024x1536', 0.004740, NULL, '2026-09-14T20:15:38.104886+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1024x1536', 0.010290, NULL, '2026-09-14T20:15:56.850833+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1024x1536', 0.041160, NULL, '2026-09-14T20:16:16.330217+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'low', '1536x1024', 0.004700, NULL, '2026-09-14T20:16:51.619868+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'medium', '1536x1024', 0.010300, NULL, '2026-09-14T20:17:08.713892+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.5-flare', 'high', '1536x1024', 0.041200, NULL, '2026-09-14T20:17:21.029995+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'low', '1024x1024', 0.024690, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'low', '1024x1536', 0.019920, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'low', '1536x1024', 0.019920, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'medium', '1024x1024', 0.043470, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'medium', '1024x1536', 0.033960, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'medium', '1536x1024', 0.033960, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'high', '1024x1024', 0.052680, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'high', '1024x1536', 0.041160, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'openai'::llm_provider_enum, 'gpt-image-2.6-flare', 'high', '1536x1024', 0.041160, NULL, '2026-11-06T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '1024x1024', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '1536x1024', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '1024x1536', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '2048x2048', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '2448x1632', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0', 'standard', '1632x2448', 0.024754, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '1024x1024', 0.034380, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '1536x1024', 0.034380, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '1024x1536', 0.034380, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '2048x2048', 0.068761, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '2448x1632', 0.068761, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'qwen'::llm_provider_enum, 'qwen-image-3.0-pro', 'standard', '1632x2448', 0.068761, 0.002750, '2026-09-23T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '1024x1024', 0.033600, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '1264x848', 0.033600, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '848x1264', 0.033600, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '2048x2048', 0.050400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '2528x1696', 0.050400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '1696x2528', 0.050400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '4096x4096', 0.113400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '5056x3392', 0.113400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW()),
    (gen_random_uuid(), 'gemini'::llm_provider_enum, 'gemini-nano-banana-2.1', 'standard', '3392x5056', 0.113400, NULL, '2026-11-18T00:00:00+00:00', true, NOW(), NOW())
ON CONFLICT (model, quality, size, effective_from) DO NOTHING;

SET session_replication_role = DEFAULT;
