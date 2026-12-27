# Timeout Registry

Single source of truth for every timeout configurable in LIA (excluding LLM
timeouts which are governed via the `llm_config` table and the Configuration
LLM admin UI).

## Conventions

- **Constant** (in `apps/api/src/core/constants.py`): `<DOMAIN>_<USAGE>_TIMEOUT_<UNIT>_DEFAULT`
  (e.g. `BROWSER_TOOL_TIMEOUT_SECONDS_DEFAULT`). The `_DEFAULT` suffix marks
  values that are configurable defaults — pure invariant constants do not
  carry the suffix. Pre-existing constants (e.g. `HTTP_TIMEOUT_OAUTH`) keep
  their historical name to avoid churn.
- **Pydantic Field** (in `apps/api/src/core/config/<module>.py`): snake_case
  without the `_DEFAULT` suffix (e.g. `browser_tool_timeout_seconds`).
- **Environment variable** (in `.env.example` / `.env.prod.example`):
  SCREAMING_SNAKE without the `_DEFAULT` suffix
  (e.g. `BROWSER_TOOL_TIMEOUT_SECONDS`).
- **Range guidance**: every Pydantic Field that holds a timeout SHOULD declare
  `ge` / `le` bounds. The lower bound prevents pathological values
  (e.g. 0 ms); the upper bound prevents a single misconfiguration from
  silently consuming a worker for hours.
- **Description guidance**: every `Field()` description SHOULD answer two
  questions: *"what does this timeout protect against?"* and *"what symptom
  appears if it is too short / too long?"*.

## Layers (top-down request flow)

```
Cloudflare tunnel → Nginx → FastAPI → LangGraph run → Node → Tool → HTTP outbound → DB / Redis / MCP
```

A child timeout SHOULD always be strictly less than its parent. Cascade
inversions are tracked in section *Known conflicts* below.

## Index

1. [HTTP outbound — external APIs](#1-http-outbound--external-apis)
2. [HTTP outbound — connector platform layer](#2-http-outbound--connector-platform-layer)
3. [HTTP outbound — internal infrastructure](#3-http-outbound--internal-infrastructure)
4. [Tool execution — orchestration](#4-tool-execution--orchestration)
5. [Sub-agent / browser / MCP delegated runs](#5-sub-agent--browser--mcp-delegated-runs)
6. [Graph / Node level](#6-graph--node-level)
7. [Database / Cache](#7-database--cache)
8. [SSE / WebSocket / streaming](#8-sse--websocket--streaming)
9. [Scheduler / background jobs](#9-scheduler--background-jobs)
10. [Locks / concurrency](#10-locks--concurrency)
11. [Lifecycle (startup / shutdown)](#11-lifecycle-startup--shutdown)
12. [LLM-related (out-of-scope)](#annex-a--llm-related-out-of-scope)

---

## 1. HTTP outbound — external APIs

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `HTTP_TIMEOUT_OAUTH` | `http_timeout_oauth` | 10.0 s | 1.0–60.0 | `base_oauth_client.py`, `oauth_refresh_exchange.py` | OAuth HTTP phase timeout; refresh additionally enforces one total deadline from `worst_case_refresh_seconds()`, including retries and backoffs, shared with the claim's budget (AC-029, ADR-302 amendment 2026-11-22) |
| `HTTP_TIMEOUT_TOKEN` | `http_timeout_token` | 5.0 s | 1.0–60.0 | `base_oauth_client.py` | Token exchange endpoint |
| `HTTP_TIMEOUT_EXTERNAL_API` | `http_timeout_external_api` | 5.0 s | 1.0–60.0 | OAuth fallback | Generic external HTTP fallback |
| `HTTP_TIMEOUT_ROUTES_API` | `http_timeout_routes_api` | 30.0 s | 1.0–60.0 | `google_routes_client.py` | Connect splitted: `connect=10.0` |
| `HTTP_TIMEOUT_PLACES_API` | `http_timeout_places_api` | 10.0 s | 1.0–60.0 | `google_places_client.py` | |
| `HTTP_TIMEOUT_GEOCODING_API` | `http_timeout_geocoding_api` | 5.0 s | 1.0–60.0 | `google_geocoding.py` | |
| `HTTP_TIMEOUT_PERPLEXITY` | `http_timeout_perplexity` | 60.0 s | 1.0–180.0 | `web_search_tools.py` | High because deep-search queries are slow |
| `HTTP_TIMEOUT_WEATHER` | `http_timeout_weather` | 10.0 s | 1.0–60.0 | `weather_tools.py` | OpenWeatherMap |
| `HTTP_TIMEOUT_WIKIPEDIA` | `http_timeout_wikipedia` | 15.0 s | 1.0–60.0 | `wikipedia_tools.py` | |
| `HTTP_TIMEOUT_BRAVE_SEARCH` | `http_timeout_brave_search` | 5.0 s | 1.0–60.0 | brave search service | Per single HTTP request |
| `BRAVE_SEARCH_ENRICHMENT_TIMEOUT_SECONDS` | `brave_search_enrichment_timeout_seconds` | 8.0 s | 2.0–60.0 | brave enrichment service | Job-level wrapper. **Was 3.0s — raised to fix cascade inversion (see G2)**. |
| `CURRENCY_API_TIMEOUT_SECONDS` | `currency_api_timeout_seconds` | 5.0 s | 1.0–60.0 | `currency_api.py` | Replaces deprecated `http_timeout_currency_api` (see G1) |
| `HUE_BRIDGE_TIMEOUT_SECONDS` | `hue_bridge_timeout_seconds` | 10.0 s | 1.0–60.0 | `philips_hue_client.py` | Hue Bridge HTTP API |
| `HUE_PAIRING_TIMEOUT_SECONDS` | `hue_pairing_timeout_seconds` | 30.0 s | 5.0–120.0 | `philips_hue_client.py` | Pairing handshake (long-poll) |
| `OLLAMA_DISCOVERY_TIMEOUT_SECONDS` | `ollama_discovery_timeout_seconds` | 5.0 s | 1.0–60.0 | `ollama_discovery.py` | `/api/tags` + `/api/show` |
| `WEB_FETCH_TIMEOUT_SECONDS` | `web_fetch_timeout_seconds` | 15.0 s | 1.0–120.0 | `web_fetch_tools.py` | Single fetch (readability extraction) |
| `APPLE_CONNECTION_TIMEOUT` | `apple_connection_timeout` | 30.0 s | 1.0–120.0 | apple connector | |

## 2. HTTP outbound — connector platform layer

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `HTTP_TIMEOUT_CONNECTOR_STANDARD` | `http_timeout_connector_standard` | 15.0 s | 1.0–120.0 | `connectors/router.py` (×4) | Standard read paths |
| `HTTP_TIMEOUT_CONNECTOR_LONG` | `http_timeout_connector_long` | 30.0 s | 1.0–300.0 | `connectors/router.py`, `base_api_key_client.py` | Bulk / attachments |

## 3. HTTP outbound — internal infrastructure

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `HTTP_TIMEOUT_CONDITIONAL_EVAL` | `http_timeout_conditional_eval` | 5.0 s | 1.0–30.0 | `parallel_executor.py:1727` | Jinja conditional evaluation |
| `HTTP_TIMEOUT_SSE_POLLING` | `http_timeout_sse_polling` | 30.0 s | 5.0–120.0 | `notifications/router.py:271` | SSE long-polling |
| `MCP_OAUTH_HTTP_TIMEOUT_SECONDS` | `mcp_oauth_http_timeout_seconds` | 10 s | 1–60 | `mcp/auth.py`, `mcp/oauth_flow.py` (×3) | OAuth discovery + token exchange |

## 4. Tool execution — orchestration

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `DEFAULT_TOOL_TIMEOUT_SECONDS` | `default_tool_timeout_seconds` | 30.0 s | 5.0–300.0 | `parallel_executor.py:1627` | Floor for generic tools |
| `MAX_TOOL_TIMEOUT_SECONDS` | `max_tool_timeout_seconds` | 120.0 s | 30.0–600.0 | `parallel_executor.py:1638` | Hard ceiling for generic tools |
| `DEFAULT_TOOL_TIMEOUT_MS` | `default_tool_timeout_ms` | 30000 ms | 5000–300000 | catalogue manifests | Per-tool default in catalogue |
| `BROWSER_TOOL_TIMEOUT_SECONDS` | `browser_tool_timeout_seconds` | 300.0 s | 30.0–900.0 | `parallel_executor.py:1625` | Floor for `browser_task_tool` |
| `MAX_BROWSER_TOOL_TIMEOUT_SECONDS` | `max_browser_tool_timeout_seconds` | 600.0 s | 60.0–1800.0 | `parallel_executor.py:1634` | Hard ceiling for `browser_task_tool` |
| `BROWSER_DEFAULT_TIMEOUT_MS` | `browser_default_timeout_ms` | 120000 ms | 30000–600000 | `catalogue_loader.py:417` | Catalogue default for browser steps |
| `IMAGE_GENERATION_TOOL_TIMEOUT_SECONDS` | `image_generation_tool_timeout_seconds` | 180.0 s | 10.0–600.0 | `parallel_executor.py` | Floor for `generate_image` / `edit_image`. Raised 90→180 (ADR-160): measured on gpt-image-2, `medium 1024x1536` = 47.2 s, `high 1024x1536` = 138.3 s. |
| `MAX_IMAGE_GENERATION_TOOL_TIMEOUT_SECONDS` | `max_image_generation_tool_timeout_seconds` | 300.0 s | 10.0–900.0 | `parallel_executor.py` | Hard ceiling for the image family — dedicated because the generic 120 s ceiling sat BELOW the measured 138.3 s, making `quality=high` unreachable at any floor value (ADR-160). |
| `IMAGE_GENERATION_RESULT_DOWNLOAD_TIMEOUT_SECONDS` | `image_generation_result_download_timeout_seconds` | 60.0 s | 5.0–300.0 | `image_generation/providers/result_download.py` | Total deadline to download an image a vendor returned as a URL (Qwen, valid 24 h). The image is billed before the download starts, hence generous (ADR-305). |
| `DEVOPS_CLAUDE_TOOL_TIMEOUT_SECONDS` | `devops_claude_tool_timeout_seconds` | 120.0 s | 30.0–900.0 | `orchestration/step_timeouts.py` + `tools/devops_tools.py` | One step of an operations tool (ADR-408): the inspection follows its run for that long, less a margin, then HANDS IT OVER — the run goes on, on the host, up to `DEVOPS_COMMAND_TIMEOUT`, and its answer is told in the discussion when it ends |
| `MCP_REACT_STEP_TIMEOUT_SECONDS` | `mcp_react_step_timeout_seconds` | 300 s | 30–900 | `parallel_executor.py` + `smart_planner_service.py` | Floor for MCP iterative `*_task` steps (ReAct sub-agent loop). Raised 120→300 (ADR-100/D1): one diagram-generation LLM call alone ≈ 105 s. |
| `MCP_REACT_STEP_MAX_TIMEOUT_SECONDS` | `mcp_react_step_max_timeout_seconds` | 600 s | 60–900 | `parallel_executor.py` | Hard ceiling for MCP iterative `*_task` steps — dedicated family so the generic 120 s ceiling no longer kills legitimate multi-iteration work (ADR-100/D1). |

A tool of `TOOL_LLM_SLOTS` and an MCP `*_task` have their floor and ceiling lifted to their slots' calls through `run_bound_seconds`: a ceiling below is the environment's value, never a cut before admin-llm-config says (ADR-221 amendment 2026-11-05).

## 5. Sub-agent / browser / MCP delegated runs

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `SUBAGENT_TOOL_TIMEOUT_SECONDS` | `subagent_tool_timeout_seconds` | 180.0 s | 30.0–600.0 | `parallel_executor.py:1607` | Sub-agent step floor |
| `SUBAGENT_TOOL_MAX_TIMEOUT_SECONDS` | `subagent_tool_max_timeout_seconds` | 300.0 s | 60.0–900.0 | `parallel_executor.py:1635` | Sub-agent step ceiling |
| `MCP_TOOL_TIMEOUT_SECONDS` | `mcp_tool_timeout_seconds` | 120 s | 5–120 | mcp client | Per MCP tool call |
| `REACT_AGENT_TIMEOUT_SECONDS` | `react_agent_timeout_seconds` | 120 s | 10–600 | `utils/react_budget.py` | ReAct loop REASONING budget (compute time charged by `react_call_model`, never wall clock — ADR-170) |
| `REACT_TOOL_BUDGET_SECONDS` | `react_tool_budget_seconds` | 900 s | 30–3600 | `utils/react_budget.py` | ReAct time spent INSIDE tools. Counted apart from the reasoning budget: a delegating tool opens its own LLM loop, and one delegation at its pipeline bound would consume the whole reasoning budget (ADR-256) |

## 6. Graph / Node level

LLM-call timeouts (router, planner, response, semantic validator, …) are
managed in the `llm_config` table and the Admin > Configuration LLM UI.
They are NOT listed here. See section 12.

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `TASK_ORCHESTRATOR_EXECUTION_TIMEOUT_SECONDS` | `task_orchestrator_execution_timeout_seconds` | 600.0 s | 30.0–1800.0 | `parallel_executor.py` (wave executor) | Wired in Vague 5. Soft plan-wide budget, read between two waves and between two items of a loop played one after the other: it cuts no call short. A step it leaves unstarted is a `TIMEOUT` failure the answer tells, or goes to the pass that follows. Raised 120→600 (ADR-100/D1) so it dominates the longest per-step family ceilings (MCP react / browser / sub-agent up to 600 s). |
| `CONTEXT_RESOLUTION_TIMEOUT_MS` | `context_resolution_timeout_ms` | 500 ms | 50–10000 | `analysis/memory_resolver.py` | |
| `PLAN_PATTERN_SUGGESTION_TIMEOUT_MS` | `plan_pattern_suggestion_timeout_ms` | 100 ms | 10–5000 | `plan_pattern_learner.py` | Redis lookup, fail-open |
| `HEALTH_METRICS_HEARTBEAT_FETCH_TIMEOUT_SECONDS` | `health_metrics_heartbeat_fetch_timeout_seconds` | 2.0 s | 0.5–30.0 | `heartbeat/context_aggregator.py:1029` | Safety wrapper |

## 7. Database / Cache

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `DATABASE_POOL_TIMEOUT` | `database_pool_timeout` | 30 s | 1–300 | sqlalchemy session | Pool acquire timeout |
| `REDIS_SOCKET_TIMEOUT` | `redis_socket_timeout` | 30 s | 1–300 | redis client | Idle close |
| `REDIS_SOCKET_CONNECT_TIMEOUT` | `redis_socket_connect_timeout` | 5 s | 1–60 | redis client | Connect handshake |
| `CIRCUIT_BREAKER_TIMEOUT_SECONDS` | `circuit_breaker_timeout_seconds` | 10 s | 1–600 | `resilience/circuit_breaker.py` | Time before half-open retry |

## 8. SSE / WebSocket / streaming

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `SSE_HEARTBEAT_INTERVAL` | `sse_heartbeat_interval` | 15 s | 5–120 | `agents/api/router.py` | Backend → frontend heartbeat |
| `VOICE_WS_IDLE_TIMEOUT_SECONDS` | `voice_ws_idle_timeout_seconds` | 120 s | 30–600 | `voice/router.py` | STT WebSocket idle close |
| `VOICE_PARALLEL_TIMEOUT_SECONDS` | `voice_parallel_timeout_seconds` | `VOICE_PARALLEL_TIMEOUT_SECONDS_DEFAULT` (`core/constants.py`) | the field's bounds (`core/config/voice.py`) | `agents/services/streaming/voice_coordinator.py` | How long the answer's progressive or parallel voice may still run once the answer is complete; past it, it is cancelled, and the answer is voiced again directly unless its engine is down — a sentence sent once a failure was known failed too (ADR-082 amendment 2026-12-04) |
| `USAGE_LIMIT_WS_IDLE_TIMEOUT_SECONDS` | `usage_limit_ws_idle_timeout_seconds` | 120 s | 30–600 | `usage_limits/websocket.py:163` | Usage limit live-stream WS idle close |
| `BACKGROUND_RUNS_XREAD_BLOCK_MS` | `background_runs_xread_block_ms` | 2000 ms | 250–15000 | `infrastructure/streaming/run_stream_broker.py` | XREAD BLOCK window for run-stream subscribers (ADR-117). MUST stay well below `REDIS_SOCKET_TIMEOUT`×1000 — redis-py raises `TimeoutError` past it (POC-proven). Doubles as the subscriber keepalive cadence |
| `BACKGROUND_RUNS_STREAM_TTL_SECONDS` | `background_runs_stream_ttl_seconds` | 3600 s | 60–86400 | `infrastructure/streaming/run_stream_broker.py` | EXPIRE armed on the run stream at the terminal marker; must exceed the longest window during which a reload may still replay the run |
| `BACKGROUND_RUNS_LISTENER_TTL_SECONDS` | `background_runs_listener_ttl_seconds` | 30 s | 5–300 | `infrastructure/streaming/run_stream_broker.py` | TTL of the subscriber-presence counter gating voice synthesis; re-armed on INCR/DECR and touched ~TTL/3 by attached subscribers |
| `BACKGROUND_RUNS_CANCEL_POLL_SECONDS` | `background_runs_cancel_poll_seconds` | 1 s | 1–10 | `agents/api/background_runner.py` | Producer-side poll of the cancel signal — bounds the stop-button latency |
| `BACKGROUND_RUNS_CANCEL_TTL_SECONDS` | `background_runs_cancel_ttl_seconds` | 600 s | 30–3600 | `infrastructure/streaming/run_stream_broker.py` | Self-cleaning TTL of the cancel-signal key (producer already gone → nothing to cancel) |

### World authority and transport

Defaults and accepted bounds are defined by
[WorldSettings](../../apps/api/src/core/config/world.py), using the matching
`WORLD_*_DEFAULT` constants in `core/constants.py`. The deadlines below are
independent from the existing voice sockets and the translator's model timeout.

| Environment variable | Field | Protects |
| --- | --- | --- |
| `WORLD_AUTH_TIMEOUT` | `world_auth_timeout` | First-frame WebSocket authentication and fresh session/capability validation |
| `WORLD_SEND_TIMEOUT` | `world_send_timeout` | One outgoing snapshot write; a slow browser cannot retain a worker indefinitely |
| `WORLD_AUTHORITY_TIMEOUT` | `world_authority_timeout` | One Redis operation or CAS transition; failure suspends authority instead of using local state |
| `WORLD_POLICY_TIMEOUT` | `world_policy_timeout` | Fresh native SQL/account policy, private projections and owned preference operations |

`WORLD_TICKET_SECONDS`, `WORLD_LEASE_SECONDS`, `WORLD_QUEUE_SECONDS`,
`WORLD_OFFER_SECONDS`, `WORLD_IDLE_SECONDS` and `WORLD_STATE_SECONDS` instead
bound tickets, admission, inactivity and Redis retention. They are not socket
read timeouts. Their current values and limits live in the same settings module;
the [World guide](WORLD_PROTOTYPE.md) explains reconnect and expiry behavior.

## 9. Scheduler / background jobs

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS` | `scheduled_actions_execution_timeout_seconds` | 300 s | 30–1800 | `scheduled_action_executor.py` | One attempt of a routine, never below the model calls of one turn (`unattended_turn_seconds`, ADR-221) |
| `WORKBOARD_RUN_TIMEOUT_SECONDS` | `workboard_run_timeout_seconds` | 600 s | 30–3600 | `workboard_runner.py` | One attempt of a ticket run, never below the model calls of one turn (`unattended_turn_seconds`, ADR-221) |
| `SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES` | `scheduled_actions_stale_timeout_minutes` | 10 min | 1–120 | `scheduled_action_executor.py:402` | Recovery threshold for stuck `executing` rows |
| `DEVOPS_GATE_TIMEOUT_SECONDS` | `devops_gate_timeout_seconds` | 20.0 s | 5.0–120.0 | `infrastructure/devops/gate.py` | Reaching a host's operations gate, and a verb that gives one answer (ADR-408); a run is not bounded by it |
| `DEVOPS_COMMAND_TIMEOUT` | `devops_command_timeout` | 300 s | 30–3600 | the host kit's runner (`infrastructure/claude-cli/host/lia_ops/runner.py`) | Wall clock of one Claude CLI run, enforced ON THE HOST: the CLI and everything it started are stopped when it is reached (ADR-408) |
| `SKILLS_SCRIPT_TIMEOUT_SECONDS` | `skills_script_timeout_seconds` | 30 s | 5–120 | `skills/runner` | Skill script exec |

## 10. Locks / concurrency

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `OAUTH_REFRESH_WRITE_LOCK_TIMEOUT_MS` | `oauth_refresh_write_lock_timeout_ms` | `OAUTH_REFRESH_WRITE_LOCK_TIMEOUT_MS_DEFAULT` (ms, `core/constants.py`) | the field's bounds (`core/config/locks.py`) | `domains/connectors/oauth_refresh.py` | Longest wait of one refresh-door transition (the conditional write, the verified revocation) for its row (audit AC-029); past it a write is abandoned — the caller is served the new token unstored — and a revocation is reported as a failure |
| `DATABASE_LOCK_TIMEOUT_MS` | `database_lock_timeout_ms` | `DATABASE_LOCK_TIMEOUT_MS_DEFAULT` (ms, `core/constants.py`) | the field's bounds (`core/config/database.py`) | `infrastructure/database/server_bounds.py` | PostgreSQL `lock_timeout` every application connection starts with (audit AC-028); 0 = the server's own setting; a transaction may tighten it with `SET LOCAL`; reaching it is counted (`db_bound_reached_total`) |
| `DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS` | `database_idle_in_transaction_timeout_ms` | `DATABASE_IDLE_IN_TRANSACTION_TIMEOUT_MS_DEFAULT` (ms, `core/constants.py`) | the field's bounds (`core/config/database.py`) | `infrastructure/database/server_bounds.py` | PostgreSQL `idle_in_transaction_session_timeout` (audit AC-028, ADR-304): the server ends a session idle inside a transaction past it; 0 = the server's own setting; the migration engine and the LangGraph pools carry neither bound |
| `BACKGROUND_RUNS_ACTIVE_TTL_SECONDS` | `background_runs_active_ttl_seconds` | `DEFAULT_BACKGROUND_RUNS_ACTIVE_TTL_SECONDS` (`core/constants.py`) | 5–120 | `infrastructure/streaming/runtime_redis.py`, `agents/api/stream_relay.py` | Heartbeat age past which a reattached subscriber stops reading a running execution as alive, and the TTL of its Redis write grant (ADR-117 Lot 2). It frees no account: occupancy is SQL (ADR-378), released by the owner's close or the recovery runbook |
| `BACKGROUND_RUNS_HEARTBEAT_SECONDS` | `background_runs_heartbeat_seconds` | `DEFAULT_BACKGROUND_RUNS_HEARTBEAT_SECONDS` (`core/constants.py`) | 1–60 | `infrastructure/streaming/run_admission.py` | Owner heartbeat renewing the execution's SQL supervision and Redis write grant; boot-time validator enforces `heartbeat <= active_ttl / 2` (a single missed beat must not expire a healthy run's grant) |

## 11. Lifecycle (startup / shutdown)

| Env var | Field | Default | Range | Used in | Notes |
| --- | --- | --- | --- | --- | --- |
| `BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS` | `background_runs_drain_timeout_seconds` | `DEFAULT_BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS` (`core/constants.py`) | 5–300 | `startup/shutdown.py` (ADR-123) / `infrastructure/streaming/run_admission.py` | How long the executions a worker holds are left to end on their own on shutdown (ADR-117); those still running are then stopped and joined within a further `EXECUTION_STOP_JOIN_SECONDS`, and the worker names what it leaves open within `EXECUTION_REPORT_TIMEOUT_SECONDS` (amendment 2026-12-04). Drain + stop + generic-task timeouts must stay below the compose `stop_grace_period` of every service running the API (`api` in `docker-compose.prod.yml` and `docker-compose.dev.yml`, `demo-instance-api` in `docker-compose.demo-instance.yml`), held by `test_graceful_shutdown_budget_guard.py` |
| `SHUTDOWN_BACKGROUND_TASKS_TIMEOUT_SECONDS` | `shutdown_background_tasks_timeout_seconds` | `DEFAULT_SHUTDOWN_BACKGROUND_TASKS_TIMEOUT_SECONDS` (`core/constants.py`) | 1–120 | `startup/shutdown.py` (ADR-123) / `infrastructure/async_utils.py` | Max wait for generic fire-and-forget tasks (memory/interest extraction, warmups) after the executions' drain |

> *Remaining candidates flagged in audit V3 — Vague 6: PostgreSQL*
> *`statement_timeout`, FastAPI lifespan startup wrap, MCP `session.close()`*
> *shutdown wrap, sub-agent / browser / MCP ReAct loop temporal guards.*

## Annex A — LLM-related (out-of-scope)

These timeouts are managed via the `llm_config` table (database) and exposed
in the Admin > Configuration LLM UI. **Do not migrate these to environment
variables**: per-LLM-type tuning (router vs planner vs response vs query
analyzer …) requires per-row granularity that env vars cannot offer.

| Constant | Default | Owner |
| --- | --- | --- |
| All `timeout_seconds` rows in `llm_config/constants.py` | per slot | `llm_config` BDD |

Every `asyncio.wait_for` around a model call reads the slot through
`llm_call_timeout_seconds`, and a bound around work that calls a model yields to
it through `run_bound_seconds` (ADR-221 amendment 2026-11-05, guard
`test_llm_wall_clock_guard.py`): the value displayed is the value applied.

## Annex B — Frontend-side timeouts

The frontend has its own timing constants in `apps/web/src/constants/timing.ts`.
They are **not part of the backend `Settings` surface** but are mirrored here
so operators have a single map of every wall-clock budget at any layer of the
stack.

| Constant | Default | Module / role |
| --- | --- | --- |
| `REFRESH_INTERVALS.USER_STATISTICS` | 30 000 ms | Polling cadence for the user-stats card |
| `REFRESH_INTERVALS.CHAT_RECONNECT` | 5 000 ms | Backoff between chat-stream reconnect attempts |
| `REFRESH_INTERVALS.HEARTBEAT` | 15 000 ms | SSE keepalive (must match backend) |
| `REFRESH_INTERVALS.CONVERSATIONS` | 60 000 ms | Conversation-list polling fallback |
| `TIMEOUTS.OAUTH_REDIRECT` | 3 000 ms | UX delay after successful OAuth |
| `TIMEOUTS.API_REQUEST` | 30 000 ms | `fetch` per-request abort budget — paired with backend `DEFAULT_TOOL_TIMEOUT_MS` |
| `TIMEOUTS.SSE_RECONNECT` | 5 000 ms | Delay before reconnecting a dropped SSE stream |
| `TIMEOUTS.TOOL_APPROVAL` | 300 000 ms | Inactivity timer on the HITL approval modal |
| `TIMEOUTS.SEARCH_DEBOUNCE` | 300 ms | Per-keystroke debounce on search inputs |
| `SSE_CONFIG.RETRY_INTERVAL` | 5 000 ms | EventSource `retry` field |
| `SSE_CONFIG.MAX_RETRIES` | 3 | Reconnect cap before surfacing an error |
| `SSE_CONFIG.HEARTBEAT_INTERVAL` | 15 000 ms | Must match backend `SSE_HEARTBEAT_INTERVAL` |
| `DURATIONS.TOAST` | 5 000 ms | Toast auto-dismiss |
| `DURATIONS.MIN_LOADING` | 200 ms | Anti-flash floor on loading indicators |
| `DURATIONS.MODAL_TRANSITION` | 150 ms | Modal open/close transition |

Cross-stack pairs to keep in sync when tuning either side:
- Backend `HTTP_TIMEOUT_SSE_POLLING` (30 s) ↔ frontend `SSE_CONFIG.HEARTBEAT_INTERVAL` (15 s)
  — backend MUST send the keepalive at least twice per client retry window.
- Backend `DEFAULT_TOOL_TIMEOUT_MS` (30 000) ↔ frontend `TIMEOUTS.API_REQUEST` (30 000)
  — frontend should match or slightly exceed the backend tool floor.
- Backend `llm_config` row `radio_translator` (its `timeout_seconds`, set in the LLM admin) ↔
  frontend `RADIO_ARTICLE_TIMEOUT_MS` (`apps/web/src/lib/constants.ts`) — the radio page waits
  for an article's translation past the slot's bound, which stays under the edge proxy's
  documented 100 s read timeout (a plain request, no stream; ADR-324 decision 29).

## Annex C — Known gaps deferred to a future Vague 6

The following timeouts are known to exist (or be missing) but were
intentionally left untouched by Vagues 1–5 because they require either a
schema migration, cross-layer coordination, or a product decision. Tracking
them here so the next wave can pick them up explicitly.

| # | Gap | Where it lives | Why deferred |
|---|-----|----------------|--------------|
| C1 | `postgres_statement_timeout` | PostgreSQL session-level setting (asyncpg `server_settings`) | Requires a connection-string change + per-pool tuning; out of `.env` scope today. |
| C2 | `app_startup_timeout_seconds` / `app_shutdown_timeout_seconds` | `main.py` lifespan context | No clean Pydantic surface yet; needs a small `LifecycleSettings` module. |
| C3 | `mcp_session_close_timeout_seconds` | `infrastructure/mcp/client_manager.py` | Currently inlined; ADR-079 follow-up. |
| C4 | Sub-agent / browser / MCP nested-ReAct temporal guards | `subagent_runner.py`, `browser_react_loop.py`, `mcp_react_loop.py` | Inner-loop wall-clock caps (per-iteration) distinct from the outer step timeout. Warrants a dedicated nested-ReAct timeout family. |
| C5 | Frontend chat SSE watchdog | `apps/web/src/lib/api/chat.ts` / `useChat.ts` | A long-running SSE without a server keepalive currently waits indefinitely. Needs a client-side dead-stream detector tied to `SSE_CONFIG.HEARTBEAT_INTERVAL`. |
| C6 | APScheduler per-job timeout | `infrastructure/startup/schedulers.py` | APScheduler natively supports `misfire_grace_time` but not a per-job hard timeout. Workaround would wrap the job callable in `asyncio.wait_for`. |
| ~~C7~~ | ~~`parallel_execution_global_timeout_total{plan_outcome}` regression test~~ | `tests/unit/domains/agents/orchestration/test_parallel_executor_global_timeout.py` | **Resolved in v1.20.6**: 2 unit tests (`test_global_timeout_fires_immediately_with_zero_budget`, `test_global_timeout_does_not_fire_with_generous_budget`) cover both increment and no-false-positive paths. |

## Known conflicts

### G1 — Currency API duplicate (resolved in Vague 4)

Two Settings fields used to point at the same constant:

- `http_timeout_currency_api` (`connectors.py`) — never read.
- `currency_api_timeout_seconds` (`advanced.py`) — actually used in
  `currency_api.py:65`.

`http_timeout_currency_api` and the env line `HTTP_TIMEOUT_CURRENCY_API` were
removed in Vague 4. Operators MUST use `CURRENCY_API_TIMEOUT_SECONDS`.

### G2 — Brave search cascade inversion (resolved in Vague 1)

The job-level wrapper `BRAVE_SEARCH_ENRICHMENT_TIMEOUT` (3.0 s) used to fire
**before** the per-request HTTP timeout `HTTP_TIMEOUT_BRAVE_SEARCH` (5.0 s),
so the HTTP-level value was mathematically unreachable. The job-level
default was raised to **8.0 s** (`> HTTP * 1.5`) and made tunable via
`BRAVE_SEARCH_ENRICHMENT_TIMEOUT_SECONDS`. Both env vars MUST stay in the
relation `enrichment_timeout >= http_timeout * 1.5`; operators changing
either one should verify the relation.

### G3 — `MCP_DEFAULT_TIMEOUT_SECONDS` overload

The constant `MCP_DEFAULT_TIMEOUT_SECONDS` is used both as the default for
the global Pydantic Field `mcp_tool_timeout_seconds` AND as the default for
the per-server DB column `user_mcp.timeout_seconds`. Not a duplicate, but
the dual usage is documented inline in `constants.py` to avoid future
confusion.

## Wave-by-wave changelog

### Vague 1 — HTTP external timeouts migration

Migrated to `Settings` + `.env`:

- `http_timeout_perplexity`, `http_timeout_weather`, `http_timeout_wikipedia`,
  `http_timeout_brave_search`, `brave_search_enrichment_timeout_seconds`,
  `ollama_discovery_timeout_seconds`, `web_fetch_timeout_seconds`.

Bug fix: G2 (Brave cascade inversion) — enrichment timeout raised from 3.0 s
to 8.0 s. Behavior change is intentional but conservative (operators losing
hits at 3.0 s today will see them succeed; nothing slower than 8.0 s gets
through where it didn't before).

### Vague 2 — Connectors / locks / SSE / scheduler

Migrated:

- `http_timeout_connector_standard`, `http_timeout_connector_long`,
  `http_timeout_conditional_eval`, `http_timeout_sse_polling`,
  `oauth_lock_timeout_seconds` (removed 2026-10-23 with the lock it bounded, audit
  AC-029), `mcp_oauth_http_timeout_seconds`,
  `hue_pairing_timeout_seconds`, `usage_limit_ws_idle_timeout_seconds`,
  `health_metrics_heartbeat_fetch_timeout_seconds`,
  `scheduled_actions_execution_timeout_seconds`,
  `scheduled_actions_stale_timeout_minutes`.

New Pydantic modules introduced: `LocksSettings` (`config/locks.py`),
`SchedulerSettings` (`config/scheduler.py`). Both registered in the Settings
MRO.

### Vague 3 — Tools

Migrated: `default_tool_timeout_seconds`, `max_tool_timeout_seconds`,
`default_tool_timeout_ms`, `browser_tool_timeout_seconds`,
`max_browser_tool_timeout_seconds`, `browser_default_timeout_ms`.

Magic numbers extracted: `image_generation_tool_timeout_seconds` (was inline
`90.0` at `parallel_executor.py:1609`), `devops_claude_tool_timeout_seconds`
(was inline `120.0` at `parallel_executor.py:1610`).

### Vague 4 — Hygiene

Removed dead code: `HTTP_TIMEOUT_PROMPT_REGISTRY`,
`BACKGROUND_TASK_TIMEOUT_DEFAULT`.

Resolved G1: removed `http_timeout_currency_api` Field +
`HTTP_TIMEOUT_CURRENCY_API` env line; the surviving setting is
`currency_api_timeout_seconds` / `CURRENCY_API_TIMEOUT_SECONDS`.

### Vague 5 — Orphan wiring

Wired `task_orchestrator_execution_timeout_seconds` as a
wall-clock cap around the wave gather in `parallel_executor.py`.
Behavior change: multi-step plans now abort cleanly past the configured
budget instead of running forever. Default value (120 s) unchanged from
prior — the field was previously inert.

`hitl_max_wait_seconds`: removed on 2026-12-04, see *Pending decisions* below.

## Pending decisions

- **HITL max wait** — decided 2026-12-04: **removed** (ADR-107 amendment
  2026-12-04 b). A pending question already ends with its Redis record, which
  lives `HITL_PENDING_DATA_TTL_SECONDS` (3600 s); the second bound, which
  nothing ever read, left with the other unread settings. An explicit
  auto-cancel remains possible as a product decision. The options were:
  - **(a) Wire** as a hard cap on HITL pending state: a HITL session left
    pending past `hitl_max_wait_seconds` is auto-cancelled (state moved
    back to a graceful "abandoned" terminal). Preserves resources, predictable
    UX. Requires touching the HITL resumption flow (`hitl/resumption_strategies`)
    plus a probable migration to persist the deadline.
  - **(b) Remove** if the product position is "HITL stays pending until the
    user acts, no auto-timeout". Then drop the Field, the constant, the
    env lines, and document the decision.
  See audit V3 for context.
