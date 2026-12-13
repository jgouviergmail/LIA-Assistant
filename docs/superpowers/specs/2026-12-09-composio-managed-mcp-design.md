# Composio as a managed MCP platform, and per-tool enablement — design

Date: 2026-12-09. Status: approved by the owner (Q1–Q5, 2026-12-09).

## Intent

1. **Per-tool enablement for every personal MCP server.** A person switches off one
   tool of a server; LIA never offers it again, in any mode, until switched back on.
2. **Composio as a managed MCP platform.** A per-user connector holds the person's
   Composio *Platform* project key (`ak_…`). With it active, « + MCP Composio » (left of
   « + MCP connus ») opens the Composio catalogue (2,177 toolkits measured); connecting a
   toolkit turns it into an ordinary personal MCP server badged « Composio ». Switched off
   in LIA's list it leaves that list and stays, switched off, in the catalogue.

## Measured facts the design rests on (2026-12-09, API v3.1)

- Composio's « MCP servers » API is deprecated; **sessions** replace it. A session never
  expires, `PATCH` keeps its MCP URL, a deleted one answers 404 (code 4331).
- Session MCP endpoint: Streamable HTTP, POST only (GET/DELETE 405), stateless, protocol
  2025-11-25, `x-api-key` required (401 without). LIA's exact client (mcp 2.2.0 auto mode
  + httpx2) connects, lists, calls and closes cleanly (5 POSTs, 0.34 s connect).
- Tools declare standard annotations (+ per-tool OAuth scopes). Composio states its hints
  are assigned « on a best-effort basis ». Results are JSON text
  (`successful`/`data`/`error`/`log_id`), `isError` on failure.
- Catalogue: 158 managed OAuth, 323 DCR OAuth, 39 no-auth, ~1,500 person-entered
  credential schemes → 2,028 connectable from LIA; 149 need an auth config created in the
  Composio dashboard (session creation answers 400 code 4300).
- The `important` tag is unreliable (14/23 sampled toolkits have none, some have all);
  the session `tags` filter accepts hints only. Tool definitions weigh 670–1,353 o200k
  tokens on average (one Notion tool: 20,621).
- `instant: false` disables Instant Tools (which spend the organisation's balance).
- Organisation rate limit 2,000 req/min (Hobby); a 401 body echoes a key fragment.
- The `composio` Python SDK is not used: 3.3 s / ~124 MB allocated per import, a
  telemetry thread on by default, 2 automatic retries of non-idempotent POSTs.

## Decisions

### Per-tool enablement (generic)
- Table `user_mcp_tool_disables(server_id → user_mcp_servers CASCADE, tool_name)`, unique
  per pair. Presence = disabled. A restriction is never bound to a declaration (unlike
  « never ask »): it survives catalogue changes; a name the server no longer lists stays
  inert. Never copied by a share or an install.
- Applied at the source: a disabled tool is never registered in the turn's personal MCP
  context (standard and iterative servers), hence absent from every mode. The MCP Apps
  proxy refuses a call to a disabled tool or to an unusable server.
- The behaviour synthesis states each tool's `enabled`; mode summaries and the
  unattended-refusal list count enabled tools only.
- The assistant may only disable (tighten-only, like confirmations, spec 2026-10-30 D7).

### Managed platforms (generic seam) and Composio (first platform)
- A personal MCP server may be **managed by a platform**: `user_mcp_servers.managed_by`
  (closed vocabulary `ManagedPlatform`), `managed_item` (the platform's catalogue key, a
  toolkit slug), `managed_state` (platform-typed JSONB). `auth_type = "managed"`. CHECKs
  hold the three together; a partial unique index allows one server per (account,
  platform, item).
- The platform key lives in its connector only. One door reads it (no « last used »
  stamp) for the servers a run or a probe uses; a managed server whose platform is not
  available (connector not ACTIVE, capability off) is inert and said, never deleted.
  Connector state changes disconnect the platform's pool entries (shared seam).
- Composio servers are **sessions** (one per account × toolkit) with the direct-tools
  shape: toolkit enabled, explicit tool list, `manage_connections`/`workbench`/`search`/
  multi-execute off, `preload.tools = "all"`, `instant: false`.
- Composio `user_id = "lia-" + account UUID` (stable, isolating, no personal data).
- Default exposed tools: all when ≤ `mcp_max_tools_per_server`; else `important` first then
  Composio's order, cut at the cap. The person changes the exposed set (picker); no schema
  is ever trimmed.
- Connection: Composio's hosted Connect Link (managed OAuth, DCR OAuth, person-entered
  credentials); a toolkit needing a dashboard auth config uses the project's existing one,
  else is shown « setup required ». Return through an API callback with a single-use state
  verified against Composio; native shells reuse the `mcp-callback` deep link host; a lost
  return is recovered from Composio's state (« Verify »).
- « Disable » = `is_enabled=false` (row, choices, pre-approvals kept; hidden from LIA's list,
  shown disabled in the catalogue). « Disconnect » = delete Composio's connected account and
  session, then the row. Deleting a managed server from LIA's list is refused (as a plugin's).
- **Q5**: a managed server's declarations are untrusted for loosening — only a declared
  read-only tool may skip confirmation under « follow declarations »; explicit per-tool
  choices still apply.
- Not shareable with peers; URL/auth immutable; MCP URL origin must equal the API origin;
  Composio error bodies are never logged.
- New capability `COMPOSIO` (prod on, demonstrator off); cost bearer: the person.
- Catalogue cache per account (USER_CACHE). Descriptions shown in English (`lang="en"`);
  logos from `logos.composio.dev` only.
- Account deletion: best-effort cleanup at Composio; connector deletion: nothing (reversible).
- The assistant follows (application operations), tighten-only where it loosens nothing.

## Non-goals
Instance-level Composio key; « For You » keys; several accounts of one toolkit; Composio
triggers; translating catalogue descriptions; per-tool enablement of the administrator's
shared servers.
