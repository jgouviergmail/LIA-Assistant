# Skills Integration Guide

Skills may be [shared as independent recipient-owned copies](PEER_CAPABILITY_TRANSFERS.md).
They install disabled and show sender/time metadata. The explicitly approved
peer trust exception uses authored execution after activation, decided only by
the native trust seam; URL/library/ordinary-plugin imports keep their isolation.

## Overview

LIA implements the [agentskills.io](https://agentskills.io/) open standard for Skills — specialized instructions that extend the assistant's capabilities. Skills are SKILL.md files on disk (YAML frontmatter + markdown body), loaded into an in-memory cache at startup. No database required.

**Feature flag**: `SKILLS_ENABLED=true` (default: `false`)

> **Agent Plugins (ADR-225)**: skills can also arrive as a portable package — the open [agent-plugins.org](https://agent-plugins.org) standard bundles agentskills.io skills and MCP servers into a plugin installed in one step. The plugin pipeline reuses the hardened importer described here, skill by skill, with persisted provenance and a group uninstall — see [PLUGINS_INTEGRATION.md](./PLUGINS_INTEGRATION.md).

## Standard Compliance

| Level | Standard | Conformity |
|-------|----------|------------|
| agentskills.io (30+ products) | name, description, license, compatibility, metadata, allowed-tools, progressive disclosure, scripts/, references/, assets/ | 100% |
| Claude Code extensions | context, $ARGUMENTS, disable-model-invocation, user-invocable, model, agent, hooks, argument-hint | Parse lenient (stored, not implemented) |
| Anthropic API | container, /v1/skills, beta headers, VM execution | N/A (own API) |

Skills from marketplaces (skillsmp.com, GitHub) are **100% compatible** — they follow Level 1.

## Architecture

```
data/skills/
├── system/                    # Admin skills (git-tracked, shipped with app)
│   ├── briefing-quotidien/
│   │   └── SKILL.md
│   ├── redaction-professionnelle/
│   │   └── SKILL.md
│   └── ...
└── users/{user_id}/           # User-imported skills
    └── my-skill/
        ├── SKILL.md
        ├── scripts/           # Optional: executable Python scripts
        ├── references/        # Optional: documentation loaded on demand
        └── assets/            # Optional: templates, icons
```

```
Startup → SkillLoader.scan() → SkillsCache (in-memory)
                                     │
              ┌──────────────────────┼──────────────────────┐
              ▼                      ▼                      ▼
    SkillBypassStrategy     QueryAnalyzer Prompt     Always-loaded
    (deterministic          ({available_skills})     (L2 passive,
     plan_template)                │                  additive)
                                   ▼
                         detected_skill_name
                         in QueryIntelligence
                                   │
                         ┌─────────┴────────┐
                         ▼                  ▼
                    Planner route     Response route
                    (plan.metadata     (query_intelligence
                     → skill_name)     → detected_skill_name)
                         │                  │
                         └────────┬─────────┘
                                  ▼
                     Response Node (unified activation)
                                  │
                    ┌─────────────┼─────────────┐
                    ▼             ▼              ▼
              Has scripts?   Resources only?   Neither?
                    │             │              │
                    ▼             ▼              ▼
                 Runner       Python load     L2 passive
                 (ReAct)      + L2 passive      only
                    │
              activate_skill_tool
              read_skill_resource
              run_skill_script
```

## Progressive Disclosure (3 Tiers)

| Tier | When loaded | Token cost | Content |
|------|------------|------------|---------|
| L1 Catalogue | Session start | ~50-100/skill | name + description + location |
| L2 Instructions | Skill activated | <5000 tokens | SKILL.md body + resources listing |
| L3 Resources | On demand | Variable | scripts/, references/, assets/ |

## SKILL.md Format

### Required Fields

| Field | Description |
|-------|-------------|
| `name` | Max 64 chars, `[a-z0-9-]`, no consecutive hyphens |
| `description` | Max 1024 chars, 3rd person ("Generates..." not "Generate...") |

### Standard Optional Fields

| Field | Description |
|-------|-------------|
| `license` | License name or file |
| `compatibility` | Max 500 chars, environment requirements |
| `metadata` | Key-value map |
| `allowed-tools` | Pre-approved tool list (experimental) |

### LIA Extensions

| Field | Default | Description |
|-------|---------|-------------|
| `category` | null | UI category for organization |
| `priority` | 50 | Sort priority (higher = first) |
| `always_loaded` | false | L2 always injected into response prompt |
| `plan_template` | null | Deterministic plan (bypass LLM planner) |
| `dialogue` | false | Multi-turn dialogue skill (ADR-118) — surfaced as a `/` slash command |
| `outputs` | null | Declared output channels, subset of `[text, frame, image]` (v1.25.16) — shown in the gallery detail sheet; validated tolerantly by the loader (invalid ⇒ warn + null) and strictly by the generator's `validate_skill.py` (`VALID_OUTPUTS` parity is CI-pinned) |

### Example

```yaml
---
name: briefing-quotidien
description: >
  Generates a comprehensive morning briefing combining calendar events,
  priority tasks, and weather forecast. Use when the user asks for a
  daily briefing, morning summary, or "what's on my schedule today".
category: quotidien
priority: 70
plan_template:
  deterministic: true
  steps:
    - step_id: get_events
      agent_name: event_agent
      tool_name: get_events_tool
      parameters: {days_ahead: 1, include_today: true}
      depends_on: []
---

# Briefing Quotidien

## Instructions
1. Retrieve today's and tomorrow's events
2. List priority and overdue tasks
3. Get local weather (today + 3-day trend)
4. Format: Agenda → Tasks → Weather → Notes
```

## Activation Model

### 1. QueryAnalyzer Detection (Unified)

The `QueryAnalyzer` sees the skills catalogue (`{available_skills}`) in its prompt and sets `skill_name` in the analysis output. This works for both planner and response routes — the `response_node` reads `detected_skill_name` from state.

**MCP-domain guard** (`services/analysis/skill_suppression.py`): the LLM fills `skill_name` and `domains` in one output with no coherence guarantee, and the routing decider gives the skill absolute priority. When the **primary** domain is an MCP domain (`mcp_*`), the detection is suppressed at the chokepoint — before routing AND before storage on `QueryIntelligence` — so a diagram request reaches `mcp_excalidraw_task` instead of being hijacked by a semantically-poor skill match. The ADR-118 dialogue exemption is preserved (a conversational answer mid-dialogue keeps its `dialogue: true` skill); every suppression is logged and counted (`skill_detection_suppressed_total{reason}`, drawn on dashboard 19 since 2026-09-20). The guard's collateral was measured that day: the analyzer prompt told the model to ALWAYS fill a functional domain beside a skill, so a board game borrowed the drawing MCP and lost its skill on 3 of 4 turns; the prompt now leaves `primary_domain` null for a skill that touches no functional domain (replayed: 12 of 12 null), and `domains = []` retains the skill.

### 2. Planner Pre-activation (Complementary)

The LLM planner also sees the L1 catalogue and can include `"skill_name": "<name>"` in its JSON output. The `response_node` treats this identically to the QueryAnalyzer-detected skill.

### 3. Unified Activation in Response Node

Both routes converge in the `response_node` which activates the skill based on its nature:

- **Scripts present** → `ReactSubAgentRunner` (same pattern as MCP/browser agents), handed the skill ALREADY ACTIVATED: the node calls `activate_skill` itself and the instructions travel in the task (`<skill_instructions>`), so the runner binds `skills_runner_tools` (`run_skill_script`, `read_skill_resource`, `import_user_skill`) and no activation tool — before 2026-09-20 its first round trip was the activation, and a runner that never got past it answered in prose. A runner that calls NO tool is said (`skill_runner_no_tool_call`) and counted (`skill_runner_outcomes_total{outcome}`, dashboard 19), and the instructions fall back to the passive injection instead of vanishing with the dropped result (production 2026-09-20, 18:00: the tic-tac-toe runner, misled by an earlier text game in the history, produced 315 characters of prose the node discarded in silence). Runs in isolation (no streaming impact). If plan_executor collected data, it is injected in the task. Uses `llm_type="mcp_react_agent"` and `skill_react_agent_prompt`, whose `<Context>` carries `UserLocation` — the position resolved through the `resolve_location()` chokepoint (browser geolocation first, then home address, `"unknown"` otherwise) by `services/skill_location_context.py` — so location-dependent skills receive coordinates instead of improvising. The prompt makes a successful `run_skill_script` FINAL (retry only after an explicit error, once) and the final message VERBATIM.
- **Resources only (no scripts)** → L2 instructions + all reference files loaded in Python and injected in the prompt. No extra LLM call.
- **Neither** → L2 passive injection only.

A synthetic `tool_calls` entry is added to the result `AIMessage` so the streaming service Route 3 detects the activation and shows the frontend badge.

### 4. Resource Loading (L3)

`read_skill_resource(skill_name, path)` reads bundled files (references/, templates, etc.) listed in `<skill_resources>` after L2 activation. Two modes:
- **Skills with scripts**: resources loaded on-demand by the `ReactSubAgentRunner` via the `read_skill_resource` tool.
- **Skills without scripts**: resources loaded directly in Python by the `response_node` and injected in the prompt alongside L2 instructions. No extra LLM call.

### 5. Deterministic Bypass (Optimization)

Skills with `plan_template.deterministic: true` bypass the LLM planner entirely via `SkillBypassStrategy`. Eligibility is resolved by the **semantic identification** produced by `QueryAnalyzer`: when the LLM detects that the user's request aligns with a skill's description, it populates `QueryIntelligence.detected_skill_name`; `SkillBypassStrategy` then loads the template by name and builds the plan directly.

**Matching logic**:
- `can_handle` is a cheap presence check on `intelligence.detected_skill_name`.
- `plan` performs the **user-scoped** lookup via `SkillsCache.get_by_name_for_user(name, user_id)` — user skills override admin skills of the same name, and no other user's skill is ever reachable.
- The resolved skill must have `plan_template.deterministic = true` and be present in `active_skills_ctx` for the current user. Any mismatch falls through to the LLM planner gracefully.

No domain-overlap heuristic is used anywhere: skill identification is purely description-driven. This ensures the same signal carries both deterministic and non-deterministic skills, avoiding false positives on queries that share domains with a skill but not its intent (e.g., *"send the weather by email to my wife and plan us a meeting"* covers {weather, email, event} but is not a briefing).

**Descriptions must be written trigger-first** (2026-07 over-match incident): because identification is purely description-driven, an example-flavored description over-matches adjacent queries — `briefing-quotidien` mentioning *"what's on my schedule today"* captured *"my next N appointments"* (whose D+2 agenda window structurally cannot answer it), and a trailing *"Do NOT use for…"* clause proved insufficient for the classifier. Write the strict positive trigger condition FIRST (*"Trigger ONLY when the user explicitly asks for a briefing or a WHOLE-day overview"*), then explicitly exclude the adjacent single-category intents with the instruction to leave `skill_name` null. For a guaranteed opt-out from LLM selection, `disable_model_invocation: true` removes the skill from the analyzer catalogue entirely.

**Scope-aware step filtering**: after lookup, the bypass filters out template steps whose tools require OAuth scopes the user hasn't granted. This allows graceful partial execution (e.g., a briefing without email for users who haven't connected Gmail). The `depends_on` references to removed steps are automatically cleaned up.

**Example**: *"Je veux mon briefing quotidien"* → QueryAnalyzer reads the `briefing-quotidien` description and sets `detected_skill_name="briefing-quotidien"` → `SkillBypassStrategy.plan` loads the template for the user → deterministic plan with all 5 steps (or fewer if OAuth scopes are missing).

**A system template is checked against what runs** (`tests/unit/domains/skills/test_system_skill_templates_guard.py`): every step of every deterministic system template names a tool the catalogue holds (every feature flag on), under that tool's own agent, with parameters the registered tool accepts — its argument schema, which takes some the planner is never shown (`days_ahead`) — and a step type a template can run. A typo would otherwise fail at RUN time, for every account the skill is detected for; the guard is proven on a failing fixture.

**Detection is measured, not assumed** (`task skills:detection:measure`, `apps/api/scripts/skills/measure_skill_detection.py`): requests in a person's own words — triggers of the skills under test, and neighbours one domain away that a loose description would take — go through the production `analyze_query` with the checkout's system skills in its list, on the families named by `--models`. A hijack (a neighbour taken by a skill under test) is read first, a miss second; a failed analysis is an error, never « no skill ». Measured on 2026-11-13 for `revue-hebdomadaire` and `tri-boite-reception` (22 requests, three families): no hijack in 72 neighbour asks over two runs; every trigger found by two families, and 20 of 22 requests right on the third, whose two misses fall back to the ordinary planner. The first wording missed five triggers on that family; naming the missed phrasings in the trigger sentence brought it to two, with no hijack appearing. Cost of the measurement: 0.15 EUR.

**Managing an installed skill is the settings', writing one is the generator's** (ADR-327, amendment 2026-12-25): the analyzer reads the `setting` domain's description beside the skills' own, so that description says what the application's operations do to a skill — install one that is ready, enable, disable, delete, list (`agents/registry/program_domain_configs.py`) — and `skill-generator` says that writing or changing one touches no functional domain. Before it, « install the skill you just proposed » was read as the generator's. The `setting` description also says that such a request leaves `skill_name` null even when it names a skill: a skill named beside the settings is run when it carries its own plan, so « switch off the briefing » would play it. The two texts and the operations that serve them are held by `tests/unit/domains/skills/test_skill_management_routing.py`; how a model reads them is measured by `task skills:detection:measure -- --only setting`, which counts the domain missed where it is wanted and leaked beside a skill. An instance whose analyzer runs on another configuration plays it before relying on it.

**Weekly review and inbox triage** (system skills, lot 13): `revue-hebdomadaire` reads the tasks completed and still open, the tracked commitments (`get_lia_open_loops_tool`), the next seven days of the calendar and the pending reminders, and answers done / still open / the week ahead / to decide; `tri-boite-reception` reads the unread inbox once (`in:inbox is:unread`, `detail=summary`, the page size the operator's setting) and sorts it into to answer / to read / for information / promotions, `reply_state` keeping an answered message out of « to answer » — it never replies, archives or deletes. A part whose step did not run (a capability off, no account connected) is left out, never shown as empty. The studio's ready-made routines ask for both in words ([SCHEDULED_ACTIONS.md](SCHEDULED_ACTIONS.md)).

### 6. Early Detection Guard

The planner has an "early insufficient content detection" feature that short-circuits LLM planning when required parameters are missing (e.g., *"send an email"* without subject/body). This must be skipped whenever the user's request has been identified as a skill invocation — otherwise the skill's template or instructions would be replaced by a clarification prompt.

**Solution**: `_has_potential_skill_match()` in `planner_node_v3.py` returns `True` whenever `intelligence.detected_skill_name` is set, regardless of whether the skill is deterministic. Downstream, `SkillBypassStrategy` handles deterministic skills and the LLM planner handles the rest.

### 7. Script-only skills cumulate with the native plan (ADR-160)

A **script-only** skill — scripts, no `deterministic` `plan_template` — used to
emit an **empty plan**, short-circuiting the LLM planner so the
`ReactSubAgentRunner` could execute the script without the "spurious" domain
tool calls a planner derives from `primary_domain`.

That trade cost the user the feature they asked for. Production 2026-07-27: an
image request matched `skill-generator`, the empty plan dropped `generate_image`
— already selected by the router with a **semantic score of 1.0** — and the
sub-agent was left with the four skill tools alone. No image, four attempts out
of six.

Since ADR-160, the strategy yields to the LLM planner instead
(`skill_bypass_yielded_for_native_plan`). The skill is **not** lost: step 3 of
`response_node` activates `query_intelligence.detected_skill_name`
independently of the plan, so the native steps AND the skill both run. Set
`SKILL_SCRIPT_ONLY_CUMULATES_NATIVE_PLAN=false` to restore the historical
empty-plan bypass.

Deterministic skills are unaffected — their template already declares its steps.

### 8. Detection hygiene (ADR-160)

`effective_skill_name` filters the analyzer's `skill_name` before it reaches the
router, which grants it absolute priority:

1. **Sentinel text** — the prompt says "leave it null" in prose and the
   structured output is not strict, so the model writes the string `null`
   (truthy). Normalised away at the parsing boundary by a `field_validator` on
   `QueryAnalysisOutput`.
2. **Existence** — the name must resolve through
   `SkillsCache.get_by_name_for_user`. Fail-open when the cache is not loaded.
3. **MCP-domain coherence** — the original guard (2026-07-21).

Kept detections are counted by `skill_detection_retained_total{skill_name,
primary_domain}`, the counterpart of `skill_detection_suppressed_total{reason}`.

### 9. A skill's description is what the analyzer reads (2026-09-20)

The analyzer detects a skill by its SKILL.md description alone. `interactive-map`
described « a given location (city, landmark, address) » and « show me where I
am » reached the skill on 1 of 8 replays; naming the user's own position in
the description took it to 8 of 8, with the `place` domain kept. A skill that
serves a request its description does not name is a skill the analyzer cannot
see — the runner's `UserLocation` context existed for exactly that request.

## Backend Files

| File | Purpose |
|------|---------|
| `domains/skills/__init__.py` | Module init |
| `domains/skills/loader.py` | Parse SKILL.md, scan directories |
| `domains/skills/cache.py` | SkillsCache singleton |
| `domains/skills/injection.py` | L1 catalogue builder |
| `domains/skills/activation.py` | L2 structured wrapping |
| `domains/skills/executor.py` | Script subprocess executor |
| `domains/skills/tools.py` | LangChain tools (activate_skill, run_skill_script, read_skill_resource) |
| `domains/skills/command_tool.py` | `run_skill_command`: a skill's own shell command, in a copy of its folder — offline unless it declares `hosts` ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md) lots 2-3) |
| `domains/skills/command_network.py` | A command's network run through ADR-298's proxy: the decision, the act, the runner's network line (lot 3) |
| `domains/skills/command_bundle.py` | The tar a command receives (skill + turn files) and the bounded reading of the tar it hands back |
| `domains/skills/command_sandbox.py` | The `docker run` line, the constant bootstrap, the bounded reader |
| `domains/skills/command_outputs.py` | What a command wrote under `out/` becomes the person's generated files |
| `domains/skills/sandbox_toolbox.py` | What the sandbox image holds — commands, libraries, absences — declared once |
| `domains/skills/sandbox_env.py` | The environment LIA itself sets in a sandbox run: the names no key may take |
| `domains/skills/keys.py`, `keys_service.py`, `keys_repository.py`, `keys_schemas.py` | The keys a person keeps for a skill or a plugin: what makes one acceptable, the screen's reads and writes, what a run carries ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md) amendment 2026-12-04) |
| `domains/skills/keys_router.py`, `domains/plugins/keys_router.py` | The keys' routes, for a skill and for a plugin |
| `domains/skills/catalogue_manifests.py` | Tool manifests |
| `domains/skills/router.py` | API endpoints (list, import, delete, toggle, reload) |
| `domains/skills/usage.py` | A skill's use: one atomic count per run, the dormancy verdict, the ONE door the answer to the switch-off proposal goes through (lot 14) |
| `domains/skills/previous_version.py` | The ONE previous version a replacement keeps (the person's own words only), settled after every commit (lot 14) |
| `domains/skills/restore.py` | Restoring that version through the import pipeline, itself reversible (lot 14) |
| `domains/skills/lifecycle_router.py` | `POST /skills/dormant-decision`, `POST /skills/{name}/restore-previous` (lot 14) |
| `domains/agents/application/skill_restore.py` | The same restoration proposed by the assistant (`restore_lia_skill_previous_version_tool`, ADR-339 exact confirmation): the proposal seals the skill and a digest of every file of the version put aside, compared again under the account's file lock and the owner's row lock before `restore_previous` runs (2026-11-14) |
| `domains/skills/proposals.py`, `proposal_service.py`, `proposal_attempt.py`, `proposal_router.py` | A skill written in the chat: the proposal kept for a day, the ONE door that installs it (`proposal_service.install`), the attempt that settles it, the card's routes ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)) |
| `domains/agents/application/skill_proposal_read.py`, `skill_proposal_install.py` | The same install where no card is drawn: the assistant reads the pending proposals (`get_lia_skill_proposals_tool`) and prepares the install of one for the person's confirmation (`install_lia_skill_proposal_tool`), bound to the package's fingerprint (amendment 2026-12-24) |
| `domains/skills/trust.py` | What a third-party skill may do: `is_third_party`, the isolated runner's scope ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)) |
| `domains/skill_library/` | The skill library: portal search, GitHub origin, install and update ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)) |
| `core/config/skills.py` | SkillsSettings |
| `core/config/skill_library.py` | SkillLibrarySettings |

## Frontend Files

| File | Purpose |
|------|---------|
| `hooks/useSkills.ts` | API hook (list, import, delete, reload, toggle, download, translateDescription, updateDescription, deleteAdmin, restorePreviousSkill, settleDormant) |
| `components/settings/SkillsSettings.tsx` | User skills (Features tab) — list, import, delete, toggle, download, the switch-off proposal, the restoration |
| `components/settings/DormantSkillsNotice.tsx`, `SkillRestoreDialog.tsx`, `lib/skill-life.ts` | The proposal to switch off unused skills, the confirmation of a restoration, the usage line (lot 14) |
| `components/settings/AdminSkillsSection.tsx` | Admin skills (Administration tab) — list, import, reload, translate, edit description, download, delete |
| `components/settings/SkillGuideModal.tsx` | User guide modal (SKILL.md format, plan_template reference) |
| `components/settings/skill-library/` | « Find skills »: search, GitHub address, preview, install, installed skills and their updates |
| `hooks/useSkillLibrary.ts`, `lib/skill-library/` | The library's API calls, its dialog state machine and its refusal sentences |
| `components/settings/skill-keys/SkillKeysPanel.tsx`, `hooks/useSkillKeys.ts`, `lib/skill-keys.ts` | The keys of a skill (its detail sheet) and of a plugin (a row action): the list, the form, the server's refusals |

## API Endpoints

### User Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/skills` | User | List skills (admin + user, override semantics) |
| POST | `/skills/import` | User | Import SKILL.md or .zip (user scope) |
| POST | `/skills/import-from-url` | User | Install from an https URL (v1.25.16) — SSRF-validated fetch feeding the same hardened pipeline |
| GET | `/skills/{name}/preview` | User | Gallery preview image — serves ONLY `assets/preview.png` (name-pattern traversal guard, 2 MiB cap, 404 for admin-disabled system skills) |
| DELETE | `/skills/{name}` | User | Delete user skill |
| PATCH | `/skills/{name}/toggle` | User | Toggle skill on/off for current user |
| GET | `/skills/{name}/download` | User | Download skill as .zip (own or admin skills) |
| POST | `/skills/dormant-decision` | User | Answer the unused-skill proposal: `{skill_ids, decision: switch_off \| keep}`; only the listed skills still dormant are settled (lot 14) |
| POST | `/skills/{name}/restore-previous` | User | Put back the version the last replacement of the person's own skill replaced; 404 when none was kept (lot 14) |

### Skill library endpoints ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md))

Under both the `skills` and the `skill_library` capability switches, rate limited per
account, holding no request session while they wait on the network.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/skill-library/search?q=` | The portal's answer, with `installed` and `supported` per skill |
| GET | `/skill-library/preview` | A skill read at the commit its ref points at now (`repository` + `skill_id`, or `address`, with an optional `path`), or the folders to choose from |
| POST | `/skill-library/install` | Install the folder at the commit the preview read |
| GET | `/skill-library/installed` | The library skills with `update`: `current`, `available`, `unknown` |
| GET | `/skill-library/installed/{skill_id}/update` | The next version and the files it changes |
| POST | `/skill-library/installed/{skill_id}/update` | Install that version |

Removing a library skill is `DELETE /skills/{name}`; its provenance row cascades.

### Skill keys endpoints ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md) amendment 2026-12-04)

The same three routes for a skill (`/skills/{skill_id}/keys`) and for a plugin
(`/plugins/{plugin_id}/keys`), both mounted with the skills. The skills' capability switch
stands on the `PUT` alone: a key already stored is always read and deleted.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/skills/{skill_id}/keys` | The keys — never their values — with the bounds a writer is held to and whether a command reaches the network now |
| PUT | `/skills/{skill_id}/keys/{name}` | Keep a key under that variable name (`{value, host, header_name}`): a new one within the cap, or a replacement. A refusal is a structured 422, `skill_key_<field>_<reason>` |
| DELETE | `/skills/{skill_id}/keys/{name}` | Forget it; 404 when the scope keeps none |

### Admin Endpoints (Superuser only)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/skills/admin/import` | Superuser | Import SKILL.md or .zip (admin scope) |
| GET | `/skills/admin/{name}/download` | Superuser | Download admin skill as .zip |
| DELETE | `/skills/admin/{name}` | Superuser | Delete admin (system) skill |
| PATCH | `/skills/admin/{name}/description` | Superuser | Update description + auto-translate to all 6 languages |
| POST | `/skills/admin/{name}/translate-description` | Superuser | Re-translate existing description to all 6 languages |
| POST | `/skills/reload` | Superuser | Force reload all skills from disk |

### Description Update Flow

When `PATCH /skills/admin/{name}/description` is called with `{ description, source_language }`:

1. LLM translates the description to all 6 languages (fr, en, es, de, it, zh) in a single call
2. The `en` translation is written back to `SKILL.md` (YAML frontmatter update)
3. All 6 translations are saved to `translations.json` in the skill directory
4. `SkillsCache.invalidate_and_reload()` reloads from disk and publishes cross-worker invalidation via Redis Pub/Sub (ADR-063)

The translation uses the existing `skill_description_translation_prompt.txt` which accepts any source language and produces all 6 outputs simultaneously.

### Download Format

Downloaded files are `.zip` archives:
- If the skill has only `SKILL.md` → single-file zip
- If the skill has `scripts/`, `references/`, `assets/` subdirectories → full directory zip
- Frontend uses the `fetch` + blob URL trick with credentials for authenticated download

## Install from URL (v1.25.16)

`POST /skills/import-from-url {url}` downloads a `SKILL.md` or `.zip` from a
user-supplied address and hands the raw bytes to the **untouched**
`SkillImportService.import_upload` (S1 traversal / S2 cross-scope 409 /
S3 zip-bomb / S4 validation all apply verbatim). Hardening layers, in order:

1. **https-only** pre-check (no http→https upgrade for code imports);
2. the reused SSRF validator (`agents/web_fetch/url_validator.validate_url`):
   hostname blacklist, DNS resolution, blocked ranges (RFC 1918, loopback,
   link-local/metadata, CGNAT, ULA, IPv4-mapped IPv6);
3. `follow_redirects=False` — a 3xx answer is a refusal, not a hop;
4. streamed read bounded by `SKILLS_URL_IMPORT_MAX_BYTES` (aborts mid-transfer)
   under a **TOTAL** transfer deadline (`asyncio.timeout` — httpx timeouts are
   per-phase and would never trip on a dripping server);
5. content sniffing (zip magic / markdown frontmatter) before the pipeline;
6. a per-user Redis sliding-window rate limit (failed imports consume no skill
   quota, hence the dedicated window; fail-open on Redis outage, like auth).

Error `detail` prefixes are a stable frontend contract (`url_not_https`,
`url_blocked`, `url_fetch_failed`, `url_too_large`, `url_not_skill_content`)
mapped to localized toasts. Outcomes are counted in
`skill_url_imports_total{outcome}` (ok | blocked | too_large | fetch_failed |
invalid_content | pipeline_rejected). The request connects to the address
the validator resolved (`pinned_stream`, [ADR-326](../architecture/ADR-326-Linear-Flatteners-And-Pinned-Fetches.md)):
the name travels in `Host` and the SNI, so a DNS answer that changes between
the check and the connection (rebinding) reaches nothing.

## Third-party skills ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md))

`skills.provenance` records how a skill's content arrived: `system`, `authored` (an upload,
the chat), `url`, `plugin`, `library`. The last three are **third-party**, decided once per
request (`third_party_skills_ctx`, bound beside the active set; unbound, every user skill is
third-party). A third-party skill:

- is marked in both catalogues, with a line saying its description is a label, and its
  priority is ignored; it never runs a `plan_template` and is never `always_loaded`;
- runs only in the isolated runner (scripts or not), which binds its own `run_skill_script`
  and `read_skill_resource` — scoped to that skill by `isolated_skill_ctx` — and nothing else;
- answers through `markdown_literal.untrusted_markdown`: no image, no raw HTML, no invisible
  reference definition or tag character;
- reaches the main loop and the pipeline as external content (`activate_skill_tool` runs the
  isolated runner on a `request` instead of handing its instructions over);
- draws no frame and only `data:` images (`output_builder.restrict_third_party_output`);
- when managed (`plugin`, `library`) is updated from its source, never edited by the chat.

## Skill library ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md))

The portal (skills.sh) indexes, the GitHub repository serves. A preview resolves the ref to a
commit; install and update send that commit back. The listing is read at the commit (refused
when truncated), the folder located by name then by manifest name, its size checked against
the package bounds before any download, every file verified against its blob SHA, links and
submodules skipped. The files go through `SkillImportService.import_directory` with the
`library` provenance, and `skill_library_sources` (repository, ref, folder, commit, folder
tree SHA) is written in the same transaction. A different tree SHA at the ref's head is an
update. Audits are read under every name the skill may carry and refuse the install at and
above `SKILL_LIBRARY_AUDIT_BLOCK_LEVEL`. Every request is validated at every hop (ADR-326);
an optional `SKILL_LIBRARY_GITHUB_TOKEN` reaches `api.github.com` alone. Refusals are stable
`detail.code`s (`skill_library_*`), counted in `skill_library_operations_total`.

## Configuration

```env
# URL import (v1.25.16)
SKILLS_URL_IMPORT_ENABLED=true
SKILLS_URL_IMPORT_MAX_BYTES=5242880
SKILLS_URL_IMPORT_TIMEOUT_SECONDS=15
SKILLS_URL_IMPORT_RATE_MAX_CALLS=10
SKILLS_URL_IMPORT_RATE_WINDOW_SECONDS=3600

# Skill library (ADR-327) — see .env.example for every bound
SKILL_LIBRARY_ENABLED=true
SKILL_LIBRARY_PORTAL_URL=https://skills.sh
SKILL_LIBRARY_AUDIT_URL=https://add-skill.vercel.sh/audit
SKILL_LIBRARY_AUDIT_BLOCK_LEVEL=high
SKILL_LIBRARY_GITHUB_TOKEN=

# Feature flag
SKILLS_ENABLED=false

# Paths
SKILLS_SYSTEM_PATH=data/skills/system
SKILLS_USERS_PATH=data/skills/users

# Limits
SKILLS_MAX_PER_USER=20
SKILLS_DORMANT_AFTER_DAYS=60   # lot 14: unused this long (7-365) → the settings propose switching it off

# Import hardening (ADR-118)
SKILLS_CHAT_IMPORT_ENABLED=true
SKILLS_ZIP_MAX_DECOMPRESSED_KB=2048
SKILLS_ZIP_MAX_FILES=64

# Script execution
SKILLS_SCRIPTS_ENABLED=false
SKILLS_SCRIPT_TIMEOUT_SECONDS=30
SKILLS_SCRIPT_MAX_OUTPUT_KB=50
SKILLS_SCRIPT_MAX_INPUT_KB=100

# Skill commands (ADR-327 lot 2) — see .env.example for every bound
SKILL_COMMAND_TIMEOUT_SECONDS=60
SKILL_COMMAND_MAX_INPUT_MB=50
SKILL_COMMAND_MAX_OUTPUT_FILES=10
SKILL_COMMAND_NETWORK_ENABLED=true   # lot 3: `hosts` through the egress proxy (needs PYTHON_SANDBOX_EGRESS_ENABLED)
SKILL_COMMAND_RATE_LIMIT_CALLS=12    # commands one account may run per window (read at every call)
SKILL_COMMAND_RATE_LIMIT_WINDOW_SECONDS=60

# Skill keys (ADR-327 amendment 2026-12-04)
SKILL_KEYS_MAX_PER_SCOPE=10          # keys one skill or one plugin may keep per account; 0 keeps none
SKILL_KEY_VALUE_MAX_CHARS=4096       # the longest key
```

## Import Pipeline (ADR-118)

Every skill import — user upload, admin upload, or chat-driven — goes through
the single hardened pipeline in `src/domains/skills/import_service.py`
(`SkillImportService`). Stages:

1. **Stage** into a temp directory: bare `SKILL.md` write, bounded zip
   extraction (decompressed-size cap `SKILLS_ZIP_MAX_DECOMPRESSED_KB`,
   member-count cap `SKILLS_ZIP_MAX_FILES`, per-member zip-slip check, only
   the SKILL.md subtree extracted), or text-file map (chat path — text
   extensions only).
2. **Validate**: strict agentskills.io name contract
   (`^[a-z0-9][a-z0-9-]*[a-z0-9]$`, ≤64 chars, no consecutive hyphens, no
   `claude`/`anthropic` prefix) enforced BEFORE any write into the live tree
   (path-traversal guard), then full `parse_skill_file` content validation.
3. **Conflict + quota** (user imports): rejects names owned by a system skill
   or another user (409, existence not disclosed); re-importing one's own
   skill upserts; `SKILLS_MAX_PER_USER` enforced.
4. **Commit**: atomic swap staging → live tree, DB registration
   (`create_skill_for_import`), `SkillsCache.invalidate_and_reload()`
   (cross-worker, ADR-063).

### Chat-driven proposal (`import_user_skill` tool, ADR-327)

The skill-generator never installs anything: it calls
`import_user_skill(files={path: content, ...})` (in `skills_tools`, so it is
available inside the skill ReAct runner), which **proposes** the package. The
person installs it: from the card under the answer, or — where no card is
drawn — by asking for it and confirming (« Installing a proposal where no card
is drawn », below). Their word is the one way a skill the model wrote enters
their skills, whatever the model read before writing it.

- `SkillImportService.validate_files` runs every check the import runs (paths,
  sizes, manifest, package integrity, a system skill's name, a managed skill,
  the quota) and writes nothing, so a card never offers an install that cannot
  happen. Failures return structured errors the LLM uses to fix the files and
  retry once; after two it falls back to the code-block delivery protocol.
- The proposal (`skills/proposals.py`) keeps the files for
  `SKILL_PROPOSAL_TTL_SECONDS` in Redis, under the conversation family (a
  reset forgets it with its card); an account keeps
  `SKILL_PROPOSALS_MAX_PER_USER` live ones, the oldest making room — one
  atomic Lua script, proven on a real Redis. A replacement records a
  fingerprint of the installed text files and what it adds, changes and
  removes.
- One version of a skill waits per discussion (amendment 2026-12-25): a newer
  one takes the place of the version of that name still PENDING there, in the
  same script and before the cap is applied; an install under way, one whose
  outcome is unknown and one already installed are left as they are. An answer
  that proposed a skill twice shows its last card alone, streamed and archived
  alike. `skill_proposed` logs the two losses apart (`superseded`, `evicted`).
- The card reads `GET /skill-proposals/{id}` (its status after a reload, the
  files' contents while pending) and installs through
  `POST /skill-proposals/{id}/install` (`skills/proposal_service.install`):
  one install in flight per proposal (an owner-token claim), refused as
  `skill_proposal_stale` when the skill it replaces changed since the card
  described it, idempotent (a second click answers « installed »). The install
  is an ACTION of the person's (`shared/action_sink`, capability
  `skill_proposal_install`), claimed after every refusal. Every refusal is a
  stable `detail.code` with a sentence in six languages (pinned both ways);
  `skill_proposals_total{operation,outcome}` counts the three operations
  (dashboard 19) — an install asked in the chat is counted as an install.
- The tool's policy is `draft` — the card IS the confirmation — so an
  unattended run (a routine) is refused rather than leaving a card nobody
  asked for, and so is a run nobody reads in a conversation (a ticket, whose
  rows stay out of the chat). On a surface that draws no card — a messaging
  channel, a person's device, an e-mail to LIA's mailbox — the tool proposes
  all the same: its message names neither a card nor a button, and tells the
  model that nothing is installed until the person asks, which takes their
  confirmation. Its result names the proposal in its data (`proposal_id`,
  `skill_name`, `replaces`, `file_count`), declared in the catalogue. Gated by
  `SKILLS_CHAT_IMPORT_ENABLED` (the proposal and the install alike), the tool
  rate-limited 10/min/user, the card's routes by `SKILL_PROPOSAL_RATE_LIMIT_*`.

#### Installing a proposal where no card is drawn (amendment 2026-12-24)

The card's button was the one way in, and a person who talks to LIA on
Telegram, from a device linked by a key or by e-mail could not take it. Two
application operations close it, on the pattern of the other skill operations
(`skill_library.*`, `skill_settings.*`); the install itself stays
`proposal_service.install`.

| Operation | Tool | What it does |
|---|---|---|
| `skill_proposal.read` | `get_lia_skill_proposals_tool` | The account's pending proposals, newest first, paged with their exact total: id, name, description, dates, each file by path and size, whether it replaces one of the person's skills. Never a file's text; a cache that does not answer is `DEPENDENCY_ERROR`, never an empty list. |
| `skill_proposal.install` | `install_lia_skill_proposal_tool` | Prepares the install of ONE proposal for the person's confirmation, then runs it through the proposal's own door. |

- **The confirmation's card** (`application/cards/views_skills.py`) states what
  the proposal's own card states — the skill, its description, its files with
  their sizes, what a replacement adds, changes and removes — and where the
  files are read: on the proposal's card, in the application's chat (every
  turn archives its queued cards, whatever surface answered it).
- **The approval is bound to the package.** The sealed intent carries
  `package_fingerprint` of the proposal's files (never shown to the person nor
  to the editor), and the door is handed a `proposal_service.CommandApproval`:
  the package, checked under the proposal's claim; how long the approval holds,
  checked again before the files are swapped in and before the commit; the
  hook that says « committed ».
- **One install, one row.** The effect gate claims every confirmed application
  action, so the door files its own row (`skill_proposal_install`) for the
  card's click alone: an install asked in the chat is the command's row
  (`effects.labels.app.install_lia_skill_proposal`).
- **Twice is once.** The button and a confirmation elsewhere meet under the
  proposal's claim; the second answers a success that ran nothing, and its
  result card says « already installed ».

What a refusal of the door reads as on the command's card
(`skill_proposal_install.PROPOSAL_COMMAND_CODES`; the model also reads the
door's own code):

| The door says | The command says |
|---|---|
| `skill_proposal_not_found` (expired, replaced by newer ones, or another account's) | `NOT_FOUND_OR_UNAUTHORIZED` |
| `skill_proposal_stale` (another package, or the replaced skill changed) | `STALE_STATE` |
| `skill_proposal_busy` | `BUSY` |
| `skill_proposal_disabled` | `CAPABILITY_DISABLED` |
| `skill_proposal_name_taken`, `skill_proposal_quota_reached`, `skill_proposal_invalid` | `CONSTRAINT_VIOLATION` |
| `skill_proposal_unavailable` | `DEPENDENCY_ERROR` |
| `skill_proposal_completion_unknown` (in flight, or an outcome never learnt: never replayed) | `COMPLETION_UNKNOWN` |

A proposal already installed is refused when the confirmation is PREPARED
(`STALE_STATE`, the model told why); once a confirmation waits, the button
running first makes it a success that changed nothing.

Failure atomicity: the previous version of a re-imported skill is parked in
the staging temp directory during the swap and restored if the DB
registration or commit fails — a failed import can neither destroy an
existing skill nor leave disk and DB diverging. A lost registration race
(concurrent import winning the name between check and flush) rolls the disk
back and answers the same 409 as the up-front conflict check.

### Editing an existing skill (ADR-165)

The same tool updates a skill: pass the **same name** with the complete
regenerated package. A skill is never patched — the manifest, the scripts and
the references must stay consistent with each other, so the assistant reads the
current package, applies the request on top, and rewrites all of it.

Four mechanisms make that safe:

| Mechanism | Why |
|---|---|
| `read_skill_resource` also serves `SKILL.md` and `translations.json` | Activation strips the frontmatter; without this the assistant cannot see `description`, `category`, `priority`, `plan_template`, `outputs` and would silently drop them. Both files stay out of `all_resources`, so no activation prompt changes. |
| The proposal's card is the confirmation (ADR-327) | The card lists what the replacement adds, changes and removes, and its click installs — where no card is drawn, a confirmed command that lists the same (above). It replaced a two-call token the model echoed back — the person's agreement was the model's word. HITL is unavailable here — a skill with `scripts/` runs in an isolated ReAct sub-agent whose drafts never reach the main graph — and a card works wherever the answer is shown. The install refuses a version the card never described (`skill_proposal_stale`). |
| Server-side carry-over of untransportable files | Chat accepts text only, so `assets/preview.png` (14/14 system skills ship one) could never be resent. Copied back from the parked previous version. Chat path only; a zip upload stays a strict full replacement. |
| Blocking package integrity | `outputs: [frame\|image]` with no `scripts/`, or a resource declared under `## Ressources disponibles` and not shipped, is rejected. The generator only ever validated the manifest *text*, never the real package. |

Three refusals, by design: **system** skills (no fork offered), another user's
skill (undifferentiated, its existence is not disclosed), and a skill the user
has **disabled** — it is absent from the injected catalogue, but
`SkillsCache.get_by_name_for_user` does not filter on activity, so naming it
explicitly would otherwise edit something the user believes is off.

The card is the safeguard before the click, which is why it enumerates the
files that disappear instead of announcing a vague modification. After the
click, **one way back** exists (lot 14, see « A skill's life » below): the
version a replacement put aside stays restorable until the next replacement.
There is still no version *history* — one step, never a list.

### A skill's life: its use, the switch-off proposal, the way back (lot 14)

**Use.** A run uses a skill when the response node activates the one it settled
on, or when the ReAct loop activates one itself (`activate_skill_tool`); a skill
injected passively (`always_loaded`) is no use. A run reports a skill once at the
source — the loop's first activation, or the response node when the loop did not
activate it (`react_activated_skills`) — to ONE door
(`skills/usage.py::record_skill_use`): a single `UPDATE` on the person's
`user_skill_states` row, `use_count + 1` only when `last_used_run_id IS DISTINCT
FROM` the run (the second net), off the turn's path on a short session of its
own. Counting began with the migration (`usage_counted_since`): a count is
always stated « since » that day, and a skill used every day before it never
reads as unused.

**The switch-off proposal.** A skill left on and unused still enters the
analyzer's list on every message. `is_dormant` is ONE rule: on, observable (not
`always_loaded`, whose use cannot be seen), and nothing used or kept it during
`SKILLS_DORMANT_AFTER_DAYS` (default 60) of counting. The settings name those
skills above the folds and ask: **switch them off**, or **keep them** — keeping
stamps `dormancy_kept_at` and the proposal waits a whole period again, on every
device. Both answers go through `settle_dormant` (`POST
/skills/dormant-decision`), which takes the verdict again on the state locked
for the write and touches only the skills the screen showed. The assistant reads
the same facts (`get_lia_skills_tool`: `use_count`, `counted_since`,
`last_used_at`, `dormant`, `previous_version_at`) and can switch a skill off
through its confirmed settings update; those facts stay outside the identity a
confirmation seals, so a use between a draft and its click never reads as a
changed skill.

**The way back.** After every committed replacement of a person's skill, the
version the swap parked moves to `<users>/<owner>/.lia-previous/<name>/`
(`settle_previous`, inside the import's account fence and owner lock), replacing
the older one — only when both the replaced and the replacing version are the
person's own words (`authored`, an upload or a chat edit). A third party's bytes
(an address, a library, a plugin, a peer) are never restored as the person's
own: that would launder ADR-327's trust decision, and a managed skill changes
through its channel only. Every other replacement empties the slot, so a
previous version never outlives the incarnation it belongs to; deleting the
skill removes it, deleting the account removes the tree. The disk is the record:
the listing reads the slots (`previous_version_at`, the slot's time — when the
version was replaced). `POST /skills/{name}/restore-previous` puts it back
through `import_directory`, every check included, and the version it puts aside
becomes the previous one: a restoration can be undone in turn. The restoration
name passes the same `validate_skill_name` contract as an import before any
account lookup or filesystem access; malformed names never reach the previous
version path. The source is then resolved against that account's previous-version
scope, with a directory boundary that also refuses similarly named siblings.
The importer receives only this checked canonical path. The archive's bounded
resource walk refuses symbolic links, junctions and nonregular resources before
the manifest is read. Admission runs under the account's transaction lock;
cancellation waits for its read worker before closing the durable file-write record.
An operator's link at the configured root remains supported. A disk failure
after a committed replacement loses at most the way back, never the new
version, and is logged (`skill_previous_version_unsettled`).

### Dialogue skills (`dialogue: true` extension field)

Skills whose workflow spans several turns (the skill-generator's
clarify → answer → generate flow) declare `dialogue: true` in their
frontmatter (LIA extension, default `false`). Effect: the QueryAnalyzer's
chat override — which normally clears a detected `skill_name` on confidently
conversational turns to prevent history contamination — preserves the
detection for dialogue skills, because the user's conversational reply IS
part of the skill's flow. Combined with the conversation history forwarded to
the skill ReAct runner (`<conversation_history>` block in the runner task —
for a `dialogue` skill ONLY: on a one-shot script skill the same block carried
an earlier text game, the model took the request for a reply within it and ran
no script, production 2026-09-20), the dialogue resumes where it left off
instead of restarting. One-shot skills (qr-code, dice-roller…) keep the
anti-contamination behavior and never see the history.

#### A skill made from what was just done (lot 20)

« Make it a skill » right after a task needs no mechanism of its own: the generator is a
dialogue skill, so its runner reads the conversation, and the answers tell what was done.
Measured on 2026-11-13 with fictional conversations
(`apps/api/scripts/skills/measure_skill_from_conversation.py`, three families, two
skills per scenario and arm, €0.26):

| Arm | Facts of the conversation copied into the skill |
|---|---|
| the history, as today | 7 |
| plus the tools that ran after each answer (what the archive's execution trace holds) | 7 |
| plus a rule « generalise: never write a name, place or subject of that conversation » | 6 |

Neither addition was adopted: the tools that ran are already inferred from the answers and
the catalogue, and the family that copies names copies them under the rule too. The proposal
card is where a copied name is caught: the person reads the files before installing.
Detection is the analyzer family's: for « make it a skill » the generator was found 8/8,
8/8 and 0/8 times on three families, and the third finds it once in 12 even for a skill
described in words (`task skills:detection:measure -- --only skill-generator`). A
description naming the conversation case changed none of it and was not kept.

## Script Execution Security

### Default mode — throwaway container (SEC-001)

`SKILLS_SCRIPT_SANDBOX=container` (the default) runs every script in a
one-shot sibling container instead of a local subprocess. This is what
actually removes the Docker socket from a script's reach: the in-process path
below only isolates when the API itself runs as root, and in production it
runs as `appuser`, a member of the `docker` group — a group a child process
inherits, socket included.

| Property | Enforcement |
| --- | --- |
| Docker socket | Not mounted — the container has no `/var/run/docker.sock` at all |
| Network | `--network none` (no LAN, no metadata service, no egress) — a skill script is never online; only ADR-249's ephemeral script may declare hosts and then joins `lia-sandbox`, whose single exit is the egress proxy of [ADR-298](../architecture/ADR-298-Sandbox-Egress-Toolbox.md) |
| Filesystem | `--read-only` root + a `--tmpfs /tmp` sized by `SKILLS_SCRIPT_SANDBOX_TMPFS_MB`; `HOME=/tmp` |
| Identity | `--user 65534:65534`, `--cap-drop=ALL`, `--security-opt no-new-privileges` |
| Resources | `--memory`, `--pids-limit`, `--ulimit cpu`/`fsize` from the same `SKILLS_SCRIPT_MAX_*` settings |
| Secrets | None: no bind mount, so no `config/`, no credentials, no user data |

The script **source** is passed inline (`python -c <source>`) rather than
mounted: the API is itself a container, so a bind of `/app/data/skills/...`
would resolve against the *host* filesystem, and user skills live in a named
volume. Passing the source also keeps stdin free for the JSON payload, which
is the contract every skill relies on. Two consequences for skill authors:
a script cannot read files from its own skill directory, and it cannot import
a sibling module from `scripts/` — a single self-contained file, stdin in,
stdout out.

The image is the **dedicated sandbox image** ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md) lot 2,
`apps/api/Dockerfile.sandbox`), named by `SKILLS_SCRIPT_SANDBOX_IMAGE`:
Python on a base pinned by digest, Node, bash, jq, zip/unzip, poppler and the
promised libraries, installed system-wide from a hash-verified lock compiled
under the API's own — and neither the Docker client nor the application's
code, which the API's image carries. What it holds is declared once
(`skills/sandbox_toolbox.py`) and proven on the built image by
`task sandbox:libraries:check`, which starts it as a run starts it (no network,
uid 65534, read-only). `task sandbox:image:build` builds it; the dev tasks, the
host deployment script and the installer's local mode build it too, and a
prebuilt install pulls the release's digest. `SKILLS_SCRIPT_SANDBOX_PYTHONPATH`
is empty: the libraries need none.

> **History.** Until lot 2 the sandbox ran on the API image, whose `pip install
> --user` put the libraries under `/home/appuser`, created at **0700**: the
> path sat on `sys.path` and every third-party import raised
> `ModuleNotFoundError` in container mode (measured 2026-08-29). A system-wide
> install in an image of its own closes that class of defect.

`SkillExecutor.execute_source()` runs a **source string** through the same
`_run_source_in_container()` core, for ADR-249's ephemeral scripts. One
implementation means one set of isolation flags: hardening one path can never
leave the other behind. It refuses the legacy subprocess mode outright — see
below. A NETWORK run (ADR-298) differs from a skill run in exactly three flags:
the `lia-sandbox` network instead of `none`, the proxy's certificate authority
mounted read-only, and `HTTPS_PROXY` plus the per-run `LIA_KEY_*` tokens in the
environment — everything else is the same core.

If the Docker daemon is unreachable the execution is **refused**
(`Script sandbox unavailable`) — it never falls back to the in-process path,
since a sandbox that downgrades on demand protects nothing.

### Skill commands — `run_skill_command` ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md) lot 2)

A skill written for another agent says to RUN things: a Python script of its
`scripts/` folder called with arguments, a Node program, a shell script.
`run_skill_command` runs one
such command with bash in a **copy** of the skill's folder, in the same
throwaway container and with the same isolation flags (`executor.isolation_flags`),
offline:

| Step | What happens |
| --- | --- |
| In | The skill folder (`skill/`) and the files the person attached to this turn (`input/`) travel as ONE tar on stdin — nothing is mounted |
| Run | A constant bootstrap unpacks it, runs `bash -c "$1"` in `skill/` with `timeout -k`, and packs the result; the command is `$1`, never part of the script |
| Out | Standard output and error (cut at `SKILL_COMMAND_MAX_TEXT_KB`, the cut stated), the exit status and every regular file under `out/` come back as ONE tar on stdout, read under a ceiling |
| Files | Kept within `SKILL_COMMAND_MAX_OUTPUT_FILES` / `_MAX_FILE_MB` / `_MAX_OUTPUT_MB`; each becomes an `attachments` row of the person (gallery, lifetime, chat card). Its type is decided by its name AND first bytes: a page a skill wrote (Markdown, HTML, SVG…) comes back as text (`notes.md.txt`); any file left out is named with its reason |

Gated by `SKILLS_SCRIPTS_ENABLED` and refused outside the container sandbox;
registered with the effect gate (`sandboxed`); `skill_commands_total{outcome}`
on dashboard 19. A third-party skill's command answers as external content
outside its isolated runner. The runner's prompt lists what the sandbox holds
from the same declaration the image is proven against.

**In ReAct the loop is the runner.** When the ReAct loop itself activated a
skill this turn (`react_activated_skills`, from `activate_skill_tool`'s own
answer), the response node never runs the skill runner for it — measured on
dev, a skill written in the chat was otherwise proposed twice. A loop that
proposes one WITHOUT activating the generator is not seen here: the skill is
written twice, and the second proposal takes the first one's place. A third-party
skill's activation runs its isolated runner inside the tool, under the
sub-agent family's timeout (`compute_step_timeout`), never the generic 30 s.

**On the network (lot 3).** A command that declares `hosts` runs on ADR-298's
proxy network instead of none — HTTPS only, to exactly the hosts the operator's
list, the person's grants or, for the person's own skills alone, their
connectors permit (`skills/command_network.py`, over the Python sandbox's own
`egress/tool_path.authorize_network`). A third-party skill never reaches a
connector, and the question's card says when such a skill asks. An unknown
host is asked in the ReAct loop only, where the answer re-runs the same call;
the skill runner, a nested loop, a pipeline step or a routine refuses
it and names *Settings › Skill permissions*, where the person allows a host by
hand. The image carries npm/npx, git, curl and pip, each pointed at the
proxy's CA; offline, npm is told so and fails at once. The act is recorded as
`skill_command_network`; `skill_command_egress_total{outcome}` on dashboard 19;
`task sandbox:egress:probe` measures the clients through the real proxy.

**With a key the person typed (amendment 2026-12-04).** In the skill's detail
sheet — or, once for all its skills, behind a plugin's row — a person names the
environment variable a command reads, the host the key may travel to and the
header it travels in, and types the key (`skills/keys.py`, table `skill_keys`).
The key is encrypted, returned by no route, and never enters the sandbox: the
command reads a per-run token from that variable, and the proxy swaps it on that
host alone, in the header named or in the address's query. That host is then
permitted for this skill's commands without a question and without the turn's
data. A third-party skill carries the keys typed FOR it — never a connector's.
A name LIA sets in the sandbox, or one a process reads as configuration, is
refused; so is a key shorter than what the output scrub removes. When an import
changes a skill's provenance, the keys typed for it are forgotten.

### Legacy mode — in-process subprocess

`SKILLS_SCRIPT_SANDBOX=subprocess` keeps the historical path, retained for
environments with no Docker daemon. It runs on the API's own interpreter, which
does not carry the sandbox image's libraries (ADR-327 lot 2): a script importing
pandas or segno — the system QR skill among them — fails there.

1. **Process isolation**: `subprocess.run()` (no `shell=True`)
2. **Environment filtering**: Only PATH, HOME, LANG, LC_ALL, TZ
3. **Privilege drop** (POSIX, when the API runs as root): the subprocess is dropped to an unprivileged uid/gid (`setgroups([])` → `setgid` → `setuid` in `preexec_fn`, supplementary groups cleared first). This denies the root-owned Docker socket to skill scripts — the mount-namespace mask the audit proposed is impossible without `CAP_SYS_ADMIN` — and makes `RLIMIT_NPROC` effective. Configurable via `SKILLS_SCRIPT_DROP_PRIVILEGES` / `SKILLS_SCRIPT_UNPRIVILEGED_UID`/`GID`.
4. **Resource limits** (POSIX `rlimit` in the same `preexec_fn`): `RLIMIT_AS` (memory), `RLIMIT_NPROC` (fork bombs), `RLIMIT_FSIZE` (disk), `RLIMIT_CPU` (CPU spin) — a runaway/malicious script is killed by the kernel. Configurable via `SKILLS_SCRIPT_MAX_MEMORY_MB` / `_MAX_PROCESSES` / `_MAX_FILE_SIZE_MB` / `_MAX_CPU_SECONDS`.
5. **Network isolation** (Linux, when `CAP_SYS_ADMIN` is available): `unshare -rn`
6. **Temporary working directory**: No write access to skill/app dirs
7. **Path traversal protection**: `resolve()` + `relative_to()` check
8. **Timeout + output limits**: Configurable via env vars

See [ADR-097](../architecture/ADR-097-Concurrency-GDPR-Sandbox-Wave4-Audit.md) for the privilege-drop and resource-limit hardening (audit A1/A2). Scripts receive input via stdin JSON and return output via stdout.

## Override Semantics

Per agentskills.io, the cache resolves a user skill over an admin skill with the same name (`get_by_name_for_user`) — for its owner only. **A name is unique per account, not per instance** ([ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)): two partial unique indexes hold system names unique among system skills and a person's names unique among their own, and a CHECK pins `is_system ⇔ owner_id IS NULL`. Every lookup names its scope — `SkillsCache.get_system_by_name`, `get_exact(name, owner)`, `get_by_name_for_user`; the repository's `get_system`, `get_owned`, `resolve_for_user` — and deletes go by id: an any-scope lookup by name would hand one person another person's skill.

What the import pipeline still refuses (ADR-118 S2): a user import that shadows a system skill. An admin import is never blocked by a name some person holds — their own skill keeps shadowing the system one for them, and the listing shows the one their name resolves to.

## Gallery Previews

The detail modal serves `assets/preview.png` through
`GET /skills/{name}/preview`, and falls back to a faint icon on 404. That
fallback is indistinguishable from a working-but-empty thumbnail — which is how
all fourteen system skills shipped with no preview at all until a user reported
"empty thumbnails" on 2026-07-27.

System-skill previews are **generated, not hand-drawn**:

```bash
python scripts/generate_skill_previews.py          # write all previews
python scripts/generate_skill_previews.py --check  # verify without writing
```

Each drawing shows a schematic fragment of the **artifact the skill produces**
— a month grid, a QR pattern, forecast cards — using the slate/indigo palette
the skills' own `scripts/*.py` already render with. Geometry only, no font
dependency, so output is byte-identical across machines; the skill name is
deliberately absent since the modal displays it directly above.

Adding a system skill therefore means adding its drawing to `DRAWINGS` in that
script. `tests/unit/domains/skills/test_skill_preview_assets_guard.py` fails the
build otherwise, and also fails when a committed PNG drifts from what the
generator produces.

User-imported skills may bundle their own `assets/preview.png`; nothing is
generated for them.

## Skill Archetypes

Three patterns cover all use cases:

### 1. Prompt Expert (pure instructions)

No tools. The LLM activates the skill and follows the expert instructions.
Best for: writing assistance, coaching, analysis frameworks, structured reasoning.

```yaml
---
name: redaction-professionnelle
description: >
  Provides expert guidance for writing professional emails, reports, and messages
  with appropriate tone, structure, and formulas. Use when drafting formal
  communications, cover letters, or business correspondence.
category: communication
priority: 60
---

# Rédaction Professionnelle

## Instructions

1. Identify the communication type (email, report, letter, etc.)
2. Assess required tone: formal / business-casual / empathetic
3. Apply the appropriate structure (see references/formules.md)
4. Suggest improvements in tone, clarity, brevity
5. Offer 2-3 alternative formulations for key phrases

## Règles stylistiques
- Objet email : < 8 mots, sans ponctuation finale
- Corps : 3 parties max (contexte → demande → suite attendue)
- Formule de politesse : adaptée au niveau hiérarchique
```

### 2. Advisory (structured hints)

No tools. The LLM applies a framework but can still call tools on its own.
Best for: methodology, decision frameworks, multi-step analysis.

```yaml
---
name: synthese-recherche
description: >
  Guides structured web research with source cross-referencing and critical
  synthesis. Use when the user needs in-depth research, literature review,
  or comprehensive analysis of a topic.
category: recherche
priority: 55
---

# Synthèse de Recherche

## Méthodologie

1. **Cadrage** : identifier la question centrale + 3-5 sous-questions
2. **Recherche** : 3+ sources min. (web, Wikipedia, Perplexity ou Brave)
3. **Recoupement** : confirmer chaque fait sur ≥ 2 sources indépendantes
4. **Critique** : évaluer fiabilité, date, biais potentiel de chaque source
5. **Synthèse** : structurer en réponse principale + nuances + limites

## Format de sortie
- Réponse directe (3-5 phrases)
- Sources utilisées (avec URL)
- Limites et incertitudes identifiées
```

### 3. Plan Template (deterministic automation)

Tools called automatically, bypassing the LLM planner. The response LLM then
synthesizes the collected data using the L2 instructions.
Best for: dashboards, briefings, recurring data aggregation workflows.

```yaml
---
name: briefing-quotidien
description: >
  Generates a comprehensive daily briefing combining calendar events, priority
  tasks, weather forecast, recent emails, and pending reminders. Use when the
  user asks for a briefing, daily summary, or "what's on my schedule today".
category: quotidien
priority: 70
plan_template:
  deterministic: true
  steps:
    - step_id: get_events
      agent_name: event_agent
      tool_name: get_events_tool
      parameters: {days_ahead: 2, max_results: 5}
      depends_on: []
      description: Retrieve today's and tomorrow's events
    - step_id: get_tasks
      agent_name: task_agent
      tool_name: get_tasks_tool
      parameters: {show_completed: false}
      depends_on: []
      description: List active and priority tasks
    - step_id: get_weather
      agent_name: weather_agent
      tool_name: get_weather_forecast_tool
      parameters: {days: 3}
      depends_on: []
      description: Weather today + 3-day trend
    - step_id: get_emails
      agent_name: email_agent
      tool_name: get_emails_tool
      parameters: {query: "in:inbox newer_than:1d", max_results: 5}
      depends_on: []
      description: 5 most recent inbox emails today
    - step_id: get_reminders
      agent_name: reminder_agent
      tool_name: list_reminders_tool
      parameters: {}
      depends_on: []
      description: List pending reminders for the day
---

# Briefing Quotidien

## Instructions
1. Récupérer les rdv du jour et du lendemain via calendar
2. Lister les tâches prioritaires, en retard et à venir
3. Obtenir la météo locale (aujourd'hui + tendance 3 jours)
4. Récupérer les 5 derniers emails reçus dans la boîte de réception aujourd'hui
5. Lister les rappels en attente pour la journée
6. Formater en sections : Agenda → Tâches → Météo → Emails → Rappels → À noter
```

---

## Available Agents & Tools Reference

All `agent_name` values (from `domains/agents/constants.py`):

### Calendar & Productivity

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `event_agent` | `get_events_tool` | `query`, `time_min`, `time_max`, `days_ahead`, `include_today` | Unified v2: search, list, or get by ID |
| `event_agent` | `create_event_tool` | `title`, `start_time`, `end_time`, `location`, `description` | |
| `event_agent` | `update_event_tool` | `event_id`, fields to update | |
| `event_agent` | `delete_event_tool` | `event_id` | |
| `event_agent` | `list_calendars_tool` | — | |
| `task_agent` | `get_tasks_tool` | `query`, `show_completed`, `task_list_id` | Unified v2 |
| `task_agent` | `create_task_tool` | `title`, `due`, `notes`, `task_list_id` | |
| `task_agent` | `update_task_tool` | `task_id`, fields to update | |
| `task_agent` | `complete_task_tool` | `task_id` | |
| `task_agent` | `delete_task_tool` | `task_id` | |
| `task_agent` | `list_task_lists_tool` | — | |

### Email & Contacts

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `email_agent` | `get_emails_tool` | `query` (Gmail syntax), `max_results`, `message_id` | Unified v2. Query examples: `"in:inbox newer_than:1d"`, `"from:john"`, `"subject:invoice"` |
| `email_agent` | `send_email_tool` | `to`, `subject`, `body`, `content_instruction`, `cc`, `bcc` | `content_instruction`: LIA writes the e-mail, in the person's voice when it knows how they write (ADR-383) |
| `email_agent` | `reply_email_tool` | `message_id`, `content_instruction` or `body` | `body` only for dictated words; otherwise LIA writes the reply in the person's voice (ADR-383) |
| `email_agent` | `forward_email_tool` | `message_id`, `to`, `body` | |
| `email_agent` | `delete_email_tool` | `message_id` | |
| `contact_agent` | `get_contacts_tool` | `query`, `contact_id` | Unified v2 |
| `contact_agent` | `create_contact_tool` | `first_name`, `last_name`, `email`, `phone` | |
| `contact_agent` | `update_contact_tool` | `contact_id`, fields | |
| `contact_agent` | `delete_contact_tool` | `contact_id` | |

### Information & Research

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `weather_agent` | `get_weather_forecast_tool` | `days` (consecutive days from `date`, 1 to `WEATHER_FORECAST_MAX_DAYS`), `date`, `location` | Best for plan_template |
| `weather_agent` | `get_current_weather_tool` | `location` | Current conditions only |
| `weather_agent` | `get_hourly_forecast_tool` | `hours`, `location` | |
| `wikipedia_agent` | `search_wikipedia_tool` | `query`, `language` | |
| `wikipedia_agent` | `get_wikipedia_summary_tool` | `title`, `language` | |
| `wikipedia_agent` | `get_wikipedia_article_tool` | `title`, `language` | Full article |
| `perplexity_agent` | `perplexity_search_tool` | `query` | AI-powered web search (requires user API key) |
| `perplexity_agent` | `perplexity_ask_tool` | `question` | Direct Q&A mode |
| `brave_agent` | `brave_search_tool` | `query`, `count` | Web search (requires user API key) |
| `brave_agent` | `brave_news_tool` | `query`, `count` | News search |
| `web_search_agent` | `unified_web_search_tool` | `query` | Meta-agent: routes to best available search |
| `web_fetch_agent` | `fetch_web_page_tool` | `url` | Fetch and read a web page |

### Reminders

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `reminder_agent` | `list_reminders_tool` | — | Lists all pending reminders. No OAuth required (internal). |
| `reminder_agent` | `create_reminder_tool` | `content`, `original_message`, `trigger_datetime` | |
| `reminder_agent` | `cancel_reminder_tool` | `reminder_identifier` | UUID or natural reference ("next", "le prochain") |

### Location & Navigation

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `place_agent` | `get_places_tool` | `query`, `location`, `radius`, `type` | Unified v2 |
| `place_agent` | `get_current_location_tool` | — | Browser geolocation |
| `route_agent` | `get_route_tool` | `origin`, `destination`, `mode` (driving/walking/transit) | |
| `route_agent` | `get_route_matrix_tool` | `origins[]`, `destinations[]`, `mode` | Matrix of travel times |

### Files & Drive

| agent_name | tool_name | Key parameters | Notes |
|------------|-----------|----------------|-------|
| `file_agent` | `get_files_tool` | `query`, `mime_type`, `folder_id` | Unified v2 (Google Drive or OneDrive) |
| `file_agent` | `search_files_tool` | `query` | Legacy search |
| `file_agent` | `delete_file_tool` | `file_id` | |

---

## plan_template Fields

| Field | Required | Description |
|-------|----------|-------------|
| `deterministic` | Yes | `true` to bypass LLM planner and execute steps directly. |
| `steps` | Yes | List of execution steps (see below). |

### Step Fields

| Field | Required | Description |
|-------|----------|-------------|
| `step_id` | Yes | Unique identifier. Used in `depends_on` of other steps. |
| `agent_name` | Yes | Agent constant from table above. |
| `tool_name` | Yes | Tool function name (snake_case). |
| `parameters` | No | Dict passed to the tool. Use `{}` for no parameters. |
| `depends_on` | Yes | `[]` = parallel with other steps. `["step_id"]` = sequential. |
| `description` | No | Human-readable description (used in debug panel). |
| `step_type` | No | `"TOOL"`, the default and the only type a template runs: a template carries a TOOL step's fields alone, so any other type refuses the template and the request goes to the LLM planner (`TEMPLATE_STEP_TYPES`, ADR-346). |

**Parallel execution**: all steps with `depends_on: []` run simultaneously via `asyncio.gather`. This is the recommended default for data fetching steps.

**Sequential chaining example**:
```yaml
steps:
  - step_id: search_contacts
    agent_name: contact_agent
    tool_name: get_contacts_tool
    parameters:
      query: "{{user_input}}"
    depends_on: []
  - step_id: get_emails_from_contact
    agent_name: email_agent
    tool_name: get_emails_tool
    parameters:
      query: "from:{{search_contacts.email}}"
    depends_on: ["search_contacts"]   # waits for search_contacts
```

---

## Description Writing Guide

The `description` field is the **L1 catalogue entry** — the LLM reads it to decide whether to activate the skill.

**Template**: `"[Action verb, 3rd person]. [What it does]. Use when [trigger condition with natural language examples]."`

**Rules**:
- 3rd person: `"Generates..."` not `"Generate..."` or `"I generate..."`
- Include trigger phrases users would naturally say
- Max 2 sentences, max 1024 chars
- Do NOT use `<` or `>` characters (XML injection protection)

**Good examples**:
```
"Provides expert guidance for writing professional emails, reports, and messages
with appropriate tone, structure, and formulas. Use when drafting formal
communications, cover letters, or business correspondence."

"Guides structured web research with source cross-referencing and critical
synthesis. Use when the user needs in-depth research or comprehensive analysis
of a topic."
```

---

## Adding a New System Skill

1. Create `data/skills/system/<skill-name>/SKILL.md`
2. Follow YAML frontmatter format (name, description required)
3. Optionally add `scripts/`, `references/`, `assets/` directories
4. Restart API or call `POST /skills/reload` (superuser)
5. Optionally call `POST /skills/admin/{name}/translate-description` to generate translations for all 6 languages

## Importing Skills from Marketplaces

Users can import skills via the Settings > Features > Skills section:

1. Download a SKILL.md file or .zip package from a marketplace (e.g., skillsmp.com)
2. Click "Import skill" and select the file (.md or .zip accepted)
3. The skill is stored in `data/skills/users/{user_id}/{skill-name}/`
4. The cache is automatically reloaded
5. Toggle it on/off with the switch control

## Downloading Skills

Any user can download skills they have access to (their own + admin skills):

```
GET /skills/{name}/download          → .zip archive (user auth)
GET /skills/admin/{name}/download    → .zip archive (superuser auth)
```

The download includes the full skill directory: `SKILL.md`, `scripts/`, `references/`, `assets/`, `translations.json`.

## Localized Descriptions

Skills can have localized descriptions stored in `translations.json` alongside `SKILL.md`:

```json
{
  "fr": "Génère un briefing matinal complet...",
  "en": "Generates a comprehensive morning briefing...",
  "es": "Genera un resumen matutino completo...",
  "de": "Erstellt ein umfassendes Morgenbriefing...",
  "it": "Genera un briefing mattutino completo...",
  "zh": "生成综合晨间简报..."
}
```

The UI displays the localized description based on the user's app language (`skill.descriptions?.[lng]`), falling back to `skill.description` (English from SKILL.md).

## Per-User Toggle

Each user can enable/disable individual skills independently. Skill state is stored in two normalized tables:

- **`skills`** — Skill registry (synced from disk): name, is_system, owner_id, admin_enabled, description, descriptions.
- **`user_skill_states`** — Per-user activation: user_id, skill_id, is_active.

Active skills are loaded into an `active_skills_ctx` ContextVar per request (positive set).

- System skills disabled by **admin** (`admin_enabled=false`): hidden from users entirely, is_active set to false for all users.
- System skills disabled by **user** (`is_active=false`, `admin_enabled=true`): shown in settings but toggled off, excluded from assistant.
- User's own skills: always visible in settings, togglable by the owner.

## Admin Skill Management UI

The Administration tab (`AdminSkillsSection.tsx`) exposes per-skill action buttons (visible on hover via `group-hover:opacity-100`):

| Button | Action |
|--------|--------|
| Pencil (✏️) | Open edit description dialog → writes in admin's app language → auto-translates |
| Languages (🌐) | Trigger re-translation of existing description to all 6 languages |
| Download (⬇️) | Download skill as .zip archive |
| Trash (🗑️) | Delete skill with confirmation dialog |
| Toggle | Enable/disable skill for all users |

## Testing

```bash
# With SKILLS_ENABLED=true in .env:
# 1. Check cache loads at startup (log: "skills_cache_loaded count=5")
# 2. "fais-moi un briefing" → SkillBypassStrategy matches → deterministic plan
# 3. "rédige un email professionnel" → planner sees catalogue → sets skill_name
# 4. Import SKILL.md via API → file on disk + cache reloaded
# 5. SKILLS_ENABLED=false → normal pipeline, no injection
# 6. Admin: edit description → translated to 6 langs → SKILL.md updated → cache reloaded
# 7. User: download own skill → .zip downloaded with credentials
# 8. Admin: delete system skill → file removed → cache reloaded
# 9. SKILLS_SCRIPTS_ENABLED=true → run_skill_script executes sandboxed Python
# 10. Script timeout / path traversal → clean error returned
# 11. Rich output skill (frame/image) → SKILL_APP RegistryItem → sentinel → widget
```

## Rich Outputs (Frames + Images)

Skills can return interactive iframes and images through a typed JSON contract
on stdout. The full flow is:

```
Python script stdout JSON
     │
     ▼  parse_skill_stdout()  (src/domains/skills/script_output.py)
SkillScriptOutput { text, frame?, image? }
     │
     ▼  build_skill_app_output()  (src/domains/skills/output_builder.py)
UnifiedToolOutput.data_success(
    message=text,
    registry_updates={ rid: RegistryItem(type=SKILL_APP, payload=...) }
)
     │
     ▼  run_skill_script  →  ReactToolWrapper._accumulated_registry
     │
     ▼  ReactSubAgentRunner.run()  →  react_result.accumulated_registry
     │
     ▼  response_node.py  (merge into current_turn_registry + state.registry)
     │
     ▼  generate_html_for_registry()  →  SkillAppSentinel.render()
<div class="lia-skill-app" data-registry-id="skill_app_...">
     │
     ▼  SSE registry_update chunk  +  sentinel HTML in message content
     │
     ▼  Frontend: MarkdownDiv detects the sentinel through a stable component
     │
     ▼  SkillAppWidget (iframe srcDoc/src + optional image card)
```

### JSON contract — `SkillScriptOutput`

```json
{
  "text": "Required — caption used for voice, LLM, accessibility.",
  "frame": {
    "html": "Inline HTML (srcDoc)",
    "url":  "https://external.example.com/...",
    "title": "Frame header title",
    "aspect_ratio": 1.333
  },
  "image": {
    "url": "data:image/png;base64,...  OR  https://...",
    "alt": "Required alt text"
  }
}
```

Rules:
- `text` is always required (voice, TTS, accessibility, LLM context).
- `frame.html` XOR `frame.url` — a frame has exactly one source.
- `frame.html` capped at `SKILLS_FRAME_MAX_HTML_BYTES` (200 KB).
- `image.url` must be `data:` or `https://` (no `http://`, no `javascript:`).
- `image.alt` required and non-empty.
- The three channels (text, frame, image) are independent and combinable.
- Plain-text stdout (non-JSON) is auto-wrapped as `{text: <stdout>}` for
  backward compatibility — existing skills continue to work unchanged.

### Security model

| Layer | Behavior |
|---|---|
| iframe sandbox | `allow-scripts allow-popups` — NEVER `allow-same-origin` |
| CSP (user skills) | Strict `<meta>` tag opening `frame.html` (`frame_policy.with_leading_policy`, ADR-370) blocking `connect-src` (no outbound fetch/XHR) and `frame-src` (no nested iframes) |
| CSP (system skills) | No injection — admin-curated, trusted |
| External `frame.url` | HTTPS only; remote site controls its own headers |
| Image `url` | Only `data:` and `https://` schemes accepted |
| Bridge (`useSkillAppBridge`) | Supports only `ui/initialize`, `size-changed`, `ui/open-link` (HTTPS), `notifications/message`. NO `tools/call`, `resources/read`, `ui/download-file` |
| Script stdout | JSON only; logs on stderr. Mixed stdout falls back to text mode (no crash) |

### Runtime conventions (v1.16.8)

The backend transparently enriches the script runtime and the frontend bridge
so that Visualizer / Generator skills stay consistent with the app:

| Behaviour | Where | Details |
|---|---|---|
| `_lang` / `_tz` auto-injection | `run_skill_script` | Reads `user_language`, `user_timezone` from `runtime_configurable` and injects them into `parameters` before calling the executor. Scripts should use these — POSIX locales are not installed in the container, `strftime`+`setlocale` falls back to English silently. |
| Theme & locale sync | `useSkillAppBridge` | On iframe `load`, pushes `ui/theme-changed` + `ui/locale-changed` to each frame (with double `requestAnimationFrame` defer). A `MutationObserver` on `<html class>` and `<html lang>` propagates live theme / locale changes. Scripts listen and swap CSS via `html[data-theme="dark"]` selectors. |
| Auto-resize | Injected snippet in `build_skill_app_output._AUTORESIZE_SCRIPT` | Measures `document.body.getBoundingClientRect().bottom` and emits `ui/notifications/size-changed`. The bridge clamps and applies `aspectRatio: 'auto'` on the iframe container. |
| Client-side interactivity | CSP constraint | `onclick` inline handlers forbidden → use `addEventListener`. Use `crypto.getRandomValues` (CSPRNG) + rejection sampling for uniform randomness. |
| Parameter coercion | `_coerce_parameters` helper | Accepts `dict | str | None`. Workaround for Qwen serializing `parameters` as a JSON string instead of an object. |
| Widget always rendered | `INTERACTIVE_WIDGET_TYPES` in `data_registry/models.py` | `SKILL_APP`, `MCP_APP`, `DRAFT` are injected as HTML regardless of `user_display_mode` (HTML / Markdown / Cards). Other registry items render only in CARDS mode. |
| Skill instructions primacy | `response_node` | `skills_context` is injected as a dedicated 2nd system message prefixed with `"SKILL INSTRUCTIONS CONTRACT (PRIORITY: HIGHEST)"` so the LLM honours the skill's `references/*.md` over generic `<ResponseGuidelines>` (primacy effect). |
| Proactive initiative suppression | `response_node` | Cross-domain initiative is disabled when a skill is active — the skill owns the response. |

### Key files

Backend:
- `apps/api/src/domains/skills/script_output.py` — `SkillScriptOutput`, `parse_skill_stdout()`
- `apps/api/src/domains/skills/output_builder.py` — `build_skill_app_output()` + CSP injection + `_AUTORESIZE_SCRIPT`
- `apps/api/src/domains/skills/tools.py` — `run_skill_script` parses stdout and emits registry, auto-injects `_lang` / `_tz`
- `apps/api/src/domains/agents/data_registry/models.py` — `INTERACTIVE_WIDGET_TYPES` frozenset
- `apps/api/src/domains/agents/display/components/skill_app_sentinel.py` — sentinel HTML emitter
- `apps/api/src/domains/agents/nodes/response_node.py` — wraps `skills_tools` with `ReactToolWrapper`, merges `accumulated_registry`, splits rendering into widget vs data-card paths

Frontend:
- `apps/web/src/types/skill-apps.ts` — `SkillAppRegistryPayload`
- `apps/web/src/components/chat/SkillAppWidget.tsx` — iframe + image card (transparent background)
- `apps/web/src/hooks/useSkillAppBridge.ts` — minimal postMessage bridge + live theme/locale observers
- `apps/web/src/components/chat/markdown-presentation-div.tsx` — stable sentinel `lia-skill-app` dispatch; surrounding Markdown refreshes retain the widget lifetime

## Tool output contract for skill scripts (`structured_data`)

Deterministic plan templates can chain steps via ``$steps.<step_id>.<key>``
resolution. The values resolved by the Jinja2 template engine come from the
``structured_data`` field of ``UnifiedToolOutput``. See
[ADR-074](../architecture/ADR-074-Structured-Data-Contract.md) for the
full rationale and rules.

### What a skill script can reference

```yaml
# Example: weather-dashboard SKILL.md
plan_template:
  deterministic: true
  steps:
    - step_id: get_weather
      agent_name: weather_agent
      tool_name: get_weather_forecast_tool
      parameters: { location: auto, days: 5 }

    - step_id: render_dashboard
      agent_name: query_agent
      tool_name: run_skill_script
      parameters:
        skill_name: weather-dashboard
        script: render_dashboard.py
        parameters:
          forecasts: "$steps.get_weather.forecasts"   # ← exposed via structured_data
          location: "$steps.get_weather.location"
      depends_on: [get_weather]
```

### Canonical keys exposed by native tools

| Tool family | Plural key(s) in `structured_data` | Notes |
|---|---|---|
| `build_contacts_output` | `contacts` + `count`, `query`, `operation`, `from_cache` | google_contacts_tools, resolver |
| `build_emails_output` | `emails` + `count`, `query`, `user_timezone`, `from_cache` | emails_tools |
| `build_events_output` | `events` + `count`, `query`, `time_min`, `time_max`, `calendar_id`, `user_timezone` | calendar_tools |
| `build_tasks_output` | `tasks` + `count`, `task_list_id`, `user_timezone` | tasks_tools |
| `build_files_output` | `files` + `count`, `query`, `folder_id`, `user_timezone` | drive_tools |
| `build_places_output` | `places` + `count`, `query`, `operation`, `center`, `radius` | places_tools |
| `build_weather_output` | `weathers` (list of 1) + `count`, `location`, `city_name` | weather_tools helper (current weather) |
| `get_weather_forecast_tool` | `forecasts` (list), `location`, `days` | weather_tools (forecast) |
| `brave_tools` | `braves` + `count`, `query`, `endpoint` | brave search |
| `hue_tools::ListHueRoomsTool` | `rooms` + `count` | Hue rooms list |
| `hue_tools::ListHueScenesTool` | `scenes` + `count` | Hue scenes list |
| `hue_tools::Control*` / `Activate*` | `action`, `success`, resource id/name/state | Action confirmations |

### Rules in short

1. **Domain entities live in `structured_data`**, never in `metadata`. `metadata`
   is reserved for debug/telemetry (cache flags, execution_time_ms, totals).
2. **Flat layout** — entities are reachable in one Jinja hop:
   `{{ steps.search.contacts[0].name }}`.
3. **`count` is always present** when a list is exposed.
4. **Plural keys** are aligned with the canonical `REGISTRY_TYPE_TO_KEY`
   mapping in `apps/api/src/domains/agents/tools/output.py`.
5. When a tool also returns `registry_updates`, the parallel executor merges
   registry-derived payloads with the tool's `structured_data` without
   overwriting — registry wins on conflict (preserves `_registry_id`).

### Writing a new tool (checklist)

When adding a new native tool to LIA:

- Use `ToolOutputMixin._build_items_structured_data(items, plural_key, **meta)`
  via the existing `build_*_output` helpers, or pass `structured_data=` explicitly
  to `UnifiedToolOutput.data_success()` / `action_success()`.
- Expose at least `<plural_key>` and `count`; include search/context metadata
  (`query`, `operation`, `user_timezone`, …) when applicable.
- Never put domain entities in `metadata` — a code review tripwire.
- Add a unit test asserting the `structured_data` shape (see
  `tests/unit/domains/agents/tools/test_mixins_structured_data.py` for the
  reference pattern).
