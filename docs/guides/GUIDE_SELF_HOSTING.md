# Guide: Self-Hosting LIA — explain, configure, deploy

> **Audience:** anyone who wants to run LIA on their own machine or server.
> **Scope:** what you are installing, every setting you can choose, how the
> deployment runs, and what to do when a step fails.
>
> This guide describes the guided installer (ADR-215). The manual path in
> [GETTING_STARTED.md](../GETTING_STARTED.md) and
> [GUIDE_DEPLOYMENT.md](./GUIDE_DEPLOYMENT.md) remains fully supported and is
> the reference for anything this guide does not cover.

**Last Updated**: 2026-11-14

---

## Quick reference

```bash
git clone https://github.com/jgouviergmail/LIA-Assistant.git
cd LIA-Assistant
./install.sh
```

| I want to…                                | Command                                   |
| ----------------------------------------- | ----------------------------------------- |
| Check my machine without installing        | `./install.sh --check-only`                |
| Generate the config without starting it    | `./install.sh --dry-run`                   |
| Continue an interrupted install            | `./install.sh --resume`                    |
| Change routing/options later               | `./install.sh --reconfigure`               |
| Install unattended                         | `./install.sh --non-interactive --answers answers.env` |
| Move to a newer release                    | no command — see [Upgrading](#upgrading-to-a-newer-release) |

---

## 1. What you are installing

LIA is a multi-agent conversational assistant. Self-hosted, its services run
on your machine: conversations, memory, documents, and encrypted provider keys
are stored in **your** PostgreSQL. Model calls and enabled connectors send the
data needed for their task to their external provider. An enabled Simli avatar
receives the audio it animates.

Apple IMAP and outgoing SMTP over TLS validate the server certificate and hostname
before login. Their trust store is the API container's, not the host's: a private
certificate authority must be installed in that container's trust store. Do
not disable certificate checks to work around an untrusted certificate. The
credentials-free relay of the isolated demonstrator uses its private network.
Apple IMAP and credential probes use `APPLE_CONNECTION_TIMEOUT`. Every selected
protocol must pass before activation; a certificate refusal leaves the credentials
unchanged and reports the trust problem in the account's language.

### The stack the installer starts

| Container       | Role                                                  | Published to the network?     |
| --------------- | ----------------------------------------------------- | ----------------------------- |
| `web`           | Next.js UI + server-side proxy to the API             | Yes (this is what you open)   |
| `api`           | FastAPI backend, LangGraph agents, schedulers         | No — loopback only            |
| `postgres`      | All application data (pgvector for embeddings)        | No                            |
| `redis`         | Cache, rate limiting, cross-worker coordination       | No                            |
| `postgres-backup` | Daily/weekly/monthly `pg_dump` rotation             | No                            |
| Observability (optional) | Prometheus, Grafana, Loki, Tempo, exporters, Portainer | Loopback only        |
| `caddy` (optional) | Managed HTTPS in front of `web` and `api`          | Yes — 80/443                  |

Your browser talks **only to the web container**. It calls the API on the same
origin (`/api/v1/...`), and the web server forwards those calls internally to
`http://api:8000`. That is why the API never needs a published port.

```mermaid
flowchart LR
    B["Your browser"] -->|"HTTP(S)"| W["web (Next.js)"]
    W -->|"internal network"| A["api (FastAPI)"]
    A --> P[("postgres")]
    A --> R[("redis")]
    A -->|"model calls only"| X["LLM providers"]
    C["caddy (optional)"] -.->|"HTTPS mode"| W
    C -.-> A
```

### What the installer does in one pass

1. Checks your machine (OS, architecture, Docker, disk).
2. Asks a short questionnaire — nothing else is ever asked later — and
   checks each required provider key with its provider: a rejected key is
   reported at once and stops nothing.
3. Generates a private `.env` and a Compose overlay; creates the host
   directories it needs.
4. Builds (or pulls) the images and validates the settings **before** starting
   anything.
5. Starts the stack, applies the database migrations, and loads the reference
   seed data atomically.
6. Creates your admin account and stores your provider keys **encrypted in the
   database** — they are read from standard input, never from the command line.
7. Restarts the API so every worker picks up the committed keys.
8. Runs a verifier that proves the installation actually works, then prints a
   report that contains no secrets.

### What it deliberately does not do

- **No upgrade command.** Moving an existing installation to a newer release is
  a manual procedure — written out step by step in
  [Upgrading to a newer release](#upgrading-to-a-newer-release) — not an
  installer feature. `--resume` will refuse afterwards, by design.
- **No destructive reinstall.** There is no "wipe and start over" flag; your
  volumes are never removed by the installer.
- **No provider-key rotation.** Changing keys later is an authenticated
  operation in the Admin UI.

---

## 2. Before you start

### Host requirements

The installer refuses to continue if any of these is missing:

| Requirement       | Minimum                        | Why                                            |
| ----------------- | ------------------------------ | ---------------------------------------------- |
| Operating system  | Linux                          | The Compose stack and entrypoints target Linux |
| Architecture      | `x86_64` or `aarch64`          | Published images cover exactly these two       |
| Python            | 3.10+                          | Runs the installer itself (standard library only) |
| Docker            | Docker CLI + Compose v2        | Runs the stack                                 |
| Docker Compose    | **2.24.4+**                    | LAN port publication uses the `!override` tag  |
| Free disk space   | 10 GiB                         | Images, database, embeddings cache             |

The reference production platform is a Raspberry Pi 5 (arm64); an ordinary
x86 server or workstation works equally well.

The containers are sized for that reference host. On a larger one, raise the sizes
in `.env`, never in the Compose file: section `[88b] HOST SIZING` of
`.env.prod.example` lists them (cores and memory of the API, PostgreSQL, web and
browser containers, PostgreSQL's own caches). Raise `WEB_CONCURRENCY` with
`API_MEMORY_LIMIT`, about 2 GB per worker, and `DATABASE_MAX_CONNECTIONS` with it:
the API refuses to boot when the workers could open more connections than the
database accepts. A value above the host's cores is refused by Docker.

### What to have ready

- **Two model provider keys** — one for **Anthropic** and one for **DeepSeek**.
  These two are required because the reference configuration shipped with LIA
  (the maintainer's own proven production setup) answers the chat and runs the
  ReAct loop on DeepSeek, and analyses, plans and validates on Anthropic. You
  can change every model afterwards in the Admin UI.
- **An administrator email address** — this becomes your login.
- **A password** meeting the backend policy: at least 10 characters, 2
  uppercase letters, 2 digits, and 2 special characters. An administrator is
  never reset by e-mail
  ([ADR-363](../architecture/ADR-363-Password-Reset-Bounded-Per-Account-And-Bound-To-It.md)):
  if you forget it, set a new one from the server with the `set_password`
  command of the [Day-2 commands](#day-2-commands).
- **How people will reach LIA** — a LAN address, or a domain name if you want
  HTTPS (see §4.2).

Optional providers can be added later in the Admin UI, and LIA runs without
their keys. The installer asks for the Gemini one (skippable), and its final
report names every capability an install leaves without its key:

| Capability                | Provider   | Without its key                       |
| ------------------------- | ---------- | ------------------------------------- |
| Memory recall, search in documents, journals and interests | Gemini | Every search by meaning is unavailable |
| Image generation | OpenAI | No image is generated |
| Premium voice output (TTS) and remote dictation | ElevenLabs | ElevenLabs speech and remote dictation are unavailable; Edge TTS and local dictation remain available |
| Premium voice output, transcription and voice library | Fish Audio | Fish Audio speech, transcription and the voice library are unavailable; Edge TTS remains available |
| Native bounded decisions | TypeSafe (JEV) | Each JEV use stays off; LIA keeps its existing decision paths |

---

## 3. Installing

### The two modes

The installer never guesses. Its mode follows one rule, and that rule is true
both before and after a release has been qualified:

| Situation                                                        | Mode selected      |
| ---------------------------------------------------------------- | ------------------ |
| You cloned this repository (a complete source checkout)           | **local build**    |
| You extracted an official release whose adjacent manifest is qualified | **prebuilt digests** |
| You extracted a release whose manifest is absent or unqualified   | **local build**    |
| You pass `--local-build` in a release directory                   | **local build**, from the release's verified embedded source |
| Neither a complete checkout nor a valid embedded source exists     | It stops **before touching anything** and tells you which release asset to download |

In prebuilt mode the images are pinned to immutable digests
(`repository@sha256:...`) taken from the release manifest — never to a moving
tag such as `latest`. **Prebuilt mode stays locked until a release has passed
its clean-machine qualification**, so today a clone installs by building
locally. That takes longer on first run and is otherwise identical.

### Command-line flags

| Flag                          | Effect                                                                 |
| ----------------------------- | ---------------------------------------------------------------------- |
| *(none)*                      | Interactive install, mode resolved by the rule above                    |
| `--local-build`               | Force a local build (always wins over any manifest)                     |
| `--prebuilt`                  | Force prebuilt; fails if no qualified manifest sits next to the installer |
| `--manifest <path>`           | Point at the release manifest to use with `--prebuilt`                  |
| `--resume`                    | Continue an interrupted install                                         |
| `--reconfigure`               | Change routing/capability choices on a working installation             |
| `--non-interactive --answers <file>` | Read every answer from a file; never prompt                     |
| `--dry-run`                   | Generate and validate the configuration, start nothing                  |
| `--check-only`                | Run the prerequisite checks and exit                                    |

`--reconfigure` cannot be combined with install, resume, mode, or answers flags.

### Exit codes

| Code | Meaning                                                       |
| ---- | ------------------------------------------------------------- |
| `0`  | Success (or `--dry-run` / `--check-only` completed)           |
| `2`  | Bad usage, a rejected answer, or `.env` changes you declined during `--reconfigure` |
| `3`  | A prerequisite or safety check failed — nothing was started    |
| `4`  | A deployment step failed — the rollback path already ran       |
| `130`| You interrupted it — the line printed says how to continue: `./install.sh --resume` for an install, `--reconfigure` again for a reconfiguration |

---

## 4. Configuration reference

### 4.1 The questionnaire

Asked once, in this order. Secrets come last so you can abort before typing
anything sensitive. Each prompt is prefixed with its key (for example
`[admin_email]`), and that key is also the name to use in an answers file.

| Key                    | Asked when            | Values                                        | Default |
| ---------------------- | --------------------- | --------------------------------------------- | ------- |
| `wizard_language`      | always                | `en`, `fr`                                    | `en`    |
| `exposure`             | always                | `lan`, `proxy`, `caddy`                       | `lan`   |
| `server_host`          | exposure = `lan`      | hostname or IP your browsers will use (an IPv6 address without a zone) | —       |
| `web_domain`           | exposure = `proxy`/`caddy` | public web domain                        | —       |
| `api_domain`           | exposure = `proxy`/`caddy` | public API domain, different from the web domain (one proxy serves each name once) | —       |
| `caddy_email`          | exposure = `caddy`    | email for Let's Encrypt notifications          | —       |
| `admin_email`          | always                | your login address                             | —       |
| `admin_name`           | always                | display name                                   | `Admin` |
| `default_language`     | always                | `fr`, `en`, `es`, `de`, `it`, `zh-CN`          | `en`    |
| `observability`        | always                | `yes` / `no`                                   | `no`    |
| `self_diagnostics`     | always                | `yes` / `no` — LIA reads its own telemetry (ADR-247); with observability, alerts become in-app incidents | `no`    |
| `skill_sandbox`        | always                | `yes` / `no`                                   | `no`    |
| `live_mode`            | always                | `yes` / `no` — the Live voice mode (ADR-299): each person talks with LIA in real time on a live model they connect with their own key | `no`    |
| `personal_radio`       | always                | `yes` / `no` — on-demand personal radio (ADR-324); uses the instance's writing and voice providers and charges its cost to the listener | `no`    |
| `speaking_avatar`      | always                | `yes` / `no` — offer a speaking avatar; each person connects their own Simli key and opts in in Settings | `no`    |
| `world`               | always                | `yes` / `no` — offer LIA World, its shared presence and written exchanges; native activities remain private | `no`    |
| `writing`              | always                | `yes` / `no` — offer Writing (ADR-398): text, Markdown and Word documents with LIA's proposals as tracked changes; each request is charged to its person, and Word editing uses SuperDoc's DOCX engine, a proprietary component with its own licence | `no`    |
| `personal_growth`      | always                | `yes` / `no` — offer Focus, the Theatre and the Language Quarter (ADR-392, ADR-396): private sessions out of memory and journals, their coaching charged to each person, their voice on each person's own Live key | `no`    |
| `media`                | always                | `yes` / `no` — offer Media (ADR-401): each person's TV guide from declared public sources, and the cinema when a TMDB key is set | `no`    |
| `news`                 | always                | `yes` / `no` — offer News (ADR-402): the sources each person chooses, read in their language, translations and AI help billed to each person under their daily allowance | `no`    |
| `lia_mailbox`          | always                | `yes` / `no` — offer LIA's own mailbox (ADR-427): each person may connect a Gmail account created for LIA, writes to LIA by e-mail and receives its answers, questions and chosen notifications from it, LIA writing to that person alone; it uses the Google OAuth client configured after installation | `no`    |
| `composio`             | always                | `yes` / `no` — offer Composio (ADR-413): each person connects the apps of their own Composio project as personal MCP servers, with their own Composio key; LIA asks before it acts | `no`    |
| `external_access`      | always                | `yes` / `no` — offer external access (ADR-420): each person's own devices (a Siri Shortcut, an Android automation, an ESP32) talk to LIA in plain text over REST, each with a revocable key; the API must be reachable from those devices | `no`    |
| `external_audio_direct` | `external_access` and `live_mode` are `yes` | `yes` / `no` — offer Audio Direct (ADR-424): a device of each person's own, such as the LIA companion (an ESP32-S3 board), holds their Live direct session out loud with a revocable key of its own, on the Live provider they connect | `no`    |
| `web_search`           | always                | `yes` / `no` — the instance's web search (SearXNG, ADR-382) for every person with no search key of their own; a person's own Brave key always wins | `yes`   |
| `ntfy_server`          | always                | `yes` / `no` — the instance's own ntfy server (ADR-391): people receive LIA's notifications in the ntfy app (Android or iPhone, no Google account); without it a person can still subscribe through a public server such as ntfy.sh | `no`    |
| `ntfy_domain`          | `ntfy_server` = `yes`, exposure = `proxy`/`caddy` | the ntfy server's own public domain (ntfy serves no sub-path), different from the web and API domains | — |
| `ntfy_ios_relay`       | `ntfy_server` = `yes` | `yes` / `no` — wake iPhones at once through ntfy.sh, which then receives each message's id and a hash of its topic's address, never its text; without it an iPhone may receive them hours late | `no`    |
| `admin_password`       | always *(hidden)*     | 10+ chars, 2 uppercase, 2 digits, 2 specials   | —       |
| `tmdb_api_key`         | `media` = `yes` *(hidden, optional)* | the instance's TMDB API key for Media's cinema; Enter keeps the TV guide alone; written to the private `.env` only | —       |
| `provider_key_anthropic`| always *(hidden)*    | your Anthropic API key                         | —       |
| `provider_key_deepseek`| always *(hidden)*     | your DeepSeek API key                          | —       |
| `provider_key_gemini`  | always *(hidden, optional)* | your Google Gemini API key — memory recall and searches by meaning; an empty answer skips it | — |

Secrets are read through a hidden prompt, never echoed, and never written to
`.env`, to the installer state, or to the log. The Gemini key, like the two
others, is stored encrypted in the database and can be added later in
**Settings → Administration → LLM Configuration**.

As soon as the keys are entered, the installer asks each required provider
whether it accepts its key: one read-only request to the provider's model
list, the key in a request header. A rejected key is reported at once, and so
is a provider that could not be reached; neither stops the installation, and
the key can be corrected afterwards in the Admin UI. The optional Gemini key
is not checked.

### 4.2 Choosing an exposure

This is the one decision worth thinking about.

| Mode    | Choose it when                                          | What gets published        | URL your users open       | Session cookies |
| ------- | -------------------------------------------------------- | -------------------------- | ------------------------- | --------------- |
| `lan`   | Home or office network, no domain name                    | Web port `3000` on all interfaces | `http://<host>:3000` | Not marked secure (plain HTTP) |
| `proxy` | You already run nginx/Traefik/Caddy on this host          | Nothing new — ports stay on loopback | `https://<your-domain>` | Secure |
| `caddy` | You have domain names and want HTTPS handled for you      | `80` and `443` via a Caddy container | `https://<web-domain>` | Secure |

Notes that matter in practice:

- **`lan`** publishes the web port only. The API stays loopback-only; browsers
  reach it same-origin through the web container.
- **`proxy`** keeps every port bound to `127.0.0.1`, so **your reverse proxy
  must run on the same host** (the usual setup). If it runs elsewhere, publish
  the web port yourself in your own Compose override.
- **`caddy`** obtains and renews certificates automatically and serves two
  virtual hosts: your web domain in front of `web`, and your API domain in
  front of `api`. Point both DNS records at this machine before installing.
- **With the ntfy server** (`ntfy_server = yes`): `lan` also publishes port
  `2586`, which phones subscribe to; `proxy` keeps it on `127.0.0.1:2586`, for
  your proxy to route the ntfy domain to (see « Instance ntfy server » in
  [Optional capabilities](#46-optional-capabilities)); `caddy` serves the ntfy
  domain as a third virtual host — point its DNS record at this machine too.

### 4.3 Secrets the installer generates for you

You are never asked for these; they are created with a CSPRNG and written to
your private `.env` (mode `0600`):

| Variable            | Purpose                                                    |
| ------------------- | ---------------------------------------------------------- |
| `SECRET_KEY`        | Session/JWT signing                                        |
| `FERNET_KEY`        | Encrypts provider keys and personal data **at rest**       |
| `POSTGRES_PASSWORD` | Database password                                          |
| `REDIS_PASSWORD`    | Redis password                                             |

> **Never rotate `FERNET_KEY` by hand.** Every encrypted row in your database
> was written with it; replacing it makes those rows unreadable. On
> `--reconfigure` the installer reloads the existing values and refuses to
> continue if any is missing, duplicated, or still a placeholder.

Enabling observability also configures Grafana: the initial user is `admin` and
a strong password is generated in the private `.env` when its value is absent
or empty. Existing non-empty `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD`
values are preserved on retries, `--resume` and `--reconfigure`, including when
the profile is disabled and later enabled again. The password is hidden in
the existing reconfiguration confirmation.

`GRAFANA_ADMIN_PASSWORD` only bootstraps the admin password on
[Grafana's first run](https://grafana.com/docs/grafana/latest/setup-grafana/configure-grafana/#admin_password).
If its database is already initialized, changing `.env` does not reset the
account: keep the existing login and use Grafana's password-change procedure
when needed.

### 4.4 Values derived from your answers

| Variable                | Value                                                     |
| ----------------------- | --------------------------------------------------------- |
| `APP_URL_SERVER`        | `http://<server_host>:3000` (LAN) or `https://<web_domain>` |
| `FRONTEND_URL`, `API_URL`, `CORS_ORIGINS` | The same origin                         |
| `SESSION_COOKIE_SECURE` | `false` on LAN, `true` otherwise                           |
| `DEFAULT_LANGUAGE`      | Your chosen application language                           |
| `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_APP_URL` | **Deliberately empty**                |
| `ENVIRONMENT`, `DEBUG`, `LOG_LEVEL` | `production`, `false`, `INFO`              |
| `DIAGNOSTICS_ENABLED`, `LIVE_ENABLED`, `RADIO_ENABLED` | Your `self_diagnostics` / `live_mode` / `personal_radio` answers |
| `AVATAR_ENABLED`        | Your `speaking_avatar` answer; each account still needs its own opt-in and Simli connector |
| `WORLD_ENABLED`         | Your `world` answer; the administrator capability switch and each participant's presence consent remain effective |
| `WRITING_ENABLED`, `WRITING_DOCX_ENABLED` | Your `writing` answer; Writing's own request and budget ceilings keep their defaults |
| `FOCUS_ENABLED`, `FOCUS_COACHING_ENABLED`, `THEATRE_ENABLED`, `LANGUAGE_QUARTER_ENABLED` | Your `personal_growth` answer; the administrator capability switches remain effective |
| `MEDIA_ENABLED`, `MEDIA_AI_ENABLED` | Your `media` answer; `TMDB_API_KEY` comes from the private `tmdb_api_key` answer and is kept as configured when skipped |
| `NEWS_ENABLED`, `NEWS_AI_ENABLED` | Your `news` answer; News' own bounds (`NEWS_*`) keep their defaults, and its categories stay a JEV usage the administrator switches on |
| `COMPOSIO_ENABLED`      | Your `composio` answer; no instance key: each person's own Composio key opens the connector, and the administrator capability switch remains effective |
| `EXTERNAL_ACCESS_ENABLED` | Your `external_access` answer: it mounts the plain-text routes; the administrator capability switch and each person's own switch still open the door, and the limits (`EXTERNAL_ACCESS_*`) keep their defaults |
| `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` | Your `external_audio_direct` answer, `true` only beside `external_access` and `live_mode`: the device door opens the person's Live direct session; each person makes the device's key in Settings › External access (Audio Direct) |
| `SEARXNG_URL`, `SEARXNG_SECRET` | Your `web_search` answer: `http://searxng:8080` and a generated 64-hex secret, kept across reconfigurations (an empty URL when `no`); the `searxng` Compose profile follows the same answer |
| `NTFY_SERVER_URL`, `NTFY_PUBLIC_URL`, `NTFY_BEHIND_PROXY`, `NTFY_UPSTREAM_BASE_URL` | Your `ntfy_server`, `ntfy_domain` and `ntfy_ios_relay` answers: `http://ntfy:80` where LIA publishes, `http://<server_host>:2586` (LAN) or `https://<ntfy_domain>` where phones subscribe, `true` behind a proxy, `https://ntfy.sh` when iPhones are relayed; empty URLs when `no`. The `ntfy` Compose profile follows the same answer |
| `NTFY_PUBLISH_TOKEN`, `NTFY_ACCOUNT_HASH` | Generated when the ntfy server runs, kept across reconfigurations (and while it is off, for a re-enable), replaced only when the server could not start on them: LIA's access token, and its account's hash — random characters no password matches, so the token is the account's only key |
| `AVATAR_MINTS_PER_HOUR`, `AVATAR_SESSION_LENGTH_SECONDS`, `AVATAR_IDLE_SECONDS`, `AVATAR_HTTP_TIMEOUT_SECONDS`, `AVATAR_CONNECT_TIMEOUT_SECONDS`, `AVATAR_PRESENCE_TIMEOUT_SECONDS` | Finite defaults aligned with [the API's avatar settings](../../apps/api/src/core/config/avatars.py), including the server-controlled relay's validated-presence bound |
| `ELEVENLABS_TTS_MAX_CONCURRENCY` | The application default; lower it to your ElevenLabs account allowance before enabling its speech synthesis |
| `FISHAUDIO_MAX_CONCURRENCY` | The application default; lower it to your Fish Audio account allowance before enabling its speech or transcription |

The two empty `NEXT_PUBLIC_*` values are intentional: the web image is
host-neutral and same-origin, so the canonical address is resolved at request
time from `APP_URL_SERVER` rather than baked into the JavaScript bundle. That
is what lets one image serve any hostname.

The optional `NEXT_PUBLIC_FIREBASE_*` browser settings are explicitly empty on
a fresh installation. Empty values provision no Firebase project or push
service; configure Firebase only when you intend to use that integration.

### 4.5 What is never in `.env`

**Your provider keys.** They are sent to the API over standard input during
bootstrap and stored Fernet-encrypted in the `provider_api_keys` table. They
never appear in `.env`, in a command line, in the installer state, or in the
log. The same applies to your admin password.

### 4.6 Optional capabilities

**LIA World** (`world = yes`) offers the shared isometric campus through the
authenticated application's navigation. The browser draws it; the existing
Redis and PostgreSQL services own admission, movement and private messaging
attempts. No service, provider key question or special bootstrap step is added.
The ordinary migrations create its tables and owner preferences; its dedicated
translator slot comes from the native model registry. The installer defaults to
`no`, and older answers/state files keep it disabled. Reconfiguration preserves
the recorded choice and any tuned capacity or namespace. Forward WebSocket
upgrades for `/api/v1/world/ws`, retain the native operator capability, and
review the translator model/provider key and its price before offering paid
translation. Each participant consents to sharing their account name and
appearance; accepted peers can see coarse connection/home status, while native
activities and home contents stay private. Human voice remains a proposal. See
[the World guide](../technical/WORLD_PROTOTYPE.md) for settings and hardware or
supplier qualification limits.

**Writing** (`writing = yes`) offers a workshop for text, Markdown and Word
documents in the application's menu. LIA's proposals arrive as tracked changes
the person accepts, modifies or dismisses; each request runs on the
`writing_assist` slot, is reserved before it is sent and charged to its person,
under Writing's own ceilings (`WRITING_ASSIST_*`). Word editing self-hosts
SuperDoc's DOCX engine, a separately licensed proprietary component fetched from
npm at build time and never modified; review its licence before offering Word
editing. See [Writing](../technical/WRITING_WORKSPACE.md).

**Personal growth** (`personal_growth = yes`) offers Focus, the Theatre and the
Language Quarter. A session is not a conversation: it feeds no memory or
journal. Their paid calls run on native slots (`focus_coach`, `theatre_actor`,
`theatre_feedback`, `theatre_research`, `language_partner`, `language_coach`)
and are charged to each person; a spoken session runs on each person's own Live
connector, never on an instance key. See [Focus](../technical/FOCUS.md),
[Theatre](../technical/THEATRE.md) and [Language Quarter](../technical/LANGUAGE_QUARTER.md).

**Media** (`media = yes`) offers the TV guide of each person's country, read from
the public XMLTV sources declared per country, and the films in cinemas when the
instance's TMDB key is set (`tmdb_api_key`, written only to the private `.env`).
Without the key, the guide works and the cinema says it is not configured. Its
four AI buttons run on the `media_curator` and `media_translation` slots only when a
person clicks them. See
[Media](../technical/MEDIA.md).

**Speaking avatar** (`speaking_avatar = yes`) makes the option available on the
instance. Each person connects their own **Simli** key and enables the avatar
in Settings; new accounts keep it off. The installer adds no service, instance
credential or runtime dependency. The normal migration chain creates the
account opt-in and connector availability before the API starts; reference
content seeds need no change. Session and idle durations stay finite, as do
connection and HTTP timeouts. An open session can consume personal Simli
credits during silence; LIA does not keep a Simli credit balance or billing
ledger. See [the speaking-avatar guide](../technical/SPEAKING_AVATAR.md).

**Google and Microsoft connectors** remain optional and are configured after
the installer. If you enable either provider, register its ordinary login and
per-service callback URIs **and** the grouped callback URI derived from your
API origin and prefix: `/api/v1/connectors/oauth-bulk/google/callback` or
`/api/v1/connectors/oauth-bulk/microsoft/callback`. This enables one consent
for selected services on a verified provider account; it introduces no new
mandatory environment setting, Compose service, seed or boot step. Existing
connections continue working until a person chooses the grouped flow. The
[platform setup guide](../GETTING_STARTED.md#external-platform-setup) lists
the complete callback set. A linked Google Drive or OneDrive folder follows its
changes by push only when `PUSH_CHANNELS_ENABLED` is on and `PUSH_WEBHOOK_URL`
names a public address; otherwise it re-syncs when linked and on a manual Sync.

**An anti-robot check on the password doors** (Cloudflare Turnstile,
[ADR-364](../architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md))
stays off until you create your own widget; it adds no Compose service or boot
step, and Cloudflare's Free plan covers it. When LIA is reached on a public
domain, the guided installer asks for the widget's two keys — give both or leave
both empty; Cloudflare's testing keys are refused — and writes them with
`TURNSTILE_ENABLED=true` to the private `.env`. On an instance already running
— a reconfiguration asks no secret — set them by hand as below. In the
Cloudflare dashboard, open *Turnstile*, add a widget in *Managed* mode and list
the hosts your pages are served from — the host of `FRONTEND_URL`, and of any
other web origin you added to `CORS_ORIGINS`. Cloudflare asks for a domain
name, so the check suits an instance on a public domain, not one reached by its
LAN address; a widget takes up to ten hostnames and a domain covers its
subdomains, so an instance and its demonstrator can share one. Then add to
`.env`:

```bash
TURNSTILE_ENABLED=true
TURNSTILE_SITE_KEY=<the widget's site key>
TURNSTILE_SECRET_KEY=<the widget's secret key>
```

and recreate the API so it reads them (`liac restart` keeps the old
environment): `liac up -d --no-build --force-recreate api`, with the file list
you start it with. The web needs no rebuild — the sign-in pages read the site
key from the API — and the API refuses to start with the check on and a key
missing. From then on the sign-up, sign-in and password-reset forms carry a
single-use token the API checks with Cloudflare; most visitors never see the
widget. When Cloudflare does not answer, the sign-in still goes through — even
when the widget could not load in the browser — while sign-ups and reset
requests are refused until it answers again: the core alert
`TurnstileUnavailable` (with observability) and its
[runbook](../runbooks/alerts/TurnstileUnavailable.md) say what to check, and how
to switch the check off meanwhile. A visitor whose browser blocks
`challenges.cloudflare.com` while your server reaches it is refused until they
allow it. The Google sign-in button is not covered yet.

**Observability** (`observability = yes`) adds twelve containers — Prometheus,
Grafana, Loki, Tempo, Alertmanager, the exporters and Portainer — all bound to
loopback. Their declared memory ceilings total about 3 GiB (roughly 850 MiB
reserved), so leave it off on a small machine. When you later run Compose by
hand, add the profile:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.install.yml \
  --profile observability ps
```

**Instance web search** (`web_search = yes`, the default). Without it, a person
with no Brave key of their own is searched on Wikipedia alone; the `searxng`
service that ships in `docker-compose.prod.yml` gives them web links instead, in
the chat, the enrichment of answers, their interests and the Tools
([ADR-382](../architecture/ADR-382-The-Instance-Searches-The-Web-For-Who-Has-No-Key.md),
[WEB_SEARCH.md](../technical/WEB_SEARCH.md)). It asks public search engines
(Google, Brave's site, DuckDuckGo, Bing News…) from your server's address,
unfiltered, is never published, and takes about 150 MiB. The wizard starts the
`searxng` profile, writes `SEARXNG_URL` and generates `SEARXNG_SECRET`, which it
keeps; answering `no`, now or in a later reconfiguration, stops the container. A
person who configured Brave keeps being searched with Brave. An installation made
before this question keeps what it runs until a reconfiguration asks it.

Without the wizard, add `searxng` to `COMPOSE_PROFILES` in `.env`
(comma-separated, e.g. `COMPOSE_PROFILES=observability,searxng`), then set:

```bash
SEARXNG_SECRET=$(openssl rand -hex 32)   # SearXNG refuses to start without it
SEARXNG_URL=http://searxng:8080
```

and restart. To stop it by hand, remove the profile, empty `SEARXNG_URL` and stop
the container by name
(`docker compose -f docker-compose.prod.yml --profile searxng stop searxng`):
Compose never counts a disabled profile's container as an orphan.

**Instance ntfy server** (`ntfy_server = yes`; `no` by default). A person then
receives LIA's notifications in the free ntfy app, on Android or on an iPhone,
with no Google account and no Firebase project of yours
([ADR-391](../architecture/ADR-391-Ntfy-Brings-The-Notifications-To-Any-Device.md),
[NTFY.md](../technical/NTFY.md)): they subscribe from **Settings → Notifications**
by scanning a QR code. Without it, a person can still subscribe through a public
server such as ntfy.sh. The `ntfy` service of `docker-compose.prod.yml` runs
read-only, with no capability and none of your `.env`; LIA alone publishes, with
a token the wizard generates, and anyone holding a topic's random name may read
it — that name is the password. It takes about 17 MiB. The wizard starts the
`ntfy` profile, writes the `NTFY_*` values and keeps the credentials; answering
`no` later stops the container.

iPhones: Apple's push reaches the ntfy app only through ntfy.sh. Answering `yes`
to `ntfy_ios_relay` lets your server ask ntfy.sh to wake a phone — ntfy.sh then
receives each message's id and a hash of its topic's address, never its text;
without it, an iPhone may receive a notification hours late. Android is not
concerned.

Behind your own proxy (`proxy`), route the ntfy domain to `127.0.0.1:2586`
without buffering — ntfy streams to the phones. With nginx:

```nginx
server {
  listen 443 ssl;
  server_name ntfy.example.org;
  location / {
    proxy_pass http://127.0.0.1:2586;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_request_buffering off;
    proxy_set_header Host $http_host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_read_timeout 3m;
  }
}
```

Without the wizard, add `ntfy` to `COMPOSE_PROFILES`, then set:

```bash
NTFY_SERVER_URL=http://ntfy:80
NTFY_PUBLIC_URL=https://ntfy.example.org   # where phones reach it
NTFY_BEHIND_PROXY=true                     # behind a proxy
NTFY_PUBLISH_TOKEN=tk_...                  # printf 'tk_%s' "$(LC_ALL=C tr -dc 'a-z0-9' </dev/urandom | head -c 29)"
NTFY_ACCOUNT_HASH=...                      # LC_ALL=C tr -dc './A-Za-z0-9' </dev/urandom | head -c 53
```

and restart. To stop it by hand, remove the profile, empty `NTFY_SERVER_URL` and
`NTFY_PUBLIC_URL`, and stop the container by name
(`docker compose -f docker-compose.prod.yml --profile ntfy stop ntfy`).

**Script sandbox** (`skill_sandbox = yes`) lets skills execute their scripts
and commands in a throwaway container, and lets the assistant run the short
script it writes when a step needs a computation. This **mounts the Docker
socket into the API container** — a deliberate privilege. Leave it off unless
you need it. Every run starts from the release's **sandbox image** (Python,
Node, the command-line tools skills call; no Docker client, no application
code — [ADR-327](../architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)):
a prebuilt install pulls it by the manifest's digest, a local build builds it
(`lia-skill-sandbox:local`).

> If you enable the sandbox, set the group id of your host's Docker socket in
> `.env`, otherwise the API cannot use the socket — replacing any value already
> there, since it belongs to the host:
> ```bash
> sed -i '/^DOCKER_GID=/d' .env && echo "DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)" >> .env
> ```
> When `--reconfigure` turns the sandbox on, it writes `DOCKER_GID` itself, from
> the group of `/var/run/docker.sock`, if `.env` holds none (a value already there
> is yours and stays). Run the command above after a fresh install with the
> sandbox, or whenever the socket's group changes.

**Live voice mode** (`live_mode = yes`) publishes the capability: a person then connects a live model — Gemini Live, GPT-Live or an ElevenLabs agent — with **their own key** in *Settings › Connectors* and talks with LIA in real time from the voice icon. The instance provisions nothing for it and pays only what LIA itself spends inside a session; the audio never transits the API. The models offered are those the seeded LLM pricing table declares (the seed ships them); an ElevenLabs agent is billed by the vendor on the person's key. Every bound lives under `LIVE_*` in `.env.prod.example`.

**Personal radio** (`personal_radio = yes`) enables the radio routes and the newsroom inside the existing API service; it adds no Compose service or external bootstrap step. A listener starts a session on demand, pays for its writing and voice synthesis under a published per-account limit, and stops it with the player or timer. Configure the radio's LLM and voice slots in the Admin UI before offering it; the API reports a missing voice instead of silently producing a programme. The installer defaults to `no` so a new host opts into this paid feature deliberately. See [RADIO.md](../technical/RADIO.md).

**JEV native decisions** are configured after installation in *Settings › Administration › JEV integrations*. They have no installer question, Compose service or extra boot step: every use starts off, and an administrator first adds the TypeSafe key, an active decision model and its tariff, then enables individual uses and the general switch. LIA validates each bounded answer and falls back to its existing path when it cannot use it; paid attempts and their fallback are both accounted. See [JEV_INTEGRATION.md](../technical/JEV_INTEGRATION.md).

**ElevenLabs and Fish Audio speech capacity** is shared across API workers and voice features. The generated environment includes `ELEVENLABS_TTS_MAX_CONCURRENCY` and `FISHAUDIO_MAX_CONCURRENCY`; match each limit to the allowance on your provider account before selecting its engine in Administration. Fish Audio counts synthesis, transcription and voice design against one allowance, and so does LIA. Finished speech segments still play in their intended order even if synthesis completes out of order.

The same overlay starts the **sandbox egress proxy** (`egress` service,
[ADR-298](../architecture/ADR-298-Sandbox-Egress-Toolbox.md)): the only way a
script the model wrote may reach the Internet — HTTPS only, to the hosts the run
declares, with the person's own connector keys swapped in by the proxy and never
inside the container. The overlay switches it **on** (it sets
`PYTHON_SANDBOX_EGRESS_ENABLED=true` in the API's environment, exactly as it
sets `SKILLS_SCRIPTS_ENABLED`, so the value in `.env` does not apply under the
overlay): a script may then reach the hosts of the person's own active
connectors, the hosts you list, and the hosts a person allowed when asked. To
keep the calculator without the exit, switch **Sandbox network access** off in
the admin panel's capability map — the switch is read at every run, no restart.
The proxy's image is pinned by digest in the overlay (amd64 and arm64), it runs
as `LIA_RUNTIME_UID` (1000 by default) and mints its own certificate authority
at start; the API waits for it to be healthy. Set `PYTHON_SANDBOX_EGRESS_HOSTS`
to a JSON list of hosts every account may reach without being asked — the
templates list the package registries and git's host (`registry.npmjs.org`,
`pypi.org`, `files.pythonhosted.org`, `github.com`), which accept no anonymous
upload, so a skill's `npm install` or `git clone` needs no question — and keep
`PYTHON_SANDBOX_EGRESS_ASK_ENABLED=true` so an unknown host is asked of the
person rather than refused (off, nobody allows a host by hand either). The alert `SandboxEgressProxyDown` watches the
proxy's health once the capability is on.

### 4.7 Unattended installs

Write an answers file using the question keys, one `key=value` per line:

```ini
wizard_language=en
exposure=lan
server_host=192.168.1.50
admin_email=admin@example.org
admin_name=Ops
default_language=fr
observability=no
self_diagnostics=no
skill_sandbox=no
live_mode=no
personal_radio=no
speaking_avatar=no
world=no
admin_password=CHANGE_ME_Ab12!!cdEf
provider_key_anthropic=CHANGE_ME_ANTHROPIC_KEY
provider_key_deepseek=CHANGE_ME_DEEPSEEK_KEY
# Optional — leave it out to skip:
# provider_key_gemini=CHANGE_ME_GEMINI_KEY
```

```bash
chmod 600 answers.env
./install.sh --non-interactive --answers answers.env
```

The file must be mode `0600`; a group- or world-readable file is rejected
(`answers_file_not_private`). It is read once and never copied. A missing or
invalid entry fails immediately with `missing_answer:<key>` or
`invalid_answer:<key>` — nothing is prompted in this mode. An optional key may
be left out.

### 4.8 Changing things later

```bash
./install.sh --reconfigure
```

| Can be changed             | Is immutable                                        |
| -------------------------- | --------------------------------------------------- |
| Exposure (LAN/proxy/Caddy) | Install mode and release identity                   |
| Server host, web/API domains | Admin email and display name                      |
| Caddy ACME email           | Every generated secret (including `FERNET_KEY`)     |
| Installer and default application language | Database identity and seed data |
| Observability, self-diagnostics, skill sandbox | Provider keys (Admin UI only)     |
| Live voice mode, personal radio, speaking avatar |                                   |

It asks the routing and capability questions again, each showing the answer
in force as its default — press Enter to keep it — and never asks a secret.
The new files are rendered beside the installation and validated with the new
`.env`; each current file is then backed up privately and replaced in one
atomic step, and the containers are recreated **without rebuilding**. Turning
the script sandbox on also obtains its image (and writes `DOCKER_GID`, see
§4.6), turning observability off stops its services, and a domain or e-mail
changed under Caddy makes Caddy reread its routes. The `.env` is updated, not
regenerated: only the values your answers decide change, so the lines you
added and the values you tuned yourself survive. It never re-seeds and never
re-runs bootstrap.

The values your answers decide (§4.4 — the origin URLs and `CORS_ORIGINS`, the
cookie flag, the language, the capability switches, the diagnostics webhook)
are rewritten from your answers, and a question's default is the answer
*recorded* at install. So before anything is replaced, every such value that
would differ from the `.env` in force is listed as `KEY: before -> after` (a
secret only as `(hidden)`), and applied only if you answer `yes`. Pressing
Enter answers `no`: nothing changes and the run stops (exit `2`,
`reconfigure_declined`). This is what keeps a value you edited by hand — a
second origin in `CORS_ORIGINS`, say — from being replaced in silence: answer
`yes` and add it back afterwards, or keep it by answering `no`.

If the stack does not come back ready — or you interrupt it, with Ctrl-C, by
closing your SSH session (`SIGHUP`) or with a `kill` (`SIGTERM`) — the previous
files are restored and the previous stack is brought up again and checked
ready; fix the cause and run it again. An interrupt while the questions are
asked changes nothing. Should even the restore fail, every replaced file is
kept beside it as `<name>.backup.<time>` and the installer prints the exact
Compose commands that bring the previous stack back — its own files, the
images file of a prebuilt install and the sandbox overlay included: copy each
backup back over its file, then run them. A reconfiguration only applies to a
completed installation: an interrupted installation is continued with
`--resume`.

---

## 5. Deploying and verifying

### The exact sequence

The installer runs these steps in this order, and stops at the first failure:

1. **Capture a rollback point** — for an existing installation, the running
   image IDs are tagged aside *before* a build can overwrite them.
2. **Acquire images** — `build api web` (local) or `pull api web` (prebuilt,
   never builds).
3. **Validate settings** — a throwaway API container checks your `.env` before
   anything starts for real.
4. **Start the stack** with seeding armed.
5. **Wait for `/ready`** — this proves the entrypoint finished the blocking
   seed step and the API is up.
6. **Disarm seeding** immediately, so a later resume can never re-seed.
7. **Bootstrap** — admin account and encrypted provider keys, in one database
   transaction, fed over standard input.
8. **Recreate the API** without rebuilding, then wait for `/ready` again. This
   is the barrier that guarantees every worker loaded the committed keys.
9. **Run the verifier** (below).
10. **Write the state file and print the report** — including the capabilities
    left degraded by a missing optional key, as the bootstrap reported them.

### The verifier

`/ready` proves the process serves; it does not prove the installation is
functional. The verifier does, and it is the last gate:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.install.yml \
  run --rm --no-deps -T --entrypoint "" api \
  python -m scripts.data.verify_installation \
  --admin-email you@example.org --seed-bundle-sha256 <digest-from-the-log>
```

| Check               | What it proves                                                     |
| ------------------- | ------------------------------------------------------------------ |
| `migrations`        | Exactly one migration head, and the database is on it               |
| `seed_marker`       | The reference data was applied under the **exact** expected digest  |
| `reference_data`    | Personalities, translations and pricing tables hold their contents  |
| `admin`             | Your account exists and is active, verified, and an administrator   |
| `provider_keys`     | Both required keys exist **and decrypt**                            |
| `provider_coverage` | Every core model slot resolves to a provider you actually keyed     |

Every check runs even after one fails, so you get a complete report. It prints
stable codes, never values, and exits `0` only when all six pass.

### Where your data lives

| What                | Location                                                    |
| ------------------- | ----------------------------------------------------------- |
| Database            | Docker volume `postgres_data`                               |
| Database dumps      | `../lia-data/postgres-backups` next to your install (mode `0700`) |
| Attachments, skills, caches | Named Docker volumes                                |
| Your private config | `.env` (mode `0600`), plus timestamped `.env.backup.*`      |

The backup directory sits **outside** the installation directory on purpose:
removing the checkout must never take your dumps with it. Restore procedure:
`docs/runbooks/DATABASE_BACKUP_RESTORE.md`.

### Files the installer generates

All are ignored by git and specific to your machine:

```text
.env                          your private configuration
.install-state.json           non-secret resume state + fingerprints
install.log                   redacted installation log
docker-compose.install.yml    your exposure/seeding overlay
docker-compose.images.yml     digest pins (prebuilt mode only)
infrastructure/caddy/Caddyfile  generated vhosts (Caddy mode only)
.env.backup.*                 timestamped backups of previous configs
```

### Your first login

1. Open the URL printed in the final report (`http://<host>:3000` on LAN, or
   your domain otherwise).
2. Sign in with the administrator email and password you chose.
3. Go to **Settings → Administration → LLM Configuration** to change any
   model, adjust its parameters, or add an optional provider key (Gemini for
   searches by meaning, OpenAI for image generation, Fish Audio or ElevenLabs
   for voice).

The models LIA ships with are the maintainer's own production configuration.
They work as-is; treat them as a starting point, not a constraint.

### Day-2 commands

```bash
# Always pass the same file list the installer used
alias liac='docker compose -f docker-compose.prod.yml -f docker-compose.install.yml'

liac ps                 # status
liac logs -f api        # follow the API
liac restart api        # restart one service
liac stop               # stop everything (data is preserved)
liac up -d --no-build   # start it again

# Set a forgotten password (asked twice, hidden), then sign the account out of
# every device — the only way back for an administrator
liac exec api python -m scripts.data.set_password --email you@example.com
```

### Removing an installation

The installer will never do this for you — deleting data is always a
deliberate, manual act:

```bash
liac down                 # stop and remove containers, KEEP the volumes
liac down --volumes       # ⚠ also destroys the database and every attachment
```

Your database dumps live outside the installation directory and survive both
commands; delete them separately if you really mean to.

### Upgrading to a newer release

The installer installs; it does not migrate. Moving an existing installation to
a newer release is the manual procedure below — and it is manual on purpose:
every step is one an operator must be able to see, stop and reverse.

**Read this first.** Database migrations run automatically, inside the API
container, at every start (`alembic upgrade head` in its entrypoint). That is
what makes the upgrade short — and what makes step 1 non-negotiable, because a
migration is applied the moment the new container boots and this project ships
no downgrade path.

**From a release before 4.4.0, with Microsoft connectors:** add
`…/connectors/microsoft-onedrive/callback` and the delegated `Files.Read`,
`Files.Read.All`, `Files.ReadWrite.All` and `MailboxSettings.ReadWrite` permissions to
the Entra registration. An Outlook connection keeps working and asks to be reconnected
once for its automatic replies and rules; OneDrive is connected from Settings > Connectors.

**From a release before 4.5.0:** the migrations remove the sixteen domain-agent slots no
turn read ([ADR-371](../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)),
and any override on them leaves with its row. The `tool_assist` slot starts from your
`email_digest` row with a larger output cap, else from your `response` row; with neither it
stays on its code default, so choose its model in **LLM Configuration** after the upgrade. What LIA does from the Tools
is on as soon as the new release runs, and each click spends on the instance's keys (see
[Connected services](#connected-services-and-the-tools-workspace)): add
`TOOL_ASSISTS_ENABLED=false` to your `.env` before step 6 to keep it off. The reference seeds
are not replayed: your slots keep the models you chose, and a model the reference catalogue
retired stays active and priced on your instance.

**From a release before 4.6.0:** twelve migrations run at boot. Every account starts on the
Fluent Color icon style (Lucide stays one click away in **Settings › Appearance**); the eight
JEV collection previews and the initiative's JEV gate leave with their rows, and each JEV
threshold keeps its qualified default until you move it
([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)).
Habit learning drops the « same request at the same hour » lock: recurring needs are rebuilt
from the request ledger by the nightly job, and proposals appear in **Alerts › Proposals**
([ADR-375](../architecture/ADR-375-Learned-Usage-Becomes-Proposals.md)). The `HABITS_DEVIATION_*`,
`RECURRENCE_LOCK_*` and `HEARTBEAT_OFFERS_WINDOW_DAYS` keys are ignored if your `.env` still
holds them; `RECURRENCE_DAY_HOURS_CAP` now counts the distinct hours of a day, so remove it or
set it to `24` if it still carries the former template's `5`. The peer-delivery migration
expects no delivery worker of the previous release to be running: step 3 already ensures it. The SMS display index is not backfilled: older texts stay searchable,
checked one by one, within the published limits.

**From a release before 5.0.0:** twenty-nine migrations run at boot. Every existing
discussion becomes its account's **Main**, the files a message used are recorded per
discussion from the archive, and the history indexes are rebuilt, so the first start takes
longer on a large database. The first migration expects no worker of the previous release
to be running (step 3 ensures it), and several downgrades refuse once the new tables hold
data: the dump of step 1 is the way back
([ADR-378](../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)).

- **Web search for accounts with no key stays off** after the upgrade: turn it on with
  `./install.sh --reconfigure` (answer `yes` to `web_search`) or by hand, as described under
  « Instance web search » in [Optional capabilities](#46-optional-capabilities). The first
  reconfiguration lists
  `SEARXNG_SECRET` and `SEARXNG_URL` as going from absent to empty even when you change
  nothing: an older `.env` does not hold these keys yet.
- **The instance's ntfy server is off** after the upgrade: offer it with
  `./install.sh --reconfigure` (answer `yes` to `ntfy_server`) or by hand, as described
  under « Instance ntfy server » in [Optional capabilities](#46-optional-capabilities).
  The first reconfiguration lists the six `NTFY_*` values as going from absent to empty
  (`NTFY_BEHIND_PROXY` to `false`) even when you change nothing: an older `.env` does not
  hold these keys yet.
- **Routines started by a signed call** are served as soon as the new release runs, at
  `…/api/v1/hooks/routines/<key>`: add `ROUTINE_WEBHOOKS_ENABLED=false` to your `.env` before
  step 6 to keep that address closed
  ([ADR-386](../architecture/ADR-386-A-Signed-Call-Starts-A-Routine.md)).
- **Attachments**: the chat's composer now takes every document format a knowledge space
  reads. An `.env` made from the full template still holds
  `ATTACHMENTS_ALLOWED_DOC_TYPES=application/pdf` and keeps PDFs alone until you remove or
  update that line.
- **`SUMMARIZATION_MODEL` is ignored**: the history summary now runs on the **Context
  Compaction** slot of **LLM Configuration**.
- **A new check at boot** refuses an `.env` whose embedding retries could outlast a document's
  lease: with the defaults nothing changes; if you raised `EMBEDDING_RETRY_MAX_ATTEMPTS` or
  lowered `RAG_JOB_LEASE_TTL_SECONDS`, the pre-flight of step 6 names the field to adjust.
- **One answer runs per account at a time, held in the database.** A worker killed in the
  middle of an answer (out of memory, power loss) leaves its account occupied until you close
  that execution by hand, with the commands of the
  [recovery runbook](../runbooks/CONVERSATION_EXECUTION_RECOVERY.md): nothing replays an
  instruction whose outcome is unknown, and nothing infers a stop from a silence. Since 6.2.0
  the server attests such a death and the next request frees the account (see below).
- The reference seeds are not replayed: your slots keep the models you chose, and the new
  installer requirement (an Anthropic and a DeepSeek key) concerns new installations only.

**From 5.1.0 or an earlier release:** three directories the API writes had no volume in
`docker-compose.prod.yml` — the originals of the knowledge-space documents
(`/app/data/rag_uploads`), the installed plugins (`/app/data/plugins/users`) and the account
exports (`/app/data/exports`) — so every update erased them with the container
([ADR-395](../architecture/ADR-395-Storage-Roots-Declared-And-Mounted.md)). The new release
mounts a volume on each, and the API now **refuses to start** when a durable directory lies in
the container's own filesystem (it names the variable and the path). What the stopped
container still holds since your previous update is carried across by the shared transfer
library in step 6, **before the new API starts**. Do not remove the old container beforehand.
If restoration fails, keep the API stopped and resume `restore_unmounted_data` with the same
Compose files; `../lia-data/storage-carry` retains the archives until the whole batch has
been restored. Do not rerun capture over an unfinished batch or start the API on its partial
files. A document whose original an EARLIER update erased stays
searchable; LIA says it can no longer attach or download it. Most of them can come back:
as an administrator, open **Settings → System RAG admin → Lost originals**, select **Check**,
then **Restore from sources** — each lost Drive file and Gmail thread is asked again of its
source (an unchanged one only gets its file back; one that changed is re-embedded at its
account's cost) and the meeting minutes and kept answers are written again. An uploaded file only comes back when its owner adds it
again. Do this before any reindex that changes the embedding dimension: that reindex is
refused while a document has lost its original.

**From a release before 6.2.0:** six migrations run at boot; two of them add a liveness
column to the conversation executions and to six tables of durable claims, so the first start
is a little longer on a large database. The dump of step 1 remains the way back.

- **A worker killed outright no longer leaves anything held.** Each API worker keeps one
  PostgreSQL session for its life, holding a lock in a key space of its own, so the server
  itself attests a death, and the next request that needs the dead worker's turn, Live session,
  coaching slot or file write frees it
  ([ADR-378](../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)).
  That is one more connection per worker, which the shipped pool profiles already count;
  `DATABASE_URL` must reach PostgreSQL directly or through a pooler in session mode, as the
  installer's own database does. What the previous release left running was never attested and
  keeps the [recovery runbook](../runbooks/CONVERSATION_EXECUTION_RECOVERY.md);
  `ORPHAN_WORK_RECOVERY_ENABLED=false` keeps the operator in every case.
- **The slots you never configured change model**: the code's defaults are now the
  configuration the project's production runs, and a slot without a row follows them. A slot you
  configured keeps your choice, and the reference seed writes no slot row any more
  ([ADR-215](../architecture/ADR-215-Self-Host-Installer.md)). Open **LLM Configuration**
  after the upgrade: a card marked « Default » runs the new model.
- **The pricing workbook is now schema v5** (an image rate for live models): export it again
  before editing it; a v4 workbook is refused by its version.
- **Fifty-nine settings that no code read are gone**: their keys in an older `.env` are
  ignored, and you may delete them — the evaluator's `EVALUATOR_*`, the `TOKEN_THRESHOLD_*`
  family, `PLANNER_MAX_STEPS`, `PLANNER_MAX_COST_USD` and the others listed in
  [ADR-107](../architecture/ADR-107-Dead-Code-Remediation-S7.md).
- **A push notification expires after a day** (`FCM_MESSAGE_TTL_SECONDS`, 24 hours by
  default), so a phone switched on later no longer shows reminders of moments already past.

#### 1. Back up — before anything else

```bash
alias liac='docker compose -f docker-compose.prod.yml -f docker-compose.install.yml'

# Database dump (the nightly job also writes here; take a fresh one anyway)
liac exec -T postgres pg_dump -U lia -d lia --format=custom \
  > ../lia-data/postgres-backups/pre-upgrade-$(date +%Y%m%d-%H%M%S).dump

# Your configuration and the current pins — this is your rollback point
cp .env                       ../lia-data/pre-upgrade.env
cp docker-compose.images.yml  ../lia-data/pre-upgrade.images.yml
```

Keep `pre-upgrade.images.yml`: it holds the digests you are running now, and
restoring it is the whole of a rollback.

#### 2. Download and verify the new release

From the release page, into an **empty directory outside your installation**:
`lia-self-host-bundle.tar.gz`, its `.sha256`, and `lia-self-host-manifest.json`.

```bash
mkdir -p ~/lia-upgrade && cd ~/lia-upgrade
sha256sum --check lia-self-host-bundle.tar.gz.sha256   # must print: OK
tar -xzf lia-self-host-bundle.tar.gz
```

A failing checksum ends the upgrade. Do not continue "just to see".

#### 3. Stop the application, keep the data

```bash
cd /path/to/your/install
liac stop            # containers stop; volumes, and therefore your data, stay
```

#### 4. Replace the files the release ships

Copy the extracted tree over your installation. These paths are **owned by the
release** and are safe to overwrite:

```text
install.sh                          docker-compose.prod.yml
docker-compose.skill-sandbox.yml    .env.min.prod.example
LICENSE                             infrastructure/caddy/Caddyfile.template
infrastructure/caddy/Caddyfile.ntfy.template
infrastructure/docker/postgres-init.sql
infrastructure/searxng/settings.yml infrastructure/sandbox-egress/
infrastructure/browser/             infrastructure/browser-egress/
scripts/install/                    infrastructure/observability/
scripts/deploy/lib/deploy_volume_carry.sh
infrastructure/database/seeds/      data/skills/system/
docs/knowledge/                     docs/runbooks/
```

That list is the bundle's own contents (`BUNDLE_FILES` and `BUNDLE_DIRS` in
`scripts/release/build_self_host_bundle.py`) — copying the extracted tree
wholesale gives you exactly it, which is simpler and cannot go stale:

```bash
cp -r ~/lia-upgrade/* /path/to/your/install/
```

A prebuilt installation also remembers the manifest it was made from (the
`--manifest` path): put the new `lia-self-host-manifest.json` there, in place of
the previous one. A later `./install.sh --reconfigure` reads it, and stops on
`manifest_unreadable` when it names no image for a service the new release ships.

If you run the observability profile, its configuration files changed too and
are bind-mounted: Compose does not recreate a container for a changed file, so
restart Prometheus once the stack is up
(`liac --profile observability restart prometheus`).

**Never overwrite** `.env`, `docker-compose.install.yml`,
`infrastructure/caddy/Caddyfile`, or `.install-state.json` — those are yours.
Compare `.env.min.prod.example` against your `.env` afterwards: a setting a
release makes mandatory appears there first, and an optional one runs on its
default until you set it.

#### 5. Re-pin the images to the new digests

`docker-compose.images.yml` still points at the previous release. Regenerate it
from the new manifest, using the release's own shipped code rather than editing
digests by hand:

```bash
PYTHONPATH=. python3 -c "
from scripts.install.manifest import load_manifest, render_image_lock
import pathlib, sys
m = load_manifest(pathlib.Path(sys.argv[1]), required_qualification='passed')
services = ['api','web','postgres','postgres-backup','redis']
pathlib.Path('docker-compose.images.yml').write_text(
    render_image_lock(m, services), encoding='utf-8')
" ~/lia-upgrade/lia-self-host-manifest.json
```

Add `'caddy'` to `services` if you installed behind Caddy, `'searxng'` if the
instance's web search is on, `'ntfy'` if the instance's ntfy server runs, and
the twelve observability services if you
enabled that profile — pin exactly the services your Compose layers start, no
more. The command refuses a manifest that is not
`passed`, so an unqualified build cannot be pinned by accident.

#### 6. Start, and let the migrations run

```bash
(
set -e
export COMPOSE_FILE=docker-compose.prod.yml:docker-compose.install.yml:docker-compose.images.yml
docker compose pull
# Your settings, judged by the NEW image before anything starts: it builds the
# real configuration (no database, no network) and names a refused field, never
# its value. A refusal here costs nothing: fix `.env`, then run it again.
docker compose run --rm --no-deps -T --entrypoint "" api \
  python -m scripts.validate_settings
# The shared transfer discovers durable roots in that same NEW image. It
# verifies that the old API is stopped and restores through a one-shot
# container; neither migrations nor API startup run on partial files.
. ./scripts/deploy/lib/deploy_volume_carry.sh
capture_unmounted_data
restore_unmounted_data
docker compose up -d --no-build --wait
)
```

`--wait` blocks until the health checks pass. Migrations happen during that
window, in the API container.

Never set `APPLY_SEEDS=true` for an upgrade. The seed bundle **deletes before it
inserts**; it exists for a fresh install only. The entrypoint refuses it once
anyone has chosen a personality, but do not rely on that refusal.

#### 7. Verify

```bash
curl -fsS http://localhost:8000/health   # app_version must be the new release
liac ps                                  # every service healthy
liac logs --since 5m api | grep -iE 'error|traceback'
```

Then sign in and send one message: `/health` answers for the process, not for
the chat path.

#### Rolling back

```bash
liac stop
cp ../lia-data/pre-upgrade.images.yml docker-compose.images.yml
liac -f docker-compose.images.yml up -d --no-build --wait
```

That returns the *code* to the previous release in seconds. It does **not**
undo a migration: if the new version migrated the schema, restore the dump from
step 1 as well (`docs/runbooks/DATABASE_BACKUP_RESTORE.md`). This is why the
dump is step 1 and not step 7.

#### Why `./install.sh --resume` is not the upgrade path

Resume is deliberately fail-closed: it compares fingerprints of the files it
generated and **stops** on any mismatch rather than repairing. Step 4 changes
those files by design, so a resume after an upgrade reports a mismatch and
refuses. That is the guard working, not a bug — do not try to satisfy it.

---

## 6. When something goes wrong

Every failure prints a stable code and, when relevant, the exact command to
continue. The installer never leaves a half-applied configuration: on failure
it restores the previous images and files, or — on a first install — simply
stops its own containers without touching volumes, `.env`, backups, or logs.

### Before anything started (exit `3`)

| Code                              | What it means                              | Do this                                     |
| --------------------------------- | ------------------------------------------ | ------------------------------------------- |
| `compose_version_too_old`         | Docker Compose is older than 2.24.4        | Upgrade Docker Compose                      |
| `prebuilt_requires_passed_manifest` | No qualified manifest next to the installer | Use `--local-build`, or download a qualified release |
| `unsupported_takeover_existing_env` | An `.env` exists but no installer state   | Move it aside, or keep using the manual path |
| `resume_without_state`            | `--resume` with nothing to resume          | Run `./install.sh` normally                 |
| `resume_stop_mismatch`            | The tree changed since the interrupted run | Start from a clean copy of the same release |
| `state_parse_error`, `state_schema_unsupported` | State file unreadable or from another version | Remove `.install-state.json` and reinstall |
| `reconfigure_without_state`       | `--reconfigure` with no recorded installation | Install first with `./install.sh`        |
| `reconfigure_before_install_complete` | The installation never finished its bootstrap | Finish it with `./install.sh --resume` |
| `manifest_unreadable`             | The release manifest this installation was made from is missing or invalid | Put the release's `lia-self-host-manifest.json` back where you installed from |
| `host_path_type_mismatch:<path>`  | A required directory exists as a file      | Fix that path                               |
| `generated_secret_missing:<KEY>`, `generated_secret_placeholder:<KEY>` | `.env` lost a generated secret | Restore a `.env.backup.*` |

### While answering (exit `2`)

| Code                        | What it means                                      |
| --------------------------- | -------------------------------------------------- |
| `missing_answers_file`      | `--non-interactive` without `--answers`             |
| `answers_file_missing`      | The answers file path does not exist                |
| `answers_file_not_private`  | The answers file is not mode `0600`                 |
| `missing_answer:<key>`      | That key is absent from the answers file            |
| `invalid_answer:<key>`      | That value failed validation (email, host, password) |
| `reconfigure_flags_exclusive` | `--reconfigure` combined with an install flag     |
| `reconfigure_declined`      | You answered `no` to the listed `.env` changes; nothing changed |

### During deployment (exit `4`)

| Code                    | What it means                                | Do this                                      |
| ----------------------- | -------------------------------------------- | -------------------------------------------- |
| `acquire_failed`        | Build or pull failed                          | Check disk space and network, then `--resume` |
| `settings_invalid`      | `.env` rejected before start                  | Read the message, fix `.env`, `--resume`      |
| `start_failed`          | Compose could not start the stack             | `liac logs` to see which service              |
| `readiness_timeout`     | The API never became ready                    | `liac logs api` — usually migrations or seeds |
| `bootstrap_input_error` | The admin/keys payload was rejected           | Check the password policy and both keys       |
| `bootstrap_failed`      | Admin/keys could not be committed             | `liac logs api`, then `--resume`              |
| `api_recreate_failed`   | The API could not be recreated after bootstrap | `--resume`                                   |
| `verify_failed`         | One of the six checks failed                  | Run the verifier manually to see which        |
| `reconfigure_invalid`   | Compose rejected the reconfigured files       | Nothing was swapped; fix the answer and rerun `--reconfigure` |
| `reconfigure_failed`, `readiness_timeout`, `reconfigure_io_error` after `--reconfigure` | The reconfigured stack did not come back | The previous files and stack are back, checked ready; read `install.log`, then rerun `--reconfigure` |
| `reconfigure_restore_failed` | Even the previous configuration did not come back ready | Copy each `<name>.backup.<time>` the run left back over its file, then run the commands the installer printed — the previous Compose selection exactly, the images file and the sandbox overlay included (`liac` alone names neither); `install.log` holds what stopped the new configuration, then the restore |

`--resume` re-prompts **only** the ephemeral secrets (admin password and the
provider keys, the optional Gemini key included) when bootstrap had not
completed, and asks for nothing at all once it had. It never repeats work that
already succeeded.

---

## 7. Two related surfaces

These are separate from self-hosting and listed here so you do not confuse
them with your installation.

- **The guided showroom on `/demo`.** A client-only, fully synthetic mission
  used on the public website. It is a build-time Web setting
  (`NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT=guided`) and contacts no account, no
  model, and no external service. Your installation does not need it — see
  [GUIDE_SHOWROOM.md](./GUIDE_SHOWROOM.md) if you maintain the public site.
- **The public demonstrator.** A completely separate, disposable deployment
  that hands a throwaway account to anonymous visitors: its own process,
  database, networks and nightly purge, documented in
  [DEMO_INSTANCE.md](../technical/DEMO_INSTANCE.md). It is **not** part of a
  self-hosted installation and must never share resources with one.

---

## 8. Verifying the installer itself

You can exercise the whole installer without deploying anything — no service
is started, nothing is pulled:

```bash
task test:install              # the wizard suite
task test:install:compose-matrix  # renders every exposure/mode combination and validates it
task lint:install              # Ruff + strict MyPy over the installer
task test:install:hermetic     # all of the above plus the backend contracts
```

`task test:install:compose-matrix` is the useful one if you customised
anything: it renders every combination of exposure, mode, observability and
sandbox, then asks Docker to validate the merged model.

---

## Connected services and the Tools workspace

The **Tools** workspace reuses the person's existing connectors. By hand, it needs
no new Compose service, provider key, reference seed or installer question. Its
default availability is declared in `apps/api/src/core/config/workbench.py`; an
instance can withhold it through the capability controls. Per-provider features
remain conditional on the connected account and its permissions. See
[the workspace reference](../technical/WORKBENCH.md).

What a click asks of LIA from those screens (the yellow stars) is on by default,
and it spends: it runs on the `tool_assist`, `email_digest`, `emails_agent` and
`vision_analysis` slots, on the instance's keys, billed to whoever clicked. Each
account is bounded by `TOOL_ASSIST_RATE_LIMIT_CALLS` per
`TOOL_ASSIST_RATE_LIMIT_WINDOW_SECONDS`, then by its own ceiling and the
instance's. `tool_assist` is seeded on a fresh install and starts from the
`email_digest` row on an upgrade. `TOOL_ASSISTS_ENABLED=false` or the capability
switch removes all of it. See [what LIA does from the Tools](../technical/TOOL_ASSISTS.md).

MCP confirmation preferences and per-tool choices are created by Alembic during
the normal migration phase. Existing accounts and servers inherit the instance
defaults until the person makes a choice; no “never ask” choice is seeded or
copied from a plugin. Routine interval and daily-run limits are optional settings
whose defaults remain unchanged. The wizard therefore keeps its existing boot,
seed, readiness and verification sequence.

## Current status, stated plainly

- The wizard, the generated artifacts, the full Compose matrix, and the
  backend contracts are covered by an automated gate that runs on every
  commit.
- The migration → seed → bootstrap → verify chain has been proven against a
  disposable PostgreSQL instance.
- The complete one-pass run on a clean Linux host is the qualification step
  that unlocks prebuilt (digest-pinned) installs. Until it passes, a clone
  installs by building locally, which is the supported default.

Architecture rationale and the full list of guarantees:
`docs/architecture/ADR-215-Self-Host-Installer.md`.
