# ADR-395: Storage roots are declared, mounted, or the boot refuses

**Date:** 2026-11-19  
**Status:** Accepted. Implemented; proven by unit, guard and PostgreSQL integration tests,
by the hermetic deploy suite, and against the production mount table measured the same day.

## Context

On 2026-11-19 a person attached a document of one of their knowledge spaces to a message
from the composer's « + » and was told it « could not be attached ». The copy endpoint
(`POST /attachments/from-knowledge-document`, [ADR-295](ADR-295-Knowledge-Documents-As-Message-Attachments.md))
answered 404 « document not found » five times in a row. The document's row was sound —
`ready`, a PDF, the person's own, in the person's own space. Its file was nowhere.

`docker-compose.prod.yml` mounted a named volume for the attachments, the meetings, the
user skills and the tool cache, and **none** for `/app/data/rag_uploads`, where
`RAG_SPACES_STORAGE_PATH` points. Every original of every knowledge-space document lived
in the API container's writable layer and was destroyed by each `up --force-recreate` —
four times that day alone. No commit had ever declared that volume. Measured the same day,
read-only:

- **2 635 documents** of 19 personal spaces had lost their original: 47 uploads, 13 Drive
  files, 2 563 mail threads, 9 meeting transcripts, 3 kept answers;
- the search kept answering, because the passages and their vectors are in PostgreSQL —
  which is why nothing looked broken until a file was needed: the copy into a message, the
  download, the account export, a re-extraction;
- `/app/data/plugins/users` and `/app/data/exports` had the same hole (no plugin installed
  yet; an account archive promised for 24 hours died at the next deployment);
- the guided installer layers on the same `docker-compose.prod.yml`, so every self-hosted
  instance lost these files at each update;
- the development stack bind-mounts all of `apps/api` on `/app`: the directory persisted
  there, and the defect was invisible to everyone working locally.

Two neighbouring defects surfaced with it. The account deletion purged five storage trees
from a hand-written list and forgot the account exports — whose rows cascade with the
account while the expiry sweep reads rows only, so a deleted account's complete archive
stayed on disk. And the public demonstrator, whose root filesystem is read-only by design,
offered document generation and the account export with nowhere writable to put their files.

The existing guard on volumes (`test_volume_mount_ownership_guard.py`) checked that a
**declared** volume is created and owned by the image. Nothing checked that a directory the
application writes **has** one.

## Decision

### 1. One declaration of every storage root

`apps/api/src/core/storage_roots.py` declares every directory a setting points the
application at, and what it owes its content:

| Durability | Meaning | Roots |
|---|---|---|
| `DURABLE` | must survive the replacement of the container | attachments, knowledge-space originals, meetings audio, user skills, plugins, account exports, the tool-embeddings cache |
| `EPHEMERAL` | may vanish with the container, for a stated reason | the radio's live session audio |
| `SHIPPED` | read-only content delivered with the release | the system skills |

Each entry states why, and whether it holds one tree per account (`PER_ACCOUNT`). A
relative value lies under the application root (`/app`, the dev bind mount, pytest's root),
never under the working directory.

### 2. A guard discovers the roots by their value and holds the deployments to them

`tests/unit/test_storage_roots_mounted_guard.py` finds every setting whose **default**
points under the application's `data/` directory — by value, never by name — and refuses
one the registry does not declare. Every durable root must be covered by a mount of the
API service in `docker-compose.dev.yml`, `docker-compose.prod.yml` and
`docker-compose.demo-instance.yml` (a named volume, a bind, a parent mount, or on the
demonstrator a tmpfs). Run against the compose files of before this decision, it names
exactly the production regression and the demonstrator's unwritable roots.

Production gains `rag_uploads_data`, `plugins_data` and `exports_data`, created and owned
by `Dockerfile.prod` (the ownership guard now reads a `mkdir` continued over several lines).
The demonstrator gains one bounded tmpfs on `/app/data` (`size=256m`, uid 1000): like its
database, its files are born and die with the instance, and the tmpfs enters its memory
budget (`test_demo_instance_worker_budget.py`).

### 3. The boot refuses a durable root left on the container's own filesystem

The static guard cannot see an operator's own compose, a moved `*_STORAGE_PATH` or an
orchestrator without a volume. The running process can: `infrastructure/startup/storage.py`
reads `/proc/self/mountinfo` and, inside a container (a runtime marker, or an `overlay`
root as under containerd), refuses to start — `StartupCompletenessError`, naming each
variable and path — when a durable root is held by `/`. On a writable layer its files would
be lost at the next replacement; on a read-only root nothing could be written. A host
install, or a system without a mount table, is not judged. Measured in production: the
mounted roots are held by their `ext4` volumes, the unmounted ones by the `overlay` root —
the signal is unambiguous.

### 4. The account deletion purges every per-account root the registry declares

`domains/users/account_files.purge_account_files` replaces the hand-written list: a root
declared `PER_ACCOUNT` is purged, under the count it declares (`export_files` joins the
five existing ones in the audit log). A new root cannot be forgotten.

### 5. The deployment that adds a volume carries what the old container held

The first deployment with the new volumes recreates the container once more. In the owner's
production deployment, `scripts/deploy/lib/deploy_volume_carry.sh` asks the **new** image for
its durable roots (`python -m scripts.storage_roots`). Before the directory switch, it stops
the old API with Compose's graceful shutdown, verifies that it stopped, then copies each
nonempty root held in the container's own filesystem. A one-shot container restores the
archives into the new volumes as the API's own user **before `up` starts the application**.
This includes shutdown's final writes and prevents the new API from observing empty volumes
or writing files that restoration would overwrite. An unreadable container inventory or
several API containers is a refusal, never an empty instance or an implicit merge.

The archives wait outside the deployed tree, mode 700. An incomplete restoration keeps the
API stopped and every archive available; a retry reimports the batch into the quiescent
destination. Only after every import succeeds is the manifest atomically renamed to mark
completion, before deleting any archive. An interruption during cleanup resumes cleanup
alone. A capture refuses to replace an unrestored batch. Failures after shutdown require
recovery before the API is restarted; the old container is retained until `up` recreates it.
On later deployments all roots are mounts and nothing moves. The self-host bundle ships
the same library, and its manual upgrade procedure uses both entry points before startup.

### 6. A document whose original is gone is said so, through one door

The rows, their passages and the search outlive a lost original; each reader used to tell
its absence its own way — « not found » for a row that exists (the copy into a message, the
application download), a silent omission (the account export), a 404 code on one download
route only. `rag_spaces/document_access.py` is now the one place that answers whether an
original is stored (`original_presence`, one worker thread for a page) and the one refusal
when it is not (`raise_document_file_missing`: 404, `{"code": "document_file_missing"}`, the
code the space download already used). A refused path — a link, a name escaping its space —
stays « not found », never described.

- The composer's catalogue (`AttachableDocument.original_available`), the assistant's
  space reader (the same catalogue, and `documents_page`) and the space screen
  (`RAGDocumentResponse.original_available`, `None` when a read did not look) carry the fact.
  The picker shows such a document with its reason and no checkbox to tick; the space screen
  badges it « Original lost », explains the remedy and offers no download that could only
  fail; a document erased between the list and the click is told by its own words.
- The account export names, in `files/rag_documents/_missing.txt` (the space archive's
  convention), every listed document whose original it could not hold.
- Each row says how its own original comes back (`ORIGINAL_RECOVERY_KEYS`, web): only an
  upload is added again by its owner; a synced copy or a rendering comes back through the
  administrator's restoration — never « upload it again » for a copy a source manages, which
  would duplicate it, nor « synchronise it », which would not reach an old Gmail thread.

### 7. What a source or a record keeps comes back; nothing a lost original holds is purged

Most lost originals are COPIES: of a Drive file, of a Gmail thread, of minutes or a kept
answer LIA keeps. `rag_spaces/original_restoration.py` declares, for every source type,
where the original comes from again — `REFETCH` (drive, mail), `REPROJECT` (meeting,
bookmark), `PERSON_ONLY` (upload) — and the boot refuses a source type the table does not
answer.

- **A lost original of an unchanged copy comes back in place.** The freshness rule Drive and
  Gmail share (`drive_ingest.is_current`) compares the stamps alone; whether the original is
  still stored is the other half. A current document whose original is gone gets its file
  back through `restore_in_place`: complete bytes under a fresh opaque filename are
  published on the same row, its passages untouched, nothing
  embedded again, no moment when the document is not there — every pass that meets it does
  so, and the Drive preflight counts it as modified (its file is written). A copy that
  changed is rendered anew, and its old document is retired only once the new one exists:
  retiring first, as the code did, left a changed item with NO document when the creation
  failed — its passages, still searched, gone with it.
- **A synced copy is asked again of its source, by the id its document stored** — never by a
  full synchronisation, which reads a bounded page of the source: a label sync lists its
  newest `RAG_MAIL_MAX_THREADS_PER_SYNC` threads from the first page every time, a Drive walk
  stops at `RAG_DRIVE_MAX_FILES_PER_SYNC` files; the measured label held 2 563 threads. `mail_sync.restore_threads` reads each lost thread through the revisit the
  incremental pass uses (`revisit_threads`); `drive_push.restore_files` asks the drive for
  each lost file (`get_file_metadata`) and applies it as a push window applies a change. A
  thread that left the label, a file deleted (404) or trashed, is removed as a full sync
  would remove it. Both run under the lease of the source's « Synchronise » button, renew it
  before every provider call (its transaction ended, ADR-304), let one unreadable item never
  stop the pass, and release the source with its count read from the database — the history
  anchor and the Drive routing set untouched.
- **A rendering goes back to the domain owning its record.** `meetings` and `bookmarks`
  import `rag_spaces`, so they INSTALL their reprojector at composition
  (`startup/registries._install_original_reprojectors`, the `portrait_sources` seam): the
  minutes stage a new rendering beside their current projection (`index_minutes`) and
  publish only after indexing succeeds. An immutable kept answer rebuilds its original
  through `restore_in_place`, preserving its document, passages and bookmark link without
  another embedding call. A new kept-answer projection and its bookmark reference share
  one commit; a lost commit acknowledgement cannot compensate by deleting a published row.
- **The operator's two doors.** `GET /rag-spaces/admin/originals` scans the personal
  documents (a page per short session, the files judged off the event loop, system spaces
  excluded) and counts them by source and way back; `POST /rag-spaces/admin/originals/restore`
  asks each source once for every lost original it holds — after the checks of its button,
  and only for an account that can still act and a drive or Gmail connector still connected,
  so a source never turns to an error nobody asked for — and re-projects each rendering,
  under the reaper's concurrency bound, in the background (each way back a factory started
  once the bound admits it: a cancelled run leaves no coroutine behind).
  One restoration runs at a time across workers: one owned task takes an owner-token claim
  and renews it during both the initial survey and the restoration (bounded at six hours).
  A cancelled survey is cancelled and joined before its request returns. A second start answers 409
  `originals_restoration_running`, a cache that cannot arbitrate 503. Only a copy that
  changed, or minutes projected again, is embedded — through the ordinary pipeline,
  counted to the account owning it. The RAG admin console shows the survey on demand and
  asks for confirmation before restoring.
- **A lost claim stops its old work.** The shared Redis keeper refuses an absent or
  different token, a renewal timeout, and a cache error; it never reacquires for the
  old operation. A missing key is not evidence that no successor ran. Restoration
  stops and reports loss; it does not repeat provider calls under a new claim.
- **A changed source keeps its last usable copy until indexing succeeds.** Drive and mail
  stage the new bytes under a unique filename. The document keeps its identity, old file,
  metadata and searchable passages while extraction and embedding run. A unique revision
  claim is renewed on short independent SQL sessions; expiry, takeover, deletion or a
  changed destination refuses publication. The new metadata and chunks are committed
  together with the old file's durable retirement. An uncertain acknowledgement preserves
  both files on the request path; maintenance can later remove the exact retired file
  from the committed journal. The source's durable job owns retry
  after interruption; native jobs still require fresh consent. A failed refresh marks the
  source incomplete even when its retained documents remain ready and searchable.
- **Every document job publishes under its current owner.** Background uploads and
  reindexing use the same live document fence as native work. Discovery by the reaper
  grants no authority: its atomic update rechecks expiry, the pending grace window
  and the source lease before requeueing. It snapshots arguments while retaining the
  row lock. A heartbeat cannot revive an expired claim; a late failure cannot release
  a successor. The unused unconditional completion door was removed: the chunk and
  metadata transaction remains the sole successful publication.
- **A reindex never sacrifices a document whose original is gone.** Under a same-dimension
  model change, a document without its file is re-embedded from its stored passages
  (`RAGChunkRepository.passages_of`, its own generation, in reading order): the search keeps
  it. A dimension change purges every chunk first, so it is refused before anything moves —
  409 `{"code": "reindex_originals_missing", "count": N}` — while one ready document has
  lost its original; the console says how many and points to the restoration.

### 8. A local file effect has a durable owner and an explicit end

`rag_file_intents` records a candidate before bytes are written. Its unique path, worker
boot and owner token survive a killed process. A completed candidate is consumed in the
same transaction that publishes its document; deleting or replacing a document records
the old file's retirement in that transaction. Uploads, synced and managed projections,
restoration and moves use this journal. No directory scan guesses which files are orphans.

A revision claim names both its candidate and its launcher. After its work has
joined, an old launcher can retire its unused candidate while a successor owns
another one; it must retain bytes a successor still uses. Older or unknown claim
formats remain conservative. Ordinary claim, recovery and reindex requeue also
respect a live revision lease, even while its document keeps a serving status.

The maintenance tick claims retired entries with `FOR UPDATE SKIP LOCKED`, commits the
unique removal owner before disk I/O, and settles only that owner from the actual result.
File identity prevents deleting a different file that reused the path. A failed removal
remains retryable, and cancellation joins the owned worker and its settlement. Cleanup
remains available when new RAG use is disabled. The migration refuses downgrade while
unfinished file effects remain.

A space deletion records its tree in the same transaction as the SQL cascade. Reservations
and tree retirement share a per-space advisory lock; a retired tree refuses new writers
and waits for its existing writers/removers to close. Account and space directory links
are refused by the same exact-ownership path function used for document reads and writes.
The uncalled generic storage-path fallback was removed so it cannot offer weaker checks.

An interrupted writer or remover is never taken over on elapsed time. After proving the
exact boot and all its children stopped, an operator uses
`python -m scripts.data.recover_file_writes inspect --worker <boot-uuid>`, then
`retire --worker <boot-uuid> --confirm-worker-stopped <boot-uuid>`. Retirement changes SQL
ownership only; it performs no disk effect or provider replay. The maintenance worker
then handles unpublished bytes. This forward protocol does not recover historical files
that were written without a journal entry. A claim the server attested at its creation is
retired by the same transition, without an operator, once its boot's PostgreSQL session is
gone: by the account's erasure, or by the RAG cleanup that waits for it (ADR-378 amendment
2026-12-04).

## Consequences

- A directory the application writes cannot be added without a decision about its
  lifetime, and a durable one cannot ship without its mount — in the repository (guard) or
  anywhere else (boot refusal).
- What a source or a record keeps can come back by one restoration: in the measured
  production, every lost original but the 47 uploads (Drive, Gmail, minutes, kept answers),
  provided its folder or label is still linked — an unlinked copy has no source left and the
  survey counts it with the uploads. Those come back only from the person; their documents
  remain searchable and are marked as such everywhere they are listed.
- Restoring reads only the lost items of each source, never the whole source. An unchanged
  copy costs a provider read and a file write; an immutable kept answer costs a local write;
  a copy that changed, or minutes projected
  again, is embedded at its owning account's cost, as the person's own « Synchronise » click
  would.
- The new volumes, like `attachments_data` and `skills_data`, are not in the database
  backup ([ADR-109](ADR-109-PostgreSQL-Backup-Strategy.md), phase 2).
- The demonstrator's generated documents and account exports become writable; they live in
  memory, bounded, and disappear with the instance.

## References

- `apps/api/src/core/storage_roots.py`, `apps/api/src/infrastructure/startup/storage.py`
- `apps/api/tests/unit/test_storage_roots_mounted_guard.py`,
  `apps/api/tests/unit/infrastructure/startup/test_storage_persistence.py`
- `scripts/deploy/lib/deploy_volume_carry.sh`, `apps/api/scripts/storage_roots.py`
- `apps/api/src/domains/rag_spaces/original_restoration.py`, `originals_router.py`,
  `mail_sync.restore_threads`, `drive_push.restore_files`, `meetings/original_restorer.py`,
  `bookmarks/original_restorer.py`; the reindex refusal in `rag_spaces/reindex.py`, the
  passages in `rag_spaces/processing.py`
- `apps/web/src/components/settings/AdminLostOriginalsPanel.tsx`,
  `apps/web/src/lib/rag-spaces/source-types.ts`
- [GUIDE_SELF_HOSTING.md — Upgrading](../guides/GUIDE_SELF_HOSTING.md#upgrading-to-a-newer-release)
