# LLM defaults from production, and a power tier read from the configured model — design

Date: 2026-12-05. Status: approved by the owner in conversation (2026-12-05, 01:46 and 01:49).

## Intent

The owner wants the LLM configuration production runs **now** to be the reference everywhere a
configuration is not chosen by an administrator:

- what the « Réinitialiser » button of Settings › Administration › LLM Configuration restores, and
  what any slot without a row in `llm_config_overrides` runs (`LLM_DEFAULTS`);
- what a first installation starts from (the self-host installer, ADR-215).

He also wants the colour of each card of that screen (the slot's **power tier**: green low, blue
medium, red high) recalibrated from that same representative configuration. The colour stays
declared per slot: it must never change when an administrator points a slot at another model.

## Facts this design rests on (measured 2026-12-05, production read with a read-only session)

- Production: 88 rows in `llm_config_overrides`, latest change 2026-12-05 00:27 UTC; two declared
  slots have no row and run their code default (`jev_news_categories`, `voice_transcription`); one
  row names a slot the code no longer declares (`evaluator`) and is ignored.
- Production runs the code of this tree for `llm_config/constants.py`, `llm_config_helper.py` and
  `llm_agent_config.py` (byte-identical files), so its effective configuration is the tree's
  defaults merged with those rows by `merge_config`.
- Today `LLM_DEFAULTS` (April 2026, mostly OpenAI and Qwen) differs from production on 76 of 89
  slots; `llm_config_seed.sql` (production as of 2026-11-11) on 47.

## Decisions

1. **`LLM_DEFAULTS` is production's effective configuration**, every field of every slot (provider,
   model, temperature, top_p, penalties, max_tokens, timeout, context window, reasoning intent,
   provider_config), re-read from production immediately before it is written. The voices of the
   speech slots are left out (`voice_female` / `voice_male` in `provider_config`): a voice belongs
   to the account that chose it, and a fresh install starts on the defaults its provider ships
   (rule of the 2026-11-11 extraction, `voice/factory.py`). `writing_assist` keeps its
   environment-backed budgets (`llm_defaults_for_slot`). The loops that derived a slot's default
   from a sibling slot (discussion, inbox analysis, Media, contract judge) give way to the slot's
   own values; the registry loops stay.
2. **The installer seeds no LLM row.** `llm_config_seed.sql` stays in the six-file bundle (its
   digest contract unchanged in shape) but inserts nothing: a fresh install runs the code defaults,
   its cards say « Défaut », and « Réinitialiser » restores exactly that configuration. With it:
   the bundle verification drops the `llm_config_overrides` row floor (the referential check stays),
   the guards that read the seed read the defaults instead, and the install contract
   (`install_contract.py`) is re-derived — the core keys stay Anthropic and DeepSeek; OpenAI then
   serves image generation alone, ElevenLabs the transcription, Fish Audio the two voices. ADR-215
   receives an amendment.
3. **The power tier stays declared per slot, recalibrated once from production** (owner's
   correction, 02:16: « le code couleur ne doit pas être variable en fonction du modèle »). Each
   slot's `power_tier` in `LLM_TYPES_REGISTRY` is what the owner's table gives production's
   configuration of 2026-12-05: **low** (green) where production runs Haiku 5.5 with no effort up
   to `medium`; **medium** (blue) where it runs Sonnet 5.5 with no effort or `low`; **high** (red)
   where it runs Sonnet 5.5 from `medium` up, or DeepSeek; **no tier** (no tint) otherwise —
   decisions, voices, images. Result: 34 low, 2 medium, 33 high, 20 without. The `critical` tier
   and the orange tint go (three tiers now); the tints are today's: green `success`, blue
   `primary`, red `destructive`. The API keeps publishing the tier in the slot's static metadata
   (`LLMTypeInfo.power_tier`).
4. **The demonstrator pins its effort.** It points every chat slot at its single model (DeepSeek
   Flash) but inherited the defaults' effort, which would now round `medium` up to `high` on that
   model. A new setting `DEMO_INSTANCE_LLM_REASONING_LEVEL` (empty = inherit) is written by the
   demo provisioning on every row it points at its model; `low` in the two demo templates and the
   two live demo environment files.

## Non-goals

No write to the production or development database (production keeps its 88 rows, now equal to the
defaults, its cards still marked « Modifié »); no deployment; no commit.

## Approaches considered

- Defaults rewritten AND the seed regenerated from production: two copies of one fact, and every
  card of a fresh install marked « Modifié ». Rejected.
- Seed only: « Réinitialiser » would keep restoring April's configuration. Rejected.
- Chosen: the defaults alone carry production's configuration (one place to refresh next time).

## Verification

Backend unit suite (fast gate) and the touched integration-free guards, `lint:backend`,
`lint:docs`; frontend tests of the screen, `tsc` (clean), `lint:frontend`; environment-template
parity guard; the admin screen looked at in a browser when the dev stack allows it.
