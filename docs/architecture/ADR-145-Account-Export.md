# ADR-145: Full-Account Export — GDPR Portability (D3)

**Status**: ✅ IMPLEMENTED (2026-07-23)
**Date**: 2026-07-23
**Deciders**: jgouvier + Claude (security program, arbitrations A5/A6 decided 2026-07-23)
**Technical Story**: `docs/superpowers/specs/2026-07-23-security-account-program.md` — no account export existed (only consumption CSVs); the ADR-067 purge map (extended by Lot 0's total classification) is the data inventory.

---

## Decision

- **Durable jobs, not one-shot scheduling (A6)** — `account_export_jobs` table consumed by an interval executor (60 s, leader-elected, flag `ACCOUNT_EXPORT_ENABLED`) with `FOR UPDATE SKIP LOCKED` + atomic status transitions; one build at a time (RPi-class), one non-terminal job per user (partial unique index); RUNNING rows older than 30 min are failed `crashed` (restart-safe); the same tick sweeps expired archives (24 h retention, file deleted + row EXPIRED).
- **Metadata-driven builder — exclusions by construction** — the exportable set derives from `user_data_map.ExportPolicy.FULL`; EXCLUDED tables (connectors, MCP servers, FCM tokens, hm_ hashes, WebAuthn material, TOTP secrets, backup codes) can never reach an archive, asserted by `test_export_completeness.py` (every FULL table must be scopeable: owner column, override, or parent route — a new table fails CI until classified AND scopeable). Redaction (`return_webhook_encrypted`) and **decryption** (`callee_phone` via Fernet — portability means readable data, best-effort `[undecryptable]` fallback) are explicit, column-verified specs.
- **Archive** (amended 2026-12-16, below) — `profile.json` (users columns minus SCRUBBED), `data/{table}.json` per table (stable schemas), `readable/{conversations,journal,memories}.md` (dual-format promise), `files/attachments` + `files/rag_documents` copied `ZIP_STORED` (A5 — derived chunks/vectors excluded); built via `asyncio.to_thread` into a temp file, size-capped (2 GiB, `export_too_large`), atomic rename into `{exports_storage_path}/{user_id}/{job_id}.zip`.
- **API** — request (**step-up required** — the archive holds decrypted personal data; 400 when one is active), latest-status, authenticated ownership-scoped download (404 on unknown/not-done/expired; `download_count` audit counter, never content in logs). FCM "your export is ready" push, localized ×6.
- **Lifecycle closure** — `account_export_jobs` classified USER_PURGED/EXCLUDED + purge entry; archives live under the user's exports dir (purged with the account's file cleanup).

## Deferred (tracked)

- **The builder materializes every table in memory before writing.** Fine for typical accounts; a years-long `conversation_messages` history could pressure RAM on RPi-class hardware (the 2 GiB cap is only measured AFTER the build). The follow-up is batched/keyset iteration streaming rows straight into the ZIP — naturally the same work as period scoping below.
- **Scope selection is NOT implemented.** The `account_export_jobs.scope` JSONB column is reserved (shape documented in its comment) but always NULL: the request endpoint takes no scope payload, the builder always exports the full account, and the frontend offers no pickers. An `export_too_large` failure currently has no self-service mitigation (copy says "contact support or reduce stored files"). Wiring scope (per-domain subset + `created_at` period for conversations) is the follow-up that also becomes the `export_too_large` escape hatch.

## Consequences

- Migration `b9d5f7a32c84`; `AccountExportSettings` config module in the Settings MRO; `.env` section [91].
- Frontend `AccountExportSettings` in the Security group (step-up guarded request, status badge, download link, self-hides on 404 when the flag is off).
- Rejected: per-domain hand-written exporters (the generic metadata-driven fetch + the completeness guard beats 25 bespoke functions and cannot drift); APScheduler `run_date` one-shots (lost on restart — the exact "features die invisibly" class).

## Amendment 2026-12-16 — the person's own data leaves readable, every per-account root is decided

Owner's request (2026-12-16): « dashboard/settings?section=security-export est il bien à jour avec toutes les nouvelles données personnelles ? si ce n'est pas le cas il faudra prévoir d'y ajouter les gardes nécessaires », then « oui corriger les trous et faire les gardes ».

The table classification held (every table decided, 130 exported). An audit measured four holes it could not see:

1. The SMS command address (`sms_sending_settings.destination_encrypted`, and the one being proved) left every archive as ciphertext since v6.0.0, and the digest of the code e-mailed to prove a new one was not withheld.
2. `profile.json` carried the users row minus `SCRUBBED`: being erased with the account was read as being withheld from it. The phone number and its verification, the home, the last known position and its instant, the profile picture, the sign-in identity and the four columns of the journal portrait never reached the person's archive, and the builder's docstring had promised the locations decrypted since this ADR.
3. The archive copied two storage roots written by hand: the meetings' kept recordings and the skills the person wrote never left.
4. The FAQ and this ADR described the archive without these holes.

Decision:

- **A users column's place in the archive is decided apart from its erasure** (`users/user_column_export.py`): every column the deletion scrubs, and every column whose name says it is sealed or secret, declares `AS_STORED`, `OPENED` (decrypted by its own domain's reader, `account_export/profile.py`) or `WITHHELD` (the password hash and the ingestion key alone). A value that no longer opens leaves as `[undecryptable]`, never failing the archive.
- **A sealed value leaves opened or withheld, never as ciphertext**: every `…encrypted…` or `…_sealed` column of an exported table is declared in the builder, and every `encrypt_data(...)` visibly bound to a name binds it to a name that says so, or the binding is declared with where it lands (an AST guard; a value returned by a helper or kept in a local variable escapes it, and the name guard is the net there).
- **Every per-account root of `core/storage_roots.py` is carried or withheld with its reason** (`account_export/file_roots.py`, read by `archive_stream.FileSelection`): attachments and knowledge originals whole; a meeting's kept recording (a ready meeting until its keep date, a failed one until deleted, since a retry needs it) and the skills the person wrote (provenance `authored`) chosen by their rows; third-party plugin packages and the archives themselves withheld. A carried recording does not shorten the archive (owner decision 2026-12-16): it is the copy the person asked for, private, held for the archive's own download window and purged with the account, as attachments with a deadline already were. Tying the archive to the first recording's keep date (first built that way) let a retention of an hour or two expire the WHOLE archive within minutes. Focus and Theatre content keep shortening it: their deadline is the operator's retention, not the person's.
- **A chosen entry never leads out of the account's tree**: no link, no `..`, no absolute path, each file once; one the archive does not hold is named in its folder's `_missing.txt` (ADR-395's convention). A file deleted between the walk and its read (the meetings' reaper, the person) is no failure of the archive: a chosen one is named there, a whole tree goes on without it.
- **Account data outside what the archive reads states why the archive carries none of it** (`account_export/other_stores.py`): every Redis family of what LIA learned about the person (`USER_LEARNING`, family by family), every other Redis scope (by what it is) and LangGraph's own tables. Each is today an index, a copy or bookkeeping of what the archive already carries (the habits ledger is rebuilt from the exported `product_outcomes`, the presence hours are the exported `user_activity_days`); a family that one day holds the only copy of something about the person is carried through a reader of its own instead.
- **The users guard keeps two rules apart**: a name that says sealed (`…encrypted…`, `…_sealed`) never leaves as stored; a name that only sounds secret (`hashed`, `password`, `secret`) is decided explicitly, so an instant such as a `password_changed_at` may leave as stored once someone said why.

Guards: `test_user_column_export_guard.py`, `test_profile_export.py`, `test_export_sealed_columns.py`, `test_file_roots.py`, `test_other_stores.py` and `test_archive_stream.py` (unit), and `tests/integration/domains/account_export/test_account_export_personal_data.py` on PostgreSQL, whose oracle is that nothing the person receives is a Fernet token.

Rejected: copying every per-account root whole (the meetings tree holds the segments of recordings in flight, the skills tree third-party skills and kept previous versions); one class answering both erasure and export (that conflation was the defect).
