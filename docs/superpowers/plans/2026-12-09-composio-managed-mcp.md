# Composio managed MCP platform + per-tool enablement — Implementation Plan

> **For agentic workers:** executed inline (owner rule: no subagent), task by task, TDD,
> cold adversarial review at the end of every lot. Steps use checkbox syntax.

**Goal:** per-tool enablement for every personal MCP server, then Composio as a managed MCP
platform (connector, catalogue, connect/disconnect, tool picker, badge, assistant parity).

**Architecture:** both features reuse the personal MCP stack unchanged. Per-tool enablement is
one table read with the tool choices and applied where a run registers a server's tools.
Composio toolkits become `user_mcp_servers` rows managed by a platform (`managed_by`), each a
Composio session; the platform key stays in its connector and one door resolves it.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, Alembic, httpx (BaseAPIKeyClient), mcp 2.2 /
httpx2, Redis, Next.js 16 / React 19, react-i18next (6 locales), vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-09-composio-managed-mcp-design.md`

## Global Constraints

- Root + `apps/web` CLAUDE.md, memory feedback; inline only; no git action.
- No new dependency (Composio SDK refused, measured).
- Alembic: re-read the head right before creating a migration (other sessions add some).
- Shared working tree: re-read every file before editing; never touch other sessions' work.
- 600-SLOC cap: `infrastructure/mcp/user_pool.py` (589) must not grow; `user_mcp/service.py`
  (533), `infrastructure/mcp/user_context.py` (541) only marginally — new modules instead.
- Closed lists (`auth_type`) change on server AND web in the same lot (ADR-411 guards).
- i18n ×6 (zh duplicates `_one`), FAQ ×6, maps ×6, 8 env files (4 templates + 4 living).
- Never log a Composio key or response body (slug/code/status/request_id only).

## Review Focus

1. Disabled tool still reachable (iterative agent, ReAct, MCP Apps proxy) — test each path.
2. Platform key used after its connector is deactivated (cached pool entry, app proxy).
3. Concurrent callbacks / double clicks creating two rows or two sessions.
4. `managed` auth type reaching a web reader that does not list it (whole answer refused).
5. A Composio « send » tool executed unasked under « follow declarations » (Q5).

---

## Lot A — Per-tool enablement (all personal MCP servers)

### Task A1: storage
**Files:** create `apps/api/src/domains/user_mcp/tool_disables.py` (model
`UserMCPToolDisable`, table `user_mcp_tool_disables`, unique
`uq_user_mcp_tool_disables_server_tool`), `.../tool_disable_repository.py`
(`disabled_for(server_ids) -> dict[UUID, frozenset[str]]`, `disable(server_id, name)`
insert-on-conflict-nothing, `enable(server_id, name)` delete); migration
`alembic/versions/2026_12_09_0300-<rev>_mcp_tool_disables.py`; modify
`infrastructure/database/registry.py`, `domains/users/user_data_map.py` (USER_CASCADE,
export EXCLUDED).
**Tests:** integration (PostgreSQL): disable twice = one row; enable absent = no-op; cascade on
server delete; replay-check.

### Task A2: a run never registers a disabled tool
**Files:** `infrastructure/mcp/utils.py` (`offered_to_model(tool, disabled) -> bool`, next to
`is_app_only`), `infrastructure/mcp/user_context.py` (read disabled with the confirmations,
pass `disabled_tools` to `_register_prepared` → both register functions).
**Tests:** unit: standard + iterative server with one disabled tool → absent from
`tool_instances`, `tool_manifests`, `reactive_tool_manifests`; aliases of the others unchanged.

### Task A3: synthesis, route, projection, MCP Apps proxy
**Files:** `domains/user_mcp/behavior*.py` (`BehaviorInputs.disabled_tools`,
`ToolBehavior.enabled`, mode/unattended counts on enabled tools,
`MCPBehaviorService.set_tool_enabled(server_id, user, tool_name, enabled) -> ServerBehavior`),
`domains/user_mcp/router.py` (`PUT /{server_id}/tool-states`, body `ToolStateRequest`),
`domains/user_mcp/projection.py` + `schemas.py` (`MCPDiscoveredToolResponse.enabled`,
`UserMCPServerResponse.disabled_tool_count`), app proxy refusals.
**Tests:** unit behaviour (disabled tool not asked/not counted), route (unknown tool on
disable → 422 `tool_not_in_catalogue`; enable of a vanished name → 200), proxy refusal.

### Task A4: assistant parity (tighten-only)
**Files:** `infrastructure/mcp/personal_settings_contract.py` (`disabled_tools`),
`domains/user_mcp/personal_settings.py`, read contract `personal_metadata_contract.py`
(`PersonalMCPToolItem.enabled`, `PersonalMCPReadItem.disabled_tool_count`) + its web zod
reader, ADR-410 card view for the settings operation.
**Tests:** unit: chat disables a listed tool; unknown name → STALE_STATE; no field re-enables.

### Task A5: web
**Files:** `hooks/useUserMCPServers.ts` (types + `setToolEnabled`), behaviour panel tool rows
(switch, `busy`), `MCPServerCard.tsx` (« N disabled tools »), locales ×6.
**Tests:** vitest: switch names the tool, busy keeps focus, card line plural; e2e later (Lot E).

### Task A6: docs — FAQ `mcp_servers` ×6, `docs/knowledge/11_mcp_servers.md`,
`docs/technical/MCP_INTEGRATION.md`, CHANGELOG `[Unreleased]`.

**Lot A gate:** unit fast, touched integration suites, `lint:backend`, `lint:frontend`,
`lint:i18n`, vitest touched suites, cold review.

## Lot I — Owner additions of 2026-12-09 02:38 (same delivery)

### Task I1: MCP list filter « active / inactive » — the settings pages' existing filter pattern
(FilterChip row with exact counts), applied to the visible list (managed servers switched off
stay in their platform dialog).

### Task I2: product icon on every server card
`user_mcp_servers.icon` (normalised 64×64 PNG data URI, bounded) resolved at registration and on
an address/name change, best effort, never blocking: known server → its bundled icon; managed →
the platform's logo; manual → icons of the product's own domain (homepage `<link rel=icon>` then
`/favicon.ico`), else — generic hosting domains (declared list) — the instance web search on the
server's name, first non-generic result's domain. Every fetch through the SSRF-safe public
fetcher, size/time bounded, decoded and re-encoded off the event loop; SVG refused.

### Task I3: « MCP contract changed » notification (ADR-406 registry)
A new notification event declared in `shared/notification_events.py`, its channels switched in
Settings › Notifications; emitted when a server's tool contract (names, input schemas,
annotations) changes between two snapshots under the SAME configuration fingerprint (the server
changed, not the person's edit), naming the server(s) and the counts added/removed/changed;
once per change (the conditional publication is the claim), never on first discovery.

## Lot B — Composio connector foundation (backend)

### Task B1: connector type, capability, settings
`ConnectorType.COMPOSIO` (+ display name), `PlatformCapability.COMPOSIO` (+ setting key,
label key, family `reach`), `core/config/composio.py` (`ComposioSettings`: `composio_enabled`,
`composio_api_base_url`, `composio_http_timeout_seconds`,
`composio_catalogue_cache_ttl_seconds`, `composio_connect_state_ttl_seconds`), constants,
MRO, cost family `composio` (USER), key families `composio:catalogue` (USER_CACHE),
`composio:connect` (USER_RUNTIME), env files ×8.

### Task B2: `ComposioClient(BaseAPIKeyClient)` + typed models + error codes
`domains/connectors/clients/composio_client.py`, `composio_models.py`; header `x-api-key`;
creates sent once (`max_retries=1`); errors mapped to `ComposioErrorCode`
(`key_rejected`, `permission_denied`, `setup_required`, `session_missing`, `not_found`,
`rate_limited`, `unavailable`, `invalid_request`) from status + body `error.code`, never
logging the body. Verifier `_verify_composio` (GET toolkits, GET connected_accounts).
**Tests:** recorded fixtures (sanitised probes); exact session payload; error mapping table.

## Lot C — Managed platform seam + credential door + guards

`managed_by`/`managed_item`/`managed_state` + CHECKs + partial unique index (migration);
`UserMCPAuthType.MANAGED`; `domains/user_mcp/platforms.py` (`ManagedPlatform`,
`PlatformDeclaration(connector_type, capability, header_name, label)`, completeness assert);
`domains/user_mcp/platform_credentials.py` (door: credentials + `auth_for` + `is_callable`),
wired into run preparation, callable servers, revalidation, publication, manual test, app proxy;
Q5 (`declarations_trusted=False` for managed servers, behaviour synthesis included); guards
(create/update/delete/share/OAuth); connector-change seam (`domains/shared/connector_events.py`)
disconnecting the platform's pool entries; projection `managed_by`, `managed_item`,
`platform_status`; list response `platforms`.

## Lot D — Composio service & routes

`domains/user_mcp/composio/`: identity, catalogue (per-account cache, exclusions, exact
search/filter/pagination), pure default tool selection, pure session payload, pure state table,
connect / callback / verify / disconnect / tools picker / repair flows, router `/mcp/composio`,
error codes, status honesty in test + revalidation, account-deletion cleanup, metric + panel.

## Lot E — Web: connector card, « + MCP Composio », catalogue dialog, tools picker, badge,
hidden disabled managed rows, guards, return toasts, settings search, i18n ×6, e2e (320/360/1280,
keyboard, axe), screenshots light/dark/phone.

## Lot F — Assistant parity for Composio (application operations + cards).

## Lot G — ADR-413, ADR index, INDEX, MCP_INTEGRATION, knowledge, FAQ ×6, maps ×6, NOTICE,
CHANGELOG, CLAUDE.md (≤ 2 lines) + AGENTS mirror, settings search keywords.

## Lot H — Proofs (S9 OAuth Gmail with the owner, S10 API-key toolkit, S13 paid turn measure
after budget OK, S14 native return) + full gates + final cold review.

## Progress journal
- 2026-12-09 02:40 — plan written; Lot A starts.
- 02:41 — A1 storage GREEN (integration 6/6). A2 run filter GREEN (unit 36/36).
- 02:42 — owner additions (filter, icons, contract notification) → Lot I.
