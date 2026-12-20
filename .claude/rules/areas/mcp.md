---
paths:
  - "apps/api/src/infrastructure/mcp/**"
  - "apps/api/src/domains/user_mcp/**"
---

# Personal MCP servers

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **When LIA asks before an MCP tool** (ADR-368): tool → server → account → instance (`infrastructure/mcp/confirmation.py`); a dedicated agent is asked once before its task (`task_requires_confirmation`); the synthesis is computed (`domains/user_mcp/behavior.py`); the chat only tightens.
- **Personal MCP catalogue** (ADR-366): a snapshot (`mcp/catalogue_snapshot`), served while it is revalidated and verified at use. The progressive dashboard is one act across requests (ADR-271 amendment 2026-10-28, `docs/technical/BRIEFING_DOMAIN.md`).
- **A personal MCP server may be managed by a platform** (ADR-413): declared once in `user_mcp/platforms.PLATFORMS` (boot-complete), its key read through one door (30 s hold), its answers' envelope declared and opened by the adapter (`result_envelope`), what describes them read through `declared_output_schema`; an unusable platform leaves its servers inert, never deleted; the assistant reaches Composio through `infrastructure/mcp/composio_contract` alone, and no vendor link enters the thread.
- **An MCP authorization server that answers on another host** (ADR-224 amendment 2026-11-18): every OAuth request goes through ONE door (`infrastructure/mcp/oauth_transport`): a redirect is followed one checked hop at a time, a body only on 307/308, the crossed host said on the server's card; the authorize door answers a code (`user_mcp/authorization_errors`), never the 502 or 504 a proxy on the path replaces.
