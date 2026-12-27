# Getting Started - LIA

> Complete guide to install, configure, and get started with LIA — Multi-Agent AI Assistant.
> Start from the guided installer and the checked-in environment examples. Installer defaults are validated against the application's Settings; runtime model assignments and user preferences can differ between deployments. Review your instance's configuration before starting it.
> The guided production installer leaves optional browser Firebase settings empty. Enabling observability generates Grafana credentials in the private root `.env`; existing non-empty credentials survive retries and reconfiguration. Manual observability setups must supply a strong private Grafana password before enabling the profile.

**Version**: 4.0
**Last Updated**: 2026-11-01
**Compatibility**: LIA v7.2.0

## Table of Contents

For the optional News workspace, start with the [user guide](guides/GUIDE_NEWS.md) and [operational contract](technical/NEWS.md). Enable the deployment capability deliberately, then let each account choose its own sources and collection/AI preferences.

- [Project Overview](#project-overview)
- [Prerequisites](#prerequisites)
- [Step-by-Step Installation](#step-by-step-installation)
- [Environment Configuration](#environment-configuration)
- [Starting the Services](#starting-the-services)
- [First Steps](#first-steps)
- [External Platform Setup](#external-platform-setup)
- [Feature Configuration Reference](#feature-configuration-reference)
- [LLM Configuration](#llm-configuration)
- [Python Dependency Management](#python-dependency-management)
- [Running Tests](#running-tests)
- [Troubleshooting](#troubleshooting)
- [Production Deployment](#production-deployment)
- [Next Steps](#next-steps)
- [Final Checklist](#final-checklist)

---

## Project Overview

**LIA** is a multi-agent conversational AI assistant built with **FastAPI**, **Next.js** and **LangGraph**. It orchestrates 300+ exposed tools across 20+ domains: Google, Microsoft and Apple services (contacts, emails, calendar, files, tasks), plus Places, Routes, Weather, Wikipedia, Perplexity, Brave Search, web fetch, browser control, Philips Hue, image generation and per-user MCP servers.

Three mode choices in the chat header's menu, served by two execution engines:

- **Pipeline mode** (default) — deterministic and economical: Router → Planner → Semantic Validator → Task Orchestrator → Tools → Response. Roughly 4-8× fewer tokens than ReAct.
- **ReAct mode** — autonomous iterative reasoning loop for exploratory or ambiguous queries.
- **Automatic mode** — the router picks one of the two engines for each request, completeness first ([ADR-390](architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)); a small badge under the answer says which one ran.

Both engines converge on the same streaming response (SSE) and the same HITL (Human-in-the-Loop) approval system.

The guided self-host installer asks whether to offer the **personal radio**. It is off on a fresh guided installation until the operator opts in: programmes are produced on demand in the existing API service using the configured writing and voice providers, and their cost is charged to the listener. The installer sets `RADIO_ENABLED` from that answer; no extra Compose service or boot step is needed. Configure the radio model and voice slots in the Admin UI before enabling it. See [the self-hosting guide](guides/GUIDE_SELF_HOSTING.md) and [radio design](technical/RADIO.md).

The **speaking avatar** is also optional: the installer leaves `AVATAR_ENABLED=false` unless the operator chooses to offer it. Each person then connects their own Simli key and explicitly enables the avatar in Settings. The installer emits the finite session, idle, connection, HTTP and validated-presence bounds declared by [the avatar configuration](../apps/api/src/core/config/avatars.py); no instance Simli key or additional Compose service is needed. The API controls the signalling/audio relay; any reverse proxy must forward WebSocket upgrades for `/api/v1/avatars/ws`, as for the existing voice WebSocket. An open session can consume that person's Simli credits during silence, and the window's stop control shows confirmed or pending closure. See [the speaking-avatar guide](technical/SPEAKING_AVATAR.md).

**LIA World is optional.** The installer asks whether to offer it and leaves
`WORLD_ENABLED=false` until the operator opts in. The native administrator
capability switch and each person's presence consent still apply. Existing
PostgreSQL and Redis services own its admission, movement and private message
fences; the browser draws the scene, so no additional Compose service or
instance credential is needed. The normal boot migrations include World and
the native model registry supplies its translator slot. A reverse proxy must forward WebSocket upgrades
for `/api/v1/world/ws`. Configure the `world_message_translator` slot and its
provider key before offering paid translation, which always requires consent
and uses native spending limits. The companion's remarks are written by the
`world_companion_remarks` slot (`WORLD_REMARKS_ENABLED`, on by default): give it a
model the same way, or switch it off and the authored lines speak. Full environment examples explicitly enable
World; the guided installer and minimal production template keep it off by
default. See [World activation, architecture and qualification limits](technical/WORLD_PROTOTYPE.md).

**Writing, the personal growth spaces, Media, News and LIA's own mailbox are optional.** The installer asks about each and leaves them off until the operator opts in: `writing` sets `WRITING_ENABLED` and `WRITING_DOCX_ENABLED` (Word editing self-hosts SuperDoc's DOCX engine, a separately licensed proprietary component fetched at build time), `personal_growth` sets `FOCUS_ENABLED`, `FOCUS_COACHING_ENABLED`, `THEATRE_ENABLED` and `LANGUAGE_QUARTER_ENABLED`, `media` sets `MEDIA_ENABLED` and `MEDIA_AI_ENABLED`, `news` sets `NEWS_ENABLED` and `NEWS_AI_ENABLED`, and `lia_mailbox` sets `LIA_MAILBOX_ENABLED` (LIA's own mailbox, connected through the Google OAuth client set up after installation). Media then asks for the instance's TMDB key, hidden and optional: skipped, the TV guide works and the cinema says it is not configured. None of them adds a Compose service or a boot step; the ordinary migrations create their tables and their model slots come from the native registry. See [Writing](technical/WRITING_WORKSPACE.md), [Focus](technical/FOCUS.md), [Theatre](technical/THEATRE.md), [Language Quarter](technical/LANGUAGE_QUARTER.md), [Media](technical/MEDIA.md) and [News](technical/NEWS.md).

**Composio and external access are optional.** The installer asks about each and leaves them off until the operator opts in: `composio` sets `COMPOSIO_ENABLED` (each person then connects the apps of their own Composio project with their own Composio key; no instance key) and `external_access` sets `EXTERNAL_ACCESS_ENABLED` (each person's own devices then talk to LIA in plain text over REST, each with a revocable key; the API must be reachable from those devices). When external access and Live are both offered, `external_audio_direct` sets `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED`: a device of the person's own, such as the LIA companion (an ESP32-S3 board, firmware in `devices/companion`), then holds their Live direct session with a key of its own. None adds a Compose service or a boot step. See [MCP integration](technical/MCP_INTEGRATION.md) and [external access](technical/EXTERNAL_ACCESS.md).

**Interactive place maps are optional.** At initial setup, the installer can collect a browser Maps API key and a production Cloud map ID together. Leave both empty to skip; the Position card still lists the places. These inputs stay in the private `.env`, outside public installer state and LLM bootstrap data. Restrict the browser key by HTTP referrer and API; enable the required Google Maps services in your own project. Do not use `DEMO_MAP_ID` in production. Later changes are made in that private environment file; the installer preserves existing operator values. Loading the interactive map requires a click after its cost is shown. No additional service or migration is needed. See [HTML cards](technical/HTML_CARDS.md).

**The anti-robot check is optional.** When LIA is reached on a public domain, the installer can collect a Cloudflare Turnstile site key and secret key together; leave both empty to skip. With both, it writes `TURNSTILE_ENABLED=true` and the two keys to the private `.env`, outside public installer state: sign-up, sign-in and the password-reset request then carry Cloudflare's check, and when Cloudflare gives no usable answer only the sign-in proceeds. Create the widget in your own Cloudflare account for your sites' hostnames, and never use Cloudflare's testing keys in production. See [ADR-364](architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md).

**JEV decisions are optional after installation.** The installer leaves every JEV use off; there is no additional Compose service or bootstrap step. To use one, configure a TypeSafe (Jev) provider key, a decision model and its price in Administration, then enable that use and the general switch under **JEV integrations**. An uncertain decision uses LIA's existing path; both a paid attempt and its fallback count toward spending limits. See the [integration guide](technical/JEV_INTEGRATION.md).

Fresh installations leave `OPENAI_ORGANIZATION_ID` and `FIREBASE_PROJECT_ID` empty; no operator identity is borrowed from a development instance. Configure them only for your own integration. Existing operator overrides survive reconfiguration.

For ElevenLabs and Fish Audio speech, `ELEVENLABS_TTS_MAX_CONCURRENCY` and `FISHAUDIO_MAX_CONCURRENCY` are rendered at the application default on a fresh guided install. Set each at or below your account's concurrency allowance before using that engine. The limits are shared across API workers and speech surfaces (Fish Audio's also covers its transcription and voice design); Edge TTS remains the free default.

### Key Figures

| | |
|---|---|
| Tool domains | 38 (routable domains of `DOMAIN_REGISTRY`, measured 2026-12-03) |
| Tools | 377 (native tool manifests in the catalogue, measured 2026-12-13) |
| LLM providers (text) | 7 — OpenAI, Anthropic, DeepSeek, Google Gemini, Qwen, Perplexity, Ollama |
| Voice providers | ElevenLabs (STT/TTS), Fish Audio (STT/TTS), Edge TTS (free), OpenAI (STT/TTS), Gemini TTS + local Whisper STT |
| Configurable model and decision slots | [Model registry](../apps/api/src/domains/llm_config/constants.py) and [native JEV usages](../apps/api/src/domains/llm_config/jev_registry.py), administered per slot |
| UI languages | 6 — fr, en, es, de, it, zh |
| Prometheus metrics | 730 |
| Grafana dashboards | 35 |
| Built-in FAQ knowledge base | 709 questions in six languages; the English help corpus is indexed at startup |

### Technical Architecture

| Layer | Technologies | Versions |
|-------|--------------|----------|
| **Backend** | FastAPI + LangGraph + SQLAlchemy | FastAPI 0.163.2, LangGraph 1.3.0, LangChain 1.5.3, SQLAlchemy 2.0.59, Python 3.14 |
| **Frontend** | Next.js + React + TailwindCSS | Next.js 16.5.2, React 19.3.1 |
| **Database** | PostgreSQL + pgvector | PostgreSQL 16 (`pgvector/pgvector`, pinned by version and digest) |
| **Cache/Sessions** | Redis | Redis 7.4 |
| **Observability** | Prometheus + Grafana + Loki + Tempo (+ Langfuse in dev) | Prometheus 3.17.0, Grafana 12.4.11, Loki 3.7.8, Tempo 2.10.8 |
| **Backups** | pg_dump sidecar with 3-tier rotation | `postgres-backup-local` (its `16-alpine` build, pinned) |

### Capabilities & Integrations

| Capability | Description | Integration |
|--------|-------------|-----------|
| **Contacts** | Contact management | Google People API / Microsoft Graph / Apple CardDAV |
| **Emails** | Read/send/organize emails | Gmail API / Microsoft Graph / Apple IMAP-SMTP |
| **Calendar** | Event management | Google Calendar API / Microsoft Graph / Apple CalDAV |
| **Files** | Browse, read, organise, share | Google Drive API / Microsoft Graph |
| **Tasks** | Task management | Google Tasks API / Microsoft To Do |
| **Places** | Location search | Google Places API (New) |
| **Routes** | Directions and itineraries | Google Routes API |
| **Weather** | Real-time weather, forecast, air quality, pollen, official alerts | Google Weather, Air Quality and Pollen APIs on the instance's `GOOGLE_API_KEY` (no per-user key) |
| **Wikipedia** | Encyclopedia search | Wikipedia API |
| **Perplexity** | AI-powered web search | Perplexity API |
| **Brave Search** | Web search | Per-user API key connector |
| **Instance web search** | Web links for accounts with no search key | SearXNG, a bundled service the operator runs (ADR-382) |
| **ntfy notifications** | LIA's notifications in the ntfy app, without Google | The instance's own ntfy server (an optional bundled service) or a public one (ADR-391) |
| **Web Fetch** | Web page extraction | Built-in |
| **Browser Control** | Autonomous interactive browsing | Playwright + ReAct agent |
| **Smart Home** | Philips Hue lights | Local press-link or remote OAuth2 |
| **Telegram** | Bidirectional chat channel (text, voice, HITL) | Telegram Bot API |
| **Health Metrics** | iPhone Shortcuts ingestion + insights | Token-authenticated API |
| **Image Generation** | AI image creation/editing | OpenAI GPT Image, Qwen Image 3.0, Gemini Nano Banana 2.1 (admin catalogue) |
| **MCP** | External tool servers (admin + per-user, OAuth 2.1) | Model Context Protocol |
| **Sandboxed Python** | Short scripts the autonomous mode writes and runs to compute, diagnose, fill a gap or transform | Skills sandbox (Docker; offline, or the web through one egress proxy the person's grants and connectors permit — ADR-298) |

Beyond integrations, LIA ships assistant-level systems configured later in this guide: long-term memory, interest learning, personal journals, psychological state (Psyche), proactive Heartbeat notifications, Today Briefing home page, RAG knowledge spaces, sub-agents, skills, scheduled actions and per-user usage limits.

---

## Prerequisites

### Operating System

| OS | Version | Notes |
|----|---------|-------|
| **Linux** | Ubuntu 22.04+, Debian 11+, Fedora 38+ | Native, best performance |
| **macOS** | 12 (Monterey)+ | Docker Desktop required |
| **Windows** | 10/11 | Docker Desktop (WSL2) — the reference dev setup |

Production reference platform: Raspberry Pi 5 (linux/arm64) — all images are multi-arch (amd64 + arm64).

### Required Tools

| Tool | Minimum Version | Installation | Verification |
|------|-----------------|--------------|--------------|
| **Python** | 3.14+ | [python.org](https://www.python.org/) | `python --version` |
| **Node.js** | 24.x (LTS) | [nodejs.org](https://nodejs.org/) | `node --version` |
| **pnpm** | 10.x+ | `npm install -g pnpm` | `pnpm --version` |
| **Docker** | 24.x+ | [docker.com](https://www.docker.com/) | `docker --version` |
| **Docker Compose** | 2.x+ | Included with Docker Desktop | `docker compose version` |
| **Git** | 2.40+ | [git-scm.com](https://git-scm.com/) | `git --version` |
| **Task** | 3.x+ | [taskfile.dev](https://taskfile.dev/installation/) | `task --version` |

> **Task is the project's build tool** — every workflow command (`task setup`, `task dev`, `task test:*`, `task db:*`) is defined in `Taskfile.yml`. Manual equivalents are given where useful, but installing Task is strongly recommended.

### Optional Tools

| Tool | Usage | Installation |
|------|-------|--------------|
| **uv** | Regenerating Python lockfiles (`task deps:lock`) — not needed to install/run | [astral.sh/uv](https://docs.astral.sh/uv/) |
| **SOPS + Age** | Encrypting production secrets | `brew install sops age` / `choco install sops age` |
| **jq** | JSON parsing (logs) | `apt install jq` / `brew install jq` |
| **Redis CLI** | Debug cache & sessions | `apt install redis-tools` |

### Required API Accounts

#### Mandatory

| Service | Usage | Sign Up |
|---------|-------|---------|
| **At least one LLM provider** | Configured via Admin UI after first login (keys encrypted in DB) | OpenAI / Anthropic / DeepSeek / Gemini / Qwen — see [LLM Configuration](#llm-configuration) |

> The guided installer asks for **Anthropic and DeepSeek** keys because both are required by the current reference core configuration, then for an optional **Google Gemini** key — memory recall and searches by meaning run on it, and the final report names what stays degraded without it. The manual setup can use another provider once every required slot is repointed in the Admin UI. Image generation waits for an OpenAI key and premium voices for their provider's; both remain optional.

#### Optional (Depending on Features)

| Service | Usage | Sign Up |
|---------|-------|---------|
| **Google Cloud** | Google OAuth login + Google connectors + Places/Routes/Weather | [console.cloud.google.com](https://console.cloud.google.com/) |
| **Microsoft Azure** | Microsoft 365 connectors (Outlook, Calendar, Contacts, To Do, OneDrive) | [portal.azure.com](https://portal.azure.com/) |
| **Firebase** | Push notifications (FCM) | [console.firebase.google.com](https://console.firebase.google.com/) |
| **ElevenLabs** | Premium STT (Scribe) + TTS | [elevenlabs.io](https://elevenlabs.io/) |
| **Fish Audio** | Premium TTS (S2, S3, drama-3) + STT + voice cloning and design | [fish.audio](https://fish.audio/) |
| **Perplexity** | AI-powered web search | [perplexity.ai/settings/api](https://www.perplexity.ai/settings/api) |
| **Telegram** | Multi-channel chat (bot via @BotFather) | [t.me/BotFather](https://t.me/BotFather) |
| **Simli** | Speaking avatar — each person connects their own key and opts in in Settings | [simli.com](https://www.simli.com/) |

---

## Step-by-Step Installation

### Step 1: Clone the Repository

```bash
git clone https://github.com/jgouviergmail/LIA-Assistant.git lia
cd lia
git branch  # Should display: * main
```

### Step 2: Full Setup with Task (Recommended)

```bash
# Backend venv + lockfile install, frontend pnpm install, git hooks
task setup
```

This runs three sub-tasks you can also invoke individually: `task setup:backend`, `task setup:frontend`, `task setup:hooks`.

<details>
<summary><strong>Manual equivalent (without Task)</strong></summary>

#### Backend (from `apps/api/`)

```bash
cd apps/api

# Create the Python 3.14 virtual environment (named .venv)
python -m venv .venv

# Activate it
source .venv/bin/activate        # Linux/macOS
.venv\Scripts\Activate.ps1       # Windows PowerShell

# Install from the compiled universal lockfile (reproducible, hash-verified — ADR-112)
pip install --require-hashes -r requirements-dev.lock.txt
```

> **Do not** `pip install -r requirements.txt` — the `requirements*.txt` files are *intent manifests* with loose pins. Every environment (prod image, dev container, CI, local venv) installs from the compiled lockfiles `requirements.lock.txt` (runtime) / `requirements-dev.lock.txt` (dev). See [Python Dependency Management](#python-dependency-management).

#### Frontend (from `apps/web/`)

```bash
cd ../web
pnpm install
pnpm list next  # next 16.2.7
```

#### Git hooks

```bash
git config core.hooksPath .github/hooks
```

</details>

**Estimated time**: 4-6 minutes depending on connection speed.

### Step 3: Configure Environment Variables

```bash
# From the project root
cp .env.example .env
```

Then edit `.env` — see [Environment Configuration](#environment-configuration) for the mandatory minimum and key generation.

> **Single `.env` file**: all variables — backend, frontend `NEXT_PUBLIC_*`, observability — live in the **root `.env`**. Both the `api` and `web` containers load it via `env_file`. There is no `apps/web/.env.local` in the Docker workflow.

### Step 4: Start the Docker Infrastructure

```bash
# Start the dev environment — 20 services (foreground: task dev)
task dev:detach
# equivalent: docker compose -f docker-compose.dev.yml up -d --build

# Optional: start WITH the Langfuse LLM-tracing stack (6 extra services, opt-in compose profile)
task dev:langfuse

# Verify all services are "healthy"
docker compose -f docker-compose.dev.yml ps

# Follow logs
docker compose -f docker-compose.dev.yml logs -f api
```

See [Launched Docker Services](#launched-docker-services) for the full service/port table.

### Step 5: Apply Migrations

```bash
task db:migrate
# equivalent: cd apps/api && alembic upgrade head   (venv activated)
```

> Migrations are also applied automatically when the API container starts; running them explicitly here makes the first boot deterministic.

### Step 6: Create the Admin User and Seed Data

```bash
# Option A: Full reset (drop + migrate + admin + seed + SQL seeds) — recommended for first setup
task db:reset

# Option B: Step by step
task db:create-admin     # Creates admin user (admin@example.com / admin123)
task db:seed             # Seeds dev users and connectors
task db:seed:sql         # Seeds personalities and LLM pricing data

# Option C: Custom admin credentials
task db:create-admin -- --email you@example.com --password YourSecurePassword123
```

**Default admin account** (created by `task db:create-admin`):

| Field | Value |
|-------|-------|
| Email | `admin@example.com` |
| Password | `admin123` |
| Role | Superuser (full admin access) |

> **Important**: Change the default admin password after first login (Settings > Account).

> **Note**: `task db:seed:sql` populates assistant personalities and LLM pricing data. Without it, the assistant has no personality and cost tracking cannot price calls. This task targets the **dev** database directly; the production equivalent is the explicit `APPLY_SEEDS=true` procedure described in [Reference Content on a Fresh Production Install](#reference-content-on-a-fresh-production-install).

> **Note**: The built-in FAQ knowledge base (200+ Q/A) is automatically indexed at app startup. Manual re-indexation: `task db:seed:system-rag`.

### Step 7: Configure an LLM Provider Key (Mandatory First-Run Step)

LLM API keys are **not** read from `.env` in normal operation — they are managed in the database, encrypted (Fernet), via the Admin UI:

1. Open https://localhost:3000 and accept the self-signed certificate (dev serves HTTPS)
2. Also open https://localhost:8000/docs once and accept the API certificate
3. Log in with the admin account
4. Go to **Settings > Administration > LLM Configuration**
5. In **Provider Keys**, enter the API key for at least one provider (e.g. OpenAI)
6. Changes are hot-reloaded across workers — no restart needed

`.env` keys (e.g. `OPENAI_API_KEY`) are only a **fallback** used when no database key exists for a provider.

### Step 8 (later): moving this installation to a newer release

Installing is one procedure; upgrading is another, and the installer owns only
the first — `./install.sh --resume` is fail-closed and will refuse once the
release files change, which is the guard working rather than a defect. The
written upgrade procedure lives in
[GUIDE_SELF_HOSTING.md — Upgrading to a newer release](./guides/GUIDE_SELF_HOSTING.md#upgrading-to-a-newer-release).

Its first step is the database backup, and that ordering is not a style
preference: migrations are applied by the API container's entrypoint the moment
it starts, and this project ships no downgrade path.
The entrypoint resolves the effective number of serving workers from its
Uvicorn arguments before enabling multiprocess metrics; reload mode serves
from one process. The installer waits for the application's `/ready` response
after both the first start and the post-bootstrap API recreation, so a running
container alone is never treated as an installed service.

---

## Environment Configuration

### Generating Cryptographic Keys

```bash
# SECRET_KEY (JWT & sessions, 32+ chars)
openssl rand -base64 32

# FERNET_KEY (encryption of OAuth credentials and provider API keys)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# REDIS_PASSWORD / POSTGRES_PASSWORD
openssl rand -base64 16
```

### Minimum Configuration (`.env`)

The mandatory variables, with the production-proven values as reference (`ENVIRONMENT`, `DEBUG`, `LOG_LEVEL` and URLs are the only ones that differ between dev and prod):

```bash
# ============================================================================
# [01] ENVIRONMENT
# ============================================================================
ENVIRONMENT=development          # production in prod
DEBUG=true                       # false in prod
LOG_LEVEL=DEBUG                  # INFO in prod

# ============================================================================
# [02] SECURITY & AUTHENTICATION (MANDATORY — generate unique values!)
# ============================================================================
SECRET_KEY=CHANGE_ME_MIN_32_CHARS          # openssl rand -base64 32
ALGORITHM=HS256                            # HMAC only: HS256 / HS384 / HS512
FERNET_KEY=CHANGE_ME_FERNET_KEY            # see command above

# Session cookies (production-proven)
SESSION_COOKIE_NAME=lia_session
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_HTTPONLY=true
SESSION_COOKIE_SAMESITE=lax
SESSION_COOKIE_MAX_AGE=604800              # 7 days
SESSION_COOKIE_MAX_AGE_REMEMBER=2592000    # 30 days ("remember me")

# ============================================================================
# [03] DATABASE (PostgreSQL)
# ============================================================================
POSTGRES_USER=lia
POSTGRES_PASSWORD=CHANGE_ME_PASSWORD
POSTGRES_DB=lia
DATABASE_URL=postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB}

# SQLAlchemy pool, PER WORKER: few persistent connections (each is an idle
# Postgres backend holding ~7 MB), an overflow opened on demand (ADR-283)
DATABASE_POOL_SIZE=5
DATABASE_MAX_OVERFLOW=15
DATABASE_POOL_TIMEOUT=30
DATABASE_POOL_RECYCLE=1800

# LangGraph checkpoint/store connection pools, per worker (ADR-111)
LANGGRAPH_CHECKPOINT_POOL_MIN_SIZE=1
LANGGRAPH_CHECKPOINT_POOL_MAX_SIZE=8
LANGGRAPH_STORE_POOL_MIN_SIZE=1
LANGGRAPH_STORE_POOL_MAX_SIZE=4

# ============================================================================
# [04] REDIS
# ============================================================================
REDIS_PASSWORD=CHANGE_ME_PASSWORD
REDIS_URL=redis://:${REDIS_PASSWORD}@redis:6379/0
REDIS_SESSION_DB=1
REDIS_CACHE_DB=2
REDIS_MAX_CONNECTIONS=100

# ============================================================================
# [05] URLS & CORS  (dev values; see .env.min.prod for the prod shape)
# ============================================================================
CORS_ORIGINS=https://localhost:3000,https://localhost:8000
FRONTEND_URL=https://localhost:3000
API_URL=https://localhost:8000
NEXT_PUBLIC_API_URL=https://localhost:8000
NEXT_PUBLIC_APP_URL=https://localhost:3000
NEXT_PUBLIC_APP_NAME=LIA
DEFAULT_LANGUAGE=fr

# ============================================================================
# [06] LLM PROVIDERS
# ============================================================================
# API keys are managed via the Admin UI (encrypted in DB, hot-reloaded).
# .env keys are only a fallback if no database key exists for a provider.
# Ollama needs no key, only a base URL:
OLLAMA_BASE_URL=http://host.docker.internal:11434/v1

# ============================================================================
# [07] GOOGLE OAUTH (required for Google login + Google connectors)
# ============================================================================
GOOGLE_CLIENT_ID=YOUR_CLIENT_ID.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=YOUR_CLIENT_SECRET
GOOGLE_REDIRECT_URI=https://localhost:8000/api/v1/auth/google/callback
NEXT_PUBLIC_GOOGLE_CLIENT_ID=YOUR_CLIENT_ID.apps.googleusercontent.com
# API key for Places / Routes / Geocoding (see External Platform Setup)
GOOGLE_API_KEY=...

# ============================================================================
# [08] DATABASE BACKUP (safe defaults apply if omitted — ADR-109)
# ============================================================================
POSTGRES_BACKUP_SCHEDULE=@daily
POSTGRES_BACKUP_KEEP_DAYS=7
POSTGRES_BACKUP_KEEP_WEEKS=4
POSTGRES_BACKUP_KEEP_MONTHS=6
POSTGRES_BACKUP_EXTRA_OPTS=-Z6 --clean --if-exists
POSTGRES_BACKUP_TZ=Etc/UTC

# ============================================================================
# [09] OBSERVABILITY UIS (dev)
# ============================================================================
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=admin
PGADMIN_DEFAULT_EMAIL=admin@lia.local
PGADMIN_DEFAULT_PASSWORD=admin
```

> For production, start from **`.env.min.prod`** (the minimal working set with `CHANGE_ME` placeholders) or **`.env.prod.example`** (the full template, ~1,090 settings). Everything not listed above has sensible defaults; the [Feature Configuration Reference](#feature-configuration-reference) documents the production values of every subsystem.

### LAN Access & SSL (Development)

Both dev containers serve **HTTPS with self-signed certificates** (required for Google OAuth and service workers). The `ssl-init` service generates certificates once and shares them with `api` and `web` via a Docker volume.

To access LIA from other devices on your network (e.g. mobile testing), use [nip.io](https://nip.io):

1. Find your local IP (e.g. `192.168.1.100`)
2. Set in `.env` (the nip.io domain replaces localhost in the public-facing URLs and is **added** to the CORS origins):

   ```bash
   SSL_DOMAIN=192.168.1.100.nip.io
   CORS_ORIGINS=https://localhost:3000,https://localhost:8000,https://192.168.1.100.nip.io:3000,https://192.168.1.100.nip.io:8000
   FRONTEND_URL=https://192.168.1.100.nip.io:3000
   API_URL=https://192.168.1.100.nip.io:8000
   NEXT_PUBLIC_API_URL=https://192.168.1.100.nip.io:8000
   NEXT_PUBLIC_APP_URL=https://192.168.1.100.nip.io:3000
   NEXT_PUBLIC_ALLOWED_DEV_ORIGINS=192.168.1.100.nip.io
   GOOGLE_REDIRECT_URI=https://192.168.1.100.nip.io:8000/api/v1/auth/google/callback
   ```

3. If you use Google OAuth, also add the nip.io redirect URIs (auth + connectors) to the OAuth client in the Google Cloud Console.

4. Restart, then browse to `https://192.168.1.100.nip.io:8000` **and** `:3000` and accept both certificates.

> **Important**: `NEXT_PUBLIC_ALLOWED_DEV_ORIGINS` must be a **hostname only** (no protocol/port). A full URL causes WebSocket HMR failures and refresh loops.

### WebAuthn / Passkeys in Development (Trusted Certificate Required)

Chromium **refuses every WebAuthn ceremony on a site whose TLS certificate is not trusted** — clicking through the interstitial is NOT enough. Symptom: `POST /auth/webauthn/register/options` succeeds (200) but `navigator.credentials.create()` immediately fails with `NotAllowedError: WebAuthn is not supported on sites with TLS certificate errors.` and no `register/verify` call ever reaches the API.

To enroll passkeys against the dev stack, trust the generated certificate once (per user, reversible):

```bash
task dev:trust-cert
```

The task extracts `cert.pem` from the shared `lia_ssl_certs` volume into `exports/lia-dev-cert.pem` and, on Windows, imports it into the current user's trusted root store (`certutil -f -user -addstore Root`; undo with `certutil -user -delstore Root "<SSL_DOMAIN>"`). On Linux/macOS, import the extracted file into your system/browser trust store manually.

Three traps:

1. **Fully restart the browser afterwards** (all windows) — certificate verdicts are cached for the browser process's lifetime; a simple reload keeps failing.
2. **Firefox has its own store** — import `exports/lia-dev-cert.pem` under Settings > Certificates.
3. **`ssl-init` renews the certificate only when it must** — when it expires within `SSL_RENEW_BEFORE_DAYS` (30) of its 365-day life, when `SSL_DOMAIN` (or the LAN IP a nip.io name carries) is no longer in its SAN, when its key no longer matches it, or after `docker volume rm lia_ssl_certs`. It says which case applied (`docker logs lia-ssl-init`, with the served fingerprint) — re-run `task dev:trust-cert` when that happens. Until 2026-09-19 it renewed on AGE (older than 30 days), so the first restart after a month served a new certificate to a browser that trusted the old one.

Production is unaffected: the public domains serve real certificates (Cloudflare), and the WebAuthn rpId/origin derive from `FRONTEND_URL` (see [GUIDE_DEPLOYMENT.md](./guides/GUIDE_DEPLOYMENT.md)).

---

## Starting the Services

### Method 1: Docker Compose (Recommended)

```bash
task dev            # foreground
task dev:detach     # background
task stop           # stop everything
```

- Backend: https://localhost:8000 (Swagger: https://localhost:8000/docs)
- Frontend: https://localhost:3000

**Both services reload on a host edit, but only in polling mode.** The sources
reach the containers through a bind mount that does not forward the host's
filesystem events on Windows or macOS, so a native watcher sees nothing at all
while the file on disk is already up to date — the edit simply never reaches
the browser. The backend handles this by itself (watchfiles auto-enables
polling on a WSL2 kernel); the frontend needs `WEB_WATCH_POLL_MS`, set to
5000 ms in `.env.example`. **Do not lower it to "get a faster reload"** — a
short interval stats the tree over a transport costing ~3 ms per stat and
keeps webpack's graph invalidated, so every page view pays a rebuild. Three
consecutive hits on an already compiled `/dashboard`, nothing edited between
them: 44.5 s / 3.4 s / 2.0 s at 1000 ms, against 5.6 s / 313 ms / 200 ms at
5000 ms. Reload lands in 12.4 s either way (4.8-14 s at 1000 ms). Set it to
`false` on a Linux host, where native events work.

**Never leave a generated tree inside `apps/web/`.** Tailwind detects its own
sources from that directory and turns every file it finds into a webpack
dependency, and each file costs a bind-mount round trip. Measured 2026-08-23,
three leftover `.next-e2e*` proof dists (33 938 files, 96 % of the scan) took
the first page compile from ~20 s to **10 min 32 s**. `apps/web/.gitignore`
and the explicit `@source` in `globals.css` now keep them out, and
`apps/web/src/styles/__tests__/tailwind-source-scope.test.ts` fails if that
protection is dropped — but a dist parked under a new name still wastes your disk.

### Method 2: Hybrid (Infrastructure in Docker, App Manual)

For debugging with a native (non-polling) hot-reload, or to attach a profiler:

```bash
# Stop the containerized app, keep the infrastructure
docker compose -f docker-compose.dev.yml stop api web

# Terminal 1 — Backend (from apps/api, venv activated)
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
# or with debugpy:
python -m debugpy --listen 0.0.0.0:5678 -m uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Frontend (from apps/web)
pnpm dev
```

Or use the shortcuts `task dev:api` / `task dev:web` (require PostgreSQL + Redis already running).

### Launched Docker Services

Dev environment (`docker-compose.dev.yml`), with optional profiles marked below:

| Service | Port(s) | Description | URL |
|---------|---------|-------------|-----|
| **ssl-init** | — | Self-signed certificate generator (runs once) | — |
| **postgres** | 5432 | PostgreSQL 16 + pgvector | — |
| **postgres-backup** | — | Scheduled pg_dump, daily/weekly/monthly rotation (ADR-109) | — |
| **pgadmin** | 5050 | DB administration | http://localhost:5050 |
| **redis** | 6379 | Cache & sessions | — |
| **api** | 8000, 5678 | FastAPI backend (HTTPS) + debugpy | https://localhost:8000 |
| **web** | 3000 | Next.js frontend (HTTPS) | https://localhost:3000 |
| **prometheus** | 9090 | Metrics | http://localhost:9090 |
| **alertmanager** | 9094 | Alert management | http://localhost:9094 |
| **blackbox-exporter** | — | HTTP probes (backup healthcheck, public URL) | — |
| **grafana** | 3001 | Dashboards | http://localhost:3001 |
| **loki** | 3100 | Log aggregation | — |
| **promtail** | 9080 | Log collection (Grafana Alloy) | — |
| **tempo** | 3200, 4317, 4318 | Distributed traces (OTLP) | — |
| **cadvisor** | 8080 | Container metrics | http://localhost:8080 |
| **postgres-exporter** | 9187 | PostgreSQL metrics | — |
| **redis-exporter** | 9121 | Redis metrics | — |
| **node-exporter** | 9100 | System metrics | — |
| **egress** | — | Sandbox egress proxy: the only way out of a skill or script run (ADR-298) | — |
| **browser** | — | The browser service: one sandboxed Chromium every API worker drives (ADR-059) | — |
| **browser-egress** | — | The browser's only way out: public destinations, judged after resolution (ADR-059) | — |
| **searxng** | — | The instance's own web search, for accounts with no search key (ADR-382) | — |
| **ntfy** † | 2586 | The instance's own ntfy server, for LIA's notifications without Google (ADR-391) | http://localhost:2586 |
| **minio** * | 9092, 9093 | S3 storage for Langfuse | http://localhost:9093 |
| **langfuse-db** * | — | Langfuse PostgreSQL | — |
| **langfuse-clickhouse** * | — | ClickHouse analytics | — |
| **langfuse-redis** * | — | Langfuse Redis | — |
| **langfuse-web** * | 3002 | LLM observability UI | http://localhost:3002 |
| **langfuse-worker** * | 3030 | Langfuse worker | — |

\* Opt-in `langfuse` compose profile — started only by `task dev:langfuse`.
† Opt-in `ntfy` compose profile — started by `docker compose -f docker-compose.dev.yml --profile ntfy up -d ntfy`, with the `NTFY_*` values `.env.example` describes.

The production compose (`docker-compose.prod.yml`) runs a leaner stack: five core services (postgres, postgres-backup, redis, api, web), twelve more behind the `observability` profile (prometheus, alertmanager, blackbox-exporter, grafana, loki, promtail, tempo, node-exporter, cadvisor, postgres-exporter, redis-exporter, portainer), the optional `searxng` profile, the instance's own web search (ADR-382), and the optional `ntfy` profile, the instance's own ntfy server (ADR-391) — no pgAdmin, no Langfuse stack. Alertmanager delivers the core alerts by email (ADR-119, see [ALERTING.md](./technical/ALERTING.md)).

### Service Verification

```bash
# Backend liveness (self-signed cert → -k) — 200 even if PG/Redis are down
curl -k https://localhost:8000/health
# {"status":"healthy","environment":"development","checks":{"redis":"healthy","database":"healthy"}}

# Backend readiness — 200 only when PostgreSQL AND Redis answer (503 otherwise)
curl -k -s -o /dev/null -w "%{http_code}" https://localhost:8000/ready

# Frontend
curl -sk https://localhost:3000 | head -5

# Grafana: http://localhost:3001 (admin / admin)
# Langfuse (dev, opt-in via task dev:langfuse): http://localhost:3002 (admin@lia.local / admin123)
```

---

## First Steps

### 1. Log In and Secure the Admin Account

1. Open https://localhost:3000 (accept the certificate)
2. Log in with `admin@example.com` / `admin123`
3. **Change the password** in Settings > Account
4. Configure at least one LLM provider key (Settings > Administration > LLM Configuration) if not done in Step 7
5. Lost an administrator's password? An administrator account never receives a reset e-mail ([ADR-363](architecture/ADR-363-Password-Reset-Bounded-Per-Account-And-Bound-To-It.md)): set a new one from the server with `echo '<new password>' | task db:set-password -- --email admin@example.com` — the [self-hosting guide](guides/GUIDE_SELF_HOSTING.md) gives the production form — and every device of the account is signed out

### 2. Create User Accounts (Optional)

Via the frontend ("Sign Up") or via API:

```bash
curl -k -X POST https://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "SecurePassword123!",
    "full_name": "Jean Dupont",
    "timezone": "Europe/Paris",
    "language": "fr"
  }'
```

Supported languages: `fr`, `en`, `es`, `de`, `it`, `zh-CN`.

### 3. First Conversation

The discussion badge in the chat header opens **Main** and any named annexes. Use **New discussion** when creation is available. Automatic messages arrive in Main, and the meter shows the discussion you are reading. See the [discussion guide](technical/SECONDARY_CONVERSATIONS.md).

Open https://localhost:3000/chat and try:

```
# Simple conversation
Hello, who are you?

# Execution mode: use the menu in the chat header — Pipeline, ReAct or Automatic

# Contacts / Emails / Calendar (once a provider is connected)
Search my contacts named Jean
Show me my last 5 emails
What are my events for this week?

# Weather (Google Weather, on the instance's GOOGLE_API_KEY)
What's the weather like in Paris?

# Knowledge & web
Tell me about the Eiffel Tower
What are the latest news about AI?

# Routes
How do I get from Paris to Lyon by car?
```

The **Today Briefing** home page aggregates agenda, emails, birthdays, reminders, weather and health into a daily ritual view with an LLM synthesis.

### 4. Explore Grafana Dashboards

Open http://localhost:3001 (`admin` / `admin`), then Dashboards > Browse:

| Dashboard | Focus |
|-----------|-------|
| 01-app-overview | Global API health & latency |
| 02-slo-tracking | Service Level Objectives |
| 03-infra-resources | CPU, RAM, disk, containers |
| 04-http-api | Endpoint-level HTTP metrics |
| 05-llm-tokens-cost | Token consumption & LLM costs |
| 06-logs-traces | Loki logs + Tempo traces |
| 07-agents-pipeline | LangGraph pipeline flow |
| 08-hitl | Human-in-the-Loop approvals |
| 09-conversations-users | Conversation analytics |
| 10-oauth-connectors-mcp | OAuth health, connectors, MCP |
| 11-voice-websocket | Voice mode & WebSocket |
| 12-channels | Telegram channel |
| 13-proactive-heartbeat | Heartbeat & interest notifications |
| 14-compaction | Context compaction |
| 14-registry-checkpoints | Data registry & checkpoints |
| 15-langgraph-deep | Detailed LangGraph internals |
| 16-meta-health | Recording rules & scrape health |
| 17-user-analytics-geo | User analytics & GeoIP |
| 18-rag-spaces | RAG knowledge spaces |
| 19-subagents-skills | Sub-agents & skills |
| 20-react-browser | ReAct mode & browser control |
| 21-health-metrics | Health metrics ingestion |

### 5. Explore Langfuse (LLM Observability, Dev)

The Langfuse stack is opt-in: start it with `task dev:langfuse` and set `LANGFUSE_ENABLED=true`. Then open http://localhost:3002 (`admin@lia.local` / `admin123`) to inspect per-call LLM traces, latency, tokens and costs. It is **disabled in production**, where cost tracking relies on the built-in token/pricing pipeline and Grafana dashboard 05.

---

## External Platform Setup

LIA integrates with Google, Microsoft, Apple, Firebase and Philips Hue. Follow the sections relevant to your setup. All callback URLs below use the dev API URL — for production, replace `https://localhost:8000` with your API domain.

### 1. Google Cloud Platform

> **Required for**: Google OAuth login, Gmail, Calendar, Contacts, Drive (with Docs and Sheets), Tasks, Places, Routes, Geocoding, Weather, Street View and map images.

#### 1.1 Create a Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/) > **New Project** (e.g. `LIA`)

#### 1.2 Configure the OAuth Consent Screen

1. **APIs & Services** > **OAuth consent screen** > **External** > **Create**
2. Fill app name, support email, developer email
3. On **Scopes**, add:

   | Scope | Purpose |
   |-------|---------|
   | `openid`, `email`, `profile` | Authentication & profile |
   | `https://www.googleapis.com/auth/gmail.readonly` | Read emails |
   | `https://www.googleapis.com/auth/gmail.send` | Send emails |
   | `https://www.googleapis.com/auth/gmail.modify` | Labels, trash |
   | `https://www.googleapis.com/auth/gmail.settings.basic` | Auto-reply, filters, send-as addresses |
   | `https://www.googleapis.com/auth/contacts` + `contacts.readonly` + `contacts.other.readonly` | Contacts |
   | `https://www.googleapis.com/auth/calendar` + `calendar.readonly` + `calendar.events` | Calendar |
   | `https://www.googleapis.com/auth/drive.readonly` + `drive.file` + `drive` + `drive.metadata.readonly` | Drive, and Docs and Sheets (read and write, through the `drive` scope) |
   | `https://www.googleapis.com/auth/tasks` + `tasks.readonly` | Tasks |

4. On **Test Users**, add the Google accounts that will use LIA (required in "Testing" mode, max 100)

> While in "Testing" mode only test users can authorize, and **Google expires each of their authorizations seven days after consent**: every Google connector then switches to an error state and must be reconnected, every week, for every account. That is fine for development. For an instance in daily use, publish the app on the consent screen's **Audience** page (publishing status "In production"): Google documents the seven-day expiry for the "Testing" status only. Until Google **verifies** the app (privacy policy URL, domain ownership, and a security assessment for the restricted Gmail and Drive scopes), each user then sees an "unverified app" screen before consenting, and the project accepts at most 100 users over its whole lifetime.
>
> Google also keeps at most 100 refresh tokens per Google account and per OAuth client, silently revoking the oldest one beyond that: give each LIA instance (development, production) its own OAuth client.

#### 1.3 Enable the APIs

**APIs & Services** > **Library**, enable:

- for the OAuth connectors: **People API**, **Gmail API**, **Google Calendar API**, **Google Drive API**, **Google Docs API**, **Google Sheets API**, **Tasks API**;
- for the API key (1.5): **Places API (New)**, **Routes API**, **Geocoding API**, **Weather API**, **Air Quality API**, **Pollen API**, **Street View Static API**, **Maps Static API**, **Web Risk API**;
- for interactive maps (optional, 1.5): **Maps JavaScript API**.

#### 1.4 Create OAuth 2.0 Credentials

1. **Credentials** > **Create Credentials** > **OAuth 2.0 Client ID** > type **Web application**
2. **Authorized JavaScript origins**: `https://localhost:3000`
3. **Authorized redirect URIs** — add all of these:

   ```
   https://localhost:8000/api/v1/auth/google/callback
   https://localhost:8000/api/v1/connectors/gmail/callback
   https://localhost:8000/api/v1/connectors/google-calendar/callback
   https://localhost:8000/api/v1/connectors/google-contacts/callback
   https://localhost:8000/api/v1/connectors/google-drive/callback
   https://localhost:8000/api/v1/connectors/google-tasks/callback
   https://localhost:8000/api/v1/connectors/oauth-bulk/google/callback
   ```

4. Copy the credentials into `.env` (root — used by both backend and frontend):

   ```bash
   GOOGLE_CLIENT_ID=123456789-abcdef.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   GOOGLE_REDIRECT_URI=https://localhost:8000/api/v1/auth/google/callback
   NEXT_PUBLIC_GOOGLE_CLIENT_ID=123456789-abcdef.apps.googleusercontent.com
   ```

#### 1.5 Create the API Keys (Places, Routes, Weather, maps)

1. **Credentials** > **Create Credentials** > **API Key**
2. Restrict it to the nine APIs of the key in 1.3: **Places API (New)**, **Routes API**, **Geocoding API**, **Weather API**, **Air Quality API**, **Pollen API**, **Street View Static API**, **Maps Static API**, **Web Risk API**. A key restricted to fewer leaves the weather, the map images, Street View or link screening without an answer.
3. `GOOGLE_API_KEY=AIzaSy...` in `.env` — the server's key, never sent to a browser.
4. Optional, interactive maps: a **second** key restricted to the **Maps JavaScript API** and by HTTP referrer (your web domain), in `GOOGLE_MAPS_BROWSER_API_KEY`; empty disables interactive maps. `GOOGLE_MAPS_MAP_ID` holds the Cloud map ID the Position card's advanced markers need.

#### 1.6 Connect in the Application

Settings > **Connectors** > **Connect** on an individual Google service, or select several services and authorize the verified Google account once. Each service can later be disconnected separately. The grouped route requires the extra callback URI above; existing connections are not changed automatically.

### 2. Microsoft Azure (Optional)

> **Required for**: Outlook (email), Calendar, Contacts, To Do and OneDrive via Microsoft Graph.

1. [Azure Portal](https://portal.azure.com/) > **Microsoft Entra ID** > **App registrations** > **New registration**
   - Supported account types: **Accounts in any organizational directory and personal Microsoft accounts** (`tenant=common`)
2. **Authentication** > **Web** > add the 6 redirect URIs:

   ```
   https://localhost:8000/api/v1/connectors/microsoft-outlook/callback
   https://localhost:8000/api/v1/connectors/microsoft-calendar/callback
   https://localhost:8000/api/v1/connectors/microsoft-contacts/callback
   https://localhost:8000/api/v1/connectors/microsoft-tasks/callback
   https://localhost:8000/api/v1/connectors/microsoft-onedrive/callback
   https://localhost:8000/api/v1/connectors/oauth-bulk/microsoft/callback
   ```

   Leave implicit grant unchecked (LIA uses authorization code flow with PKCE).
3. **API permissions** > **Microsoft Graph** > **Delegated**: `User.Read`, `offline_access`, `Mail.Read`, `Mail.ReadWrite`, `Mail.Send`, `MailboxSettings.ReadWrite`, `Calendars.Read`, `Calendars.ReadWrite`, `Contacts.Read`, `Contacts.ReadWrite`, `Tasks.Read`, `Tasks.ReadWrite`, `Files.Read`, `Files.Read.All`, `Files.ReadWrite.All` (no admin consent needed for personal accounts)
4. **Certificates & secrets** > **New client secret** — copy the value immediately
5. In `.env`:

   ```bash
   MICROSOFT_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
   MICROSOFT_CLIENT_SECRET=your-client-secret-value
   MICROSOFT_TENANT_ID=common
   ```

6. Connect in Settings > Connectors. You can choose one Microsoft service, or select several and authorize the verified Microsoft account in one consent. Services remain independently disconnectable; existing connections are not migrated automatically.

> **Upgrading from an earlier release**: add the OneDrive redirect URI and the `Files.*` and `MailboxSettings.ReadWrite` permissions to the registration. An Outlook connection keeps working and asks to be reconnected once for its automatic replies and rules; OneDrive is connected from Settings > Connectors.

> **Mutual exclusivity**: only one provider per functional category (email, calendar, contacts, tasks, files) can be active. Activating Microsoft deactivates Google/Apple for that category (deactivated connectors are set INACTIVE, not deleted).

> See [MICROSOFT_365_INTEGRATION.md](./technical/MICROSOFT_365_INTEGRATION.md).

### 3. Firebase / FCM Push Notifications (Optional)

> **Required for**: OAuth health alerts, Heartbeat proactive notifications, interest notifications.

1. [Firebase Console](https://console.firebase.google.com/) > **Add project** (can be linked to your Google Cloud project)
2. Register a **Web app** and copy the config into the **root `.env`**:

   ```bash
   NEXT_PUBLIC_FIREBASE_API_KEY=AIzaSy...
   NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=lia-xxxxx.firebaseapp.com
   NEXT_PUBLIC_FIREBASE_PROJECT_ID=lia-xxxxx
   NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET=lia-xxxxx.appspot.com
   NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID=123456789012
   NEXT_PUBLIC_FIREBASE_APP_ID=1:123456789012:web:abcdef123456
   ```

3. **Project Settings > Cloud Messaging**: ensure **FCM API (V1)** is enabled; under **Web Push certificates**, **Generate key pair**:

   ```bash
   NEXT_PUBLIC_FIREBASE_VAPID_KEY=BLxxxxxxxx...
   ```

4. **Project Settings > Service accounts** > **Generate new private key**, save as `apps/api/config/firebase-service-account.json`:

   ```bash
   FIREBASE_CREDENTIALS_PATH=config/firebase-service-account.json
   FIREBASE_PROJECT_ID=lia-xxxxx
   FCM_ENABLED=true
   ```

> **Security**: `config/` is gitignored — never commit the service account JSON.

Verification: enable notifications in Settings > Notifications (browser prompt), then look for `FCM notification sent successfully` in the API logs. Guide: [GUIDE_FCM_PUSH_NOTIFICATIONS.md](./guides/GUIDE_FCM_PUSH_NOTIFICATIONS.md).

### 4. Apple iCloud (Optional)

Apple Email (IMAP/SMTP), Calendar (CalDAV) and Contacts (CardDAV):

1. Generate an app-specific password at [appleid.apple.com](https://appleid.apple.com/)
2. Connect in Settings > Connectors with your Apple ID and that password

The IMAP/SMTP/DAV endpoints are preconfigured (`imap.mail.me.com`, `smtp.mail.me.com`, `caldav.icloud.com`, `contacts.icloud.com`). See [APPLE_ICLOUD_INTEGRATION.md](./technical/APPLE_ICLOUD_INTEGRATION.md).

### 5. Philips Hue (Optional)

Two pairing modes:

- **Local** (same network): press the bridge link button when prompted in Settings > Connectors — no configuration needed.
- **Remote** (cloud OAuth2): create an app on the [Hue Developer Portal](https://developers.meethue.com/) and set `HUE_REMOTE_CLIENT_ID`, `HUE_REMOTE_CLIENT_SECRET`, `HUE_REMOTE_APP_ID` in `.env`.

See [CONNECTOR_PHILIPS_HUE.md](./technical/CONNECTOR_PHILIPS_HUE.md).

### 6. Brave Search (Per-User Connector)

Brave Search is a **per-user API-key connector**: each user enters their own key in **Settings > Connectors** (keys encrypted in DB). Get a free key at [brave.com/search/api](https://brave.com/search/api/). Weather needs no per-user key: Google Weather runs on the instance's `GOOGLE_API_KEY` (section 1.5, [ADR-307](./architecture/ADR-307-Keyless-Connectors-Belong-To-The-Instance.md)).

A person with no Brave key is not left without web links where the instance runs its own search: the `searxng` service is part of the dev stack and an optional profile in production, pointed at by `SEARXNG_URL`. A person's own Brave key keeps priority ([WEB_SEARCH.md](./technical/WEB_SEARCH.md), [ADR-382](./architecture/ADR-382-The-Instance-Searches-The-Web-For-Who-Has-No-Key.md)).

---

## Feature Configuration Reference

Every subsystem below ships with working defaults; the values shown are the **production configuration**. All of them can be tuned in `.env`.

### Feature Flags (Production Values)

| Flag | Feature | Prod |
|------|---------|------|
| `ATTACHMENTS_ENABLED` | File attachments in chat (images, PDF) | `true` |
| `SKILLS_ENABLED` / `SKILLS_SCRIPTS_ENABLED` | Skills system (SKILL.md) + skill scripts | `true` / `true` |
| `INITIATIVE_ENABLED` | Proactive initiative phase after responses | `true` |
| `RAG_SPACES_ENABLED` | Personal document knowledge spaces | `true` |
| `RAG_SPACES_SYSTEM_ENABLED` | Built-in FAQ knowledge base | `true` |
| `RAG_SPACES_DRIVE_SYNC_ENABLED` | Google Drive and OneDrive folder sync for RAG spaces | `true` |
| `SUB_AGENTS_ENABLED` | Persistent specialized sub-agents | `true` |
| `JOURNALS_ENABLED` | Assistant introspective journals | `true` |
| `PSYCHE_ENABLED` | Dynamic psychological state | `true` |
| `PSYCHE_EFFICACY_COLLECTION_ENABLED` / `PSYCHE_EFFICACY_INFLUENCE_ENABLED` | Private efficacy evidence collected from final answers / its bounded verify-clarify-state-limit guidance; each also needs the Psyche capability and the owner's preference (ADR-348) | `true` / `true` |
| `USAGE_LIMITS_ENABLED` | Per-user usage quotas | `true` |
| `IMAGE_GENERATION_ENABLED` | AI image generation | `true` |
| `TOOL_ASSISTS_ENABLED` | What LIA does from the Tools: a click asks a model on the instance's keys, billed to whoever clicked (ADR-372) | `true` |
| `HEALTH_METRICS_ENABLED` | iPhone health metrics ingestion | `true` |
| `HEARTBEAT_ENABLED` | Autonomous proactive notifications | `true` |
| `PROACTIVE_DISCUSSIONS_ENABLED` | Personal discussions LIA may open, each person opting in; bounded by `DISCUSSION_RUN_BUDGET_USD`, `DISCUSSION_OWNER_DAILY_BUDGET_USD` and `DISCUSSION_INSTANCE_DAILY_BUDGET_USD` (ADR-358/359/360) | `true` |
| `SMS_ENABLED` | Personal SMS archive fed by a phone token; assistant access stays a separate consent (ADR-357) | `true` |
| `HTTP_SCAN_PROTECTION_ENABLED` | Temporary bans, shared by every API worker, for clients probing unknown routes or failing to sign in (ADR-353) | `true` |
| `CHANNELS_ENABLED` | Multi-channel messaging (Telegram) | `true` |
| `MCP_ENABLED` / `MCP_USER_ENABLED` / `MCP_REACT_ENABLED` | Admin MCP / per-user MCP / MCP ReAct loop | `true` |
| `REACT_AGENT_ENABLED` | ReAct execution mode (off: every turn, « auto » included, runs in the pipeline) | `true` |
| `FCM_ENABLED` | Firebase push notifications | `true` |
| `NTFY_ENABLED` | Notifications through ntfy; the bundled server is a separate installer opt-in ([configuration](technical/NTFY.md)) | `true` |
| `LIVE_ENABLED` | Live voice mode (ADR-299): speech-to-speech sessions on the person's own Gemini / OpenAI / ElevenLabs key, delegating to the chat | `true` |
| `PUSH_RELAY_URL` | iOS wake relay for the native app (no default: pointing it somewhere is a privacy decision you take, not a constant) | *(unset)* |
| `FIREBASE_ANDROID_APP_ID` / `FIREBASE_API_KEY` / `FIREBASE_SENDER_ID` | Android native-app push from YOUR Firebase project (all three or none) | *(unset)* |
| `MFA_ENABLED` | Passkeys WebAuthn + TOTP + step-up (ADR-143) | `false`¹ |
| `ACCOUNT_EXPORT_ENABLED` | Full GDPR account export (ADR-145) | `false`¹ |
| `GEOIP_ENABLED` | IP geolocation in logs (DB-IP Lite MMDB) | `true` |
| `OAUTH_HEALTH_CHECK_ENABLED` | Proactive connector monitoring | `true` |
| `MEMORY_EXTRACTION_ENABLED` / `MEMORY_CONSOLIDATION_ENABLED` | Long-term memory | `true` |
| `INTEREST_EXTRACTION_ENABLED` / `INTEREST_NOTIFICATIONS_ENABLED` | Interest learning | `true` |
| `DEVOPS_ENABLED` | Operations for administrators: the Claude CLI on a prepared host — inspections, and actions under confirmation (ADR-408; needs a host declared in `DEVOPS_SERVERS`) | `true` |
| `COMPACTION_ENABLED` | Conversation context compaction | `true` |
| `RATE_LIMIT_ENABLED` | Per-user API rate limiting | `true` |
| `VOICE_STT_ENABLED` / `ELEVENLABS_STT_ENABLED` / `FISHAUDIO_STT_ENABLED` | Local Whisper STT / ElevenLabs Scribe STT / Fish Audio STT | `true` |
| `FISHAUDIO_VOICE_CREATION_ENABLED` | Administrators clone and design voices on the instance's Fish Audio account (ADR-345) | `true` |
| `LANGFUSE_ENABLED` | Langfuse LLM tracing | **`false`** (dev-only tool) |
| `PLAN_PATTERN_TRAINING_ENABLED` | Plan pattern learning | `false` |

¹ Shipped disabled: enabled in production only after the post-release smoke test (MFA needs `WEBAUTHN_RP_ID`/`WEBAUTHN_ORIGIN` matching the public domain).

### Memory (Long-Term)

```bash
MEMORY_EXTRACTION_ENABLED=true
MEMORY_EMBEDDING_MODEL=models/gemini-embedding-001   # requires a Gemini API key
MEMORY_EMBEDDING_DIMENSIONS=1536
MEMORY_MIN_SEARCH_SCORE=0.70
MEMORY_DIRECTIVES_MAX_CHARS=12000    # the person's directives are all read at every turn under this size
MEMORY_CONSOLIDATION_ENABLED=true
MEMORY_CONSOLIDATION_HOUR=5          # daily dedup/merge pass
MEMORY_CLEANUP_HOUR=4                # nightly pass: fades the passing facts nothing recalled, purges the trail
MEMORY_INVALIDATED_RETENTION_DAYS=90 # how long a faded or corrected fact stays restorable in the trail
EXCHANGE_RECALL_MAX_EXCHANGES=3      # earlier exchanges recalled into a turn, dated and attributed (0 = off)
EXCHANGE_RECALL_MIN_SCORE=0.75       # similarity an earlier message needs to be recalled
```

How long a passing (unpinned) fact stays without a recall is not an instance setting: each
person sets their own count of days on the memory screen (180 by default, ADR-415). The same
holds for the exchange history — what was said, kept beyond a reset or a delete of its
discussion (ADR-416): each person switches it and sets its count of days (90 by default) on
that screen; the instance only bounds what a turn recalls of it (ADR-417, three more
`EXCHANGE_RECALL_*` settings in `.env.example`).

> All embeddings (memory, interests, journals, RAG spaces) use Gemini `gemini-embedding-001` in production — configure a Google Gemini API key in the Admin UI (or `GOOGLE_GEMINI_API_KEY` as fallback).

### Interest Learning

```bash
INTEREST_EXTRACTION_ENABLED=true
INTEREST_NOTIFICATIONS_ENABLED=true
INTEREST_NOTIFY_START_HOUR=9          # notification window 9:00–22:00
INTEREST_NOTIFY_END_HOUR=22
INTEREST_NOTIFICATION_INTERVAL_MINUTES=5
INTEREST_GLOBAL_COOLDOWN_HOURS=1
INTEREST_PER_TOPIC_COOLDOWN_HOURS=12
INTEREST_PRIOR_ALPHA=2                # Beta(2,1) confidence prior
INTEREST_PRIOR_BETA=1
INTEREST_DECAY_RATE_PER_DAY=0.005
INTEREST_DORMANT_THRESHOLD_DAYS=15
INTEREST_DELETION_THRESHOLD_DAYS=30
```

Interests are visible in **Settings > Interests**. See [INTERESTS.md](./technical/INTERESTS.md).

### Heartbeat (Proactive Notifications)

```bash
HEARTBEAT_ENABLED=true
HEARTBEAT_NOTIFICATION_INTERVAL_MINUTES=30   # scheduler tick
HEARTBEAT_GLOBAL_COOLDOWN_HOURS=1
HEARTBEAT_ACTIVITY_COOLDOWN_MINUTES=15
HEARTBEAT_CONTEXT_CALENDAR_HOURS=4
HEARTBEAT_WEATHER_RAIN_THRESHOLD_HIGH=0.6
HEARTBEAT_WEATHER_TEMP_CHANGE_THRESHOLD=5.0
HEARTBEAT_WEATHER_WIND_THRESHOLD=14.0
HEARTBEAT_INACTIVE_SKIP_DAYS=7
```

The per-user daily cap (1-8/day) is a **user setting** (Settings > Notifications), not an env var. See [HEARTBEAT_AUTONOME.md](./technical/HEARTBEAT_AUTONOME.md).

### Journals & Psyche

```bash
JOURNALS_ENABLED=true
JOURNAL_EXTRACTION_ENABLED=true
JOURNAL_CONSOLIDATION_INTERVAL_HOURS=5
JOURNAL_CONSOLIDATION_COOLDOWN_HOURS=6
JOURNAL_MAX_ENTRY_CHARS=300

PSYCHE_ENABLED=true
PSYCHE_EMBODIED_INJECTION=true
PSYCHE_MOOD_DECAY_RATE=0.1
PSYCHE_EMOTION_DECAY_RATE=0.4
PSYCHE_EMOTION_MAX_ACTIVE=4
PSYCHE_HISTORY_RETENTION_DAYS=90
```

See [JOURNALS.md](./technical/JOURNALS.md) and [PSYCHE_ENGINE.md](./technical/PSYCHE_ENGINE.md).

### Today Briefing

```bash
BRIEFING_MAX_AGENDA_ITEMS=10
BRIEFING_AGENDA_LOOKAHEAD_HOURS=24
BRIEFING_MAX_MAILS_ITEMS=10
BRIEFING_MAX_BIRTHDAYS_ITEMS=5
BRIEFING_MAX_BIRTHDAYS_HORIZON_DAYS=14
BRIEFING_HEALTH_WINDOW_DAYS=14
BRIEFING_WEATHER_DAILY_FORECAST_DAYS=5
```

See [BRIEFING_DOMAIN.md](./technical/BRIEFING_DOMAIN.md).

### RAG Knowledge Spaces

```bash
RAG_SPACES_ENABLED=true
RAG_SPACES_MAX_SPACES_PER_USER=10
RAG_SPACES_MAX_DOCS_PER_SPACE=100
RAG_SPACES_MAX_FILE_SIZE_MB=20
RAG_SPACES_CHUNK_SIZE=1000
RAG_SPACES_CHUNK_OVERLAP=200
RAG_SPACES_RETRIEVAL_LIMIT=5
RAG_SPACES_RETRIEVAL_MIN_SCORE=0.62   # Minimum SEMANTIC similarity (ADR-242)
RAG_SPACES_BM25_BONUS_WEIGHT=0.05     # Rare-word re-ordering bonus, never a gate (0 = off)
RAG_SPACES_DRIVE_SYNC_ENABLED=true
RAG_DRIVE_MAX_SOURCES_PER_SPACE=5
```

15+ document formats supported (PDF, DOCX, PPTX, XLSX, ODT, EPUB, HTML, Markdown…). See [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md).

### Sub-Agents & Skills

```bash
SUB_AGENTS_ENABLED=true
SUBAGENT_DEFAULT_MAX_ITERATIONS=20
SUBAGENT_TOOL_TIMEOUT_SECONDS=300.0
SUBAGENT_RESEARCH_TOOLS_WHITELIST=perplexity_search_tool,brave_search_tool,fetch_web_page_tool

SKILLS_ENABLED=true
SKILLS_MAX_PER_USER=20
SKILLS_SCRIPTS_ENABLED=true
SKILLS_SCRIPT_TIMEOUT_SECONDS=30
SKILLS_SCRIPT_SANDBOX_IMAGE=lia-skill-sandbox:local   # ADR-327: every sandbox run starts from Dockerfile.sandbox
SKILL_COMMAND_NETWORK_ENABLED=true                    # a skill's command may reach the hosts it declares (egress proxy)

SKILL_LIBRARY_ENABLED=true                            # « Find skills »: search skills.sh, install from GitHub at a commit
SKILL_LIBRARY_AUDIT_BLOCK_LEVEL=high                  # refuse an install at and above this published audit level
SKILL_LIBRARY_GITHUB_TOKEN=                           # optional, no scope: lifts GitHub's 60 anonymous requests/hour
```

The sandbox image is built by the dev tasks (`task dev` runs `task sandbox:image:build`), by the host
deployment script and by the installer's local mode; `task sandbox:libraries:check` runs every command
it promises. A skill installed from the library, an address or a plugin is **third-party**: it runs in
the isolated runner and never reaches a connector (ADR-327).

See [SUB_AGENTS.md](./technical/SUB_AGENTS.md) and [SKILLS_INTEGRATION.md](./technical/SKILLS_INTEGRATION.md).

### ReAct Mode & Browser Control

```bash
REACT_AGENT_ENABLED=true
REACT_AGENT_MAX_ITERATIONS=90
REACT_AGENT_TIMEOUT_SECONDS=300
REACT_AGENT_HISTORY_WINDOW_TURNS=5
REACT_RECOVERY_PASSES_MAX=1           # ADR-310: bounded recovery passes when an answer declares a gap (0 = off, at most 3)
REACT_CROSS_TURN_CACHE_ENABLED=false  # ADR-311: exchange rhythm of an account that never chose its own (Settings >
                                      # Usage preferences). true = frequent: every tool, the context after the question
                                      # and history blocks, so a provider's prompt cache is read across turns (ADR-308)

BROWSER_REACT_MAX_ITERATIONS=50
BROWSER_MAX_CONCURRENT_SESSIONS=1
BROWSER_SESSION_TIMEOUT_SECONDS=300
BROWSER_MAX_NAVIGATIONS_PER_SESSION=30
BROWSER_AX_TREE_MAX_TOKENS=30000
```

See [BROWSER_CONTROL.md](./technical/BROWSER_CONTROL.md).

### MCP (Model Context Protocol)

```bash
MCP_ENABLED=true                       # admin (shared) MCP servers
MCP_USER_ENABLED=true                  # per-user servers (OAuth 2.1)
MCP_REACT_ENABLED=true
MCP_MAX_SERVERS=20
MCP_MAX_TOOLS_PER_SERVER=40
MCP_TOOL_TIMEOUT_SECONDS=120
MCP_REACT_MAX_ITERATIONS=50
MCP_RATE_LIMIT_CALLS=60                # per 60s window
MCP_USER_MAX_SERVERS_PER_USER=20
MCP_USER_POOL_MAX_TOTAL=50
MCP_USER_POOL_TTL_SECONDS=900
MCP_USER_OAUTH_CALLBACK_BASE_URL=https://your-api-domain   # public API URL

# Admin servers are declared as JSON (production example: Excalidraw diagrams)
MCP_SERVERS_CONFIG={"excalidraw":{"transport":"streamable_http","url":"https://mcp.excalidraw.com","timeout_seconds":60,"enabled":true,"hitl_required":false,"iterative_mode":true,"description":"..."}}
```

See [MCP_INTEGRATION.md](./technical/MCP_INTEGRATION.md) and [GUIDE_MCP_INTEGRATION.md](./guides/GUIDE_MCP_INTEGRATION.md).

### Telegram Channel

```bash
CHANNELS_ENABLED=true
TELEGRAM_BOT_TOKEN=123456:ABC-DEF...              # via @BotFather
TELEGRAM_WEBHOOK_SECRET=...                        # openssl rand -hex 32
TELEGRAM_WEBHOOK_URL=https://your-api-domain/api/v1/channels/telegram/webhook
CHANNEL_OTP_TTL_SECONDS=300                        # account linking OTP
CHANNEL_RATE_LIMIT_PER_USER_PER_MINUTE=10
```

Users link their account with an OTP code in Settings > Telegram. Requires a publicly reachable API URL for the webhook. See [GUIDE_TELEGRAM_INTEGRATION.md](./guides/GUIDE_TELEGRAM_INTEGRATION.md).

### Voice Mode

**Input (STT)** — the local engine, and a remote one: the engine of the
`voice_transcription` slot (Configuration LLM — ElevenLabs, OpenAI or Fish Audio),
each with its key and, for ElevenLabs and Fish Audio, a kill switch:

```bash
VOICE_STT_ENABLED=true                 # local Sherpa-onnx Whisper Small (free)
VOICE_STT_MODEL_PATH=/models/whisper-small
VOICE_STT_NUM_THREADS=4
VOICE_STT_MAX_DURATION_SECONDS=60
ELEVENLABS_STT_ENABLED=true            # ElevenLabs as a remote engine
FISHAUDIO_STT_ENABLED=true             # Fish Audio as a remote engine (ADR-345)
REMOTE_STT_MAX_AUDIO_DURATION_SECONDS=300   # per remote clip (the old ELEVENLABS_ name is still read)
```

The wake word (a trained model run by ONNX Runtime Web in a worker, ADR-329) and VAD (Silero)
run **in the browser** — no server configuration.

**Voice library (ADR-345)** — administrators manage the instance's Fish Audio voices
(Settings › Administration › Voice library): clone one from recordings under a consent
attestation filed in the audit log, design one from a description, rename or delete them.

```bash
FISHAUDIO_VOICE_CREATION_ENABLED=true  # clone and design; renaming and deleting stay open
FISHAUDIO_VOICE_DESIGN_COST_USD=0.01   # one design request, charged to the instance's daily budget
```

**Live mode (ADR-299, ADR-300, ADR-301)** — a real-time, speech-to-speech session on a live model each person connects with **their own key** (Settings › Connectors, family « Live »: Gemini Live, GPT-Live or an ElevenLabs agent). Nothing to provision on the server beyond the flag and the tariff rows the seed already ships; the audio never transits the API.

```bash
LIVE_ENABLED=true                      # capability ceiling: routes, header menu, settings section
LIVE_SESSION_MAX_MINUTES=10            # default cap before the extension dialog (per model, 0 = unlimited)
LIVE_IDLE_TIMEOUT_SECONDS=60           # default silence before the client ends the session (per model)
LIVE_MAX_CONCURRENT_SESSIONS=8         # sessions open at once on this instance
LIVE_DIRECT_TOOL_CALLS_MAX=60          # lookups a DIRECT session may run
TELEPHONY_CALLBACK_BASE_URL=           # phone Live mode: public base URL the vendor calls back (empty = API_URL; a private host makes owner calls run direct)
```

The full list lives in `.env.prod.example` § [97]. A live model is offered only when the LLM pricing table declares its tariff (text and audio rates, or a per-minute price) — an ElevenLabs agent is billed by the vendor on the person's key and priced by nobody here.

**Output (TTS) and the voice-comment LLM are configured in the Admin UI** (LLM slots `voice_tts`, `voice_transcription`, `voice_comment`), not in `.env`. Production uses ElevenLabs `eleven_flash_v2_5` (TTS) and `scribe_v2` (STT); Edge TTS is the free default and always available. For a paid provider, set its API key in the Provider Keys admin section (ElevenLabs keys need the `voices_read` scope for the live voice catalogue).

```bash
# Remaining .env knobs
VOICE_MAX_SENTENCES=3                  # sentences per TTS chunk in voice mode
VOICE_CHAT_MODE_MAX_SENTENCES=15      # sentence cap for chat-mode read-aloud
```

See [VOICE_MODE.md](./technical/VOICE_MODE.md).

### Image Generation & Attachments

```bash
IMAGE_GENERATION_ENABLED=true
IMAGE_GENERATION_TOOL_TIMEOUT_SECONDS=90.0
IMAGE_GENERATION_RATE_LIMIT_CALLS=10      # Per-user anti-runaway ceiling (v1.23.4)
IMAGE_GENERATION_RATE_LIMIT_WINDOW=300    # Sliding window in seconds

ATTACHMENTS_ENABLED=true
ATTACHMENTS_MAX_IMAGE_SIZE_MB=10
ATTACHMENTS_MAX_DOC_SIZE_MB=20
ATTACHMENTS_MAX_PER_MESSAGE=5
ATTACHMENTS_TTL_HOURS=24
```

The image model (production: `gpt-image-2`) and its pricing matrix are managed in the Admin UI. See [IMAGE_GENERATION.md](./technical/IMAGE_GENERATION.md) and [ATTACHMENTS_INTEGRATION.md](./technical/ATTACHMENTS_INTEGRATION.md).

### Health Metrics (iPhone Shortcuts)

```bash
HEALTH_METRICS_ENABLED=true
HEALTH_METRICS_RATE_LIMIT_PER_HOUR=60
HEALTH_METRICS_MAX_SAMPLES_PER_REQUEST=1000
HEALTH_METRICS_BASELINE_MIN_DAYS=7
```

Per-user opt-in toggle + ingestion token in Settings. Setup guide: [GUIDE_IPHONE_SHORTCUTS_HEALTH.md](./guides/GUIDE_IPHONE_SHORTCUTS_HEALTH.md).

### Usage Limits & Rate Limiting

```bash
USAGE_LIMITS_ENABLED=true              # per-user quotas (tokens, messages, cost) — set per user in the Admin UI
USAGE_LIMIT_CACHE_TTL_SECONDS=60

RATE_LIMIT_ENABLED=true
RATE_LIMIT_PER_MINUTE=60
RATE_LIMIT_BURST=10
RATE_LIMIT_SCOPE=user
```

See [USAGE_LIMITS.md](./technical/USAGE_LIMITS.md) and [RATE_LIMITING.md](./technical/RATE_LIMITING.md).

### Scheduled Actions & Reminders

Scheduled actions (deferred/recurring actions created conversationally) and one-shot reminders are always available — no feature flag.

```bash
SCHEDULED_ACTIONS_EXECUTION_TIMEOUT_SECONDS=300
SCHEDULED_ACTIONS_STALE_TIMEOUT_MINUTES=10
```

See [SCHEDULED_ACTIONS.md](./technical/SCHEDULED_ACTIONS.md) and [GUIDE_SCHEDULED_ACTIONS.md](./guides/GUIDE_SCHEDULED_ACTIONS.md).

### OAuth Health Check

```bash
OAUTH_HEALTH_CHECK_ENABLED=true
OAUTH_HEALTH_CHECK_INTERVAL_MINUTES=5
OAUTH_PROACTIVE_REFRESH_INTERVAL_MINUTES=15
OAUTH_PROACTIVE_REFRESH_MARGIN_SECONDS=1800
OAUTH_HEALTH_CRITICAL_COOLDOWN_HOURS=12
```

Failing connectors trigger an FCM notification and a reconnection modal. See [OAUTH_HEALTH_CHECK.md](./technical/OAUTH_HEALTH_CHECK.md).

### Context Management

```bash
COMPACTION_ENABLED=true
COMPACTION_THRESHOLD_RATIO=0.4
COMPACTION_PRESERVE_RECENT_MESSAGES=10
COMPACTION_PERSON_WORDS_MAX_TOKENS=2000
MAX_MESSAGES_HISTORY=150
TOKEN_ENCODING_NAME=o200k_base
```

### Database Backups (ADR-109)

The `postgres-backup` sidecar runs scheduled `pg_dump` with three-tier rotation in **both** dev and prod:

```bash
POSTGRES_BACKUP_SCHEDULE=@daily
POSTGRES_BACKUP_KEEP_DAYS=7
POSTGRES_BACKUP_KEEP_WEEKS=4
POSTGRES_BACKUP_KEEP_MONTHS=6
POSTGRES_BACKUP_EXTRA_OPTS=-Z6 --clean --if-exists
POSTGRES_BACKUP_HOST_DIR=../lia-data/postgres-backups  # prod only, OUTSIDE the deployed dir (dev uses a named volume)
```

```bash
task backup:now      # trigger an immediate backup
task backup:verify   # restore the latest dump into a throwaway container and compare schema/row counts
```

Restore procedure: [runbooks/DATABASE_BACKUP_RESTORE.md](./runbooks/DATABASE_BACKUP_RESTORE.md).

---

## LLM Configuration

LIA declares independently configurable model and decision slots in
[`LLM_TYPES_REGISTRY`](../apps/api/src/domains/llm_config/constants.py), including
the usages declared by the [JEV registry](../apps/api/src/domains/llm_config/jev_registry.py). Pipeline nodes,
agent loops and background tasks select their own provider and model; native
decision slots expose only the parameters their provider accepts. Configuration
is resolved as **code defaults (`LLM_DEFAULTS`) → database overrides** (admin
UI), applied to subsequent operations without restarting workers.

- **Admin UI**: Settings > Administration > LLM Configuration (per-slot provider, model, temperature, max tokens, reasoning effort; provider API keys encrypted at rest).
- **Providers**: OpenAI, Anthropic, DeepSeek, Google Gemini, Qwen, Perplexity, Ollama (text) + ElevenLabs, Fish Audio and Edge (voice; OpenAI and Gemini speak too). Ollama needs only `OLLAMA_BASE_URL` (the server root; the context window LIA requests and accounts with is set per LLM slot in the admin, ADR-278); Perplexity/Qwen base URLs are parameterizable.
- Model catalogue and pricing are database-driven: adding a model is an admin operation, no deploy needed.

The tables below show the **reference configuration a fresh install starts from**: the code defaults (`LLM_DEFAULTS` in `apps/api/src/domains/llm_config/constants.py`) — the maintainer's production configuration as read on 2026-12-05, voices excepted (a fresh install speaks with the defaults its provider ships). The configuration seed (`infrastructure/database/seeds/llm_config_seed.sql`) writes no slot row, so every slot of a fresh install shows « Default » and **Reset** restores exactly this. *Reasoning* is the level the slot asks for (`none` = thinking off, `—` = nothing asked). The Writing slot's budgets come from the environment (`WRITING_ASSIST_*_TOKENS`). Native decision usages (JEV, ADR-325) carry no model parameter and are not listed; each stays off until an administrator switches it on.

#### Pipeline

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `semantic_pivot` | Anthropic | `claude-haiku-5-5` | 0.0 | 5 000 | none |
| `query_analyzer` | Anthropic | `claude-haiku-5-5` | 0.0 | 10 000 | none |
| `planner` | Anthropic | `claude-haiku-5-5` | 0.0 | 100 000 | none |
| `semantic_validator` | Anthropic | `claude-haiku-5-5` | 0.2 | 5 000 | none |
| `initiative` | Anthropic | `claude-sonnet-5-5` | 0.2 | 50 000 | medium |
| `react_agent` | DeepSeek | `deepseek-flash` | 0.5 | 100 000 | low |
| `compaction` | Anthropic | `claude-sonnet-5-5` | 0.5 | 100 000 | low |

#### Query & Response

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `response` | DeepSeek | `deepseek-flash` | 1.0 | 100 000 | low |

#### Domain Agents

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `emails_agent` | Anthropic | `claude-sonnet-5-5` | 0.0 | 10 000 | medium |
| `browser_agent` | Anthropic | `claude-sonnet-5-5` | 0.2 | 100 000 | medium |
| `subagent` | DeepSeek | `deepseek-flash` | 0.5 | 100 000 | high |
| `mcp_react_agent` | Anthropic | `claude-sonnet-5-5` | 0.2 | 100 000 | medium |
| `mcp_app_react_agent` | Anthropic | `claude-sonnet-5-5` | 1.0 | 100 000 | medium |

#### HITL (Human-in-the-Loop)

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `hitl_classifier` | Anthropic | `claude-haiku-5-5` | 0.0 | 5 000 | medium |
| `hitl_question_generator` | Anthropic | `claude-haiku-5-5` | 1.0 | 5 000 | medium |
| `hitl_plan_approval_question_generator` | Anthropic | `claude-haiku-5-5` | 1.0 | 5 000 | medium |

#### Memory & Journals

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `memory_extraction` | Anthropic | `claude-haiku-5-5` | 0.5 | 10 000 | medium |
| `memory_reference_extraction` | Anthropic | `claude-haiku-5-5` | 0.0 | 10 000 | medium |
| `memory_reference_resolution` | Anthropic | `claude-haiku-5-5` | 0.2 | 10 000 | medium |
| `open_loop_extraction` | Anthropic | `claude-haiku-5-5` | 0.2 | 10 000 | medium |
| `journal_extraction` | Anthropic | `claude-haiku-5-5` | 0.5 | 50 000 | medium |
| `journal_consolidation` | DeepSeek | `deepseek-flash` | 0.5 | 100 000 | low |
| `psyche_summary` | Anthropic | `claude-haiku-5-5` | 0.7 | 10 000 | medium |
| `relation_debrief` | Anthropic | `claude-haiku-5-5` | 0.4 | 5 000 | medium |

#### Proactivity

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `interest_extraction` | Anthropic | `claude-haiku-5-5` | 0.5 | 10 000 | medium |
| `interest_content` | Anthropic | `claude-haiku-5-5` | 1.0 | 50 000 | medium |
| `heartbeat_decision` | Anthropic | `claude-haiku-5-5` | 0.5 | 10 000 | medium |
| `heartbeat_message` | Anthropic | `claude-haiku-5-5` | 1.0 | 50 000 | medium |
| `discussion_context` | DeepSeek | `deepseek-flash` | 0.5 | 100 000 | low |
| `discussion_decision` | Anthropic | `claude-haiku-5-5` | 0.3 | 50 000 | medium |
| `discussion_message` | Anthropic | `claude-haiku-5-5` | 0.7 | 50 000 | medium |

#### Briefing

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `briefing` | Anthropic | `claude-sonnet-5-5` | 0.7 | 5 000 | none |

#### Tools & E-mails

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `tool_assist` | DeepSeek | `deepseek-flash` | 0.5 | 50 000 | low |
| `email_digest` | DeepSeek | `deepseek-flash` | 0.5 | 5 000 | low |
| `mail_analysis_sort` | DeepSeek | `deepseek-flash` | 0.5 | 10 000 | high |
| `mail_analysis_brief` | DeepSeek | `deepseek-flash` | 0.5 | 10 000 | high |

#### Stay Informed (News, Media)

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `news_translation` | Anthropic | `claude-haiku-5-5` | 0.0 | 50 000 | medium |
| `news_article` | Anthropic | `claude-haiku-5-5` | 0.0 | 50 000 | medium |
| `news_curator` | DeepSeek | `deepseek-flash` | 0.5 | 50 000 | low |
| `media_curator` | Anthropic | `claude-haiku-5-5` | 0.2 | 50 000 | medium |
| `media_translation` | Anthropic | `claude-haiku-5-5` | 0.2 | 50 000 | medium |

#### Document (Meetings, Workboard, Writing)

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `meeting_synthesis` | Anthropic | `claude-sonnet-5-5` | 0.2 | 100 000 | medium |
| `workboard_contract_judge` | Anthropic | `claude-sonnet-5-5` | 0.2 | 5 000 | medium |
| `writing_assist` | Anthropic | `claude-sonnet-5-5` | 0.2 | env | medium |

#### Practise (Focus, Theatre, Languages)

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `focus_coach` | Anthropic | `claude-sonnet-5-5` | 0.2 | 10 000 | medium |
| `theatre_research` | Anthropic | `claude-haiku-5-5` | 0.0 | 10 000 | medium |
| `theatre_actor` | Anthropic | `claude-sonnet-5-5` | 0.5 | 5 000 | medium |
| `theatre_feedback` | Anthropic | `claude-sonnet-5-5` | 0.2 | 10 000 | medium |
| `language_partner` | Anthropic | `claude-sonnet-5-5` | 0.5 | 10 000 | medium |
| `language_coach` | Anthropic | `claude-sonnet-5-5` | 0.2 | 10 000 | medium |

#### Documents & Images

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `document_generation` | Anthropic | `claude-sonnet-5-5` | 0.2 | 100 000 | medium |
| `interactive_page` | Anthropic | `claude-sonnet-5-5` | 0.2 | 100 000 | medium |
| `document_extraction` | DeepSeek | `deepseek-flash` | 1.0 | 100 000 | low |
| `document_ocr` | DeepSeek | `deepseek-flash` | 1.0 | 100 000 | low |
| `vision_analysis` | DeepSeek | `deepseek-flash` | 1.0 | 100 000 | low |
| `image_generation` | OpenAI | `gpt-image-2.6-flare` | — | — | — |
| `image_prompt_enhancement` | Anthropic | `claude-haiku-5-5` | 0.4 | 50 000 | medium |

#### Voice & Telephony

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `voice_transcription` | ElevenLabs | `scribe_v2` | — | — | — |
| `voice_tts` | Fish Audio | `s3-pro-free` | — | — | — |
| `voice_comment` | Anthropic | `claude-haiku-5-5` | 1.0 | 5 000 | none |
| `telephony_synthesis` | Anthropic | `claude-sonnet-5-5` | 0.4 | 100 000 | medium |

#### Personal Radio

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `radio_writer` | Anthropic | `claude-sonnet-5-5` | 0.6 | 50 000 | medium |
| `radio_analyst` | Anthropic | `claude-sonnet-5-5` | 0.3 | 50 000 | medium |
| `radio_verifier` | Anthropic | `claude-sonnet-5-5` | 0.0 | 50 000 | medium |
| `radio_translator` | Anthropic | `claude-haiku-5-5` | 0.2 | 50 000 | medium |
| `radio_voice` | Fish Audio | `s3-pro-free` | — | — | — |

#### LIA World

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `world_message_translator` | Anthropic | `claude-haiku-5-5` | 0.0 | 50 000 | medium |
| `world_companion_remarks` | Anthropic | `claude-sonnet-5-5` | 1.0 | 10 000 | medium |

#### Platform

| Slot | Provider | Model | Temp | Max Tokens | Reasoning |
|------|----------|-------|------|------------|-----------|
| `mcp_description` | Anthropic | `claude-haiku-5-5` | 0.3 | 5 000 | medium |
| `skill_description_translator` | Anthropic | `claude-haiku-5-5` | 0.2 | 5 000 | medium |
| `broadcast_translator` | Anthropic | `claude-haiku-5-5` | 0.3 | 5 000 | medium |
| `personality_translation` | Anthropic | `claude-haiku-5-5` | 0.3 | 5 000 | medium |
| `diagnostician` | Anthropic | `claude-sonnet-5-5` | 0.0 | 100 000 | medium |
| `resident_mind` | DeepSeek | `deepseek-flash` | 0.5 | 100 000 | low |

#### How the Reference Configuration Is Laid Out

1. **Claude Haiku 5.5** takes the short, structured work: query analysis, planning, semantic validation, HITL classification and questions, the memory, interest and journal extractions, the heartbeat and discussion decisions, the translations, the news articles.
2. **Claude Sonnet 5.5** writes and reasons at length: the browser and MCP agents, documents and interactive pages, meeting synthesis, the briefing and the initiative, the radio's writer, analyst and verifier, the Writing assistant, focus coaching, the Theatre and the Language Quarter.
3. **DeepSeek Flash** writes the chat answer (`response`), drives the ReAct loop (`react_agent`) and the sub-agents, and serves the inbox analysis, the e-mail digest, the journal consolidation, picture reading (vision, OCR), the transcription of documents into records, the Tools' assists, the news curation and the mind of an autonomous account.
4. **OpenAI** serves the optional image slot (`image_generation`), and speech runs on **Fish Audio** (synthesis) and **ElevenLabs** (remote dictation): each waits for its provider's key, added in the Admin UI.

> **Cost tip**: the dominant cost drivers are `response`, `planner` and the ReAct/browser loops. Any slot can be repointed at runtime from the Admin UI — including to a local Ollama model — without restart.

---

## Python Dependency Management

Since ADR-112, Python dependencies are **locked and reproducible**:

| File | Role |
|------|------|
| `apps/api/requirements.txt` / `requirements-dev.txt` | **Intent manifests** — direct dependencies, loose pins allowed |
| `apps/api/requirements.lock.txt` | **Universal runtime lockfile** — 195 exact pins + SHA256 hashes, one file for linux/amd64, linux/arm64 and Windows; installed by `Dockerfile.prod` |
| `apps/api/requirements-dev.lock.txt` | **Dev lockfile** — layered on the runtime lock (identical runtime versions); installed by `Dockerfile.dev`, CI and the local venv |

Workflow when changing a dependency:

```bash
# 1. Edit the manifest (requirements.txt or requirements-dev.txt)
# 2. Regenerate the lockfiles (requires uv; stable — only manifest changes move versions)
task deps:lock

# A targeted upgrade (a fix, at once), or everything after its cooldown, never backwards (ADR-331):
task deps:upgrade -- <package>
task deps:refresh

# 3. Reinstall locally
pip install --require-hashes -r apps/api/requirements-dev.lock.txt

# 4. Commit manifest AND lockfiles together
```

The CI `code-hygiene` job runs `scripts/check_requirements_lock.py` and **fails any manifest change that skips lockfile regeneration**. `uv` is a compile-time tool only — installs use vanilla pip with hash verification, and uv is absent from the final images. `pyproject.toml` declares no dependencies; it only configures tools (black, ruff, mypy, pytest).

Security: `pip-audit` and the SBOM (CI + release) audit the **full transitive tree** from the lockfile.

---

## Running Tests

### Backend Tests

```bash
task test:backend:unit:fast        # fast unit tests, xdist, no coverage (hook scope)
task test:backend:unit:coverage    # the CI unit suite verbatim, measuring coverage
task test:backend:coverage         # the coverage floor, on unit + integration together
task test:backend:unit             # all unit tests
task test:backend:integration      # integration tests (requires PostgreSQL + Redis)
task test:backend:agents           # agent-specific tests
task test:markers                  # F006 gate: no test may run in zero CI jobs
task test:backend:exhaustive       # full suite with coverage (long)

# Single test file / test name
cd apps/api && .venv/Scripts/pytest tests/unit/path/to/test_file.py -v
cd apps/api && .venv/Scripts/pytest tests/ -k "test_name" -v
```

### Frontend Tests

```bash
task test:frontend                 # vitest run
task test:frontend:coverage        # + the per-file coverage thresholds CI enforces
task test:e2e                      # Playwright + axe journeys (hermetic, mocked API)
cd apps/web && pnpm test:watch     # watch mode
```

### Pre-commit & CI

Git hooks (installed by `task setup:hooks`) run on every commit, on **staged files only**: `.bak`/secret/real-infrastructure detection, Ruff + Black + MyPy + fast unit tests (backend), ESLint + TypeScript check (frontend), i18n key parity across the 6 locales, LangGraph safety checks.

```bash
task pre-commit    # ~5 min — what the git hook runs
task ci:fast       # ~10 min — every CI gate that needs no external service (before pushing)
task ci            # + PostgreSQL, Redis, Docker, a browser
```

`.github/workflows/ci.yml` calls these same tasks rather than restating their commands ([ADR-151](architecture/ADR-151-Thin-CI-Workflow.md)), so a local run and a CI job execute literally the same thing. When a job goes red, read its `task ...` call and replay it.

---

## Troubleshooting

### Backend Won't Start

#### `ModuleNotFoundError`

```bash
cd apps/api
source .venv/bin/activate    # Windows: .venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements-dev.lock.txt
```

#### `pip` fails with a hash mismatch

The lockfile and manifest are out of sync — never hand-edit a `.lock.txt` file:

```bash
task deps:lock    # regenerate from the manifests, then reinstall
```

#### `Connection refused` — PostgreSQL / Redis

```bash
docker compose -f docker-compose.dev.yml ps postgres redis
docker compose -f docker-compose.dev.yml up -d postgres redis
docker compose -f docker-compose.dev.yml logs postgres

# Redis connectivity test
docker compose -f docker-compose.dev.yml exec redis redis-cli -a "$REDIS_PASSWORD" ping   # PONG
```

### Browser Can't Reach the App / API Calls Fail

Dev serves **HTTPS with self-signed certificates**. Visit https://localhost:8000 **and** https://localhost:3000 once each and accept both certificates — until then, frontend API calls fail silently. With `curl`, use `-k`.

Note: accepting the interstitial is enough for browsing, but **NOT for WebAuthn/passkeys** — see [WebAuthn / Passkeys in Development](#webauthn--passkeys-in-development-trusted-certificate-required) (`task dev:trust-cert`).

### Frontend Won't Start

```bash
# Cannot find module 'next'
cd apps/web && rm -rf node_modules && pnpm install

# EADDRINUSE: port 3000
# Linux/macOS: lsof -i :3000 && kill -9 <PID>
# Windows: netstat -ano | findstr :3000 && taskkill /PID <PID> /F
```

### Alembic Migrations

```bash
cd apps/api && source .venv/bin/activate
alembic current
alembic upgrade head

# Last resort (WARNING: data loss!)
alembic downgrade base && alembic upgrade head
```

### LLM Errors (`AuthenticationError`, empty responses)

LLM keys live in the database, not `.env`:

1. Log in as admin > **Settings > Administration > LLM Configuration**
2. Check the **Provider Keys** status for the failing provider and re-enter the key
3. Changes apply immediately (no restart)

If the Admin UI is unreachable (e.g. first boot), a temporary `.env` fallback works: `OPENAI_API_KEY=sk-...`

### Docker Desktop Network Access on Windows

On Windows, exposed ports are only reachable on `localhost` by default, not on the LAN IP.

```powershell
# Administrator PowerShell — forward the LAN IP to localhost
netsh interface portproxy add v4tov4 listenaddress=YOUR_LOCAL_IP listenport=8000 connectaddress=127.0.0.1 connectport=8000
netsh interface portproxy show v4tov4
# Remove: netsh interface portproxy delete v4tov4 listenaddress=YOUR_LOCAL_IP listenport=8000
```

Alternatives: Docker Desktop host networking (Settings > Resources > Network), or a reverse proxy. This issue does not exist on native Linux/macOS.

### Docker Compose

```bash
docker compose -f docker-compose.dev.yml logs api          # service logs
docker compose -f docker-compose.dev.yml restart api       # restart one service
docker compose -f docker-compose.dev.yml up -d --force-recreate

# Corrupted volumes (WARNING: data loss!)
docker compose -f docker-compose.dev.yml down -v && docker compose -f docker-compose.dev.yml up -d
```

### Slow Performance

```bash
docker stats                                    # container resources
docker compose -f docker-compose.dev.yml logs api | grep -i duration
```

| Symptom | Check | Lever |
|---------|-------|-------|
| Slow LLM responses | Grafana dashboard 05 (llm-tokens-cost) | Repoint heavy slots (`response`, `planner`) to a faster model in the Admin UI |
| Slow DB | `EXPLAIN ANALYZE`, dashboard 03 | Indexes, `DATABASE_POOL_SIZE` |
| Checkpoint contention | `checkpoint_errors_total{error_type="timeout"}` | Increase `LANGGRAPH_CHECKPOINT_POOL_MAX_SIZE` |
| Saturated Redis | dashboard 03 | `REDIS_MAX_CONNECTIONS`, eviction policy |

### Voice Mode

**Wake word not detected**: check browser microphone permission (`chrome://settings/content/microphone`) and look for "Sherpa KWS initialized" in the browser console (F12).

**Paid TTS not working (OpenAI / ElevenLabs)**:

1. Verify the provider key in the admin Provider Keys section
2. In the `voice_tts` slot config, confirm provider/model and that both `voice_male`/`voice_female` are set (ElevenLabs voice dropdown requires the `voices_read` key scope)
3. ElevenLabs Voice Library (community) voices require a paid plan — the free tier rejects them with HTTP 402; use the default voices
4. Edge TTS is free and always available as fallback

---

## Production Deployment

LIA ships multi-architecture images (`linux/amd64` + `linux/arm64`) — the reference production platform is a Raspberry Pi 5.

### Guided self-host installer (`./install.sh`)

For a fresh production machine, the guided installer (ADR-215) automates the
whole sequence below — see the complete
[self-hosting guide](./guides/GUIDE_SELF_HOSTING.md) for every setting and
failure mode. Its mode is conditional — the same rule holds before
and after release qualification:

- a **complete source checkout** defaults to a **local build**;
- an **official release directory** defaults to **prebuilt digests** only
  when its adjacent `lia-self-host-manifest.json` is qualified
  (`qualification="passed"`); absent or candidate manifests keep local;
- `./install.sh --local-build` in a release directory builds from the
  release's **verified embedded source context**;
- with neither a complete checkout nor a valid embedded context, it fails
  **before any mutation** and prints the exact qualified release asset
  required.

`./install.sh --resume` continues an interrupted install (re-prompting only
the secrets it never stores — the administrator password and the provider
keys, the optional Gemini key included — when bootstrap had not completed);
`./install.sh --reconfigure` changes routing/capability choices without
touching data, seeds, or secrets, after listing every `.env` value the new
answers would rewrite and asking you to confirm. The manual path below
remains fully supported.

### Configuration

1. Start from **`.env.min.prod.example`** (minimal working set) or `.env.prod.example` (full template) → `.env.prod`
2. Replace every `CHANGE_ME_*` placeholder; set your real domains (CORS, URLs, cookie domain, OAuth redirect URIs on Google/Azure side). The full template selects the `searxng` profile: generate its secret (`SEARXNG_SECRET=$(openssl rand -hex 32)`), or remove `searxng` from `COMPOSE_PROFILES` and empty `SEARXNG_URL` — the container refuses to start without a secret ([WEB_SEARCH.md](./technical/WEB_SEARCH.md))
3. Production hardening baked into the defaults: `DEBUG=false`, `LOG_LEVEL=INFO`, secure cookies, per-user rate limiting, no pgAdmin/Langfuse

### Secrets Encryption (SOPS + Age)

```bash
# Generate an Age key pair (keys/ is gitignored)
age-keygen -o keys/age-key-prod.txt

# Encrypt / decrypt .env.prod
export SOPS_AGE_KEY_FILE=keys/age-key-prod.txt
sops --encrypt --input-type dotenv --output-type dotenv .env.prod > .env.prod.encrypted
sops --decrypt --input-type dotenv --output-type dotenv .env.prod.encrypted > .env.prod
```

### Build & Deploy

```bash
task build                 # build all production images (docker-compose.prod.yml)

task deploy:prod           # full pipeline: encrypt + prepare bundle + scp + remote build & up
task deploy:prod:dry-run   # simulate without executing
task deploy:prepare        # prepare the PROD/ bundle only
```

`task deploy:prod` runs `scripts/deploy/deploy-prod.ps1`, which prepares a `PROD/` bundle (compose file, configs, `requirements.lock.txt`, generated `deploy.sh`), ships it to the server and **rebuilds the images on the target** before recreating every service (`up --force-recreate`), the collectors last (Alloy for logs, Tempo for traces), once Loki and Prometheus are back (ADR-211 amendment 2026-11-25). The production stack is the 15-service compose described [above](#launched-docker-services).

### Reference Content on a Fresh Production Install

The migrations alone leave a brand-new production database with the default personalities and an **older, partial LLM catalogue**: a model only the reference content prices is billed by its provider and recorded at zero. The reference content lives in `infrastructure/database/seeds/` and is mounted read-only into the API container: five domain files (Google API pricing, image pricing, LLM configuration, LLM pricing, personalities) and a verification file that runs last.

The guided installer applies it for you. On the manual path it is applied **only** when you ask for it, on a **fresh install or a restore onto an empty database**, and the entrypoint needs the identity of the bundle as well as the intent. `docker-compose.prod.yml` declares `APPLY_SEEDS` alone, so both travel through a throwaway override, the way the installer's own does:

```bash
# On the server, from the deployed directory (~/lia)

# 1. The bundle digest: the six files in this order, as apply_reference_seeds.sh recomputes it
#    (the Python twin is compute_seed_bundle_sha256 in scripts/install/seed_bundle.py)
digest=$(
  for name in google_api_pricing_seed.sql image_generation_pricing_seed.sql llm_config_seed.sql \
              llm_pricing_seed.sql personalities_seed.sql verify_reference_seeds.sql; do
    file="infrastructure/database/seeds/$name"
    printf '%s\0%s\n' "$file" "$(sha256sum "$file" | cut -d' ' -f1)"
  done | sha256sum | cut -d' ' -f1
)

# 2. One start carrying the intent and the digest
cat > docker-compose.seed.yml <<EOF
services:
  api:
    environment:
      - APPLY_SEEDS=true
      - SEED_BUNDLE_SHA256=$digest
EOF
docker compose -f docker-compose.prod.yml -f docker-compose.seed.yml up -d --force-recreate api

# 3. Then remove the override: the next normal deploy must NOT carry it
rm docker-compose.seed.yml
docker compose -f docker-compose.prod.yml up -d --force-recreate api
```

> **Warning — this bundle is destructive by design.** `personalities_seed.sql`, `google_api_pricing_seed.sql` and `image_generation_pricing_seed.sql` empty their tables before re-inserting the reference rows; `llm_pricing_seed.sql` retires the tariffs it supersedes (`llm_config_seed.sql` writes no slot row: a slot's configuration is its code default until an administrator changes it). `personalities` cascades: `users.personality_id` is `ON DELETE SET NULL`, so applying the seeds to a **populated** database would reset the personality every user has chosen.

Four **independent** conditions must hold, and all of them fail closed:

| Condition | Meaning | If it cannot be established |
|-----------|---------|-----------------------------|
| Intent | `APPLY_SEEDS=true` | absent by default → seeds skipped |
| Target | no row of `users` has a `personality_id`: **nobody has chosen a personality** | unreadable **or** non-zero → seeds refused |
| Bundle | `system_settings` holds no `SELF_HOST_SEED_BUNDLE` marker: **no bundle has committed here** | unreadable **or** present → seeds refused |
| Identity | `SEED_BUNDLE_SHA256` is set and equals the digest `apply_reference_seeds.sh` recomputes from the mounted files | unset → seeds refused; different → the API stops, nothing applied |

The target and the marker are what protect a live installation. `APPLY_SEEDS` is interpolated by Compose from the shell **and** from the project `.env`, so a value left behind in an env file would otherwise re-arm the deletion on every later deploy: these two checks make that stale value harmless. Both counts are used strictly as a **veto**, never as a trigger: an unreadable count refuses, exactly like a non-zero one.

The application is atomic: one `psql` process runs the five domains and the verification file in a single transaction, an unmet postcondition rolls everything back, and the marker commits with the data or not at all.

Verify afterwards — the deploy log prints one of four unambiguous outcomes:

- `APPLY_SEEDS=true and nobody has chosen a personality - applying the seed bundle atomically ...` followed by `SQL seeds applied and verified successfully`: the bundle and its marker are committed;
- `ERROR: APPLY_SEEDS=true but ... - SQL seeds SKIPPED`, the line naming the reason (a count that could not be read, `N user(s) already chose a personality`, a marker that already exists, `SEED_BUNDLE_SHA256 is not set`): nothing was touched and the API starts;
- `ERROR: seed bundle application FAILED and was rolled back - the database is unchanged`: a digest mismatch or an unmet postcondition, and the API stops there;
- `Skipping SQL seeds (set APPLY_SEEDS=true for a fresh install only)`: the normal line on every ordinary deploy.

In development the equivalent is `task db:seed:sql` (or `task db:reset`), which targets the dev database directly and does not go through this gate.

### Post-Deploy Operations

- **Backups**: the `postgres-backup` sidecar starts with the stack; the prod deploy pipeline (`scripts/deploy/deploy-prod.ps1` → `prepare-prod.ps1`) creates the host backup directory (chmod 700). Verify restores periodically with `task backup:verify` — the restore path is documented and tested ([runbook](./runbooks/DATABASE_BACKUP_RESTORE.md)).
- **Migrations** run automatically on API startup.
- **Monitoring**: Grafana/Prometheus/Loki/Tempo are part of the prod stack; Portainer provides container administration.

> Full server setup (reverse proxy/tunnel, systemd, first-boot checklist): [GUIDE_DEPLOYMENT.md](./guides/GUIDE_DEPLOYMENT.md).

---

## Next Steps

### Recommended Reading

| Priority | Document | Description |
|----------|----------|-------------|
| **1** | [ARCHITECTURE.md](./ARCHITECTURE.md) | Overall system architecture |
| **2** | [ARCHITECTURE_LANGRAPH.md](./ARCHITECTURE_LANGRAPH.md) | LangGraph multi-agent system (Pipeline + ReAct) |
| **3** | [technical/HITL.md](./technical/HITL.md) | Human-in-the-Loop approval system |
| **4** | [technical/PLANNER.md](./technical/PLANNER.md) | ExecutionPlan DSL + FOR_EACH iteration |
| **5** | [technical/LLM_CONFIG_ADMIN.md](./technical/LLM_CONFIG_ADMIN.md) | LLM slots administration |

### Feature Deep-Dives

| Document | Feature |
|----------|---------|
| [technical/BRIEFING_DOMAIN.md](./technical/BRIEFING_DOMAIN.md) | Today Briefing |
| [technical/JOURNALS.md](./technical/JOURNALS.md) | Personal journals |
| [technical/PSYCHE_ENGINE.md](./technical/PSYCHE_ENGINE.md) | Psychological state |
| [technical/HEALTH_METRICS.md](./technical/HEALTH_METRICS.md) | Health metrics |
| [technical/SUB_AGENTS.md](./technical/SUB_AGENTS.md) | Sub-agents |
| [technical/BROWSER_CONTROL.md](./technical/BROWSER_CONTROL.md) | Browser control |
| [technical/VOICE_MODE.md](./technical/VOICE_MODE.md) | Voice mode |
| [guides/GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) | RAG knowledge spaces |
| [technical/LONG_TERM_MEMORY.md](./technical/LONG_TERM_MEMORY.md) | Long-term memory |
| [technical/SMART_SERVICES.md](./technical/SMART_SERVICES.md) | Smart services (caching, pattern learning) |

### Practical Tutorials

| Tutorial | Document |
|----------|----------|
| Create a new agent | [guides/GUIDE_AGENT_CREATION.md](./guides/GUIDE_AGENT_CREATION.md) |
| Add a tool | [guides/GUIDE_TOOL_CREATION.md](./guides/GUIDE_TOOL_CREATION.md) |
| Observability & dashboards | [technical/GRAFANA_DASHBOARDS.md](./technical/GRAFANA_DASHBOARDS.md) · [technical/METRICS_REFERENCE.md](./technical/METRICS_REFERENCE.md) |
| Prompts | [guides/GUIDE_PROMPTS.md](./guides/GUIDE_PROMPTS.md) |
| Testing strategy | [guides/GUIDE_TESTING.md](./guides/GUIDE_TESTING.md) |
| Development workflow | [guides/GUIDE_DEVELOPPEMENT.md](./guides/GUIDE_DEVELOPPEMENT.md) |

### External Resources

| Resource | Link |
|----------|------|
| **LangGraph Docs** | [langchain-ai.github.io/langgraph](https://langchain-ai.github.io/langgraph/) |
| **FastAPI Docs** | [fastapi.tiangolo.com](https://fastapi.tiangolo.com/) |
| **Next.js Docs** | [nextjs.org/docs](https://nextjs.org/docs) |
| **Task** | [taskfile.dev](https://taskfile.dev/) |
| **uv** | [docs.astral.sh/uv](https://docs.astral.sh/uv/) |
| **Langfuse Docs** | [langfuse.com/docs](https://langfuse.com/docs) |
| **Sherpa-onnx** | [k2-fsa.github.io/sherpa](https://k2-fsa.github.io/sherpa/) |

---

## Final Checklist

### Infrastructure

- [ ] `docker compose -f docker-compose.dev.yml ps` — all services healthy (20 in dev, 26 with the Langfuse profile)
- [ ] Backend answers: `curl -k https://localhost:8000/health` (liveness) and `curl -k https://localhost:8000/ready` returns 200 (readiness — DB + Redis up)
- [ ] Frontend reachable: https://localhost:3000 (certificate accepted on **both** :3000 and :8000)
- [ ] Migrations applied (`task db:migrate`), admin created, seeds loaded (`task db:seed:sql`)

### Configuration

- [ ] `SECRET_KEY` and `FERNET_KEY` generated (unique!)
- [ ] `POSTGRES_*` and `REDIS_*` credentials set
- [ ] At least one LLM provider key configured **via the Admin UI**
- [ ] A Gemini key configured if you use memory/interests/journals/RAG (embeddings)
- [ ] Google Cloud OAuth + APIs (if using Google login/connectors)
- [ ] Microsoft app registration (if using Microsoft connectors)
- [ ] Firebase + VAPID (if using push notifications)

### Features

- [ ] Login works, first conversation streams a response
- [ ] Execution mode menu (Pipeline, ReAct, Automatic) visible in the chat header
- [ ] Connectors connect and appear ACTIVE in Settings > Connectors
- [ ] Voice mode: microphone authorized, transcription works, TTS speaks
- [ ] Today Briefing renders on the home page

### Observability

- [ ] Grafana up (http://localhost:3001) — 35 dashboards load
- [ ] Prometheus up (http://localhost:9090)
- [ ] Langfuse up in dev (http://localhost:3002) if started via `task dev:langfuse` with `LANGFUSE_ENABLED=true`

### Tests

- [ ] `task test:backend:unit:fast` passes
- [ ] Pre-commit hooks installed (`task setup:hooks`)

---

## Support

| Resource | Description |
|----------|-------------|
| **GitHub Issues** | Bug reports & questions |
| **docs/runbooks/** | Operational procedures (backups, restore…) |
| **ADR Index** | [docs/architecture/ADR_INDEX.md](./architecture/ADR_INDEX.md) — 100+ architecture decisions |
| **Security** | [../SECURITY.md](../SECURITY.md) |

When creating an issue, include: LIA version (`git describe --tags`), OS and tool versions (Docker, Python, Node), sanitized logs, steps to reproduce.

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| **4.0** | 2026-07-08 | Full realignment on LIA v1.21.20: lockfile-based install (ADR-112) with dependency-management section; all defaults set to the production-proven values (`.env.prod`); LLM section rebuilt from the live production configuration (54 slots, DeepSeek-centric); HTTPS dev URLs; single root `.env` (incl. `NEXT_PUBLIC_*`); services/ports/dashboards/versions refreshed (17 dev services + opt-in Langfuse profile, 22 dashboards); added Briefing, Psyche, Health Metrics, RAG Spaces, Journals, Sub-agents, Usage Limits, Image Generation, Attachments, DevOps CLI, backups (ADR-109) and LangGraph pooling (ADR-111); removed legacy v6.x numbering, dead env vars and obsolete Claude-skills sections |
| **3.4** | 2026-04-01 | Platform setup guides (Google Cloud, Microsoft Azure, Firebase); LLM config moved to Admin UI |
| **3.2** | 2026-03-20 | Sub-Agents, Browser Control, Personal Journals, System Knowledge Spaces |
| **3.0** | 2026-03-13 | Telegram, MCP, Heartbeat, Skills, SOPS, Testing, Production Deployment sections |
| **2.0** | 2026-02-03 | Skills, FOR_EACH, Voice Mode, Interest Learning |
| **1.5** | 2025-12-15 | Routes API, OAuth Health Check |
| **1.0** | 2025-10-01 | Initial version |

---

**Congratulations!** You are now ready to use, operate and develop with LIA.

**Recommended next step**: [ARCHITECTURE.md](./ARCHITECTURE.md)

---

<p align="center">
  <strong>LIA</strong> — Multi-Agent AI Assistant
</p>
