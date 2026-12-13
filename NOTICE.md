# Third-Party Notices

This file contains attribution notices and license information for third-party
software included in or used by LIA Assistant.

## License

LIA Assistant is dual-licensed:
- **AGPL-3.0-or-later** for open-source use (see [LICENSE](LICENSE))
- **Commercial License** available for proprietary use — contact the maintainer

## Copyleft Dependencies

The following dependencies use copyleft licenses. They are compatible with
AGPL-3.0 for the open-source version. Commercial licensees must comply with
these licenses independently for these specific libraries.

### AGPLv3

| Package | License | Usage | Notes |
|---------|---------|-------|-------|
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | AGPL-3.0 | PDF processing | Commercial license available from [Artifex](https://artifex.com/) |
| [SuperDoc](https://www.superdoc.dev/) | AGPL-3.0 | Word editing interface of Writing (`WRITING_DOCX_ENABLED`) | Its DOCX engine is a separate proprietary component, listed below |

### GPLv3

| Package | License | Usage | Notes |
|---------|---------|-------|-------|
| [edge-tts](https://github.com/rany2/edge-tts) | GPL-3.0 | Text-to-Speech (Edge TTS provider) | Optional — other TTS providers available (OpenAI, Gemini) |
| [caldav](https://github.com/python-caldav/caldav) | GPL-3.0 OR Apache-2.0 (dual) | CalDAV client (Apple Calendar) | Apache-2.0 may be chosen for commercial use |

### LGPLv3

| Package | License | Usage | Notes |
|---------|---------|-------|-------|
| [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) | LGPL-3.0-or-later | Telegram messaging channel | Optional — channels feature is disabled by default |

## Proprietary Components

| Package | License | Usage | Notes |
|---------|---------|-------|-------|
| [@superdoc/docx-engine](https://docs.superdoc.dev/resources/docx-engine-license/) | SuperDoc DOCX Engine License (proprietary) | The DOCX engine behind Writing's Word editing, self-hosted and never modified | Fetched from npm at install time, not part of this repository. Its licence restricts making the engine available to third parties (section 3.1(d)): a public image that ships it needs the vendor's agreement. Leaving `WRITING_DOCX_ENABLED` off keeps text and Markdown writing. |

## Attribution Required

### CC-BY-SA 4.0

| Data | License | Usage | Notes |
|------|---------|-------|-------|
| [DB-IP Lite](https://db-ip.com/) | CC-BY-SA 4.0 | IP geolocation enrichment | Optional — `GEOIP_ENABLED` feature flag, disabled by default. Attribution: "This product includes GeoLite2 data created by DB-IP, available from https://db-ip.com/" |

### ISC

| Package | License | Usage |
|---------|---------|-------|
| [lucide-react](https://github.com/lucide-icons/lucide) | ISC | Icon library (frontend); a vendored subset of its geometry, notice included, draws the pictograms of generated presentations (`apps/api/src/domains/document_generation/lucide_icons.json`) |

## Third-Party Trademarks

The icons of the known MCP servers (`apps/web/public/mcp-icons/`) are the logos and
favicons their vendors publish on their own websites (Airtable, Asana, Calendly, Canva,
ClickUp, Dropbox, GitHub, Hugging Face, IGN, Linear, Microsoft, Notion, Stripe, Todoist,
trivago, Wolfram and the other services listed in
`apps/api/src/infrastructure/mcp/known_servers.py`). They remain the trademarks of their
respective owners, are not covered by this project's license, and are shown only to
identify each service in the list a person adds a server from; no endorsement is implied.

The marks of OpenClaw, Hermes Agent (Nous Research) and Muse (Meta) in
`apps/web/public/comparison-icons/` are the icons their publishers serve on their own
websites (openclaw.ai, hermes-agent.nousresearch.com, muse.ai), read on 2026-11-15; the
Hermes Agent logo is downscaled to 128 px and re-encoded as a lossless palette PNG, the two
others are unchanged. They remain the trademarks of their respective owners, are not
covered by this project's license, and are shown only to identify each product in the home
page comparison; no endorsement or affiliation is implied.

The marks of OpenAI dots and Claude Duet in the same directory were read on 2026-12-13:
`claude-duet.svg` is the app icon Anthropic serves for Claude Duet
(claude.com/static/duet/app-icon.svg), unchanged; dots has no icon of its own, so
`openai-dots.svg` is the favicon openai.com serves, with its dark-scheme rule removed so it
draws as published for a light ground. They remain the trademarks of OpenAI and Anthropic,
are not covered by this project's license, and are shown only to identify each product in
the home page comparison; no endorsement or affiliation is implied.

The logos of the services in the home page's integrations chapter
(`apps/web/public/integrations/v1/`: Google's, Microsoft's and Apple's services, Philips Hue,
Telegram, ntfy, Perplexity, Brave Search, Wikipedia, ElevenLabs, Fish Audio, the AI
providers, Composio and the applications reached through it, such as Slack, Jira, HubSpot,
Salesforce, Shopify, Figma or YouTube) were copied on 2026-12-13 from Composio's logo service
or from each vendor's own website; `manifest.json` in that directory records each file's
source, size and SHA-256, and the one change made (an empty `<script>` element removed from
the Google Maps mark). They remain the trademarks of their respective owners, are not covered
by this project's license, and are shown, unaltered on a white chip, only to identify the
services LIA can work with; no endorsement, partnership or affiliation is implied.

The Instagram glyph of the home page's follow badge (`apps/web/src/components/icons/InstagramIcon.tsx`)
is the path Simple Icons publishes for Instagram (simple-icons 13.21.0, CC0-1.0), read on
2026-12-13, drawn in the text colour; the README's badge draws the same mark through
shields.io. The mark remains Instagram's, is not covered by this project's license, and
links only to LIA's own account; no endorsement or affiliation is implied.

The TMDB logo (`apps/web/public/media/tmdb-logo.svg`) is the « alt short » mark The Movie
Database publishes for its attribution (themoviedb.org/about/logos-attribution), read on
2026-11-27 and unchanged (its SHA-256 is the one its address carries). The Media section
shows it, smaller than LIA's own marks, beside the notice its API terms require (section 3,
Attribution) wherever films, posters and their facts come from TMDB. It remains TMDB's
trademark, is not covered by this project's license, and its use implies no endorsement,
certification or approval by TMDB.

## Permissive Dependencies

The notebook's [FSRS scheduler](apps/api/src/domains/language_learning/fsrs.py)
is adapted from [py-fsrs](https://github.com/open-spaced-repetition/py-fsrs),
Copyright (c) 2022 Open Spaced Repetition. Its
[MIT license notice](apps/api/src/domains/language_learning/FSRS_LICENSE.txt)
ships beside the implementation. LIA omits random scheduling fuzz; the retained
equations and default parameters remain subject to that notice.

All other dependencies use permissive licenses (MIT, Apache-2.0, BSD) that are
fully compatible with both AGPL-3.0 and commercial licensing. Key frameworks:

- **FastAPI** (MIT) — Backend web framework
- **SQLAlchemy** (MIT) — Database ORM
- **LangChain / LangGraph** (MIT) — LLM orchestration
- **Next.js / React** (MIT) — Frontend framework
- **TailwindCSS** (MIT) — CSS framework
- **Firebase Admin** (Apache-2.0) — Push notifications
- **OpenTelemetry** (Apache-2.0) — Observability
- **Pydantic** (MIT) — Data validation
- **Redis** (MIT) — Caching and sessions

For the complete list of dependencies, see:
- Backend: `apps/api/pyproject.toml`
- Frontend: `apps/web/package.json`
