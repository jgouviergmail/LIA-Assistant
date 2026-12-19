---
paths:
  - "apps/api/src/domains/{feature_switches,feed,auth,external_access,workbench,tool_assists,vault}/**"
  - "apps/api/src/domains/connectors/{keyless,instance_search}.py"
  - "apps/api/src/domains/agents/authority/external_keys.py"
  - "apps/api/src/domains/agents/tools/browser_sign_in.py"
  - "apps/api/src/infrastructure/database/worker_liveness.py"
  - "apps/api/src/serve.py"
  - "apps/web/src/lib/feed/**"
  - "apps/web/src/hooks/useFeed*.ts"
  - "apps/web/src/components/feed/**"
---

# Platform, connectors, accounts and devices

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **The person's vault** (ADR-419): ONE door (`vault/service.py`), ONE cipher (`vault/crypto.py`: AES-GCM bound to account, login and field, key from `FERNET_KEY`, versioned); a password or authenticator key is written, never read back, the password sealed as typed (no model-wide `str_strip_whitespace` near a `SecretStr`); a site is an https host (`vault/sites.py`). The SERVER signs in, on that exact site, after a card or a grant (`tools/browser_sign_in`), never a model; a code goes only into a field DECLARED `one-time-code`.
- **One switch per capability** (ADR-280): `PlatformCapability` is partitioned against a list a person maintains, each spec checked. A switch removes the CAPABILITY, never the RECORD: the guard sits on the router where the router is the ability, at the ACT where it is a background act, read through `is_capability_enabled` AT CALL TIME. A map node says what it counts. `enforced_on_routes` and the service gate are separate fields.
- **Worker anatomy** (ADR-283): the supervisor imports nothing from `src` (`python -m src.serve`, AST guard); every worker publishes what it holds (`lia_worker_memory_bytes{kind}`, alert `ApiWorkerMemoryHigh`); see Size & structure.
- **A death is never inferred from a timeout** (ADR-378): it is ATTESTED by PostgreSQL — each worker boot holds a session lock for its life (`database/worker_liveness.py`, only `pg_try_` acquisitions), every durable claim records whether the server saw its boot holding it, and whoever next needs a claim frees it once ONE door (`dead_boots`: never its own boot, its own lock attested and settled) reads its boot gone (amendment 2026-12-04, `test_orphan_work_guard.py`). Anything unattested waits for an operator (`docs/runbooks/CONVERSATION_EXECUTION_RECOVERY.md`); no sweep takes it over on age.
- **The feed** (ADR-422, `docs/technical/FEED.md`): an update (the interval, or the button) reads the providers and registers new OCCURRENCE keys in `feed_entries`, dated by their addition; a display reads LIA's records again and shows what is registered and not removed: nothing copied, no model. One kind, one module of `feed/sources/registry` (boot-complete). The page opens on the feed its last read left in the browser (`lib/feed/kept.ts`, amendment 2026-12-19): an act on a card writes what the server confirmed into it, and it leaves with the session (`purgeOwnedClientStorage`).
- **Keyless connectors belong to the instance** (ADR-307): ONE predicate (`connectors/keyless.py`), no per-account row, what `ConnectorService.is_connector_active` answers; Google Weather is the DEFAULT, the person's own provider wins (`provider_resolver._instance_default`); `APIKeyActivationRequest` refuses a keyless type; a withheld one answers `CONFIGURATION_ERROR`.
- **The instance searches the web for whoever has no key** (ADR-382, `docs/technical/WEB_SEARCH.md`): the person's Brave key wins; a surface that searches the web asks the instance's SearXNG through ONE door (`connectors/instance_search`), whose failure RAISES; `SearXNGClient` is no API-key client (never a sandbox credential host).
- **The person's own devices speak in plain text** (ADR-420, `docs/technical/EXTERNAL_ACCESS.md`): a key's message runs as the person's turn (`external_access/turns.py`), its status derived from the records in a closed vocabulary, never an engine's error name; a `full` key answers a dispensable draft before its card for its own turns, for the acts `authority/external_keys.py` names (every `Act` classified, import-asserted), filed `external_key_authorization`, never a grant; a device's words never waive a card.
- **A device's voice has a key of its own** (ADR-424, `docs/technical/EXTERNAL_ACCESS.md` § Audio Direct): an `audio_direct_key` opens the Live door (`/assistant/live`) alone, each door reading the other kind as an unknown key; ONE predicate offers it (`external_access/audio_availability`); the session is LIA's own Live direct session, on the account's Live choice over a wire the device declares (`LiveProvider.wires`), driven by its key alone (`LiveService.require_key_session`).
- **Password reset** (ADR-363): ONE decision (`auth/password_reset_policy.decide_reset`) at the request AND at the use; one budget per account; a link is bound to the stored hash, so a changed password retires it; a rate-limit `key_prefix` carries no address or id. Administrator's way back: `python -m scripts.data.set_password`.
- **Turnstile** (ADR-364): `auth/turnstile_gate.py` guards the password doors after the per-IP limiter; with no usable answer from Cloudflare only the SIGN-IN proceeds, judged by the server's own view; off until the operator's widget.
- **The person's own hands** (ADR-369, `docs/technical/WORKBENCH.md`): « Tools » acts with no model and no register row (`NOT_A_CAPABILITY_READ`); one door, one refusal seam, a provider descriptor; what a client gains reaches the assistant's tools in the same lot.
- **What a click asks of LIA there** (ADR-372, `docs/technical/TOOL_ASSISTS.md`): `domains/tool_assists/`, one door (`run_assist`), a proposal and never a provider write; no control added to a screen with no room for one; a value citing a source is checked against it.
