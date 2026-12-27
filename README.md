<a id="lia"></a>

<p align="center">
  <a href="https://lia.jeyswork.com/"><img src="apps/web/public/icon.svg" alt="LIA" width="96" height="96"></a>
</p>

<h1 align="center">LIA — Your self-hosted AI personal assistant</h1>

<p align="center">
  <a href="https://lia.jeyswork.com/"><img src="https://img.shields.io/badge/Website-lia.jeyswork.com-7C3AED?style=for-the-badge&logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB3aWR0aD0iMzIiIGhlaWdodD0iMzIiIHZpZXdCb3g9IjAgMCAzMiAzMiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj48ZGVmcz48bGluZWFyR3JhZGllbnQgaWQ9ImdyYWQ0IiB4MT0iMCUiIHkxPSIwJSIgeDI9IjEwMCUiIHkyPSIxMDAlIj48c3RvcCBvZmZzZXQ9IjAlIiBzdHlsZT0ic3RvcC1jb2xvcjojMjU2M2ViO3N0b3Atb3BhY2l0eToxIiAvPjxzdG9wIG9mZnNldD0iMTAwJSIgc3R5bGU9InN0b3AtY29sb3I6IzdjM2FlZDtzdG9wLW9wYWNpdHk6MSIgLz48L2xpbmVhckdyYWRpZW50PjwvZGVmcz48cmVjdCB3aWR0aD0iMzIiIGhlaWdodD0iMzIiIHJ4PSI4IiBmaWxsPSJ1cmwoI2dyYWQ0KSIvPjxjaXJjbGUgY3g9IjEyIiBjeT0iMTIiIHI9IjIuNSIgZmlsbD0id2hpdGUiLz48Y2lyY2xlIGN4PSIyMCIgY3k9IjEyIiByPSIyLjUiIGZpbGw9IndoaXRlIi8%2BPGNpcmNsZSBjeD0iMTYiIGN5PSIxOCIgcj0iMi41IiBmaWxsPSJ3aGl0ZSIvPjxjaXJjbGUgY3g9IjEwIiBjeT0iMjAiIHI9IjIiIGZpbGw9IiM2MGE1ZmEiLz48Y2lyY2xlIGN4PSIyMiIgY3k9IjIwIiByPSIyIiBmaWxsPSIjNjBhNWZhIi8%2BPGxpbmUgeDE9IjEyIiB5MT0iMTIiIHgyPSIyMCIgeTI9IjEyIiBzdHJva2U9IndoaXRlIiBzdHJva2Utd2lkdGg9IjEuNSIvPjxsaW5lIHgxPSIxMiIgeTE9IjEyIiB4Mj0iMTYiIHkyPSIxOCIgc3Ryb2tlPSJ3aGl0ZSIgc3Ryb2tlLXdpZHRoPSIxLjUiLz48bGluZSB4MT0iMjAiIHkxPSIxMiIgeDI9IjE2IiB5Mj0iMTgiIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMS41Ii8%2BPGxpbmUgeDE9IjE2IiB5MT0iMTgiIHgyPSIxMCIgeTI9IjIwIiBzdHJva2U9IiM2MGE1ZmEiIHN0cm9rZS13aWR0aD0iMS41Ii8%2BPGxpbmUgeDE9IjE2IiB5MT0iMTgiIHgyPSIyMiIgeTI9IjIwIiBzdHJva2U9IiM2MGE1ZmEiIHN0cm9rZS13aWR0aD0iMS41Ii8%2BPC9zdmc%2B" alt="Website: lia.jeyswork.com"></a>
  <a href="https://www.instagram.com/liamyassistant"><img src="https://img.shields.io/badge/Instagram-%40liamyassistant-E4405F?style=for-the-badge&logo=instagram&logoColor=white" alt="Instagram: @liamyassistant"></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License: AGPL v3"></a>
  <a href="https://github.com/jgouviergmail/LIA-Assistant/stargazers"><img src="https://img.shields.io/github/stars/jgouviergmail/LIA-Assistant?style=flat-square&logo=github&label=Star&color=gold" alt="GitHub stars"></a>
  <a href="#talk-to-it"><img src="https://img.shields.io/badge/i18n-6%20languages-E040FB?style=flat-square" alt="Six languages"></a>
</p>

I built LIA because I wanted to pick up a conversation without piecing its context together again.
This free, open-source, self-hosted AI assistant brings your emails, meeting notes and open commitments into view, then helps you prepare the next step — in your browser, on iOS and Android, and on a small ESP32-S3 connected medallion. The software is free; hosting and connected services may incur costs.

Personal AI assistants take several approaches. Agents such as OpenClaw and Hermes Agent offer command execution and automation, with configuration aimed at people comfortable operating their own tools. OpenClaw also supports individual sign-in, shared sessions and roles for several users. [Its multi-user documentation](https://docs.openclaw.ai/concepts/multi-user) describes those boundaries.

On the other side, consumer assistants like Meta Muse, OpenAI dots or Claude Duet offer a managed experience: Muse with Spaces for lists, notes and documents, dots and Duet with an agent that works in the background on a computer of its own in its publisher's cloud. These services are hosted and operated by their publishers; none is an instance you install and administer on your own server ([Meta's Spaces announcement](https://about.fb.com/news/2026/11/introducing-spaces-customize-muse-app/), [OpenAI's dots announcement](https://openai.com/index/introducing-dots/), [Anthropic's Claude Duet](https://claude.com/product/claude-duet)).

LIA brings these two worlds together and creates its own category: a personal, family and sovereign AI platform from end to end, installed on the server of your choice.

A complete environment of 60+ building blocks under the free AGPL license, combining an AI that can act for you, everyday tools that use no AI at all when you work them yourself, and professional-grade safeguards.

https://github.com/user-attachments/assets/17da8a44-ef7f-4204-b8c2-af052dea0d34

**[Watch the presentation film in 1080p](https://github.com/jgouviergmail/LIA-Assistant/releases/download/v3.0.0/lia-presentation-v3.0.0.mp4)** (3 min 14, French) · [About the film](#product-presentation)

**Start the guided installer:**

```bash
git clone --depth 1 https://github.com/jgouviergmail/LIA-Assistant.git && cd LIA-Assistant && ./install.sh
```

For a Linux host with Git, Python and Docker Compose. [Prerequisites and setup choices](#quick-start).

**[Explore LIA](https://lia.jeyswork.com/) · [Try the interactive walkthrough](https://lia.jeyswork.com/demo) · [Installation guide](docs/guides/GUIDE_SELF_HOSTING.md) · [Documentation](#documentation)**

## About the project

I choose the product's direction, its architecture and the details of its everyday use. I use AI tools to help write the code, with a written engineering rulebook, automated checks, reviews and adversarial audits. I remain responsible for what ships.

The [full story](https://lia.jeyswork.com/story) covers the method, trade-offs and work still to do.

The [architecture plan](https://lia.jeyswork.com/architecture-plan.html) draws the whole system on one interactive page, in French: the global technical diagram, a sub-architecture for each perimeter, and inventories read from the code.

<details>
<summary><strong>Development process, project figures and engineering evidence</strong></summary>

<a id="built-by-an-ai-directed-by-a-human"></a>

|                                |                                          |                                         |                                                      |
| ------------------------------ | ---------------------------------------- | --------------------------------------- | ---------------------------------------------------- |
| **78** backend domain packages | **1,654,075** source lines (excl. tests) | **128,942** inventoried automated tests | **429** ADRs                                         |
| **305** versions shipped       | **6 languages**, parity enforced in CI   | **730** Prometheus metrics              | [Technical audit and protocol](docs/audit/README.md) |

Source-line figure: 1,654,075 physical lines in Python, TypeScript, JavaScript and CSS under `apps/api/src` and `apps/web/src`, excluding test directories and `*.test.*`/`*.spec.*` files (measured 2026-12-27). The domain figure counts backend domain packages. Test inventory combines backend collection and the frontend suite; release qualification executes the repository's required gates. The published technical audit does not score security.

- **The full story** — method, trade-offs, results and what remains to be done, weaknesses included: [lia.jeyswork.com/story](https://lia.jeyswork.com/story)
- **The audit itself** — the method, executed evidence, open work and full report: [docs/audit/](docs/audit/README.md)

</details>

<details>
<summary><strong>Latest release — LIA writes, works and reads whole</strong></summary>

<p align="center">
  <strong>Version 7.2.0</strong> — <strong>LIA writes, works and reads whole.</strong> A mailbox of LIA's own that answers you by e-mail and asks its confirmations there, pages and documents built from every document a subject concerns read whole and run before they are shown, proactive messages that bring the work already done, a guided tour you play and an illustrated user guide, 3D companions with scenes of their own, and accounts a model may live in without ever passing for a person — 27 December 2026.
</p>

[Full changelog](CHANGELOG.md)

</details>

<details>
<summary><strong>Project identity</strong></summary>

<p align="center"><img src="docs/assets/logo.png" alt="LIA — Your life. Your AI. Your rules." width="300" /></p>

**Your day. LIA keeps up. You decide.** Designed in France, open source, self-hostable, with a six-language interface.

<p align="center">
  <a href="https://lia.jeyswork.com/"><img src="https://img.shields.io/badge/🚀_Explore_LIA-lia.jeyswork.com-0EA5E9?style=for-the-badge" alt="Explore LIA"></a>
  &nbsp;&nbsp;
  <a href="https://github.com/jgouviergmail/LIA-Assistant/stargazers"><img src="https://img.shields.io/github/stars/jgouviergmail/LIA-Assistant?style=for-the-badge&logo=github&label=Star&color=gold" alt="GitHub Stars"></a>
</p>

</details>

---

## Why LIA?

The moment I wanted to improve is simple: **“I'm speaking with Claire. What did we agree, what changed, and what do I still owe her?”**

- **Pick up the relationship.** Open **Relations** for the recent exchanges, debrief and open commitments associated with a person.
- **Prepare from your own material.** Ask LIA to bring together the project brief, recent emails and previous meeting notes. Inspect the sources and anything that conflicts.
- **Choose what happens next.** Review the email draft before sending. Edit it, approve it or say no.
- **Use your services yourself.** Open **Tools** for mail, calendar, tasks, contacts, files and Hue controls: by hand with no model call, and yellow stars where one click asks LIA for a summary, a reply or a form to check. The connected provider determines the available controls.

Try: _“Prepare my catch-up with Claire using the project brief, our recent emails and the last meeting notes. Highlight anything that conflicts.”_

That continuity is LIA's focus: the relationship, its sources and the next action in one place. Start there; voice, personal Radio, routines and the rest are available when you need them. The [functional map](https://lia.jeyswork.com/maps/functional) shows how those pieces connect.

---

## Quick Start

The command above starts the installer in [install.sh](install.sh). It asks how to expose the instance, creates the administrator account and walks you through provider keys. The first source build takes longer than starting an already installed instance.

**Have these ready:** a supported Linux host, Git, Python and Docker Compose; see the [installer prerequisites](docs/guides/GUIDE_SELF_HOSTING.md) for versions and disk space. The current installer asks for **Anthropic and DeepSeek keys**. Add the optional **Gemini key** for memory recall and document search.

1. Run the command above; choose **LAN** for a first installation on your local network.
2. Follow the printed address, sign in and connect the services you want LIA to use.
3. Open **Relations**, or ask for a conversation brief using sources available to your account.

Already have the checkout? Run `./install.sh` from its root. An interrupted installation can continue with `./install.sh --resume`.

The [self-hosting guide](docs/guides/GUIDE_SELF_HOSTING.md) covers every installer choice and troubleshooting. The [getting-started guide](docs/GETTING_STARTED.md) covers the wider setup.

<details>
<summary><strong>Installer options, production hosting and optional integrations</strong></summary>

### Self-Hosting in Production

A guided installer lives at the repository root ([ADR-215](docs/architecture/ADR-215-Self-Host-Installer.md)). It asks a short questionnaire (LAN exposure, your own reverse proxy, or managed HTTPS with Caddy), generates a private `.env` and Compose overlay, applies the reference seeds atomically, creates the admin and provider keys over stdin, verifies the installation beyond `/ready` and prints a non-secret report.

The experimental speaking avatar is an optional choice, disabled by default; each person then connects their own Simli account.

A complete source checkout builds the images locally; an official release directory uses prebuilt digests only when its adjacent manifest is qualified.

The Google Gemini key is an optional question — memory recall and searches by meaning wait for it — and the final report names every capability left waiting for a key.

Two optional key pairs follow, each given whole or left empty: a Google Maps browser key with its Cloud map ID for interactive place maps, and, on an instance reached on a public domain, a Cloudflare Turnstile widget's keys for the anti-robot check on the password doors ([ADR-364](docs/architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md)).

Every line of the shipped env templates states the code's default or says why it differs, and `.env.prod.example` carries the values production runs. The model configuration works the same way: the code's defaults are the configuration production runs, so a fresh install starts from it with no slot row written, and « Reset » on a card returns to it ([ADR-215](docs/architecture/ADR-215-Self-Host-Installer.md)).

Resume an interrupted run with `./install.sh --resume`; change a running installation with `./install.sh --reconfigure`, which shows the answers in force (Enter keeps them) and every setting they would rewrite before anything changes, replaces each file atomically after a private backup, recreates the containers without rebuilding and puts the previous files and stack back if the new one does not come back ready.

The shipped `.env` profiles size the connection pools against the database's memory floor as well as its ceiling, and a guard reads both profiles with the Compose file so the sizing cannot drift ([ADR-283](docs/architecture/ADR-283-Worker-Memory-Anatomy.md)).

**Full guide: [docs/guides/GUIDE_SELF_HOSTING.md](docs/guides/GUIDE_SELF_HOSTING.md)** — what it installs, every setting, and what to do when a step fails. Production targets include the Raspberry Pi (ARM64) through multi-arch Docker images (`linux/amd64,linux/arm64`).

</details>

<details>
<summary><strong>Development setup — prerequisites, Task, manual steps and environment reference</strong></summary>

### Prerequisites

| Software                      | Version | Required         |
| ----------------------------- | ------- | ---------------- |
| Python                        | 3.14    | Yes              |
| Node.js                       | 24 LTS  | Yes              |
| Docker                        | 24+     | Yes              |
| pnpm                          | 10+     | Yes              |
| [Task](https://taskfile.dev/) | 3+      | Yes (build tool) |

Every command lives in `Taskfile.yml`.

### Express Setup

```bash
# 1. Clone the repository
git clone https://github.com/jgouviergmail/LIA-Assistant.git
cd LIA-Assistant

# 2. Configure environment
cp .env.example .env  # Edit with your API keys

# 3. Full setup (backend + frontend + git hooks)
task setup

# 4. Start all services (API + Web + PostgreSQL + Redis + observability)
task dev
```

<details>
<summary><strong>Manual setup (without Task)</strong></summary>

```bash
# 1. Start the infrastructure
docker compose -f docker-compose.dev.yml up -d postgres redis prometheus grafana

# 2. Backend setup
cd apps/api
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.lock.txt  # compiled lockfile (reproducible)
cp ../../.env.example .env  # Configure your API keys

# 3. Database migrations
alembic upgrade head

# 4. Frontend setup
cd ../web
pnpm install

# 5. Start the services
# Terminal 1 - Backend:
cd apps/api && uvicorn src.main:app --reload --port 8000

# Terminal 2 - Frontend:
cd apps/web && pnpm dev
```

</details>

### Development URLs

| Service    | URL                        | Credentials |
| ---------- | -------------------------- | ----------- |
| Frontend   | http://localhost:3000      | —           |
| API Docs   | http://localhost:8000/docs | —           |
| Grafana    | http://localhost:3001      | admin/admin |
| Prometheus | http://localhost:9090      | —           |

### Minimal Configuration (.env)

```bash
# Database
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/lia
REDIS_URL=redis://localhost:6379/0

# Security (REQUIRED - change in production)
SECRET_KEY=change-me-in-production-use-openssl-rand-base64-32
FERNET_KEY=your-fernet-key-here

# LLM provider API keys are configured in the Admin UI after first login
# (Settings > Administration > LLM Configuration). At least one provider is required.

# Google OAuth (optional)
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...

# Feature flags (optional, disabled by default unless stated)
MCP_ENABLED=false               # Admin MCP servers
MCP_USER_ENABLED=false          # Per-user MCP (requires MCP_ENABLED)
CHANNELS_ENABLED=false          # Multi-channel messaging (Telegram)
HEARTBEAT_ENABLED=false         # Autonomous proactive notifications
SUB_AGENTS_ENABLED=false        # Persistent specialized sub-agents
SKILLS_ENABLED=false            # Skills system (agentskills.io standard)
RAG_SPACES_ENABLED=true         # Knowledge spaces (document upload & retrieval)
FCM_NOTIFICATIONS_ENABLED=false # Firebase push notifications
```

Every optional subsystem is governed by a `{FEATURE}_ENABLED` flag, checked at startup, at route wiring and at node entry; the full list with defaults is in [`.env.example`](.env.example).

</details>

---

## Try LIA Online

<details>
<summary><strong>Public walkthrough and hosted access</strong></summary>

[Explore LIA and its real interface](https://lia.jeyswork.com/) or try the [public demonstration](https://lia.jeyswork.com/demo).

The public walkthrough is available without an account and uses example data. It shows how context, results and approval controls fit together. A live demonstrator is also offered when the instance publishes one.

**Hosted access** — account access and activation are granted at the administrator's discretion. To request an invitation, write to **liamyassistant@gmail.com**.

To run your own LIA, start with [Quick Start](#quick-start) or the [production installation guide](docs/GETTING_STARTED.md).

The walkthrough runs without a real model, connected account or external action. Its source links let you inspect the mechanisms it illustrates.

</details>

---

## Features

Start with one use case. Open a chapter when you want the details.

Every capability below is documented in an architecture decision record (ADR) or a technical document — the links lead there.

| Explore                                            | What you'll find                                                       |
| -------------------------------------------------- | ---------------------------------------------------------------------- |
| [LIA World](#lia-world)                            | A shared campus, your private home and familiar LIA functions          |
| [Grow](#grow)                                      | Rehearse a conversation, practise a language, focus on one task        |
| [Talk to it](#talk-to-it)                          | Chat, voice, live sessions, radio and a companion that feels present   |
| [Connect your world](#connect-your-world)          | Your accounts, documents, home, health, tools and skills               |
| [Act, under your control](#act-under-your-control) | Orchestration, approvals, calls, creation and browser work             |
| [Stay informed](#stay-informed)                    | The feed, the weather, TV, cinema and Stream, News in your language    |
| [Document](#document)                              | Meeting minutes, the workboard, knowledge spaces and tracked writing   |
| [Anticipate](#anticipate)                          | Timely suggestions, routines, reminders and a daily briefing           |
| [Remember](#remember)                              | Memory, journals, people and saved work                                |
| [Trust it](#trust-it)                              | Records, spending limits, authentication, data protection and controls |

<details>
<summary><strong>Remember — memory, journals, Relations and what you keep</strong></summary>

### Remember

#### Long-term memory

- Four memories, strongest first: the rules and directives you give, always pinned and read whole at every turn; lasting facts, extracted after each conversation or written by hand and injected by relevance with their scores visible in the debug panel; passing facts, which fade a number of days after their last recall that you choose and stay restorable; and the history of everything that was said, kept beyond a reset or a deleted discussion and erased by age alone ([ADR-415](docs/architecture/ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md), [ADR-416](docs/architecture/ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md), [LONG_TERM_MEMORY](docs/technical/LONG_TERM_MEMORY.md), [EXCHANGE_HISTORY](docs/technical/EXCHANGE_HISTORY.md)).
- A pin protects a memory from forgetting and from nothing else, so corrections and merges reach it too ([ADR-405](docs/architecture/ADR-405-A-Memory-Pin-Protects-Only-From-Forgetting.md)). Settings › Memory shows the four parts with their exact sizes and one search across them and the journal; an export of your memories (CSV or JSON) is imported back whole or not at all, with exact counts, from the settings or a confirmed request in the chat with the file attached.
- The chat's search and the assistant read the history of exchanges too, and a turn recalls the closest earlier exchanges, dated and attributed, as what was said — never as a fact — at no extra model call ([ADR-417](docs/architecture/ADR-417-What-Was-Said-Is-Found-Again-And-A-Turn-Recalls-It.md)).
- The planner, the ReAct loop and the phone look them up on purpose through one lookup door that answers what was asked, never just the latest memories ([ADR-313](docs/architecture/ADR-313-Long-Term-Memory-As-An-Active-Lookup.md)).

#### Personal journals

- Introspective notebooks the assistant keeps in the first person, stratified from raw observations to a user portrait, with an epistemic status per entry and a deferred self-evaluation at zero added LLM cost.
- The journal climbs its ladder again: an observation is written whenever a turn shows one, what you say again counts as evidence, and the consolidation reads the history of exchanges as a whole ([ADR-088](docs/architecture/ADR-088-Journal-Restraint-And-Level-Routed-Injection.md), [ADR-079](docs/architecture/ADR-079-Stratified-Journal-Consciousness.md)).
- The portrait is an analysis of the person, not an inventory, read from everything LIA keeps — memories, interests, learned habits, relationship debriefs, open loops, Workboard tickets, routines, reminders and kept answers — each read whole under its own gates; its brief is a summary of its own, a journal change marks it stale rather than erasing it, and it shows which sources it used ([ADR-079](docs/architecture/ADR-079-Stratified-Journal-Consciousness.md), [ADR-292](docs/architecture/ADR-292-Portrait-Reads-Four-Sources.md), [ADR-343](docs/architecture/ADR-343-Portrait-Reads-The-Whole-Material-And-Its-Brief-Is-A-Synthesis.md), [JOURNALS](docs/technical/JOURNALS.md)).
- A read tool searches them on demand — directives, patterns and facets, never raw observations ([ADR-318](docs/architecture/ADR-318-Assistant-Tools-Exact-Answers-And-Own-Records.md)).

#### People

- Share a skill, MCP server or plugin with an accepted connection as an independently owned, disabled copy. The recipient sees who shared it and when, the sharer whom it went to — under the card's line, a copy already given never sent twice —, and the recipient supplies their own credentials and manages it with the existing controls ([ADR-350](docs/architecture/ADR-350-Peer-Capability-Copies-Without-Credentials.md)).

- A 360° relationship lens over open loops, calls, messages and memories, with a written debrief per person built lazily when the card opens, and the contact's own photo when the address book holds one ([ADR-176](docs/architecture/ADR-176-Personal-CRM-Relations.md), [ADR-190](docs/architecture/ADR-190-Overview-Scope-And-Full-Contact-Card.md), [ADR-193](docs/architecture/ADR-193-Read-Capabilities-And-Merged-Identity.md), [ADR-269](docs/architecture/ADR-269-Relationship-Debrief.md)).
- A timeline on each relationship card lines up its dated records — commitments, calls, memories, relayed messages, text messages — on one thread, page after page, never repeating or dropping one.
- Connections between users of the same instance, assistant to assistant — a message asked in words leaves without a confirmation card and is delivered once by the recipient's own assistant, field-level read-only shares, silent blocking; a first name reaches the person it designates, and a name that fits several people is asked about, never guessed ([ADR-180](docs/architecture/ADR-180-Peer-Connections.md), [ADR-182](docs/architecture/ADR-182-Peer-Routing-Awareness-And-Honest-Failure.md)).
- A generated image shared with a connection as a copy, in one click and one transaction, its comment quoted literally in their chat ([ADR-316](docs/architecture/ADR-316-Sharing-A-Generated-Image-With-A-Connection.md)).

#### What LIA produced is yours

- Generated images, documents and browser screenshots have their own galleries with search, exact totals and a visible retention deadline.
- Clearing a conversation never clears them ([ADR-279](docs/architecture/ADR-279-Generated-Assets-Gallery.md)).
- LIA finds them again when asked and shows them as the chat's own cards ([ADR-318](docs/architecture/ADR-318-Assistant-Tools-Exact-Answers-And-Own-Records.md)).

#### What you keep is yours too

- A bookmark on every answer copies it with the request that produced it and the answer's date, so it outlives the conversation.
- A Bookmarks tab beside the galleries lists them newest first, with search, an exact total against the account's cap, sharing, a Markdown export and deletion.
- A kept answer or a generated file comes back into any discussion, from the composer's « + » or from its own card, as a copy — the original stays where it is.
- Every kept answer is also indexed in a knowledge space of your own, so LIA cites it weeks later when a question concerns it, and the card shows the indexing state and two named costs — what the answer cost to produce and what indexing it cost, as billed ([ADR-282](docs/architecture/ADR-282-Message-Bookmarks.md), [ADR-291](docs/architecture/ADR-291-Kept-Answers-Knowledge-Space.md), [BOOKMARKS](docs/technical/BOOKMARKS.md)).

</details>

<details>
<summary><strong>Act, under your control — drafts, calls, documents and delegates</strong></summary>

### Act, under your control

#### Your own workspace

**Tools** opens mail, calendar, tasks, contacts, files and Hue through the services
you connected. Browse and act directly, by hand, without a model call or an entry in LIA's
activity registers, as in the provider's own application and on every provider:

- **Mail** sorts (archive, move, star, spam, restore, Undo), composes with files, formatting,
  a signature and a moment to take a message back, keeps a reply or a forward as a draft in
  its thread, follows a conversation, and reads a
  message in an isolated original layout. Outlook's automatic replies and rules stand beside
  Gmail's vacation and filters. Turned on, the **inbox analysis** classes each new mail once —
  Urgent, Action expected, Important, Information, Billing or Unneeded — with a summary and
  ready gestures that act only on your click; your correction always wins
  ([ADR-399](docs/architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md),
  [MAIL_ANALYSIS](docs/technical/MAIL_ANALYSIS.md)).
- **Calendars** answer invitations, repeat events and change a whole series (RFC 5545 rules
  on Google and iCloud, Graph patterns on Microsoft), in Day, Week, Month and Agenda views; a
  time you set travels to the provider with its zone
  ([ADR-380](docs/architecture/ADR-380-A-Persons-Time-Travels-With-Its-Zone.md)).
- **Tasks** open on every open task of every list, each naming its list, with Today, Overdue
  and Coming up views; **contacts** hold photos, groups, vCard export and import, and your
  latest exchanges.
- **Files** work on Google Drive and OneDrive, and documents read in the page: PDF, Word,
  Markdown, spreadsheets. **Ctrl+K** searches every tool at once.
- On a touch screen, a finger slides a row of any list but the lights aside to delete it,
  asking first wherever deleting asks, the same act still in the row's **⋮**; every search
  asks on Enter, and the Day and Week views open on today and the current hour.

Yellow stars mark what LIA can do from these screens: one click, one call, one proposal. A
summary, a translation, a reply to review, a form filled from a sentence or a business card,
the messages of a page weighed. Nothing is sent or saved until you do it by hand, the cost
stands beside the answer, and an administrator can switch it off
([what a click asks of LIA](docs/technical/TOOL_ASSISTS.md),
[ADR-372](docs/architecture/ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md)).

The same help reaches every screen. Select readable text anywhere in LIA, the chat
included: a small menu reads it aloud, explains, summarises, simplifies, translates or
searches the web, naming the service it asked and its sources, and turns it into a task,
an event, a reminder, a ticket or a memory through the usual form, saved by your own click.
While you write, a selection is translated, corrected, formatted, shortened, made more
formal or warmer, and a replacement keeps the browser's undo; a focused field has its own
dictation. Passwords, security codes and isolated frames are left out, and every answer
states its cost. A card in the chat opens its e-mail, event, contact, task, file or light
here, checked against the account that answered it.

What a provider's client gains reaches the assistant's tools in the same release, deleting for
good excepted, so the same gesture can be asked in words, with a confirmation card when it
reaches someone else. Screens publish provider limitations and preserve explicit unknown
outcomes. See
[the workspace reference](docs/technical/WORKBENCH.md) and
[ADR-369](docs/architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md).

When asking LIA to act instead, designate a shown item by its sender, title or
position. Several matches produce a numbered choice, then the task continues on
the item you selected ([ADR-367](docs/architecture/ADR-367-Shown-Item-Designated-By-What-It-Is-Resolved-By-Code-Asked-When-Several-Fit.md)).

#### Manage LIA through conversation

Ask LIA to inspect or change supported preferences and application objects:
reminders, routines, memories, skills and other declared capabilities. Reads and
minor reversible settings follow their own authorization policy; creations,
deletions and sensitive operations present a reviewable confirmation. File,
private-input and connector authorization steps continue through their native
browser flows. Commands remain account-scoped, expiring and checked against
current authority; administrator capabilities stay reserved to administrators.
The [application commands guide](docs/technical/APPLICATION_COMMANDS.md) describes
the supported surfaces and secure continuation contract.

#### Two execution modes, one toggle

- The _pipeline_ builds and validates a plan, applies the required approval gates and executes tools in dependency-aware waves.
- _ReAct_ adapts its next steps to tool results for exploratory or ambiguous requests. Token use and latency depend on the task and configured models.
- Both stream through the same response node ([ADR-070](docs/architecture/ADR-070-ReAct-Execution-Mode.md), [PLANNER](docs/technical/PLANNER.md)).
- A ReAct tool result is projected item by item under a token budget derived from the slot's own window, never cut mid-item, the cut stated to the model and counted ([ADR-286](docs/architecture/ADR-286-Tool-Result-Projected-Per-Item-Under-A-Token-Budget.md)).
- In the pipeline too, what a read step found beyond the cards — durations, connections, a next page — reaches the answer through the same projection, and a tool's declared failure is never returned as a success; a for-each with failed items keeps its successes ([ADR-347](docs/architecture/ADR-347-Read-Tool-Data-Reaches-The-Pipeline-Answer-A-Declared-Failure-Is-Never-A-Success.md)).
- The loop binds its tools by relevance — the detected domains' tools, the best-ranked doors of every other family, the top of the turn's global ranking, a large catalogue such as the settings reached through its own domain — so no family falls off a blind cap and the schemas stop being most of the prompt, and it reads the same knowledge spaces the pipeline reads ([ADR-293](docs/architecture/ADR-293-React-Tools-Bound-By-Relevance.md)).
- A ReAct turn is judged on its result: every fact the loop set out to obtain ends obtained or declared with the rungs tried. A declared gap buys one bounded recovery pass through a node that calls no model ([ADR-310](docs/architecture/ADR-310-ReAct-Turn-Judged-On-Its-Result.md)).
- Requested outcomes are checked against canonical structured observations, including the value, operation, account and completeness expected. A draft, opaque result or delegated announcement does not prove completion. Independent eligible reads return checkpointed segments; exact fresh reads may be reused within the same turn, with mutation invalidation and bounded budgets ([ADR-336](docs/architecture/ADR-336-Requested-Outcomes-Checked-Against-Canonical-Observations.md), [ADR-337](docs/architecture/ADR-337-Checkpointed-ReAct-Read-Segments-And-Turn-Local-Reuse.md)).
- Each person picks an exchange rhythm. Frequent binds every tool, moves the turn's context after the question and drops the history by blocks anchored on the turn counter, so the provider's prompt cache is read from one turn to the next — on Claude the history's end becomes a read point too, kept for an hour when a person is waiting, each write billed at its own rate, and an earlier turn's thinking goes back to the model that wrote it. Occasional keeps a steady cost — the relevance selection, or every tool loaded on demand where the model allows it — and a new account starts there ([ADR-308](docs/architecture/ADR-308-ReAct-Cross-Turn-Prompt-Cache.md), [ADR-311](docs/architecture/ADR-311-Exchange-Rhythm-Is-The-Persons-Choice.md), [ADR-362](docs/architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md), [ADR-404](docs/architecture/ADR-404-Deferred-Tool-Loading-And-The-Tool-Ceiling-Are-Declared-Per-Model.md)).

#### Human-in-the-Loop

- Approvals that interrupt the turn: clarification, draft review, a choice between matching people or items, tool confirmation and bulk `FOR_EACH` confirmation. Plan approval is currently auto-approved because tool-level approval supersedes it ([HITL](docs/technical/HITL.md), [ADR-106](docs/architecture/ADR-106-HITL-Contract-Coherence.md)).
- Several independent drafts in one turn are reviewed one per question, with their position stated and nothing executed before the last answer, while a lot you pre-approved as a list keeps its grouped confirmation In ReAct too, the drafts of one message form one sequence, its reads run and its other calls wait for the answers ([ADR-288](docs/architecture/ADR-288-Independent-Drafts-Reviewed-One-At-A-Time.md)).
- « Stop asking me »: on a card, dispense LIA from asking for one act toward one target — a person, an address, a site — or say it in your own words; Settings › Security › Permissions lists and revokes every grant, and every act so dispensed is filed with what allowed it ([ADR-418](docs/architecture/ADR-418-The-Person-Dispenses-LIA-From-Asking-Act-By-Act-And-Target-By-Target.md)).
- Every settings operation the assistant can run declares its card, in the screens' own words, and a result is its draft's card closed by its outcome; « Edit » is offered only where a draft can be edited ([ADR-410](docs/architecture/ADR-410-Every-Application-Operation-Declares-Its-Card.md), [ADR-132](docs/architecture/ADR-132-HITL-Approval-Cards.md)).
- A draft and its report are described once and drawn per surface — a `lia-card` in the chat, Markdown on a ticket or an external channel — the report naming to whom and what ([ADR-289](docs/architecture/ADR-289-Draft-Surfaces-Drawn-From-One-Description.md)).
- An e-mail to yourself needs no confirmation, because its recipient is not a parameter — the address your mailbox's provider states, or your verified one through LIA's relay — so a routine can send you its result ([ADR-314](docs/architecture/ADR-314-An-E-Mail-To-Oneself-Needs-No-Confirmation.md)).

#### Phone calls on your behalf — and to you

- Through your own ElevenLabs + Twilio connector, calls to third parties require confirmation before dialing. You review the recipient, number and objective; instructions bound the mandate, calendar access exposes free/busy information, and the call is not recorded. The post-call summary and available usage information remain reviewable ([ADR-127](docs/architecture/ADR-127-Agentic-Telephony.md), [TELEPHONY](docs/technical/TELEPHONY.md)).
- **The phone as a channel:** LIA calls _you_ on a number you declared and verified by a spoken code, with no confirmation card, the chat's own context and your configured personality on the line.
- The voice agent reads everything the chat reads through the same read-only tools (mails, calendar, tasks, contacts, files, places, weather, memory, past exchanges, the TV guide, films, news — one switch per domain, yours) and acts on nothing.
- What you say comes back as your own message, with drafts to confirm in the chat, ten relay verdicts and one bill per call for what LIA spent, shown on the call's report in the chat ([ADR-290](docs/architecture/ADR-290-Phone-As-A-Channel-Owner-Calls.md)).
- Since ADR-301 a voice session has a **mode**, and the policy follows it whatever the line. In _Live_ (the default), each request is a chat turn of yours handled while you speak; a question LIA asks is the answer, and the next request resumes the run that asked. In _Live direct_, the voice reads and the words are relayed at the end. Phone and browser share one closing; the effective mode is derived and published, and the browser's direct session is relayed like a call ([ADR-301](docs/architecture/ADR-301-Voice-Sessions-One-Policy-Per-Mode.md)).

#### Documents and images

- CSV, Excel, Word, PowerPoint, PDF, Markdown or text produced by local renderers with each format's native mechanisms (styles, fields, layouts, typed tables, bookmarks).
- Format-specific renderers manage layout, and truncated structured model output is rejected instead of silently producing an incomplete file ([ADR-226](docs/architecture/ADR-226-Document-Generation-Agent.md), [ADR-274](docs/architecture/ADR-274-Document-Craft-Renderer-Owned-Model-Semantic.md), [ADR-275](docs/architecture/ADR-275-Truncated-Structured-Output-Is-A-Refusal.md)).
- The writer says what a thing is, and the renderer uses what the format can do: a spreadsheet's formulas recalculate, with totals, named assumptions, key figures, drop-down lists and native charts; a presentation gains key-figure tiles, quotes, pictograms and editable charts; a report a cover page, numbered figures and cited sources. Illustrations are image generations you allow in the settings, each counted in your costs ([ADR-388](docs/architecture/ADR-388-Documents-Use-What-Their-Formats-Can-Do.md), [DOCUMENT_GENERATION](docs/technical/DOCUMENT_GENERATION.md)).
- Image generation and natural-language editing on OpenAI GPT Image, Qwen Image 3.0 or Google's Gemini Nano Banana 2.1 — a model family declares its offer, so nothing the configured model cannot serve is priced, offered or selected, the person's preference is resolved to that offer and every image arrives in the chosen format ([ADR-305](docs/architecture/ADR-305-Image-Model-Declares-Its-Offer.md), [IMAGE_GENERATION](docs/technical/IMAGE_GENERATION.md)).
- On request, a new image's description is rewritten following the provider's own advice — a quoted text kept word for word, the original sent whenever in doubt, an edit never rewritten ([ADR-315](docs/architecture/ADR-315-Image-Prompt-Enhancement.md)).
- A game, a quiz or a calculator asked in words runs in the conversation, in a sandboxed frame that reaches neither your account nor any site of its choosing, with its `.html` file below it; a map is drawn from the tile sources the operator allows, and asking for the code still answers with the code ([ADR-370](docs/architecture/ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md)).

#### Keep and send what LIA made

- Generated images, documents and screenshots can be kept without a deadline within published account limits, or released to a fresh normal deadline.
- Their chat cards reflect the current state ([ADR-319](docs/architecture/ADR-319-A-Generated-File-Can-Be-Kept.md)).
- A file or answer can be sent by e-mail with a subject and optional note: chosen recipients through a connected mailbox, or the account's verified address through LIA's relay, under the selected provider's displayed size limit; typing a recipient suggests the person's contacts by name or phone number and inserts their address ([ADR-321](docs/architecture/ADR-321-A-File-Or-An-Answer-Sent-By-E-Mail.md)).

#### A browser, a sandbox, delegates

- A browser that finishes the job: one sandboxed Chromium behind its own egress proxy, a network guard on every hop and the page read through Playwright's AI snapshot, with progressive screenshots; it asks only before an act that carries your contact details or your account, hands you the wheel live for a sign-in or a CAPTCHA and carries on, and signs you in from your vault on the exact site, never through a model ([ADR-059](docs/architecture/ADR-059-Browser-Control.md), [ADR-403](docs/architecture/ADR-403-The-Person-Takes-The-Wheel-Of-The-Browser.md), [ADR-419](docs/architecture/ADR-419-The-Persons-Vault.md), [BROWSER_CONTROL](docs/technical/BROWSER_CONTROL.md)).
- A short Python script run in the skills sandbox when a step needs real computation, ReAct only ([ADR-249](docs/architecture/ADR-249-Ephemeral-Python-In-The-Existing-Sandbox.md)) — and, when the person allows it, reaching the web through one egress proxy that swaps per-run tokens for the person's own connector keys, an unknown host asked with three answers and settled inside the loop ([ADR-298](docs/architecture/ADR-298-Sandbox-Egress-Toolbox.md)).
- Persistent read-only sub-agents with their own instructions, skills and budgets; at their step limit they still write their deliverable from what they found, and a failure says how far it got ([SUB_AGENTS](docs/technical/SUB_AGENTS.md), [ADR-083](docs/architecture/ADR-083-Sub-Agent-Delegation-React.md)).

</details>

<details>
<summary><strong>Stay informed — the feed, the weather, TV, cinema, Stream and News in your language</strong></summary>

### Stay informed

#### The feed

- One page between Home and Chat lists as cards what is new for you across LIA — important mail,
  events, tasks, SMS, reminders, birthdays, weather and its alerts, TV, cinema, streaming, News,
  meetings, tickets, health, LIA's initiatives and discussions, interests, routine runs and what your
  peers sent — newest first, the kinds interleaved. An update registers occurrence keys, a display
  reads LIA's own records again: nothing is copied, an erasure leaves at once, no model runs
  ([ADR-422](docs/architecture/ADR-422-The-Feed-An-Update-Registers-A-Display-Reads-Again.md),
  [FEED](docs/technical/FEED.md)).
- Yours to shape: filters, a tint per kind, an interval from 15 minutes to a day, a depth up to
  thirty days, a card removed with Undo, the cost of a paid read on the cards it feeds; a search
  by what the cards show, and a card opened leads back to the feed, at the card.
- It opens at once on the copy your last visit left in the browser, then updates without a sign;
  that copy leaves with your session.

#### Weather

- A page for your place: now, the next 24 hours, the coming days and the authorities' warnings in
  their own words.
- **Weather alerts** on the thresholds you set (frost, gusts, rain likely) and the official levels
  you choose, checked without a model and said once per event within your hours, a critical rule or
  an extreme warning excepted
  ([ADR-397](docs/architecture/ADR-397-Weather-Alerts-Are-Deterministic-Claimed-And-Bounded.md),
  [WEATHER_ALERTS](docs/technical/WEATHER_ALERTS.md)).

#### Media: TV, cinema and Stream

Your country's TV guide, films in cinemas and a streaming selection, in your language, on one page.

- **The TV guide:** **Live**, **Evening** (prime time and late evening), **Day** and **Grid**,
  filtered by favourite channels, genres and moment of the day, with a sheet for every programme.
- **The cinema:** films now showing and coming soon from TMDB, filtered by genre and by country
  or region of origin, with synopsis, cast and trailer.
- **Stream:** the platforms of your country with their logos, **Recent releases**, **Top rated**
  and **Hidden gems**, filters by platform, format, genre and origin, and a platform chosen under
  **All** browsed through its whole catalogue, page by page, its offers verified as you go.
  Subscription, free, rental and purchase offers stay separate; favourite platforms are
  preferences, not a declaration of subscriptions.
- **Three acts:** **Remind me** before a programme starts, **Add to my calendar**, and **To watch**:
  LIA can tell you when a film of your list airs, once per TV day and within your own hours.
  Cinema and Stream keep independent personal lists, including for the same film. Stream
  supports films and series; the Cinema list displays saved films without TV commentary.
- **In the chat and on the home page:** ask what is on tonight; the **Tonight on screen** card reads
  the same guide, and four AI buttons run only when you click them.
  A prepared Stream selection can add one film and one series. Reloading a paid AI answer
  reads its retained receipt; an uncertain outcome never triggers an automatic new call, and the
  foot of the page says what the section's AI cost today.
- **Why watch it?** compiles what specialised film sites say of a work — its reception, the
  anecdotes of its making — and its director's career on TMDB, every point quoting the page it
  comes from; an answer already written is served at once and costs nothing.
- **Films by the director:** a film's directors and a series' creators, with their works newest
  first, each poster opening its sheet; the assistant reads the same door, nothing billed.

An opt-in section: guides come from XMLTV sources declared per country and checked on programmes
at a fixed hour; Cinema and Stream use the instance's TMDB key. See [Media](docs/technical/MEDIA.md)
and [ADR-401](docs/architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md).

#### News, in your language

Follow the sources you choose — RSS, Atom, JSON Feed, a feed found from a site's address, or a
page that lists articles — and read every article in your language. Words already in it stay as
the publisher wrote them and cost nothing; the rest is translated, and a translation that is
missing or partial says so.

- **Your feed, your way:** **Latest**, **My topics**, **Saved** and **My categories**; filters by
  reading state, period, source, topic, category and language; **Mark all as read** in one press,
  with its exact count; a page as long as you want, as a
  **List**, **Cards** or, on a wide screen, a composed **Magazine**. A saved article is your own
  copy, its translations included.
- **LIA reads with you:** **The essentials** of the last 24 hours, the events several sources tell
  to **Compare**, **Sum up** for the page shown; on an article, **In brief**, **Explain** (the
  context dimension by dimension, the information decoded with a reading between the lines, then
  its outlook, from four angles of web research, the model's own knowledge kept apart and labelled) and **Ask a
  question**. Every answer quotes its passages, checked against the text.
- **Check the facts:** an article's testable claims, each searched in two to four of twenty-four
  declared reference sources, the closest pages read, and a verdict the code holds to its
  evidence — a primary source or two independent ones before anything is called confirmed or false.
  It also flags opinions, unsupported claims, loaded wording, attempts at influence and
  imprecisions in the article's own words, and gives the accurate information beside a claim it
  could not confirm.
- **Categories, and advertising set aside:** a JEV decision files each article under fourteen
  categories; **Set advertising aside** keeps sponsored content away from every reader of the feed
  and says how many articles it set aside.
- **What it cost today:** a folding block gives each AI function's calls, tokens and cost of the
  day, with its switch beside it, under a daily News allowance you set — the one lever for
  everything News pays, categories included, and sized for a heavy feed: foreign titles are
  admitted by the window, and a source's archive older than your retention is never collected.

Every paid act is claimed before it is sent and never replayed after an unknown outcome. See the
[user guide](docs/guides/GUIDE_NEWS.md), [News](docs/technical/NEWS.md) and
[ADR-402](docs/architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md).

</details>

<details>
<summary><strong>Document — meetings, the workboard, knowledge spaces and writing</strong></summary>

### Document

#### Meetings and minutes

- Search complete minutes from the meeting list, with server-side filtering and pagination, and delete a meeting from its row.
- Record from the phone or the computer while the chat stays usable, with a capture that survives reloads and lost microphones. Its result returns to the discussion on screen when recording started, or to Main if that discussion has since been retired.
- Import a recording you already hold — WAV, MP3 or M4A — and it becomes a meeting with its minutes: sent in chunks under published bounds, read only as the format it claims, its length measured before any engine is paid.
- A chain of transcription engines walked at processing time.
- Minutes filled from one of thirty built-in templates or your own, reformatted in place or derived into a second set from the same transcript ([ADR-258](docs/architecture/ADR-258-Meeting-Recording-And-Structured-Minutes.md), [ADR-259](docs/architecture/ADR-259-Meeting-Template-Library-And-Reformatting.md), [MEETINGS](docs/technical/MEETINGS.md)).

#### The workboard

A ticket has a lifecycle, a holder and a result ([ADR-276](docs/architecture/ADR-276-Workboard.md), [WORKBOARD](docs/technical/WORKBOARD.md)):

- One row per ticket, shared by its owner and its holder, across seven columns with sub-tickets, comments and a history that names both ends of every hand-over; the holder can be you, a connected peer, or LIA. You sort your tickets into categories of your own, and the board draws one lane per category, then two built-in lanes, « Ideas » and « Bugs »: what you file there is held by the administration of your instance, read by its administrators and answered on the ticket.
- When LIA holds it, a sweep claims one ticket at a time, runs it in the execution mode the ticket declares, and settles from an explicit result — a quota ceiling or a busy conversation postpones the run, never fails it.
- A run that needs a decision asks instead of refusing: the ticket lands in « To confirm » carrying the exact card the chat would show, and your comment _is_ the answer.
- A ticket can wait for the ones before it and carry a « Done when… » contract, judged on the ticket's own record before it closes.

#### Knowledge spaces

- Personal document bases in 20+ formats with hybrid search (pgvector cosine + BM25), Google Drive and OneDrive folder sync, a Gmail label as a source, and a system space that indexes the product's own help corpus so LIA can explain itself — drawn from the in-app FAQ, whose 709 questions cover every feature a person can use, in six languages.
- Scanned PDFs, photos of pages and Word files of pasted scans are read by OCR, their cost shown on the document; a document that cannot be indexed says why in your language.
- Ask for everything a set of documents gives, not just an answer from excerpts: LIA identifies the documents, reads each one whole, checks what it drew from them line by line, builds the page, the workbook or the report on that data without retyping it, and says which documents it rests on ([ADR-428](docs/architecture/ADR-428-What-A-Set-Of-Documents-Gives-Is-Read-From-Whole-Documents.md), [WHOLE_DOCUMENTS](docs/technical/WHOLE_DOCUMENTS.md)).
- Search spaces by their name or a file's, sort them by name, recency, file count or activity, and keep favourites in their own group at the top of the list: a favourite changes the list, never what retrieval reads.
- Any indexed document, paused space or not, attaches to a chat message as a copy from the composer's « + » ([ADR-295](docs/architecture/ADR-295-Knowledge-Documents-As-Message-Attachments.md), [GUIDE_RAG_SPACES](docs/guides/GUIDE_RAG_SPACES.md), [ADR-055](docs/architecture/ADR-055-RAG-Spaces-Architecture.md), [ADR-058](docs/architecture/ADR-058-System-RAG-Spaces.md)).

#### Writing, where LIA proposes and you decide

A document workshop for plain text, Markdown and Word (`.docx`). Create or import a
document, write in the page and let saving happen on its own. Ask LIA to rephrase,
proofread, shorten, simplify, expand, translate, write an introduction or follow your own
request — or to summarise, check facts and suggest an outline without changing a word.

- **Tracked changes, never a silent rewrite:** a proposal opens in the document as revisions —
  what LIA adds in green, what it removes struck through, the formatting it changes in orange —
  with **Initial**, **Revision** and **Final** views, then **Accept**, **Modify** (any single change
  can be removed) or **Dismiss**.
- **The passage you mean:** the selection, the current section or paragraph, the cursor or the
  whole document, with word-by-word touch selection on a phone. Protected passages stay yours.
- **Figures where you write:** in a Word document, **Generate an image** draws a description with
  the instance's image model at the cursor, and **Chart from the selection** draws exactly the
  figures selected — the model says what the data is and supplies no number, so a reading that
  does not match the selection draws nothing. Each figure is billed once and kept as a generated file.
- **Nothing lost:** every version is kept with its differences and can be restored — a Word
  version on its formatted page, changed paragraphs outlined where tracked marks cannot show
  them —, the imported original stays intact, a version from an accepted proposal downloads as
  Word with tracked changes, and a copy can go to a knowledge space or to Drive.
- **Sources you can see:** LIA consults your active knowledge spaces and, only when you tick it,
  the web, and lists what it used. Each request shows its tokens and cost, under ceilings of its own.

Documents are encrypted and stay out of memory and the chat. Word editing runs on SuperDoc,
whose interface is AGPL and whose DOCX engine is a separately licensed proprietary component,
fetched at install time and never modified. See [Writing](docs/technical/WRITING_WORKSPACE.md)
and [ADR-398](docs/architecture/ADR-398-Writing-Proposals-Need-Revision-Authority.md).

</details>

<details>
<summary><strong>Anticipate — briefings, reminders, routines and proactive help</strong></summary>

### Anticipate

#### The heartbeat

- LIA takes the initiative when it is worth it: calendar, mail, tasks, weather changes, interests, memories, habits, the workboard and, as background that never interrupts you on its own, the evening's programmes and your unread news ([ADR-423](docs/architecture/ADR-423-Every-Agent-Domain-Is-Decided-On-Every-Surface.md)) are aggregated, a cheap structured decision says whether to speak, at your local time, and a second pass writes it in your voice and language, opening from where your conversation stands unless it is urgent; the departure advice is a kept plan said once inside its window ([ADR-407](docs/architecture/ADR-407-An-Interest-Notification-Tells-A-Story-And-A-Score-Follows-Reactions.md), [ADR-261](docs/architecture/ADR-261-Push-Driven-Heartbeat-Wake-And-Incremental-Drive-Sync.md)).
- Each source has a switch that says whether it is connected, you set the window and the channels — there is no daily quota: every pass of the window reaches the decision, bounded by the cooldowns ([ADR-328](docs/architecture/ADR-328-Heartbeat-Without-A-Daily-Quota.md)) —, rate every notification, and every pass files what it read in your registers ([HEARTBEAT_AUTONOME](docs/technical/HEARTBEAT_AUTONOME.md), [GUIDE_HEARTBEAT](docs/guides/GUIDE_HEARTBEAT_PROACTIVE_NOTIFICATIONS.md)).

#### Discussions it opens

- Beyond telling you something, LIA may start a personal conversation when you allow it — off until you switch it on: your hours and daily maximum, each source and sensitive topic chosen, topics to avoid, and four reactions on every opening.
- What LIA understood stays visible: every element of its context can be excluded, deleted, purged or rebuilt, and the last run says why it ended, what it read and what it cost. Each opening is filed as LIA's own act, every call counts under your quotas and three budgets, and an opening touching a sensitive topic stays private — a masked push, never an external channel; an opening left unanswered holds the next one back for an hour, not a day, and the panel says when LIA is waiting for your reply ([ADR-358](docs/architecture/ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md), [ADR-359](docs/architecture/ADR-359-Longitudinal-Discussion-Context-And-User-Control.md), [ADR-360](docs/architecture/ADR-360-Bounded-Discussion-Research-And-Accounted-Abstention.md), [PROACTIVE_DISCUSSIONS](docs/technical/PROACTIVE_DISCUSSIONS.md)).

#### Moments served to the minute

- A periodic sweep cannot serve an instant, so a finished meeting or an awaited reply is kept as an anticipated moment, claimed under a lock, revalidated, and served under the full eligibility checker while bypassing only the deferrals; an invitation still unanswered is recalled before it starts, and LIA welcomes you back after an absence of several days.
- Mail watches are answered from the push-driven wake that already holds the Gmail delta ([ADR-281](docs/architecture/ADR-281-Anticipated-Moments-And-Mail-Watches.md), [ADR-261](docs/architecture/ADR-261-Push-Driven-Heartbeat-Wake-And-Incremental-Drive-Sync.md)).

#### Routines and reminders

- A scheduled routine or reminder uses the timezone-aware recurrence engine ("every three days", "the 2nd Tuesday of the month"). A reminder that rang can be postponed from its chat card or Telegram keyboard without moving the recurring series. **Stop** ends the series and prevents its future occurrences.
- A condition routine has no schedule: it is checked at the system's cadence for its source and records a run only when it fires. A weather condition always reads Google Weather and fires only on a change due within the next hours, above a published precipitation threshold, the run told the hour, the day and the source.
- A routine runs in the discussion it names: Main, an existing one kept by identity, or a new one created at its first run and recreated if deleted; a run asked in the chat answers there ([ADR-378](docs/architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)).
- A condition can watch a public web page: the system reads it with no model, at its own cadence, and the routine runs when new lines appear — a price, a stock notice, a date ([ADR-387](docs/architecture/ADR-387-A-Watched-Page-Is-Read-Without-A-Model.md)).
- A condition can also wait on what LIA keeps itself, with no model — an article of the person's News, an SMS received, a health measure reaching a level, a Workboard ticket waiting on them or late — or on a contact's birthday coming, read from the contact book. Each reads through its own feature's door and gates, so a feature switched off reads « not configured », never « nothing new » ([ADR-322](docs/architecture/ADR-322-One-Clock-Per-Routine.md)).
- A third clock starts a routine on another system's signed call: its own address, a secret shown once, an HMAC-SHA256 signature, a call stored before it is acknowledged and read as another system's words, never as instructions ([ADR-386](docs/architecture/ADR-386-A-Signed-Call-Starts-A-Routine.md), [ROUTINE_WEBHOOKS](docs/technical/ROUTINE_WEBHOOKS.md)).
- The studio offers one mode at a time, four templates that fill its form, and a week view of actual runs. A routine tells you when it failed, was skipped at a usage ceiling or missed its time, and can notify only when its run found something new ([ADR-268](docs/architecture/ADR-268-Generic-Recurrence-And-Reminder-Management.md), [ADR-322](docs/architecture/ADR-322-One-Clock-Per-Routine.md), [ADR-265](docs/architecture/ADR-265-Routine-Week-Timeline-And-Run-History.md), [SCHEDULED_ACTIONS](docs/technical/SCHEDULED_ACTIONS.md)).

#### Interests and habits, learned with restraint

- An interest is created only on a named ground quoted from your own words, with six exclusion classes and a cap on deletions per run ([ADR-166](docs/architecture/ADR-166-Extraction-Admission-Doctrine.md), [INTERESTS](docs/technical/INTERESTS.md)).
- An interest notification tells a dated story you were not told, the fact first in your personality's voice, or stays silent when nothing is worth it; every interest takes its turn, a thumbs-up keeps one alive and a thumbs-down really lowers it, and no story is told twice ([ADR-407](docs/architecture/ADR-407-An-Interest-Notification-Tells-A-Story-And-A-Score-Follows-Reactions.md)).
- Habits are learned deterministically from a request ledger, promoted, refreshed or demoted by a nightly job and never on doubt: a recurring need is recognised by the days it comes back, and its hour only describes it.
- What LIA learns becomes proposals rendered by code — automate a need, move a routine you run by hand, look at a failing one, widen your notification hours, pause notifications nobody reacts to, connect a source — accepted, put off or refused in one click, at most one a day under a chat answer. A status you set holds for the proposals, the heartbeat's timing and the assistant's context alike, and one learning switch closes every door ([ADR-214](docs/architecture/ADR-214-Habitudes-Utilisateur-Apprentissage-Deterministe.md), [ADR-375](docs/architecture/ADR-375-Learned-Usage-Becomes-Proposals.md)).

#### A daily briefing

The home page opens on the date and LIA's living face, then aggregates your sources in parallel with a per-section cache and an LLM synthesis — an agenda on a timeline, an illustrated weather, a Workboard card with exact counts of what waits on you, what LIA holds, what your connections hold and what is overdue — served by a read-only domain outside the agent graph ([BRIEFING_DOMAIN](docs/technical/BRIEFING_DOMAIN.md)). The page fills in as it can: what is ready appears at once, each slower card arrives on its own request under one act, and the greeting and synthesis come once every card is there ([ADR-271](docs/architecture/ADR-271-One-Page-Load-One-Act-Of-Reading.md)). A new account starts small: where the instance provides the weather, the dashboard opens on that card alone and a starter checklist asks for the home address first, the other cards one switch away ([ADR-307](docs/architecture/ADR-307-Keyless-Connectors-Belong-To-The-Instance.md)). Meetings and calls read as timelines by day and part of day, and a list that cannot load says so instead of looking empty.

</details>

<details>
<summary><strong>Talk to it — conversation, voice, Live, Radio and companions</strong></summary>

### Talk to it

#### A chat that streams

- The interface follows your style: three icon styles — Lucide, Fluent Color (the default) or Streamline Flex, the colour ones completed by attributed LIA drawings where a collection lacks a concept, the system's forced colours kept — and an automatic appearance, light during the hours you choose and absolute black otherwise, in your account's time zone ([icon styles](docs/technical/ICON_STYLES.md), [display preferences](docs/technical/DISPLAY_PREFERENCES.md)).
- Answers arrive over SSE with rich HTML cards, interactive widgets and a per-message cost badge.
- Reply to any answer: it sits above the field with a cross to remove it and your message carries an « In reply to » line; an answer's icons show on hover, a touch or the keyboard ([ADR-381](docs/architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md), [ADR-208](docs/architecture/ADR-208-Une-Rangee-Expose-Ses-Actions-D-Une-Seule-Facon.md)).
- The pictures, videos and maps a tool brings sit in the answer where the response model places them, at the size it chooses, and every card family wears its own material — a mail's paper, a reminder's pin, the sky of the weather — without a word lost ([ADR-421](docs/architecture/ADR-421-The-Answer-Places-Its-Media-And-The-Response-Model-Sizes-Them.md), [ADR-332](docs/architecture/ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md)).
- Data cards take the shape of their content (Enveloppes): an envelope for a mail, an invitation for an event, a folder for files, research with its sources in the margin, in your palette, light, dark or OLED, on a computer and a phone. Every supplied fact and actual photo, map, weather slot or document preview stays available, and a long collection folds after its first items without another provider or model request. The model reads a versioned semantic view of the answer, never the card's HTML ([ADR-332](docs/architecture/ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md), [HTML_CARDS](docs/technical/HTML_CARDS.md)).
- Reply, forward, move an e-mail to the trash or adjust a reminder from its card: the request is prepared in the composer, and the server re-checks the original message, source and account grant. E-mail deletion still passes through approval before changing its original mailbox. A route opens as an interactive Google map whose estimated cost is announced first and every construction counted ([ADR-332](docs/architecture/ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md)).
- MCP cards name the server's public origin and the called method above an accessible response disclosure; opening it reveals the received result without another call. Weather icons follow the provider's condition codes and day/night information, across current, daily and hourly forecasts.
- In the rich HTML mode every data-bearing answer is a composed page — a lead sentence, one section per facet in the component that fits it, a closing callout — laid out on conversational turns too unless a voice is reading them ([ADR-177](docs/architecture/ADR-177-Rich-HTML-Response-Components.md)).
- Images and documents in fifteen formats can be attached — PDF, Word, Excel, PowerPoint, OpenDocument, EPUB, CSV, Markdown and more, each recognised by its content (vision analysis, text extraction, strict per-user isolation).
- Long conversations are compacted by an LLM summary that preserves identifiers, the history scrolls back page by page without limit, and each answer is shared — to the device's sheet, or to a connection through an ordinary confirmed message — or downloaded as a dated Markdown file in one click. A formatted answer keeps its headings, lists, tables, links and code in that file, its cards summed up as a heading and a few bullets; copying stays plain text ([ADR-177](docs/architecture/ADR-177-Rich-HTML-Response-Components.md)).
- The text size is a per-account preference from 14 to 20 px: only the text scales, panels, spacing and icons keep their dimensions.

#### Discussions across devices and channels

- The badge in the middle of the chat header opens your discussions: a permanent Main, which receives reminders, routines and unsolicited messages, and the side discussions you create for another subject, titled by you or by the beginning of your first message. Each has its own history, draft and session meter; rename, reset or delete one, export any as Markdown, and search your words across all of them. The account's preferences, memory and journal apply throughout, and one answer runs per account at a time ([ADR-378](docs/architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md), [discussion guide](docs/technical/SECONDARY_CONVERSATIONS.md)).
- Words written while LIA works wait their turn: the composer stays open, the message is kept on the server, one per discussion, and leaves by itself after an answer that ended normally, never as the answer to a question LIA asked. In ReAct mode it can join the answer being written instead, read at the loop's next step ([ADR-384](docs/architecture/ADR-384-A-Message-Written-While-LIA-Works-Waits-Its-Turn.md), [ADR-385](docs/architecture/ADR-385-A-Note-Joins-The-Answer-Being-Written.md), [WAITING_MESSAGES](docs/technical/WAITING_MESSAGES.md)).
- Every message carries the instant it was written, in your zone, and every model that reads the conversation reads it: a discussion resumed days later is not read as if everything had just been said ([ADR-381](docs/architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md)).
- Once a message is committed, the open chat learns of it and merges the new history without replacing older pages, moving the reader or interrupting an action. Other tabs, calls, routines and external channels become visible without a reload.
- A reconnected tab catches up after an interruption ([ADR-320](docs/architecture/ADR-320-The-Chat-Follows-The-Server-Without-A-Reload.md)).

#### Voice, both ways

- Push-to-talk, or the wake word "Dis LIA" — a small trained model run by ONNX Runtime in a browser worker, every file checked against its SHA-256, so no audio leaves the device for detection. "Stop" cuts LIA's voice while it reads an answer. French only for now, in beta; the other interface languages keep tap-to-speak ([ADR-329](docs/architecture/ADR-329-Live-Standby-And-Multilingual-Wake-Word.md), [WAKE_WORD_TRAINING](docs/technical/WAKE_WORD_TRAINING.md)).
- Offline Whisper transcription in the user's own language, or the remote engine the administrator configured (ElevenLabs Scribe, OpenAI, Fish Audio, or a model of the instance's own Ollama server, which bills nothing), named before anyone opts in.
- Spoken answers from a catalogue-driven TTS (Edge, free; OpenAI; ElevenLabs; Gemini; Fish Audio; the instance's own Ollama server, free, speaking with its model's own voices — [ADR-267](docs/architecture/ADR-267-Ollama-Native-Provider-And-Discovered-Capabilities.md)), streamed sentence by sentence; an engine that fails sentence after sentence is not asked again for that answer. Playback can begin before the complete answer is available; startup latency depends on the model, provider and connection ([VOICE](docs/technical/VOICE.md), [ADR-081](docs/architecture/ADR-081-Voice-TTS-Catalogue-Driven.md), [ADR-082](docs/architecture/ADR-082-Progressive-Sentence-Streaming.md)).
- Every heard sentence is billed once, by the engine that spoke it; ElevenLabs synthesis and every Fish Audio request share an administrator-set allowance per vendor account across API workers and speech surfaces; the browser plays queued audio in sequence, even when synthesis completes out of order.
- On the engines that perform them, LIA's spoken comments carry a few expressive cues (a sigh, a laugh, a whisper) in each engine's own syntax, while text it reads aloud never turns a bracket into a cue. Each cue is chosen from what it means: it colours the news, never how LIA's own act went — a confirmation, a failure or a search that found nothing is said plainly. Administrators manage the instance's Fish Audio voices: clone one under a consent attestation filed in the audit log, design one from a description, rename or delete ([ADR-345](docs/architecture/ADR-345-Fish-Audio-Served-Whole-One-Door-One-Allowance-Cues-Each-Engine-Reads.md)).
- Each person picks LIA's male and female voice among the voices of the engine that speaks in the chat, kept per provider so a change of model keeps them; every voice picker — LIA's, the radio's, the administrator's slots — can be narrowed to the person's language and the multilingual voices, never hiding a voice already chosen ([ADR-345](docs/architecture/ADR-345-Fish-Audio-Served-Whole-One-Door-One-Allowance-Cues-Each-Engine-Reads.md)).

#### A personal speaking avatar, experimental

- Connect your own Simli account, choose a face and explicitly authorize its use. The operator must first enable the optional capability; it is off by default.
- A floating window with three sizes follows existing voice comments and Live conversations, with touch/pointer dragging and keyboard movement. The avatar and local player share one audible destination.
- The window keeps its explicit stop control even when the chat encounters an error, and reports confirmed or pending closure. Mobile keyboard, rotation and zoom adjustments preserve the chosen placement.
- The connection stays open while the voice mode is active; silence can consume your personal Simli credits. Live standby closes it, and waking opens a new connection. Radio is outside this integration.
- Provider lip motion, long silence, renewal and physical Android/iOS audio remain subject to qualification ([SPEAKING_AVATAR](docs/technical/SPEAKING_AVATAR.md), [proposed ADR-334](docs/architecture/ADR-334-Personal-Speaking-Avatar-And-One-Audible-Output.md)).

#### Live, voice to voice

- A real-time session on a live model the person connects with their own key (Gemini Live over a WebSocket, GPT-Live over WebRTC, or an ElevenLabs or Fish Audio agent whose voice stays on its portal, [ADR-393](docs/architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)).
- The Live provider connection carries audio directly between the browser and provider. With the optional avatar enabled, LIA's spoken output also passes through the API-controlled Simli relay; its provider token stays encrypted server-side.
- In supported Live configurations, the voice model can delegate a data request or action to the chat engine. The delegated turn uses the graph’s approvals, registers and quotas and appears in the thread. Concurrent speech, interruption and delegation behavior depend on the provider, model and mode.
- A provider declares its wire and the seam never branches on its name: Fish Audio's Realtime model runs without an agent over a WebSocket opened by a single-use token bound to the page, and Gemini Live 1 joins Gemini's wire.
- One voice session at a time: Live, Live direct, a device, a rehearsal and a phone call exclude each other, a start is refused and never a session cut, and « End this session » frees what blocks; every phase of an opening is measured ([ADR-301](docs/architecture/ADR-301-Voice-Sessions-One-Policy-Per-Mode.md)).
- A direct session holds the read-only tools itself and acts on nothing.
- GPT-Live-1.2 sees through a track of its WebRTC connection, the camera billed per shared minute; a model sees by its catalogue row and every live tariff states its camera price.
- With a model that sees, the person can show LIA their camera — a computer's webcam, a phone's front or back camera: still images, one a second at most, only while the session is live, off at every start and released at standby, billed on the person's key at the vendor's image rate and offered only where that rate is known ([ADR-299](docs/architecture/ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md)).
- Every voice of the person — Live, Live direct, a call with them and the chat's spoken comment — speaks in the personality they chose, facts untouched; on an ElevenLabs agent LIA writes the expression palette that fits, its own greeting and exactly the session's tools, and a call to a third party stays cordial ([ADR-373](docs/architecture/ADR-373-The-Personality-Governs-The-Voice.md)).
- A silence puts the session on standby instead of ending it: the provider connection closes and nothing is billed until the phrase or a tap wakes it into a new connection; only the person ends a session ([ADR-329](docs/architecture/ADR-329-Live-Standby-And-Multilingual-Wake-Word.md)).
- The provider's own usage is folded into an indicative meter and shown, never recorded — the vendor's bill read once at the end where it has one ([ADR-299](docs/architecture/ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md), [ADR-300](docs/architecture/ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md), [LIVE_MODE](docs/technical/LIVE_MODE.md)).

#### A personal radio, on demand

- A deterministic programme grid blends the listener's day with news from identified sources, over the station's own instrumental music, lowered under every voice.
- Models write and voice the segments, while verification decides what may air. The listener chooses subjects, sources, voices and verification, sees sources and live cost, and ends the session with a timer. Production runs only while someone listens.
- An administrator controls the capability and the guided self-host installer asks before enabling it ([ADR-324](docs/architecture/ADR-324-A-Personal-Radio-A-Grid-Decides-Models-Only-Write.md), [RADIO](docs/technical/RADIO.md)).
- The radio settings group programme, sources, verification, voices and spending so a listener can see what will be used before starting.
- Debates and discussions are voiced in takes on the engines that voice several speakers — never more voices per take than the engine accepts —, each commentator with the voice the listener chose, never one shared with LIA, the anchor or another commentator. Where a programme converses, a chuckle, a laugh or a sigh may open a turn; the news is never read with one. The second-model verification is off unless the listener chooses it, because every check is billed ([ADR-324](docs/architecture/ADR-324-A-Personal-Radio-A-Grid-Decides-Models-Only-Write.md)).
- Editorial selection excludes advertisements, sponsorships and purchase pitches while retaining genuine news, scientific reporting, invoices, reservations and appointments. Raw PCM and µ-law speech are wrapped with their actual format before mixing.

#### An expressive companion

The complete native catalogue uses original designs and contextual expressions.
Reviewed offline artwork supplies bounded body relief, while the shared rig
owns head pose, eyes, brows, mouth and the limbs each design actually has.
**Every companion also comes in real 3D**, feminine and masculine, Bip included: bodies,
gestures, umbrella, scarf and crown of ice have volume, the same rig moves them, and when all
is quiet they play little scenes written once for every body and answer the person's hand;
Bip 3D greets visitors on the public home page
([ADR-425](docs/architecture/ADR-425-A-Companion-Can-Be-A-Real-3D-Model-Read-From-The-Same-Rig.md),
[ADR-426](docs/architecture/ADR-426-The-3D-Companions-Play-A-Theatre-Written-Once-For-Every-Body.md),
[COMPANION_3D](docs/technical/COMPANION_3D.md)).
Arms, wrists and feet join listening, thought, speech and body scenes, with
breath-led settling, planted support and articulation calibrated for each variant.
Scenes coordinate preparation, action and recovery; cold-weather scarves are
fitted to each silhouette in both live and fallback rendering. Reduced motion and unavailable graphics
retain their native fallback. See the [volume guide](docs/technical/NATIVE_AVATAR_VOLUME.md)
for projection and performance limits.

- Psyche temperament, actual tool execution and the delivered answer's tone share one animation rig across the companion catalogue. Eyes lead a head with depth and weight.
- Continuous mouth/brow contours, quiet thought and varied resting scenes keep transitions natural. The mouth opens on the voice actually heard, a speaking face looks at you, and a prepared draft never earns an accomplished-action gesture. The weather LIA already read at your place is played around the face — a first drop before the umbrella, a snowflake followed with the eyes — without a provider or LLM call of its own.
- You place the companion — a drag, the arrow keys, or a fold into its restore dot — and on a phone nothing else moves it.
- Its night follows the sun at your place, read with the weather, the moon standing behind it; the frost crown sits around its head, as the scarf does.
- Reduced motion keeps static contextual poses ([ADR-240](docs/architecture/ADR-240-expressive-eyes-widget.md), [ADR-252](docs/architecture/ADR-252-Expressive-Eyes-Animation-Rig.md), [ADR-253](docs/architecture/ADR-253-Per-Turn-Expressivity-Annotation.md), [ADR-264](docs/architecture/ADR-264-Living-Brows-And-Mouth.md), [ADR-294](docs/architecture/ADR-294-A-Face-That-Never-Plays-The-Same-Twice.md)).

#### A psyche of its own

- Big Five traits, a mood space, discrete emotions, a relationship stage and curiosity drives shape word choice and rhythm without ever being announced.
- Settings › LIA's psyche draws it — emotion rings around the mood, a pleasure × arousal plane, the Big Five pentagon, relationship and drive meters, an evolution chart on a true time axis — beside the temperament sliders and two reset scopes ([PSYCHE_ENGINE](docs/technical/PSYCHE_ENGINE.md)).
- An experience per domain learned from evidence, never from its own grade: what an answer verifiably established and the usefulness you expressed (👍/👎) are kept apart, and an index needs several recent observations. Where evidence is thin, LIA checks a point, asks one question or names its limit — a pilot, no gain claimed before a held-out comparison ([ADR-348](docs/architecture/ADR-348-Efficacy-Learned-From-Evidence-Results-And-Usefulness-Kept-Apart.md)).

#### Wherever you are

- Six languages end to end (UI, approvals, notifications, Telegram, skills).
- A bidirectional Telegram channel with OTP linking, readable replies, photos and documents, generated files, optional spoken answers, localized approval keyboards and the same stop and waiting-message controls as the chat ([GUIDE_TELEGRAM](docs/guides/GUIDE_TELEGRAM_INTEGRATION.md)).
- **A connected medallion:** a Waveshare ESP32-S3 AMOLED board (the 1.8, or the round 1.75C: one firmware for both), two living eyes and a button, on USB or its own battery, opens your own Live direct session with a key of its own (Settings › External access (Audio Direct)), on the provider you chose; its firmware lives in [`devices/companion`](devices/companion/README.md) ([ADR-424](docs/architecture/ADR-424-Audio-Direct-A-Device-Key-Opens-The-Persons-Live-Direct-Session.md), [GUIDE_COMPANION_DEVICE](docs/guides/GUIDE_COMPANION_DEVICE.md)).
- Native Android and iOS shells on Capacitor 9 that load _your_ server — a notification tap opens its page, the back button walks the history — with native push and the sign-in flow Google permits ([ADR-246](docs/architecture/ADR-246-Native-Push-And-Wake-Relay.md), [GUIDE_MOBILE_ANDROID](docs/guides/GUIDE_MOBILE_ANDROID.md), [GUIDE_MOBILE_IOS](docs/guides/GUIDE_MOBILE_IOS.md)).
- Notifications without Google, in the free ntfy app: on a public server or on the instance's own, which the installer offers; a notice by default, the full text if you choose it ([ADR-391](docs/architecture/ADR-391-Ntfy-Brings-The-Notifications-To-Any-Device.md), [NTFY](docs/technical/NTFY.md)).
- Every kind of event chooses its channels — push, toast and banner — and a banner under the header keeps what you have not read, the companion's badge its exact count ([ADR-406](docs/architecture/ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md), [NOTIFICATIONS_FLOW](docs/technical/NOTIFICATIONS_FLOW.md)).
- Your own devices talk to LIA in plain text over REST — a Siri Shortcut, an Android automation, an ESP32 — each with its own revocable key, read only, standard or complete, the turn running as yours, in your main discussion and under your ceilings; the administrator chooses to open it ([ADR-420](docs/architecture/ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md), [EXTERNAL_ACCESS](docs/technical/EXTERNAL_ACCESS.md)).
- An offline-capable PWA ([ADR-146](docs/architecture/ADR-146-Offline-PWA.md)).

</details>

<details>
<summary><strong>Connect your world — your services, MCP, skills and plugins</strong></summary>

### Connect your world

#### Mail, calendar, contacts, tasks

- Google (OAuth 2.1 + PKCE), Apple iCloud (IMAP/SMTP, CalDAV, CardDAV) and Microsoft 365 (Graph API, personal and business tenants).
- One active provider per category, files included (Google Drive or OneDrive); activating one deactivates its competitor.
- Google and Microsoft each offer one consent to connect or reconnect several services on the same verified account, and the connection alert offers it as soon as two services of one provider have expired. Each service can still be disconnected separately ([ADR-302](docs/architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md), [OAUTH](docs/technical/OAUTH.md)).
- Access is renewed through one door: one exchange per token whoever asks and on whichever worker, no transaction held while the provider answers, a write conditioned on the token it started from, and a service marked disconnected only after the provider's refusal is confirmed ([ADR-302](docs/architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md)).
- The SMS your phone receives, relayed by an iPhone Shortcuts automation into an encrypted personal archive — search, sender names from your contacts, erasure and export — with replay-safe receipts and recognised access codes kept out; the assistant reads them only under a separate consent ([ADR-357](docs/architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md), [SMS_INGESTION](docs/technical/SMS_INGESTION.md), [GUIDE_IPHONE_SHORTCUTS_SMS](docs/guides/GUIDE_IPHONE_SHORTCUTS_SMS.md)); SMS written or answered from LIA leave through your own iPhone and number, handed over by a command e-mail from your own mailbox, with the assistant's drafts confirmed on a card ([ADR-394](docs/architecture/ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md)).

#### E-mail, read whole and clean

- The three providers speak one vocabulary at the client boundary: a text body, never HTML, with quoted history and signature removed, measured on real payloads.
- The assistant chooses how much to read from the question: headers to list, a body paginated by paragraph to read, or a digest per message to reason over many. A small model computes each digest once; it is cached thirty days and counted in your usage. If digest generation fails or is truncated, the original body remains available ([ADR-287](docs/architecture/ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md), [EMAIL_FORMATTER](docs/technical/EMAIL_FORMATTER.md)).
- An attachment is read too — its text when it has one, the vision slot for a picture or a scan — bounded, paginated and treated as what a stranger sent ([ADR-296](docs/architecture/ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md)).
- Your mailbox drafts — Gmail, Outlook, iCloud — are saved, listed, edited and trashed from the conversation without a confirmation, since nothing reaches anyone; sending one asks once, on a card that shows the draft as the mailbox holds it, and a draft edited elsewhere since is not sent ([ADR-344](docs/architecture/ADR-344-Mailbox-Drafts-Kept-Freely-Sent-After-One-Confirmation.md)).
- A listed mail says whether it was answered: one read of the page's conversations, no model call, shown on the chat's cards, the home and the Tools. LIA stops offering to answer what you answered, and a state that could not be read is « not known », never « unanswered » ([ADR-379](docs/architecture/ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md), [MAIL_REPLY_STATE](docs/technical/MAIL_REPLY_STATE.md)).
- A mail says whether you wrote it, so LIA never tells you about your own sent mail as if it had been sent to you, and the inbox analysis proposes your own label or folder in one click ([ADR-412](docs/architecture/ADR-412-Who-The-Person-Is-And-Which-Side-They-Are-On.md), [ADR-399](docs/architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md)).
- E-mails are drafted in your own voice: a profile of how you write — greeting, sign-off, signature, register —, learned when you ask (in the settings or in a conversation) from your latest sent e-mails and never from what they said, stored encrypted, shown in the settings and forgotten on request; words you dictate are sent as they are, any other text goes through LIA's writer ([ADR-383](docs/architecture/ADR-383-A-Draft-Speaks-In-The-Persons-Voice.md), [WRITING_STYLE](docs/technical/WRITING_STYLE.md)).

#### Connected from the first day

- The connectors that ask nothing of the person (Wikipedia, page browsing, Google Places, Weather and Environment) belong to the instance: no per-account row and no entry in « My connectors », always on unless the administrator switches one off for everyone or the instance has no platform key.
- The weather comes from Google Weather, provided by the instance ([ADR-307](docs/architecture/ADR-307-Keyless-Connectors-Belong-To-The-Instance.md), [CONNECTORS_PATTERNS](docs/technical/CONNECTORS_PATTERNS.md)).
- Where the operator runs the bundled SearXNG service, an account with no search key still gets web links in the chat, the interest watch and the Tools; a person's own Brave key keeps priority, and a failed search is said, never read as « nothing found » ([ADR-382](docs/architecture/ADR-382-The-Instance-Searches-The-Web-For-Who-Has-No-Key.md), [WEB_SEARCH](docs/technical/WEB_SEARCH.md)).

#### Documents and places

- Google Drive and OneDrive folders, sub-folders included, and a Gmail label as knowledge sources, synced incrementally, with the exact number of files stated before a large sync starts ([ADR-262](docs/architecture/ADR-262-Opt-In-Mail-Label-RAG-Source.md), [ADR-297](docs/architecture/ADR-297-Drive-Folder-Is-A-Tree-And-The-Count-Is-Exact.md)).
- Google Maps places, routes and geocoding. A Position card precedes place cards in Cards, HTML and Markdown; the interactive map loads once its card is on screen, its cost shown beside it, with an address-list fallback ([ADR-352](docs/architecture/ADR-352-Position-Before-Places-In-Every-Display-Mode.md)). Each place carries one number in the list and on its pin; selecting it shows the details the answer already gathered and one priced route — walking up to 2 km, otherwise driving — from your position, your last known one or home ([ADR-355](docs/architecture/ADR-355-Acquired-Place-Details-And-Accounted-Selected-Routes.md), [ADR-356](docs/architecture/ADR-356-Responsive-Position-Details-And-Shared-Place-Numbers.md)).
- A last-known-position cascade so every feature knows where you are, with the age of the fix stated ([ADR-219](docs/architecture/ADR-219-Derniere-Position-Connue-Generalisee.md)).

#### Home and body

- Philips Hue lighting by voice (rooms, zones, scenes in motion, local bridge or cloud).
- Daily steps and heart-rate batches pushed from an iPhone Shortcut, idempotently, with baselines, variation detection and charts ([ADR-076](docs/architecture/ADR-076-Health-Metrics-Ingestion.md), [ADR-148](docs/architecture/ADR-148-Health-Daily-Rollup.md), [GUIDE_IPHONE_SHORTCUTS_HEALTH](docs/guides/GUIDE_IPHONE_SHORTCUTS_HEALTH.md)).

#### Your own tools (MCP)

- Per-user servers with API key, bearer or OAuth 2.1 authentication (dynamic registration, PKCE), HTTPS-only, SSRF-checked, credentials encrypted.
- Conformant to the protocol's current revision on both halves and reading tool declarations to the letter of JSON Schema 2020-12 ([ADR-224](docs/architecture/ADR-224-Conformite-MCP-2026-07-28-SDK-v2.md), [ADR-255](docs/architecture/ADR-255-MCP-Tool-Declaration-Conformance.md)).
- MCP Apps rendered as sandboxed widgets behind a CSP airlock ([ADR-098](docs/architecture/ADR-098-CSP-Widget-Airlock.md)).
- An iterative mode where a dedicated agent reads a complex server's docs before calling it ([MCP_INTEGRATION](docs/technical/MCP_INTEGRATION.md)).
- A gallery of known vendor-hosted servers opens the form already filled, each with its icon and how it signs in; the catalogue ships no credential, and the same key works from the chat.
- The apps of your own Composio project become personal MCP servers: browse its catalogue, connect an app, authorize it on Composio's page and choose its tools, LIA asking before it acts; a platform that becomes unusable leaves its servers inert, never deleted ([ADR-413](docs/architecture/ADR-413-A-Personal-MCP-Server-May-Be-Managed-By-A-Platform.md), [MCP_INTEGRATION](docs/technical/MCP_INTEGRATION.md)).
- Any tool of a personal server can be switched off, every tool of a server set at once (used or not, always or never asked), the list sorted by last use or number of tools, and a server whose tools change tells you once.
- Choose confirmations for your account, each server and each tool, and inspect **What it will do** before changing them. A dedicated agent asks once before a task when one of its tools needs approval, then completes that task. Only the settings page can reduce confirmations; an explicit “never ask” is suspended when the tool's declaration changes ([ADR-368](docs/architecture/ADR-368-The-Person-Decides-When-LIA-Asks-Before-An-MCP-Tool.md)).
- A provider's cooldown is shared across workers for that person's server, so another concurrent request cannot restart a wait the service already imposed.
- What a personal server offers is kept as a snapshot every worker shares and served while it is revalidated, so a message waits for none of your servers; one that must be asked again is prepared in parallel under a ceiling and named when it is slow, and a call checks the declaration it relies on before it is sent ([ADR-366](docs/architecture/ADR-366-Personal-MCP-Catalogue-Snapshot-Served-While-Revalidated-Verified-At-Use.md)).

#### Skills and plugins

- Agentskills.io skills with progressive disclosure, sandboxed scripts and rich outputs (maps, dashboards, calendars, QR codes…), written from a conversation and proposed on a card the person installs in one click ([SKILLS_INTEGRATION](docs/technical/SKILLS_INTEGRATION.md)).
- A public skill library: search skills.sh, read a skill's every file, source, exact version and published audits before installing it at the commit that was read, and update it when its folder moves; a skill from the library, an address or a plugin is third-party — run in an isolated runner, never near a connector, its answer drawn without images or HTML ([ADR-327](docs/architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md)).
- Skills that run their own commands — Python, Node, shell — in a throwaway copy of their folder, from a dedicated sandbox image with no Docker client and no application code; what they write comes back as generated files, and a command reaches only the hosts it declares, through the egress proxy.
- The API keys a person keeps for a skill, or for all of a plugin's skills: encrypted, never shown again, and carried by a run as a stand-in the proxy swaps for the key on that one host, in a header or the query, never a body — typing a key permits that host for the skill, without the conversation's data, and a skill from elsewhere still never reaches a connector ([ADR-327](docs/architecture/ADR-327-Skill-Library-And-Third-Party-Skills.md), [ADR-298](docs/architecture/ADR-298-Sandbox-Egress-Toolbox.md)).
- Agent Plugins v1 packages — skills plus streamable-http MCP servers — installed in one step with an exhaustive per-component report ([ADR-225](docs/architecture/ADR-225-Standard-Agent-Plugins-v1.md)).
- Each skill shows how often it was used; one left unused is proposed for switch-off, and replacing a skill of your own keeps one previous version to restore ([ADR-165](docs/architecture/ADR-165-Skill-Editing-By-Regeneration.md)).

</details>

<details>
<summary><strong>Trust it — approvals, registers, privacy, spending and reliability</strong></summary>

### Trust it

#### Three registers, sealed on request

- Optional JEV badges qualify displayed emails (professional, personal, spam or phishing/scam; normal, urgent or critical priority; a reply expected, never on spam or phishing) and appointments (professional or personal). Accepted labels also inform the answer. Uncertainty produces no badge; these advisory labels grant no permission and provide no guarantee of safety ([ADR-351](docs/architecture/ADR-351-Advisory-Source-Annotations-Shared-With-The-Answer.md)).

- One row per action (claimed before it happens, closed from an explicit result), one per consultation (which capability read what, when, with what outcome), one per turn.
- Proactive acts and direct reads are recorded too.
- Extractions are complete, never capped.
- An opt-in per-account hash chain makes the registers tamper-evident while preserving the right to erasure, and LIA answers « what did you do? » from them with exact totals ([ADR-263](docs/architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md), [ADR-270](docs/architecture/ADR-270-Spend-Roads-And-Register-Authorship.md), [ADR-273](docs/architecture/ADR-273-Complete-Register-Extractions.md), [ADR-318](docs/architecture/ADR-318-Assistant-Tools-Exact-Answers-And-Own-Records.md), [AI_ACT_TRACEABILITY](docs/technical/AI_ACT_TRACEABILITY.md)).

#### Spend that answers to two ceilings

- Every platform-paid token counts against the account's quota _and_ the instance's daily budget.
- A refusal carries a dedicated code and a `Retry-After`.
- Where each module's spend is recorded is declared and guarded, never inferred.
- The rule covers more than model tokens: every euro the platform pays for a person — a Maps lookup during a call, the briefing's weather, a photo shown, a voice synthesis — reaches their ledger whatever the path. One persistence predicate covers every family the tracker holds, and a counter fails closed into an alert ([ADR-216](docs/architecture/ADR-216-Plafond-De-Depense-D-Instance.md), [ADR-272](docs/architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md), [USAGE_LIMITS](docs/technical/USAGE_LIMITS.md)).
- Spend uses the price the provider bills: tariffs read from the vendors' pages, a prompt-cache write billed at its price, a pricing window that names its days, a Maps call filed at the SKU its request triggers, and every tariff writer reaching every worker ([ADR-306](docs/architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md), [LLM_PRICING_MANAGEMENT](docs/technical/LLM_PRICING_MANAGEMENT.md)).
- Every reported model attempt keeps the tariff and exchange rate captured when it started. Paid failures, retries and background work reach the same ledger, including work that finishes after a cancelled conversation; missing usage is not invented ([TOKEN_TRACKING_AND_COUNTING](docs/technical/TOKEN_TRACKING_AND_COUNTING.md)).
- A provider call is spent on what changed: after an act a screen reads again only what the act may have changed, and one trigger reads a thing once ([ADR-414](docs/architecture/ADR-414-A-Provider-Call-Is-Spent-On-What-Changed.md)).

#### Strong authentication

- WebAuthn passkeys, a TOTP second factor with backup codes, step-up re-authentication on sensitive actions, device sessions with per-device revocation, server-side Redis sessions behind HTTP-only cookies ([ADR-143](docs/architecture/ADR-143-Strong-Authentication-Passkeys.md), [ADR-144](docs/architecture/ADR-144-Device-Sessions.md), [AUTHENTICATION](docs/technical/AUTHENTICATION.md)).
- A federated sign-in proves an address, never a right — it can neither activate nor unblock an account ([ADR-002](docs/architecture/ADR-002-BFF-Pattern-Authentication.md)) — and every « who is calling? » reads one resolver ([ADR-213](docs/architecture/ADR-213-L-Identite-De-L-Appelant-Vient-D-Un-En-Tete-Qu-Il-Ne-Peut-Pas-Ecrire.md)).
- A client that probes unknown routes or keeps failing to sign in is banned for a while by every API worker at once, ordinary errors never counted, and every « too many requests » names its client in the logs ([ADR-353](docs/architecture/ADR-353-API-HTTP-Scan-Bans-In-Shared-Redis.md), [ADR-354](docs/architecture/ADR-354-Canonical-Client-IP-In-Every-HTTP-429.md)).
- A password reset answers for one account: one decision when the link is asked for and when it is used — nothing for an administrator, a notice and never a link for an account that signs in with Google without a password —, an e-mail budget per account whoever asks, and a link bound to the account and to its password; an administrator's way back is a command on the server ([ADR-363](docs/architecture/ADR-363-Password-Reset-Bounded-Per-Account-And-Bound-To-It.md)). An optional Cloudflare Turnstile anti-robot check guards sign-up, sign-in and the reset request, and when Cloudflare cannot answer only the sign-in proceeds ([ADR-364](docs/architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md)).

#### Your data, by construction

- Credentials are encrypted with Fernet. Logs keep facts, never the words of the people they concern; the guard checks the value rather than the field name ([ADR-317](docs/architecture/ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md)).
- A full-account GDPR export carries every personal column and every per-account file root, each decided by a guard — your phone, home, last position, photo and portrait, meeting recordings and the skills you wrote ([ADR-145](docs/architecture/ADR-145-Account-Export.md)). External content keeps its provenance through compaction, and its envelope holds in every spelling ([ADR-167](docs/architecture/ADR-167-Content-Trust-Registry.md)); mail servers present a verified certificate before any login.
- A vault keeps the logins the server signs you in with, sealed with AES-GCM bound to your account, a password never read back, the code of an authenticator app typed only into the field made for it ([ADR-419](docs/architecture/ADR-419-The-Persons-Vault.md)).
- Skill scripts run in a throwaway container. Automated backups have a tested one-command restore ([ADR-109](docs/architecture/ADR-109-PostgreSQL-Backup-Strategy.md), [SECURITY](docs/technical/SECURITY.md)).

#### Exact where it must be

Arithmetic, dates and currencies use tools in both execution modes, never a model's estimate:

- Calculations are parsed and evaluated in exact decimal, with rounding stated.
- Durations are counted between absolute instants across a clock change.
- Currency conversion uses the European Central Bank reference rate with its date ([ADR-318](docs/architecture/ADR-318-Assistant-Tools-Exact-Answers-And-Own-Records.md)).

#### Failures made visible

- One status vocabulary whose every member is produced and read, one success predicate for the register, the metrics and the ReAct loop, a structural failure marker on the ReAct message, and an honesty directive that names the tool that failed and the exact total, so the response has the recorded failure evidence instead of an unexplained gap ([ADR-303](docs/architecture/ADR-303-Tool-Failure-Restitution.md)).
- What a page refuses of its server's answer is held to the server's shape, said and survivable, and a page opened before a deployment says so and offers the reload ([ADR-411](docs/architecture/ADR-411-What-A-Page-Refuses-Is-Held-Said-And-Survivable.md)).
- Each step of an answer says what it did — how many calls, results found and read, failures — live and in the trace kept with the message ([ADR-133](docs/architecture/ADR-133-Execution-Trace-Per-Message.md)).
- Every act is filed under its own turn and stated to the response as the assistant's own ([ADR-263](docs/architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md)).
- A notification is filed delivered only once it was archived, pushed or sent on a channel — an SSE event alone never counts ([ADR-263](docs/architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md)).
- A worker that stops closes what it holds, and one killed outright leaves nothing held for long: each worker's boot holds a PostgreSQL session lock for its life, so the server itself attests a death — never a delay read as one — and whoever next needs the turn, the Live session, the coaching slot or the file write it held frees it through the operator's own transition, each recovery counted and alerted ([ADR-117](docs/architecture/ADR-117-Background-Chat-Runs.md), [ADR-378](docs/architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)).
- No database transaction stays open while a provider answers, and the database bounds what the code might forget — a lock wait, an idle transaction — counting and alerting every bound it reaches ([ADR-304](docs/architecture/ADR-304-No-Transaction-Across-A-Network-Call.md)).
- A routine never asks a question nobody can see and never repeats an action after a timeout; an e-mail is sent once, and a provider's rate limit is waited out rather than reported as an outage ([ADR-276](docs/architecture/ADR-276-Workboard.md)).
- A call whose outcome is unknown is never repeated: no model generation is relaunched after a timeout or once its stream began, and a calendar create carries the provider's own idempotency, so a lost answer never makes a second event ([ADR-221](docs/architecture/ADR-221-Timeout-Par-Emplacement-Applique.md)).

#### Switches, not redeploys

- Every capability switches off from the admin panel, each declaring where it is enforced.
- The tools a switched-off capability names leave both execution modes at once: the switches are applied to the turn's catalogue once, and the Pipeline planner, the ReAct loop, a delegated sub-agent and a skill's ready-made plan all read that same catalogue; the Workboard, LIA connections, MCP servers and Skills switches name no tools and close their pages alone ([ADR-280](docs/architecture/ADR-280-Complete-Capability-Control.md)).
- A switch removes the capability, never the record ([ADR-217](docs/architecture/ADR-217-Capacites-Administrables.md), [ADR-280](docs/architecture/ADR-280-Complete-Capability-Control.md)).

</details>

<details>
<summary><strong>LIA World — an optional shared campus and private workspaces</strong></summary>

### LIA World

An isometric campus makes LIA's capabilities places you can visit. Explore its
rooms and garden with keyboard or touch, use the minimap and camera controls,
and let LIA accompany you. Daylight, optional cached weather and separately
controlled sounds give the place atmosphere without calling a model for decoration.

The optional [Language Quarter](docs/technical/LANGUAGE_QUARTER.md) is a small town —
a station, a post office, cafés, shops, a market and a square — whose shopkeepers and
residents speak the language you practise. A shop's door or a resident opens a conversation
in one of six languages; the same sessions, coach and notebook are available from the menu.

- **Your familiar assistant, in a place:** rooms and the Functions menu open
  private native panels for conversations, meetings, knowledge, Relations and
  other enabled activities. Drafts, approval requests, costs and quotas follow
  the same application rules.
- **Your own home and appearance:** start from one of ten editable appearances
  or build your avatar, and choose your home's colour palette. Home contents and
  native assistant data do not enter shared presence.
- **A place to meet:** consent to showing your native account name, see other
  admitted people and exchange direct or explicitly public text. A quick bar
  addresses the nearest reachable person, otherwise the public channel, and shows
  the destination before you send. Six gestures greet without a word. Translation
  requires an explicit choice and uses the configured model and spending controls.
  Coarse presence information is shared with accepted, unblocked connections.
- **A place that lives:** a garden that grows, and LIA living its own day — seated, lying,
  with a word about what it is doing — beside a mini theatre and a few small gags.
- **A place to play:** three arcade cabinets — tic-tac-toe, four-in-a-row and
  Reversi — for two people or against a deterministic computer. The server
  confirms every move and result; playing calls no model.
- **A place that answers:** sit at a table and choose whether to open your full
  dashboard; familiar objects show your own fired reminders, messages and tickets;
  LIA's face follows what it is really doing; seasons, the pond, the fountain,
  lamps and machines react locally. A private photo keeps the moment — your avatar,
  LIA and the scenery only — to download, or share where your device offers it.
- **A bounded shared space:** the server admits people, manages the waiting
  queue and validates movement. Losing authority suspends interaction until
  reconnection; a second tab cannot silently take control.

World is optional and starts disabled in the minimal installer. An operator
enables it for the instance, with the native capability policy still applying.
Live voice with LIA remains its existing feature; direct voice between people
is a separate proposal. See the [World guide](docs/technical/WORLD_PROTOTYPE.md),
[architecture decision](docs/architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md)
and the qualification ledgers ([World](docs/superpowers/qualification/2026-10-23-world-v1-ledger.md),
[interactions and play](docs/superpowers/qualification/2026-10-27-world-interactions-and-play.md))
for implementation, evidence and remaining physical-device/provider checks.

</details>

<details>
<summary><strong>Grow — rehearse a conversation, practise a language, focus on one task</strong></summary>

### Grow

Three private spaces under **Practise** in the menu, also reachable from LIA World. They
are not conversations: they feed neither memory nor journals, and LIA only knows how many
sessions you held this week, for how long and under which titles.

#### Theatre

Rehearse a conversation before it happens: asking for help, setting a boundary, giving feedback.
LIA plays the person in front of you, in writing or aloud on your own Live connector; a coach
reads your words and suggests another wording and a goal for next time. Retry from a chosen
passage, keep the takeaways that matter and prepare an e-mail from them. See
[Theatre](docs/technical/THEATRE.md).

#### Language Quarter

Practise French, English, Spanish, German, Italian or Mandarin in conversation, from A1 to C2:
twenty-eight everyday situations, your own scene, an encounter in the quarter, reviews and
exercises. A coach helps during the conversation and debriefs your mistakes by category; a
**Notebook** brings each word back just before you would forget it, and the **Progress** tab
follows your recall. Aloud, your partner speaks in a native voice of the language. See
[Language Quarter](docs/technical/LANGUAGE_QUARTER.md) and
[ADR-396](docs/architecture/ADR-396-Private-Practice-The-Theatre-And-The-Language-Quarter.md).

#### Focus

Give one task your full attention: prepare, start, pause with the exact time kept, resume, then
take stock. Optional help from LIA, a history by day or by session, and **Focus together**, where
connected people share one end time, each on their own task. See [Focus](docs/technical/FOCUS.md)
and [ADR-392](docs/architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md).

Preparing is free; every paid call shows its cost, and voices run on your own key. An
administrator switches each space on.

</details>

---

<details>
<summary><strong>More everyday uses — Radio, shared planning, LIA World and team deployments</strong></summary>

## What is LIA?

LIA is an open-source personal AI assistant in a web application you can host yourself. It connects the information you make available — emails, calendar, documents, preferences and commitments — to help you prepare conversations, organize your day and follow through.

Its strength is the continuity between those activities. Memory, knowledge spaces, meeting records and **Relations**, its personal relationship view, make relevant context available for the next supported request. A preference you correct, a document you keep or a commitment you record can become useful again. Each feature contributes through its own sources, permissions and settings.

LIA also helps between conversations: a daily briefing, a personal **Radio**, reminders, routines, proactive suggestions and, when you allow it, a personal discussion it opens itself. You choose the sources and enabled features, and the time windows and channels for proactive help. Chat, rich cards, voice and Live sessions keep this assistance accessible in the same application.

**LIA World** gives that assistance a place. Walk through a shared campus with LIA, open your private workspaces from its rooms, return to your own home or exchange text with other people. The world is shared; your assistant's conversations, documents and home preferences stay private. The operator chooses whether to enable this optional experience.

You can inspect sources, correct remembered information and review prepared drafts. Actions covered by approval flows ask for your decision before execution. Registers expose recorded consultations, action attempts and outcomes; usage and budgets are visible to users and operators.

### Start with something that would help you

| Your situation                | Ask LIA, or use its dedicated view                                                                                                                                                                          |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **A discussion to prepare**   | “Prepare my catch-up with Claire using the project brief, our recent emails and the last meeting notes. Highlight anything that conflicts.”                                                                 |
| **A promise to follow up**    | Open **Relations** to review recent exchanges, the debrief and open commitments before contacting someone.                                                                                                  |
| **A message to get right**    | “Draft an email to the supplier asking which delivery date they can commit to. Show me the draft before sending it.”                                                                                        |
| **A meeting to keep useful**  | Record it, review and correct the minutes, search their full content, then export a PDF. Successfully indexed minutes can be retrieved in a later conversation.                                             |
| **A day to listen to**        | Choose personal and news sources in **Radio**, then listen with the programme, transcript and articles beside you.                                                                                          |
| **People to coordinate with** | “Find a time for dinner with Sam tomorrow evening using the availability shared with me. Show the invitation before sending it.” This uses an accepted connection and its permissions on the same instance. |
| **A place to work and meet**  | Enter **LIA World**, find LIA in the campus, open your private calendar or meeting records, then exchange a message with another person without sharing your assistant's context.                           |

These examples use the services and permissions enabled on your instance. Generated conclusions and documents remain yours to review.

### What LIA brings together

| What matters in daily use                  | What LIA provides                                                                                                                                                                                   |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Relevant context, ready to reuse**       | Memory, knowledge, meeting records, saved answers and Relations support relevant requests from their authorized sources. You can inspect and correct what is kept.                                  |
| **Help when you ask and between requests** | Conversation, daily briefing and personal Radio, alongside reminders, scheduled work, conditional routines, proactive suggestions and opt-in discussions with their own source and timing controls. |
| **A clear next step**                      | Rich results, reviewable drafts, downloadable documents and compatible skills or MCP apps present information and controls in the appropriate form.                                                 |
| **A choice of how to work**                | Pipeline builds and validates a plan before execution; ReAct explores iteratively from tool results; the automatic mode picks one per request. Chat and Live voice use documented provider and mode capabilities.                             |
| **One installation for several people**    | Separate accounts have their own connectors, memory and preferences. Accepted connections choose what to share and can exchange messages through their assistants.                                  |
| **A system you can inspect and operate**   | Open code, a documented architecture, registers, model configuration, account and instance budgets, administration, Grafana dashboards and alert rules.                                             |

Cloud models and compatible local models served through native Ollama can be configured for supported processing roles. Model capabilities, host resources and enabled external services determine the available features and where information is processed. Hosting and provider services may incur costs.

### A foundation for an internal company assistant

Preparing meetings, retrieving business knowledge and following commitments can also help colleagues. LIA's multi-user web application, connectors, MCP, APIs and observability provide a foundation to customize and integrate into your organization.

Define the deployment's identity, permissions, business sources, usage rules, integrations and hosting. The [architecture](#architecture), [documentation](#documentation) and [self-hosting guide](docs/guides/GUIDE_DEPLOYMENT.md) help scope that work.

</details>

---

## Screenshots

Browse the views that interest you; open any image at full resolution.

<details>
<summary><strong>Start here — your dashboard, alerts, conversations, Relations, your circle and personal Radio</strong></summary>



<p align="center">
  <a href="apps/web/public/screenshots/dashboard-wide.png"><img src="apps/web/public/screenshots/dashboard-wide.png" alt="Personal home dashboard — daily briefing, agenda, mail, tasks and reminders" width="1000" /></a>
  <br /><em>Your personal hub — the day’s priorities, appointments and useful context in one place.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/dashboard-actions.png"><img src="apps/web/public/screenshots/proof/dashboard-actions.png" alt="Dashboard — appointment menu with directions, reminder and meeting preparation" width="1000" /></a>
  <br /><em>Act from a dashboard card: get directions, set a reminder or prepare an appointment.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/notifications.png"><img src="apps/web/public/screenshots/proof/notifications.png" alt="Alerts — LIA's proactive notifications beside the reminders, routines and tickets to come" width="1000" /></a>
  <br /><em>See what LIA told you of its own accord, and the reminders and routines to come.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/chat-selection.png"><img src="apps/web/public/screenshots/chat-selection.png" alt="Chat — a selected passage of an answer with the Ask LIA about this text toolbar" width="1000" /></a>
  <br /><em>Select a passage of an answer and ask LIA about exactly that.</em>
</p>



<p align="center">
  <a href="apps/web/public/screenshots/proof/dossier.png"><img src="apps/web/public/screenshots/proof/dossier.png" alt="Chat — project sources, conflicting dates and practical next steps" width="1000" /></a>
  <br /><em>Prepare a decision with the relevant documents, emails and meeting notes in view.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/relations.png"><img src="apps/web/public/screenshots/proof/relations.png" alt="Relations — person overview, debrief, open commitments and recent exchanges" width="1000" /></a>
  <br /><em>Pick up a conversation with useful context and commitments beside you.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/peers.png"><img src="apps/web/public/screenshots/proof/peers.png" alt="Connections — a request with its message, and what each side of a connection shares" width="1000" /></a>
  <br /><em>Connect with people on your instance and choose what each one sees.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/radio.png"><img src="apps/web/public/screenshots/proof/radio.png" alt="Personal Radio — programme, transcript, upcoming segments and source articles" width="1000" /></a>
  <br /><em>Follow a personal programme with its transcript and inspectable sources.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/lia-world.jpg"><img src="apps/web/public/screenshots/proof/lia-world.jpg" alt="LIA World — isometric campus, LIA companion, private home and rooms leading to native functions" width="1000" /></a>
  <br /><em>LIA World — a shared campus and a private place for your assistant.</em>
</p>

</details>

<details>
<summary><strong>Your tools — mail and its inbox analysis, calendar, tasks, contacts, files, lights and SMS</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools.png"><img src="apps/web/public/screenshots/proof/tools.png" alt="Mail — inbox, open message, attachments and labels" width="1000" /></a>
  <br /><em>Read and manage your mailbox with the message and its attachments beside the list.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-mail-analysis.png"><img src="apps/web/public/screenshots/proof/tools-mail-analysis.png" alt="Inbox analysis — each new mail classed, with what to remember and the next step" width="1000" /></a>
  <br /><em>Let LIA sort each new mail once — urgent, to act on, important, bills — with what to remember and the next step.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-mail-analysis-classify.png"><img src="apps/web/public/screenshots/proof/tools-mail-analysis-classify.png" alt="Inbox analysis — correcting a mail's class, kept for every mail from its sender" width="1000" /></a>
  <br /><em>Correct a class in one click and keep it for every mail from that sender.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-mail-analysis-phone.png"><img src="apps/web/public/screenshots/proof/tools-mail-analysis-phone.png" alt="Inbox analysis on a phone — the same triage and its gestures" width="1000" /></a>
  <br /><em>The same triage on your phone, a reply or an event one tap away.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-mail-ask.png"><img src="apps/web/public/screenshots/proof/tools-mail-ask.png" alt="Mail — the Ask LIA list on an open message" width="1000" /></a>
  <br /><em>Ask LIA from the mail itself: sum it up, translate it, propose a reply, make it an event or a task.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-mail-assist.png"><img src="apps/web/public/screenshots/proof/tools-mail-assist.png" alt="Mail — LIA summary, key points and suggested next steps" width="1000" /></a>
  <br /><em>Ask LIA to summarize the message without leaving your mailbox.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-search.png"><img src="apps/web/public/screenshots/proof/tools-search.png" alt="Search across your tools — mail, calendars, contacts and files answering one search" width="1000" /></a>
  <br /><em>One search for your mail, calendars, contacts and files.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-calendar.png"><img src="apps/web/public/screenshots/proof/tools-calendar.png" alt="Calendar — week view, two calendars and appointments" width="1000" /></a>
  <br /><em>Plan the week across your calendars, with appointments and task deadlines in view.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-tasks.png"><img src="apps/web/public/screenshots/proof/tools-tasks.png" alt="Tasks — project lists, deadlines and completion controls" width="1000" /></a>
  <br /><em>Organize a project’s next steps and mark completed work.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-contacts.png"><img src="apps/web/public/screenshots/proof/tools-contacts.png" alt="Contacts — address book and open contact details" width="1000" /></a>
  <br /><em>Find a contact and read their details and recent exchanges.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-files.png"><img src="apps/web/public/screenshots/proof/tools-files.png" alt="Files — Drive browser and spreadsheet preview" width="1000" /></a>
  <br /><em>Browse your files and inspect a budget directly in the application.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/tools-lights.png"><img src="apps/web/public/screenshots/proof/tools-lights.png" alt="Lights — rooms, brightness, colour and scenes" width="1000" /></a>
  <br /><em>Adjust connected lights through the native room and lamp controls.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/sms.png"><img src="apps/web/public/screenshots/proof/sms.png" alt="My SMS — the texts received on the iPhone, by day, and one LIA handed back to it" width="1000" /></a>
  <br /><em>Read the texts your iPhone receives, and the ones LIA handed back to it.</em>
</p>

</details>

<details>
<summary><strong>Stay informed — the weather, its alerts, the TV guide and the cinema</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/weather-page.png"><img src="apps/web/public/screenshots/proof/weather-page.png" alt="Weather — now, hour by hour, the days ahead and the official warning in force" width="1000" /></a>
  <br /><em>Read the weather now, hour by hour and for the days ahead, with the warnings in force.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/weather-alerts.png"><img src="apps/web/public/screenshots/proof/weather-alerts.png" alt="Weather alerts — rules on your places, official level, quiet hours and history" width="1000" /></a>
  <br /><em>Set your own thresholds and see what was notified, official warnings included.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/media.png"><img src="apps/web/public/screenshots/proof/media.png" alt="Media — tonight's TV guide with programme stills and a film of the list" width="1000" /></a>
  <br /><em>Tonight’s TV in your language, with the films of your list marked.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/media-cinema.png"><img src="apps/web/public/screenshots/proof/media-cinema.png" alt="Media — this week's films in cinemas with their posters, ratings and the list" width="1000" /></a>
  <br /><em>This week’s films in cinemas, with their posters, ratings and your list.</em>
</p>

</details>

<details>
<summary><strong>Document — meetings and their reports, the workboard, knowledge spaces and writing</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/meetings-list.png"><img src="apps/web/public/screenshots/proof/meetings-list.png" alt="Meetings list — recordings and reports with their processing states" width="1000" /></a>
  <br /><em>Find your meetings and follow the processing state of each recording or report.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/meetings.png"><img src="apps/web/public/screenshots/proof/meetings.png" alt="Detailed meeting report — participants, summary, decisions and assigned action items" width="1000" /></a>
  <br /><em>Inspect the detailed meeting report: participants, summary, decisions and assigned actions, with editing and export controls.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/meeting-transcript.png"><img src="apps/web/public/screenshots/proof/meeting-transcript.png" alt="Meeting transcript — recorded conversation and report controls" width="1000" /></a>
  <br /><em>Read the conversation behind the meeting report.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/meeting-templates.png"><img src="apps/web/public/screenshots/proof/meeting-templates.png" alt="Meeting templates — available report structures and formats" width="1000" /></a>
  <br /><em>Choose the structure used to turn a recording into a useful report.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/workboard.png"><img src="apps/web/public/screenshots/proof/workboard.png" alt="Workboard — projects and work organized by stage" width="1000" /></a>
  <br /><em>Follow projects and tasks across their working stages.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/workboard-dossier.png"><img src="apps/web/public/screenshots/proof/workboard-dossier.png" alt="Project dossier — tasks, working context and follow-ups" width="1000" /></a>
  <br /><em>Keep a project’s tasks, context and next steps together.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/knowledge-library.png"><img src="apps/web/public/screenshots/proof/knowledge-library.png" alt="Knowledge library — spaces and indexed document collections" width="1000" /></a>
  <br /><em>Find the knowledge spaces that hold your documents and reference material.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/knowledge.png"><img src="apps/web/public/screenshots/proof/knowledge.png" alt="Knowledge space — documents, Drive folders and mail sources" width="1000" /></a>
  <br /><em>Inspect indexed documents and manage the sources attached to a space.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/writing.png"><img src="apps/web/public/screenshots/proof/writing.png" alt="Writing — a Markdown note with LIA's proposal shown as tracked changes" width="1000" /></a>
  <br /><em>Read LIA’s proposal as tracked changes, then accept, modify or dismiss it.</em>
</p>

</details>

<details>
<summary><strong>Personal growth — Theatre, Language Quarter and Focus</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/theatre.png"><img src="apps/web/public/screenshots/proof/theatre.png" alt="Theatre — a finished rehearsal and written feedback quoting each line" width="1000" /></a>
  <br /><em>Rehearse a difficult conversation and read feedback that quotes your own words.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/language-quarter.png"><img src="apps/web/public/screenshots/proof/language-quarter.png" alt="Language Quarter — ways to practise, everyday situations and notebook words due" width="1000" /></a>
  <br /><em>Practise a language in everyday situations, with the words of your notebook due.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/focus.png"><img src="apps/web/public/screenshots/proof/focus.png" alt="Focus — a session under way with its timer and optional help" width="1000" /></a>
  <br /><em>One task, a timer that keeps going, and LIA’s help only if you ask.</em>
</p>

</details>

<details>
<summary><strong>Places, maps and routes</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/places.png"><img src="apps/web/public/screenshots/proof/places.png" alt="Google Places — complete place card with opening hours and practical details" width="1000" /></a>
  <br /><em>Inspect a complete place card with opening hours, rating, price range, address and accessibility details.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/maps.png"><img src="apps/web/public/screenshots/proof/maps.png" alt="Google Maps — location card with geographic map and address" width="1000" /></a>
  <br /><em>Inspect a location with its geographic map and address in the conversation.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/routes.png"><img src="apps/web/public/screenshots/proof/routes.png" alt="Walking route — geographic map, distance and travel time" width="1000" /></a>
  <br /><em>Read a walking itinerary with its map, distance and travel time in view.</em>
</p>

</details>

<details>
<summary><strong>Memory, avatars, personal portrait, emotional context, habits and health</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/memory-library.png"><img src="apps/web/public/screenshots/proof/memory-library.png" alt="Memory library — remembered facts, preferences, categories and management controls" width="1000" /></a>
  <br /><em>Find what LIA remembers and manage the facts and preferences you keep.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/memory.png"><img src="apps/web/public/screenshots/proof/memory.png" alt="Memory — editing a stored preference" width="1000" /></a>
  <br /><em>Correct a remembered preference through the actual edit form.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/portrait.png"><img src="apps/web/public/screenshots/proof/portrait.png" alt="Personal portrait — accumulated context and profile sections" width="1000" /></a>
  <br /><em>Review the portrait that brings your personal context together.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/avatar-picker.png"><img src="apps/web/public/screenshots/proof/avatar-picker.png" alt="Avatar picker — companion previews and appearance selection gallery" width="1000" /></a>
  <br /><em>Preview the companion styles and choose LIA’s appearance in the actual avatar gallery.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/psyche.png"><img src="apps/web/public/screenshots/proof/psyche.png" alt="Psyche Engine — personality traits, emotional state and responsiveness" width="1000" /></a>
  <br /><em>Inspect the personality and emotional settings that shape LIA’s responses.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/psyche-evolution.png"><img src="apps/web/public/screenshots/proof/psyche-evolution.png" alt="Emotional evolution — state timeline and associated events" width="1000" /></a>
  <br /><em>Follow emotional state changes and the events associated with them.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/habits.png"><img src="apps/web/public/screenshots/proof/habits.png" alt="Habits — the learned rhythm, recurring requests and the hourly activity map" width="1000" /></a>
  <br /><em>See the rhythm LIA has learned — visible, correctable and deletable.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/health.png"><img src="apps/web/public/screenshots/proof/health.png" alt="Health data — heart rate and steps over time" width="1000" /></a>
  <br /><em>Follow heart rate and steps over time, from your own devices.</em>
</p>

</details>

<details>
<summary><strong>Routines and schedules</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/routine-studio.png"><img src="apps/web/public/screenshots/proof/routine-studio.png" alt="Routine studio — workflow instructions, recurrence and execution settings" width="1000" /></a>
  <br /><em>Prepare a recurring workflow with its instructions, timing and execution settings.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/routine-week.png"><img src="apps/web/public/screenshots/proof/routine-week.png" alt="Routine calendar — scheduled workflows across the week" width="1000" /></a>
  <br /><em>See the week’s routines and their upcoming runs together.</em>
</p>

</details>

<details>
<summary><strong>Actions to approve, connected services, interactive skills and transparency registers</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/approval.png"><img src="apps/web/public/screenshots/proof/approval.png" alt="Approval — prepared message and confirm, modify and cancel controls" width="1000" /></a>
  <br /><em>Review a prepared action through the application’s approval controls.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/connections.png"><img src="apps/web/public/screenshots/proof/connections.png" alt="Connections — linked services and access management" width="1000" /></a>
  <br /><em>Manage connected services and inspect the access available to LIA.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/skills-library.png"><img src="apps/web/public/screenshots/proof/skills-library.png" alt="Skills library — available skills and activation controls" width="1000" /></a>
  <br /><em>Browse the skills you can use and manage their activation.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/skill.png"><img src="apps/web/public/screenshots/proof/skill.png" alt="Weekend Budget Studio — interactive custom skill with a category breakdown and editable trip controls" width="1000" /></a>
  <br /><em>A custom skill example inside the conversation — adjust travellers, nights and budget to explore an illustrative spending breakdown.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/registers.png"><img src="apps/web/public/screenshots/proof/registers.png" alt="Transparency registers — every act of LIA, its outcome and origin, under an integrity seal" width="1000" /></a>
  <br /><em>Everything LIA did, with its outcome and who set it in motion, under an integrity seal.</em>
</p>

</details>

<details>
<summary><strong>Models, consumption and account budgets</strong></summary>

<p align="center">
  <a href="apps/web/public/screenshots/proof/model-routing.png"><img src="apps/web/public/screenshots/proof/model-routing.png" alt="Model routing — provider and model selection for each operation" width="1000" /></a>
  <br /><em>Choose the providers and models used by each operation.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/consumption.png"><img src="apps/web/public/screenshots/proof/consumption.png" alt="Consumption — usage figures, costs and operation details" width="1000" /></a>
  <br /><em>Inspect usage and costs with the operations that produced them.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/administration.png"><img src="apps/web/public/screenshots/proof/administration.png" alt="Administration — account quotas and instance spending ceiling" width="1000" /></a>
  <br /><em>Set account limits and the instance ceiling with visible usage gauges.</em>
</p>

</details>

The [Administration & Monitoring](#administration--monitoring) section below includes the current provisioned Grafana dashboards with fictional metric values.

<details>
<summary><strong>Capture notes, manifests and reproduction commands</strong></summary>

The Media stills and film posters are generated pictures of fictional programmes and films; their model and prompts are recorded in [their manifest](apps/web/e2e/capture/media-stills/manifest.json).

The World view is captured from the current application's canvas with fictional people and an isolated session. Its [provenance manifest](apps/web/public/screenshots/proof/world-manifest.json) records the unmodified screenshot.

Explore the real application interface in English and light mode, filled with fictional demonstration data. The geographic maps and walking route use [real Google Maps imagery and geographic data](apps/web/e2e/fixtures/maps/provenance.json), prepared separately and served locally with attribution. The browser captures exercise the actual pages, controls and widgets without model inference, provider calls, connected accounts or external actions. Radio uses a local silent audio fixture. The interactive budget is a custom skill example produced by an executed [Python fixture generator](apps/web/e2e/capture/render_trip_budget.py); its estimates are illustrative and no booking is made.

Open any image at full resolution. The [home capture manifest](apps/web/public/screenshots/manifest.json), [workflow manifest](apps/web/public/screenshots/proof/manifest.json) and [extended application manifest](apps/web/public/screenshots/proof/extended-manifest.json) record the images and their provenance. Reproduce the campaigns with the [public capture workflow](apps/web/e2e/README.md#public-screenshots), [workflow runner](apps/web/e2e/capture/run-landing-proof.mjs) and [extended capture runner](apps/web/e2e/capture/run-extended-screenshots.mjs).

</details>

---

## Product presentation

<details>
<summary><strong>About the presentation film and its editable sources</strong></summary>

The film at the [top of this page](#lia) runs 3 min 14 in French and follows six
chapters: what LIA knows about you, what it produces, how it anticipates, where it
follows you, the circle it connects and the control you keep, before every
capability links up around it. Between the second and the third, an inbox LIA has
already sorted puts the urgent first and remembers a correction, then the five
spaces of v6.0.0 play their own gesture, each beside a picture of the moment it
serves: a proposal accepted in tracked changes, tonight's programmes, a rehearsal
and its coach, an order in Italian, a shared focus session. Every screen is rebuilt from the product's own
interface with fictional demonstration data, and the companions are played by
their real animation rig. The landing's blue **Presentation** button opens the
same film with sound and controls in an exclusive fullscreen player.

The [editable construction](tools/lia-motion/src/promo/README.md) holds the story,
the beat grid of its original soundtrack, every on-screen word and the render,
audio and review commands; the [production and publication
procedure](docs/technical/MOTION_DESIGN.md) and the [decision
record](docs/architecture/ADR-341-Editable-Motion-Production-And-Exclusive-Presentation.md)
describe how it reaches the landing. The music and sound effects were generated
for the film; their prompts and hashes are in its
[provenance record](tools/lia-motion/public/audio/promo/PROVENANCE.json).
The video is a product demonstration, not a recorded provider session.

</details>

---

## Administration & Monitoring

<details>
<summary><strong>Administration, debugging and the Grafana views</strong></summary>

The admin interface brings deployed capabilities, accounts, model configuration, budgets and diagnostics into one place. The observability stack adds metrics, logs, traces and alerts. Deployment settings still define which services and capabilities are available.

### Admin Dashboard

| Area                          | What you control                                                                                                                                                                                                                                                                                                                                                           |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **LLM configuration**         | The model behind every node and slot, provider parameters, prompt versions, the context window per slot                                                                                                                                                                                                                                                                    |
| **Bounded JEV decisions**     | An independent opt-in switch for each native decision, a general switch, dedicated model and price settings, each decision threshold within its published bounds, thirty days of counted judgements, and diagnostic traces of duration, fallback and spend; uncertain results return to the established path ([ADR-374](docs/architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md), [ADR-325](docs/architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md), [guide](docs/technical/JEV_INTEGRATION.md)) |
| **Model catalogue & pricing** | Providers, capability flags, accepted reasoning depths, a provenance badge and prices per model — the source of truth for the LLM factory, with its status against the public registries; image-generation and Google API pricing alongside; live cross-worker invalidation                                                                                                |
| **Platform capabilities**     | One switch per capability, grouped in families, each row showing the deployment bound, the operator choice and the state actually enforced                                                                                                                                                                                                                                 |
| **Budgets & limits**          | Per-user token, message and cost quotas with live gauges; the instance daily ceiling in euros, today's spend and what remains                                                                                                                                                                                                                                              |
| **Knowledge & skills**        | Knowledge spaces and reindexation, the system FAQ space, skills (enable, translate, delete), admin MCP servers and plugins                                                                                                                                                                                                                                                 |
| **People & voice**            | Users with every per-account switch as a sortable column, roles, connector health, assistant personalities, the TTS catalogue and voice picker                                                                                                                                                                                                                             |
| **Platform health**           | Incidents and their diagnoses, each shown with the evidence it was written from                                                                                                                                                                                                                                                                                            |
| **Job agenda**                | Every background job with its cadence in words and its next run in the reader's timezone, soonest first, published every minute by the scheduler's leader; an agenda nobody publishes says that no job runs ([ADR-046](docs/architecture/ADR-046-Background-Job-Scheduling.md))                                                                                          |
| **Registers**                 | Readable, technical and Article-12 extractions over one, several or all accounts — masked unless audited                                                                                                                                                                                                                                                                   |
| **Broadcast, debug, demo**    | Announcements to everyone or to chosen accounts, each stored with its recipients and listed with its audience; per-user debug verbosity, the public demo link, CSV consumption exports                                                                                                                                                                                     |

### Execution Diagnostics

The chat's debug panel observes a turn live while it is open, on a transport of its own leased on the server, where account, role and conversation revision are checked, and it captures nothing while closed.

| View                           | What it shows                                                                                                                                                       |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Steps**                      | Each node, tool and model call with its kind, time and outcome; opened, a property sheet of what it received and returned, a long text cut in its middle, the cut marked in place |
| **Durations · Tokens · Euros** | The captured operations ranked, filtered by all, nodes or models; parallel work is never summed into a wall time                                                   |
| **Events**                     | Every captured fact with its coordinates, one chronology per invocation, repeated attempts kept apart                                                              |
| **Recorded facts**             | On demand, the run's invocations, model calls, decisions, effects, consultations and billing, each with its exact total                                           |
| **JEV calls**                  | The account's native decision traces, for a short, bounded time                                                                                                    |

> Built for developers and operators: a credential is always masked and a script shown to administrators alone, and a late opening says what it missed rather than reconstructing it ([DEBUG_PANEL](docs/technical/DEBUG_PANEL.md), [ADR-209](docs/architecture/ADR-209-Debug-Panel-Ordre-D-Execution-Et-Chronologie-Ancree.md)).

### Observability

- **Optional execution panel**: a chronological view of observed calls, outcomes, timings and recorded spend, with desktop and mobile layouts. Capture belongs to the visible panel; hiding it stops local work and retires its bounded server lease. Missing observations and partial history are stated explicitly; opening the panel starts no model call ([debug panel](docs/technical/DEBUG_PANEL.md)).
- **Prometheus**: 730 custom metrics (agents, LLM, infrastructure), labelled by route template — a name or a search in an address never becomes a series. A metric nobody can see is a metric nobody acts on: every one must be wired to a Grafana panel, a recording rule or an alert, and a shrink-only ratchet fails the build on a newly blind metric — and the reverse holds: every panel reads a series something produces.
- **Grafana**: 35 dashboards, including product-value and radio cockpits · **Loki**: structured JSON logs that keep facts, never people's words, shipped by Grafana Alloy ([ADR-317](docs/architecture/ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md)) · **Tempo**: distributed tracing, spans named by the route template · **Langfuse**: LLM tracing with prompt versions. The whole stack runs on supported versions, pinned by digest.
- **Linked signals, a pipeline that watches itself**: a log line opens its trace, a trace its logs and metrics, a latency point its exemplar; Loki, Alloy, Tempo and Grafana are scraped on closed keep-lists and `LogsNotDelivered` fires when lines go missing; every dashboard opens on seven days (logs and traces on four hours) behind one shared menu — [ADR-333](docs/architecture/ADR-333-Linked-Signals-And-A-Pipeline-That-Watches-Itself.md).
- **Probes**: liveness (`GET /health`) split from readiness (`GET /ready`, 503 unless PostgreSQL **and** Redis answer) — [ADR-115](docs/architecture/ADR-115-Liveness-Readiness-Probes.md).
- **Alerting**: a vital core (service, database and Redis down, disk, OOM, 5xx rate, SSE latency, backup failure, public-endpoint and TLS probes, chain self-monitoring) evaluated by Prometheus, emailed by a dedicated Alertmanager, unit-tested with `promtool`, every alert linking its runbook. The latency alert observes only turns a person waits for, and only over enough of them for a p95 to mean something; the operator's daily report opens on the alerts that fired, the incidents still open and the container restarts, each source named when it cannot be read. One Alertmanager template drops what is not configured, every severity reaches the team receivers it announces, deduplicated, and the routing matrix runs against the production image's real entrypoint. The core also watches failing chat turns, checkpoint errors, refused OAuth callbacks, the model failure rate, PostgreSQL connections near their limit, the instance spend ceiling, each surface of the runs outside the graph and every orphaned work recovered: an alert enters with cases where it must fire and stay silent, each stack loads the thresholds of its own environment, inhibitions pair a real cause with its symptoms, and the runbook index is rendered from the rule file — [ADR-119](docs/architecture/ADR-119-Alerting-Reactivation-Minimal-Core.md).
- **Per-process memory**: every API worker publishes what it holds (`lia_worker_memory_bytes`, one series per live worker), drawn on the infrastructure dashboard and watched by an alert that names the process; what a process loads is declared, measured on the target host and bounded where it multiplies — the supervisor never imports the application, heavy libraries load where they are used, and the speech engine keeps one resident model per worker ([ADR-283](docs/architecture/ADR-283-Worker-Memory-Anatomy.md)).
- **Self-diagnostics**: a leader-elected self-check of the golden signals, one incident per outage whichever observer saw it first, and a budget-capped diagnosis written in each administrator's language from evidence collected at diagnosis time — metrics, a sanitised log excerpt, the running build, the alert's runbook — shown under its verdict in Settings › Platform health; an alert incident whose resolution never arrived is reconciled from Alertmanager and closed ([ADR-247](docs/architecture/ADR-247-Self-Diagnostics-And-Answer-Resilience.md), [ADR-266](docs/architecture/ADR-266-Diagnosis-Evidence-At-Diagnosis-Time-And-Exact-Str-Embedding-Inputs.md)).
- **Operations**: from the chat, LIA inspects a host or acts on it through the Claude CLI under a kit that bounds it, every command shown on a card before it runs; Settings › Administration › Operations follows each host and each run ([ADR-408](docs/architecture/ADR-408-The-Claude-CLI-Works-On-The-Host-And-A-Run-Never-Loses-Its-Answer.md), [GUIDE_DEVOPS_CLAUDE_CLI](docs/guides/GUIDE_DEVOPS_CLAUDE_CLI.md)).

---

### See the instance from the operator's side

These screenshots show the current provisioned Grafana dashboards with fictional metric values served locally. They illustrate the interface, not measured production performance. The [Grafana manifest](apps/web/public/screenshots/proof/grafana-manifest.json) records their sources and dimensions.

<p align="center">
  <a href="apps/web/public/screenshots/proof/grafana-overview.png"><img src="apps/web/public/screenshots/proof/grafana-overview.png" alt="Grafana — Host CPU, memory, disk, network and container resources" width="1200" /></a>
  <br /><em>Grafana — infrastructure and host/container resources.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/grafana-costs.png"><img src="apps/web/public/screenshots/proof/grafana-costs.png" alt="Grafana — LLM token consumption, cost breakdowns and cache ratio" width="1200" /></a>
  <br /><em>Grafana — LLM tokens, costs and cache.</em>
</p>

<p align="center">
  <a href="apps/web/public/screenshots/proof/grafana-activity.png"><img src="apps/web/public/screenshots/proof/grafana-activity.png" alt="Grafana — Accounts, conversations, logins and request activity" width="1200" /></a>
  <br /><em>Grafana — accounts, conversations, logins and request activity.</em>
</p>

</details>

---

## Architecture

<details>
<summary><strong>Execution modes, code structure and design patterns</strong></summary>

Three layers: a **Next.js** front end (chat, settings, six languages, SSE streaming, voice) talking over HTTP-only cookies to a **FastAPI** backend, whose **LangGraph** graph orchestrates the agents and tools; **PostgreSQL** (data, checkpoints, pgvector) and **Redis** (cache, sessions, rate limiting, locks) underneath, with Prometheus, Langfuse, Loki and Tempo watching. The backend follows Domain-Driven Design: one bounded context per domain, each with its router, service, repository and schemas.

### Execution Modes

Chosen per user in the chat header's menu — two engines, and an automatic mode that picks one per request:

- **Pipeline** (default) — a **Planner** decomposes the request into an execution plan (a small DSL with dependencies, conditions and `FOR_EACH` iteration), a **Semantic Validator** checks its coherence, tool-level approval flows review the actions that require confirmation, and a **Task Orchestrator** runs the tools in parallel waves; Bayesian pattern learning shortens the next similar request. Planning and validation precede execution; token use depends on the task and selected models.
- **ReAct** (⚡) — the model reasons iteratively, calling tools one by one and adapting to each result. Suited to exploratory, research or ambiguous queries; cost and latency depend on the work and selected models. Its iteration budget is extended while the loop keeps producing results, a turn that stops mid-flight closes its own books, the tools it binds are chosen by relevance to the question rather than cut by a cap — or all of them, when the person chose frequent exchanges so the provider's cache reads each turn back from the previous one — and a turn is judged on its result: a gap it declares buys a bounded recovery pass.
- **Automatic** — the router picks one of the two engines for each request: the loop for what one plan cannot finish, otherwise a native decision model judges whether a figure must be computed, results cross-checked or the work is open-ended, and the pipeline runs only when none is; any doubt goes to the loop. A small badge under the answer names the engine ([ADR-390](docs/architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)).

```mermaid
graph TD
    A[User Message] --> CP[Compaction]
    CP --> B[Router Node]
    B -->|conversation| C[Response Node]
    B -->|pipeline mode| D[Planner Node]
    B -->|react mode| R1[ReAct Setup]
    D -->|empty plan| C
    D --> E[Semantic Validator]
    E -->|ambiguous| CL[Clarification]
    CL --> E
    E -->|replan| D
    E --> F{Approval Gate}
    F --> G[Task Orchestrator]
    G --> H[Tools]
    G -->|drafts| HD[HITL Dispatch]
    G -->|bulk action| FE[FOR_EACH Confirm]
    FE -->|approved| G
    H --> I[Initiative]
    HD --> I
    I --> C
    R1 --> R2[ReAct Call Model]
    R2 -->|tool_calls| R3[ReAct Execute Tools]
    R3 --> R2
    R3 -->|draft| HD
    R2 -->|declared gap| R5[ReAct Recovery]
    R5 --> R2
    R2 -->|done| R4[ReAct Finalize]
    R4 --> I
    C --> J[SSE Stream]
```

### Code Structure

```
apps/api/src/
├── core/                 # Settings composed per domain, constants, i18n tables, recurrence engine
├── domains/              # Bounded contexts (DDD); shared helpers stay separate
│   ├── agents/           # The LangGraph graph: nodes (router, planner, react ×4, response…), tools, prompts, orchestration
│   ├── connectors/       # Google, Apple and Microsoft clients behind one provider resolver
│   ├── heartbeat/ proactive_discussions/ moments/ scheduled_actions/ reminders/ habits/ interests/ briefing/  # initiative
│   ├── memories/ journals/ rag_spaces/ meetings/ relations/ peers/ sms/ workboard/ attachments/               # what LIA keeps
│   ├── auth/ users/ usage_limits/ capabilities/ feature_switches/ diagnostics/              # control
│   └── voice/ skills/ plugins/ user_mcp/ telephony/ document_generation/ image_generation/ …
└── infrastructure/       # Cross-cutting: cache and Redis key families, LLM factory and providers,
                          # MCP client pool, browser pool, rate limiting, scheduler, startup steps, observability
apps/web/src/             # Next.js App Router under app/[lng]/, components, hooks, stores, six locales
apps/mobile/              # Capacitor shells for Android and iOS, loading a self-hosted server
infrastructure/           # Compose stacks, database seeds, observability config, backups, Caddy
scripts/                  # Release, audit, deployment and measurement tooling
docs/                     # Architecture, technical documents, guides, runbooks, ADRs, the public audit
```

### Key Design Patterns

| Pattern                    | What it buys                                                                                                                                                                                                                                                         |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Five-layer tool system** | A generic connector base with OAuth auto-refresh, a meta-decorator composing metrics + rate limiting + context save, domain formatters, a declarative `ToolManifest`, and a catalogue loader — a tool is a few lines, not a file                                     |
| **Domain taxonomy**        | One declarative `DOMAIN_REGISTRY` (agents, result key, related domains, priority, routability) feeds catalogue filtering, semantic expansion and the initiative phase — never a second hand-maintained table                                                         |
| **Data registry**          | Tool results live in an in-memory store decoupled from the message history, so aggressive message windowing never loses a `$steps.X.field` reference                                                                                                                 |
| **Semantic validator**     | A dedicated LLM, distinct from the planner, inspects every plan for hallucinated capabilities, ghost dependencies, cardinality and scope errors before anything runs                                                                                                 |
| **Re-plan before running** | Validator issues go back to the planner a bounded number of times, and _panic mode_ retries planning once over a wider catalogue; once a plan has run, a failed step is stated in the answer, never replayed                                                         |
| **Connector abstraction**  | Python protocols and normalisers make Google, Apple and Microsoft interchangeable behind unified domain models; a resolver guarantees one provider per category                                                                                                      |
| **Published bounds**       | Whatever a validator can reject, its producer can read: every enforced limit is published to the planner, and what is mechanically repairable is repaired before validation ([ADR-184](docs/architecture/ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md)) |
| **Exact counts**           | A number shown to a person is exact or it does not exist — aggregates over the whole set, pages of rows, never a count derived from a capped page ([ADR-185](docs/architecture/ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md))                           |
| **Boot-time completeness** | Every registry keyed by an enum or a domain is asserted complete at startup; the app refuses to boot on a missing entry rather than failing silently later                                                                                                           |
| **Error architecture**     | Tools return `ToolResponse` / `ToolErrorModel` with a closed `ToolErrorCode` taxonomy and a recoverability flag; the API raises through centralised exception helpers, never a raw `HTTPException`                                                                   |

> The long version: [How does LIA work?](https://lia.jeyswork.com/how) (public architecture guide), [ARCHITECTURE.md](docs/ARCHITECTURE.md), [ARCHITECTURE_LANGRAPH.md](docs/ARCHITECTURE_LANGRAPH.md), and the [living maps](docs/maps/README.md) — the functional map, the technical map and the history of every decision, also published in six languages on the [public site](https://lia.jeyswork.com/maps).

</details>

---

## Technologies

<details>
<summary><strong>Stack, supported providers and local Ollama models</strong></summary>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.14-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.14"></a>
  <a href="https://nodejs.org/"><img src="https://img.shields.io/badge/Node.js-24%20LTS-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white" alt="Node.js 24 LTS"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.163.2-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://nextjs.org/"><img src="https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js 16"></a>
  <a href="https://langchain-ai.github.io/langgraph/"><img src="https://img.shields.io/badge/LangGraph-1.3.0-FF6F00?style=flat-square" alt="LangGraph"></a>
  <a href="https://python.langchain.com/"><img src="https://img.shields.io/badge/LangChain-1.5.3-4B8BBE?style=flat-square" alt="LangChain"></a>
  <a href="#talk-to-it"><img src="https://img.shields.io/badge/i18n-6%20languages-E040FB?style=flat-square" alt="6 languages"></a>
  <a href="#license"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License"></a>
  <a href="https://deepwiki.com/jgouviergmail/LIA-Assistant"><img src="https://deepwiki.com/badge.svg" alt="Ask DeepWiki"></a>
</p>

### Stack

| Layer         | Technology                                                                                                            | Role                                                              |
| ------------- | --------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| Backend       | Python 3.14 · FastAPI 0.163.2 · Pydantic 2.14.3 · SQLAlchemy 2.0.59 · Alembic                                         | REST API, SSE streaming, validation, async ORM, migrations        |
| Orchestration | LangGraph 1.3.0 · LangChain 1.5.3 · `mcp` SDK (Streamable HTTP)                                                     | Multi-agent graph, LLM abstraction, Model Context Protocol        |
| Data          | PostgreSQL 16 + pgvector · Redis 7.4                                                                                  | Data, checkpoints, vector search · cache, sessions, locks         |
| Frontend      | Node.js 24 LTS · Next.js 16.5.2 · React 19.3.1 · TypeScript · TailwindCSS · Radix UI · TanStack Query · react-i18next | App Router UI, accessible primitives, server state, six languages |
| Voice         | ONNX Runtime Web (wake word) · sherpa-onnx (offline Whisper) · Edge TTS · OpenAI · ElevenLabs · Gemini · Fish Audio   | In-browser detection, server transcription, speech synthesis      |
| Observability | Prometheus · Grafana · Loki · Alloy · Tempo · Langfuse · structlog                                                    | Metrics, dashboards, logs, traces, LLM tracing                    |
| Delivery      | Docker (multi-arch amd64/arm64) · GitHub Actions · Task                                                               | Images, CI/CD, one build tool for every command                   |

The UI is responsive by design — desktop, tablet and phone — with touch-friendly, mobile-first components.

### Supported LLM Providers

The model catalogue lives in the database, curated from vendored public registries and editable from the admin panel; every row states where its capabilities came from, and a slot's output budget is held to the cap a vouched row declares, flagged on the configuration screen when it exceeds it ([ADR-244](docs/architecture/ADR-244-LLM-Catalogue-Truth.md)). Reasoning depth has one stored shape for every provider ([ADR-245](docs/architecture/ADR-245-Reasoning-Unification.md)); a model family is declared once, and a caller that needs two sentences asks for no reasoning rather than a small budget — a reasoning model bills its thinking inside `max_tokens` ([ADR-285](docs/architecture/ADR-285-Short-Answer-Without-Reasoning-And-One-Family-Declaration.md)). What a prompt says is what the code enforces, and nothing else: every placeholder has a producer, every published bound is the applied bound, prose never lives in a `.py` ([ADR-284](docs/architecture/ADR-284-Prompt-States-What-The-Code-Enforces.md)). Every prompt follows one layout — stable before volatile, one boundary each provider adapter translates into its own cache mechanism, no cache write nobody reads — and what each model generation accepts is measured on its API and declared once ([ADR-309](docs/architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md), [ADR-306](docs/architecture/ADR-306-Claude-Request-Surface-And-Billed-Prompt-Cache.md)).

Each model declares whether it takes deferred tool loading and how many tools it binds; a deferring model receives every tool deferred, grouped by domain, through its provider's own mechanism ([ADR-404](docs/architecture/ADR-404-Deferred-Tool-Loading-And-The-Tool-Ceiling-Are-Declared-Per-Model.md)).

| Provider   | Notes                                                                                                                                                              |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| OpenAI     | Prompt caching, reasoning models, structured output                                                                                                                |
| Anthropic  | Extended and adaptive thinking; request surface declared per generation, prompt cache read back across turns and its writes billed                                 |
| Google     | Gemini, multimodal; `gemini-embedding-001` for retrieval; Gemini Nano Banana 2.1 images                                                                            |
| DeepSeek   | Cost-effective reasoning with a thinking-mode toggle (`deepseek-flash`, `deepseek-v4-pro`); tariff by UTC window                                                   |
| Qwen       | Thinking, tools and vision through Alibaba Cloud DashScope; explicit prompt cache where the family needs it; Qwen Image 3.0; regional endpoint via `QWEN_BASE_URL` |
| Perplexity | Web-augmented answers; endpoint via `PERPLEXITY_BASE_URL`                                                                                                          |
| Ollama     | Compatible local models, capabilities discovered from the server, native client; `OLLAMA_BASE_URL`                                                                 |

### Local Models as First-Class Models

Compatible chat models hosted on your own machine can serve processing slots whose required capabilities they meet. Image generation, embeddings, Live and native decision providers have their own supported paths. Local inference depends on the chosen model and host resources. LIA drives Ollama through its **native API** rather than an OpenAI compatibility layer ([ADR-267](docs/architecture/ADR-267-Ollama-Native-Provider-And-Discovered-Capabilities.md)):

- **Thinking is controlled, not endured** — the configured depth reaches the server as `think`, including switching it off, and the thinking trace comes back separated from the answer.
- **The server declares the capabilities** — tools, vision, thinking and context length are read from the tag listing, so a depth never reaches a model that cannot think and a control a local model would ignore is not offered.
- **The context window belongs to the configured slot** ([ADR-278](docs/architecture/ADR-278-Per-Slot-Context-Window.md)) — a frugal router and a generous responder can share one model with different windows; it is the number LIA _asks_ for and the number it _counts_ with.

</details>

---

## Quality: Tests, CI/CD, Security

<details>
<summary><strong>Tests, delivery checks, security controls and performance limits</strong></summary>

### Tests

```bash
task test:backend:unit:fast        # fast unit suite, parallel (what the pre-commit hook runs)
task test:backend:unit:coverage    # the CI unit suite verbatim, measuring coverage
task test:backend:coverage         # the coverage floor, on unit + integration together
task test:backend:integration      # requires PostgreSQL + Redis
task test:backend:agents           # LangGraph agent suite
task test:frontend                 # vitest
task test:e2e                      # Playwright + axe journeys (hermetic, mocked API)
```

| Metric                  | Value                                                                                                                        |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Backend tests           | 78,544 collected over `tests/`, across 5,090 files (`pytest --collect-only -q --no-cov`, Windows/Python 3.14, 2026-12-05)    |
| Frontend tests (vitest) | 26,357 across 1,923 files (`vitest list`, 2026-12-05), plus hermetic Playwright journeys with axe, dark-mode and zoom checks |
| Coverage floor          | 88% enforced in CI on the backend — a shrink-only ratchet, never lowered; frontend thresholds per glob                       |
| Technical audit         | Method, evidence and open findings — [full public report & protocol](docs/audit/README.md)                                   |

Tests are risk-driven and behavioural: a module never disables itself on a missing provider key, a test double that receives a coroutine owns it, and an unawaited coroutine or a post-summary warning is a failure ([GUIDE_TESTING](docs/guides/GUIDE_TESTING.md)).

### CI/CD

Two layers: a **local pre-commit hook** (fast, on staged files) and a **GitHub Actions pipeline** on every push and PR to `main`. The workflow orchestrates and the Taskfile implements: every CI step is a `task <name>` call, so the pipeline runs literally the command a developer runs, and a guard fails on any inline step.

```
Pre-commit (local)              GitHub Actions CI
===================             ==================
.bak files check                Lint Backend (Ruff + Black + MyPy strict)
Secrets grep                    Lint Frontend (ESLint + TypeScript)
Ruff + Black + MyPy             Fast unit tests + coverage floor
Fast unit tests                 Integration tests (PostgreSQL + Redis)
Critical pattern detection      Agents suite
i18n keys sync                  Code hygiene (i18n, Alembic, lockfiles, patterns, docs)
Alembic migration conflicts     Docker build smoke test
.env.example completeness       Secret scan (Gitleaks)
ESLint + TypeScript check       ──────────────────────
Pre-push: secret scan           Security workflow (weekly)
                                  CodeQL (Python, JS/TS, Actions)
                                  Dependency audit (pip-audit + pnpm audit)
                                  Trivy filesystem scan
                                  SBOM generation
                                Dependency watch (weekly, ADR-331)
                                E2E + a11y matrix: Chromium · Firefox · WebKit (weekly)
```

| Practice                     | Implementation                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Reproducible builds**      | Universal Python lockfiles (linux/amd64, arm64, Windows), hash-verified installs everywhere, a guard failing manifest edits without lock regeneration ([ADR-112](docs/architecture/ADR-112-Python-Dependency-Locking.md))                                                                                                                                                                                                                             |
| **Supply chain**             | Every GitHub Action pinned by commit SHA and every production build input by version and digest, `permissions: contents: read`; a weekly watch of the advisories each dependency publishes, a refresh under a cooling-off period that never moves backwards, Dependabot on the same cooldowns ([ADR-331](docs/architecture/ADR-331-Dependency-Watch-And-A-Refresh-That-Never-Goes-Back.md)); the CI's secret scan before every push; SBOM per release |
| **Shrink-only ratchets**     | Coverage, file size, cyclomatic complexity, MyPy debt, React hooks, accessibility and metric visibility can only improve — a baseline is lowered after the work, never raised to absorb a regression                                                                                                                                                                                                                                                  |
| **Coverage where code runs** | The backend floor holds over the unit and integration suites together, combined strictly, and the lines a change adds are held at the floor in CI ([ADR-113](docs/architecture/ADR-113-Backend-Test-Suite-Rehabilitation.md))                                                                                                                                                                                                                         |
| **Findings register**        | Every audit finding lives in a machine-readable public register checked on every documentation build: a closure or a remediation carries its proof, and a release is refused while a priority finding is overdue ([AUDIT_PROTOCOL](docs/audit/AUDIT_PROTOCOL.md))                                                                                                                                                                                     |
| **Documentation gate**       | Every version, count and threshold a document states is recomputed from the code that owns it and a mismatch fails the build; broken links, stale code paths and unreachable documents too                                                                                                                                                                                                                                                            |
| **Release pipeline**         | A tag builds candidates; a release is promoted only from a qualified, disposable-machine installer run ([ADR-215](docs/architecture/ADR-215-Self-Host-Installer.md)); multi-arch images on ghcr.io                                                                                                                                                                                                                                                    |

> Full details: [CI/CD documentation](docs/technical/CI_CD.md).

### Security

| Reference                                                                              | Concrete measure                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [GDPR / RGPD](https://eur-lex.europa.eu/eli/reg/2016/679)                              | PII filtering, data minimisation, full-account export and account deletion that also removes linked OAuth grants and transparency records ([privacy guide](docs/knowledge/15_privacy.md))                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| [EU AI Act](https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai) | The interface identifies LIA as AI; approval according to each action’s policy and separate records of actions, reads and decisions support transparency and traceability. Applicable duties still depend on the deployment and use case ([traceability boundaries](docs/technical/AI_ACT_TRACEABILITY.md))                                                                                                                                                                                                                                                                                                                                                                       |
| OWASP Top 10                                                                           | XSS, SQL injection and CSRF safeguards; a global Redis-backed rate limit before routes; request bodies bounded before they are read, webhooks included; reset links bound to their account and capped per account, an optional anti-robot check on the password doors ([ADR-363](docs/architecture/ADR-363-Password-Reset-Bounded-Per-Account-And-Bound-To-It.md), [ADR-364](docs/architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md))                                                                                                                                                                                                           |
| Prompt injection                                                                       | External content wrapped in safety markers, trust classified by data type rather than by producing tool, and a provenance that survives history compaction — a summary built from third-party text inherits its banner instead of promoting the claim to system authority                                                                                                                                                                                                                                                                                                                                                                                       |
| SSRF & hostile text                                                                    | Every fetched URL is validated, then fetched on the very address the check resolved, one redirect hop at a time; text flatteners run in linear time on hostile input, held by growth and equivalence tests ([ADR-326](docs/architecture/ADR-326-Linear-Flatteners-And-Pinned-Fetches.md))                                                                                                                                                                                                                                                                                                                                                                       |
| OAuth / PKCE                                                                           | PKCE S256, single-use state and issuer/identity checks; grouped Google/Microsoft consent shares grants only within the verified provider account, and every token renews through one door ([ADR-302](docs/architecture/ADR-302-OAuth-Grant-Par-Compte-Et-Consentement-Groupe.md)); linking a federated identity never changes an account's status ([ADR-002](docs/architecture/ADR-002-BFF-Pattern-Authentication.md))                                                                                                                                                                                                                                          |
| [MCP](https://modelcontextprotocol.io/) / plugins                                      | Model Context Protocol servers and apps, agentskills.io skills and Agent Plugins v1 packages use documented open interfaces, with separately reviewed trust and sandbox boundaries ([MCP](docs/technical/MCP_INTEGRATION.md), [plugins](docs/technical/PLUGINS_INTEGRATION.md))                                                                                                                                                                                                                                                                                                                                                                                 |
| Supply chain                                                                           | Hash-verified universal lockfiles and every build input pinned by digest, pip-audit on the full transitive tree, a weekly watch of each dependency's own advisories and end-of-life dates, a refresh that never moves a version backwards ([ADR-331](docs/architecture/ADR-331-Dependency-Watch-And-A-Refresh-That-Never-Goes-Back.md)), a CycloneDX SBOM per release                                                                                                                                                                                                                                                                                           |
| Untrusted code                                                                         | A page the model writes runs in a sandboxed frame with an opaque origin, under a policy that names no host but the map tile sources the operator allows ([ADR-370](docs/architecture/ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md)). Skill scripts execute in a throwaway container — no Docker socket, no network, read-only filesystem, unprivileged uid, all capabilities dropped — and no sandbox means no execution, never a weaker fallback; a script the assistant writes, or a skill's command that names its hosts, reaches the web only through one egress proxy holding the keys and the allowlist ([ADR-298](docs/architecture/ADR-298-Sandbox-Egress-Toolbox.md)) |

These references describe implemented controls, not a GDPR/AI Act legal opinion, OWASP or ISO certification, or a security-audit score. The [public technical audit](docs/audit/README.md) measures 24 technical-quality areas against an ISO/IEC 25010:2023-inspired grid and explicitly excludes security.

**Reporting a vulnerability** — do not open a GitHub issue. Write to **liamyassistant@gmail.com** with a description, the steps to reproduce and the potential impact; we answer within 48 hours. Policy and supported versions: [SECURITY.md](SECURITY.md).

### Performance

Instrumentation and caching are in place — per-node message windowing, LLM context compaction with a threshold derived from the response model's window, prompt caching shaped for every provider mechanism (breakpoints, explicit markers, implicit prefixes) with a cross-turn cache for ReAct that the exchange rhythm switches on, asymmetric Gemini embeddings, parallel execution of independent domains, persistent HTTP pools — all instrumented in production. The perceived response time is dominated by the LLM call cascade (seconds to tens of seconds depending on the request and the hardware); that is the optimisation programme in progress. The [technical audit](docs/audit/README.md) describes the current performance limits: no sustained load campaign has been executed yet, and the figures will be published when one has.

</details>

---

## Documentation

| Entry point                                   | What it covers                                                                                                                                                                                                             |
| --------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [GETTING_STARTED.md](docs/GETTING_STARTED.md) | Detailed installation guide                                                                                                                                                                                                |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md)       | Complete system architecture                                                                                                                                                                                               |
| [INDEX.md](docs/INDEX.md)                     | The full documentation map                                                                                                                                                                                                 |
| [Living maps](docs/maps/README.md)            | A functional map, a technical map and the illustrated history of every decision — interactive pages on the public site (`/maps`, six languages) and offline French documents, from one set of data checked on every commit |
| [Architecture plan](docs/maps/README.md)      | The whole system on [one interactive page](https://lia.jeyswork.com/architecture-plan.html), in French: the global technical diagram, a sub-architecture per perimeter and inventories read from the code                  |
| [CLAUDE.md](CLAUDE.md)                        | The engineering rulebook the AI works under — its systemic rules, each paid for by a measured defect                                                                                                                       |

<details>
<summary><strong>Technical documentation by domain, guides, runbooks and architecture decisions</strong></summary>

| Domain                 | Documents                                                                                                                                                                                                                                                                            |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Agents & LLM**       | [ARCHITECTURE_LANGRAPH](docs/ARCHITECTURE_LANGRAPH.md) • [PLANNER](docs/technical/PLANNER.md) • [SEMANTIC_ROUTER](docs/technical/SEMANTIC_ROUTER.md) • [LLM_PROVIDERS](docs/technical/LLM_PROVIDERS.md)                                                                              |
| **HITL & registers**   | [HITL](docs/technical/HITL.md) • [AI_ACT_TRACEABILITY](docs/technical/AI_ACT_TRACEABILITY.md) • [PROVENANCE_AND_CAPABILITIES](docs/technical/PROVENANCE_AND_CAPABILITIES.md)                                                                                                         |
| **Voice & meetings**   | [VOICE](docs/technical/VOICE.md) • [VOICE_MODE](docs/technical/VOICE_MODE.md) • [MEETINGS](docs/technical/MEETINGS.md)                                                                                                                                                               |
| **Memory & knowledge** | [LONG_TERM_MEMORY](docs/technical/LONG_TERM_MEMORY.md) • [MEMORY_RESOLUTION](docs/technical/MEMORY_RESOLUTION.md) • [JOURNALS](docs/technical/JOURNALS.md) • [GUIDE_RAG_SPACES](docs/guides/GUIDE_RAG_SPACES.md)                                                                     |
| **Reach**              | [MCP_INTEGRATION](docs/technical/MCP_INTEGRATION.md) • [SKILLS_INTEGRATION](docs/technical/SKILLS_INTEGRATION.md) • [PLUGINS_INTEGRATION](docs/technical/PLUGINS_INTEGRATION.md) • [BROWSER_CONTROL](docs/technical/BROWSER_CONTROL.md) • [SUB_AGENTS](docs/technical/SUB_AGENTS.md) |
| **Initiative**         | [HEARTBEAT_AUTONOME](docs/technical/HEARTBEAT_AUTONOME.md) • [SCHEDULED_ACTIONS](docs/technical/SCHEDULED_ACTIONS.md) • [WORKBOARD](docs/technical/WORKBOARD.md) • [BRIEFING_DOMAIN](docs/technical/BRIEFING_DOMAIN.md)                                                              |
| **Channels & mobile**  | [CHANNELS_INTEGRATION](docs/technical/CHANNELS_INTEGRATION.md) • [GUIDE_TELEGRAM](docs/guides/GUIDE_TELEGRAM_INTEGRATION.md) • [GUIDE_MOBILE_ANDROID](docs/guides/GUIDE_MOBILE_ANDROID.md) • [GUIDE_MOBILE_IOS](docs/guides/GUIDE_MOBILE_IOS.md)                                     |
| **Security**           | [SECURITY](docs/technical/SECURITY.md) • [AUTHENTICATION](docs/technical/AUTHENTICATION.md) • [OAUTH](docs/technical/OAUTH.md) • [RATE_LIMITING](docs/technical/RATE_LIMITING.md)                                                                                                    |
| **Operations**         | [CI_CD](docs/technical/CI_CD.md) • [OBSERVABILITY_AGENTS](docs/technical/OBSERVABILITY_AGENTS.md) • [METRICS_REFERENCE](docs/technical/METRICS_REFERENCE.md) • [ALERTING](docs/technical/ALERTING.md) • [runbooks](docs/runbooks/)                                                   |
| **Costs**              | [LLM_PRICING_MANAGEMENT](docs/technical/LLM_PRICING_MANAGEMENT.md) • [GOOGLE_API_TRACKING](docs/technical/GOOGLE_API_TRACKING.md) • [USAGE_LIMITS](docs/technical/USAGE_LIMITS.md)                                                                                                   |

| Guide                                                       | Description                   |
| ----------------------------------------------------------- | ----------------------------- |
| [GUIDE_DEVELOPPEMENT](docs/guides/GUIDE_DEVELOPPEMENT.md)   | Complete development workflow |
| [GUIDE_AGENT_CREATION](docs/guides/GUIDE_AGENT_CREATION.md) | How to create a new agent     |
| [GUIDE_TOOL_CREATION](docs/guides/GUIDE_TOOL_CREATION.md)   | How to create a new tool      |
| [GUIDE_TESTING](docs/guides/GUIDE_TESTING.md)               | Testing strategy              |
| [GUIDE_DEBUGGING](docs/guides/GUIDE_DEBUGGING.md)           | LangGraph and log debugging   |
| [GUIDE_SELF_HOSTING](docs/guides/GUIDE_SELF_HOSTING.md)     | Production self-hosting       |

### Architecture Decision Records

429 ADR files (ADR-001 through ADR-432 — ADR-008 has no separate file and ADR-349 remains reserved) record every major architectural decision with its context, the alternatives and, increasingly, the production measurement that motivated it. Three to start with, and [the full index](docs/architecture/ADR_INDEX.md):

- [ADR-070: ReAct Execution Mode](docs/architecture/ADR-070-ReAct-Execution-Mode.md) — why two execution modes rather than one
- [ADR-263: Execution Authority Chain and Effect Register](docs/architecture/ADR-263-Execution-Authority-Chain-And-Effect-Register.md) — how every act is claimed, closed and recorded
- [ADR-184: Published Bounds and Non-Prescriptive Verdicts](docs/architecture/ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) — an enforced-but-hidden bound is a trap, not a contract

</details>

---

## Contributing

Contributions are welcome — bug fixes, features, documentation, tests, translations in the six supported languages, performance work. Start with the [Contributing Guide](CONTRIBUTING.md).

<details>
<summary><strong>Contributor setup, checks and commit conventions</strong></summary>

```bash
git clone https://github.com/YOUR-USERNAME/LIA-Assistant.git && cd LIA-Assistant
git checkout -b feature/my-feature
task setup                          # backend + frontend + git hooks
task test:backend:unit:fast         # develop and test
git commit -m "feat(agents): add weather forecast agent"   # Conventional Commits
git push origin feature/my-feature  # then open a PR
```

- **Python**: Black + Ruff + MyPy strict · **TypeScript**: ESLint + Prettier · **Commits**: [Conventional Commits](https://www.conventionalcommits.org/)
- **Before pushing**: `task ci:fast` runs every CI gate that needs no service; `task pre-commit` is what the git hook runs
- **Rules that are not stylistic**: read the _Systemic Rules_ in [CLAUDE.md](CLAUDE.md) — each one closes a bug class measured in production, and a guard enforces most of them

</details>

---

## Support

| Channel                                                                          | Usage                  |
| -------------------------------------------------------------------------------- | ---------------------- |
| [GitHub Issues](https://github.com/jgouviergmail/LIA-Assistant/issues)           | Bugs, feature requests |
| [GitHub Discussions](https://github.com/jgouviergmail/LIA-Assistant/discussions) | Questions, ideas       |
| liamyassistant@gmail.com                                                         | General inquiries      |

Also: the [documentation index](docs/INDEX.md), the [practical guides](docs/guides/) and the [operational runbooks](docs/runbooks/).

---

## License

Copyright (c) 2024-2026 LIA Contributors.

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [LICENSE](LICENSE).

A commercial license is available for organizations that cannot comply with AGPL-3.0 terms: contact liamyassistant@gmail.com.

---

## Acknowledgments

<details>
<summary><strong>The open-source projects LIA builds on</strong></summary>

LIA stands on excellent open source work: [Python](https://www.python.org/), [FastAPI](https://fastapi.tiangolo.com/), [LangGraph](https://github.com/langchain-ai/langgraph) and [LangChain](https://python.langchain.com/), [SQLAlchemy](https://www.sqlalchemy.org/), [Pydantic](https://docs.pydantic.dev/), [Alembic](https://alembic.sqlalchemy.org/), [PostgreSQL](https://www.postgresql.org/) with [pgvector](https://github.com/pgvector/pgvector), [Redis](https://redis.io/), [structlog](https://www.structlog.org/), [Edge TTS](https://github.com/rany2/edge-tts), [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), [Docker](https://www.docker.com/); [Node.js](https://nodejs.org/), [Next.js](https://nextjs.org/), [React](https://react.dev/), [TypeScript](https://www.typescriptlang.org/), [TailwindCSS](https://tailwindcss.com/), [Radix UI](https://www.radix-ui.com/), [TanStack Query](https://tanstack.com/query/), [react-i18next](https://react.i18next.com/); [Prometheus](https://prometheus.io/), [Grafana](https://grafana.com/), [Loki](https://grafana.com/oss/loki/), [Alloy](https://grafana.com/oss/alloy-opentelemetry-collector/), [Tempo](https://grafana.com/oss/tempo/) and [Langfuse](https://langfuse.com/); and the [Model Context Protocol](https://modelcontextprotocol.io/), [agentskills.io](https://agentskills.io/) and [Agent Plugins](https://agent-plugins.org/) open standards.

---

<p align="center">
  <strong>LIA</strong> — Your life. Your AI. Your rules.
</p>

<p align="center">
  Built with ❤️ using Python, FastAPI, LangGraph, Next.js and Node.js
</p>

<p align="center">
  <a href="#lia">Back to top</a>
</p>

</details>
