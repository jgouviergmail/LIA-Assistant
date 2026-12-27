# Guide RAG Spaces — LIA

> Technical and user guide for RAG Knowledge Spaces (Retrieval-Augmented Generation).

**Version**: 1.0
**Date**: 2026-03-14
**Status**: ✅ Complete
**ADR**: [ADR-055](../architecture/ADR-055-RAG-Spaces-Architecture.md)

---

## Table of Contents

- [Overview](#overview)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Document Processing Pipeline](#document-processing-pipeline)
- [Hybrid Search & Retrieval](#hybrid-search--retrieval)
- [Google Drive Sources (ADR-056, ADR-297)](#google-drive-sources-adr-056-adr-297)
- [Gmail Label Sources (ADR-262)](#gmail-label-sources-adr-262)
- [Cost Tracking](#cost-tracking)
- [System RAG Spaces (App Self-Knowledge)](#system-rag-spaces-app-self-knowledge)
- [Admin Operations](#admin-operations)
- [API Endpoints](#api-endpoints)
- [Frontend Components](#frontend-components)
- [Observability](#observability)
- [Troubleshooting](#troubleshooting)

---

## Overview

RAG Spaces allows users to create personal knowledge spaces containing their own documents (PDF, TXT, MD, DOCX). These documents are automatically processed (text extraction, chunking, embedding) and used to enrich AI assistant responses through hybrid search (semantic + the question's rare words, counted in the database).

**Key features**:
- Multiple spaces per user with activation/deactivation toggle
- The list searches by space name or filename (including processing/error files),
  and orders by name, newest creation, file count or active then inactive by name.
  The standalone page and Settings share the same controls.
- Background document processing with status tracking
- Hybrid search (semantic similarity + a bonus for the question's rare words, counted in the database)
- Optional reranking of a search's candidates by a decision model (JEV), observed before it is applied, both switches off by default
- Full cost transparency (embedding costs per document and per query)
- Admin reindexation when embedding model changes

---

## Organizing spaces

The application menu opens knowledge spaces immediately after Meetings, using
its library icon on desktop and mobile. The management screen (also embedded
in Settings) groups matching spaces into **Favorites** and **Other spaces**.
The star persists the account owner's `is_favorite` preference through the
existing `PATCH /rag-spaces/{space_id}` endpoint. It does not activate the space
or change retrieval. Managed spaces can also be favorites.

The **Managed by LIA** filter selects spaces whose `kind` declares an owning
domain. It combines with name/filename search and ordering across the complete
metadata list. Changing a favorite retains the current filters and restores
focus to its star after the refreshed group is rendered. Failed writes leave
the confirmed preference unchanged and show an error.

## Configuration

The management listing accepts `q`, `field=name|filename` and
`sort=name|recent|files|active` on `GET /rag-spaces`. The query bound is declared
by `RAGSpaceListQuery` in [schemas.py](../../apps/api/src/domains/rag_spaces/schemas.py).
[SpaceListingRepository](../../apps/api/src/domains/rag_spaces/listing.py) reads
one account-scoped metadata aggregate: no document body, ready-only filter,
per-space query, or creation-quota ceiling on historical rows. Search uses
the shared display normalizer (literal substring, not the person's identity
normalizer); filenames never leave this listing response. Ordering ties end
on the space ID. This list performs no model call or indexing work.

On the client, a criteria change cancels the prior read; the list remains
loading until that criteria's response arrives. A failed read is shown as a
failure with retry. Mutations invalidate the current filtered list rather
than guessing whether the modified space still belongs in it. Account
changes retire data, callbacks, the filter and any open form.

All settings are in `src/core/config/rag_spaces.py` with defaults in `src/core/constants.py`.

| Setting | Default | Description |
|---------|---------|-------------|
| `rag_spaces_enabled` | `true` | Feature flag |
| `rag_spaces_storage_path` | `/app/data/rag_uploads` | File storage directory — a mounted volume in every deployment (`rag_uploads_data` in production); the API refuses to boot when it lies in the container's own filesystem ([ADR-395](../architecture/ADR-395-Storage-Roots-Declared-And-Mounted.md)) |
| `rag_spaces_max_file_size_mb` | `20` | Max upload size |
| `rag_spaces_max_spaces_per_user` | `10` | Max spaces per user |
| `rag_spaces_max_docs_per_space` | `50` | Max documents per space |
| `rag_spaces_archive_max_mb` | `200` | Max total size of one archive download (ADR-259) |
| `rag_spaces_max_chunks_per_document` | `500` | Max chunks per document |
| `rag_spaces_chunk_size` | `1000` | Target chunk size (chars) |
| `rag_spaces_chunk_overlap` | `200` | Overlap between chunks (chars) |
| `rag_spaces_retrieval_limit` | `5` | Max chunks per query |
| `rag_spaces_retrieval_min_score` | `0.62` | Minimum **semantic** score, applied before the lexical bonus (ADR-242) |
| `rag_spaces_max_context_tokens` | `2000` | Hard cap on RAG context tokens |
| `rag_spaces_bm25_bonus_weight` | `0.05` | Max bonus the question's rare words add on top of the semantic score, for re-ordering only; `0` turns the lexical road off (ADR-242) |
| `rag_spaces_embedding_model` | `models/gemini-embedding-001` | Gemini embedding model |
| `rag_spaces_embedding_dimensions` | `1536` | Vector dimensions |

---

## Architecture

### Domain Structure (DDD)

```
src/domains/rag_spaces/
├── models.py          # RAGSpace, RAGDocument, RAGChunk
├── schemas.py         # Pydantic API schemas
├── repository.py      # Data access (pgvector similarity search)
├── service.py         # Business logic (CRUD, upload, delete)
├── processing.py      # Background pipeline (extract → chunk → embed)
├── retrieval.py       # Hybrid search + prompt formatting
├── embedding.py       # TrackedOpenAIEmbeddings singleton
├── reindex.py         # Admin reindexation service
└── router.py          # FastAPI endpoints
```

### Database Tables

- **`rag_spaces`**: User-owned spaces with name, description, is_active toggle
- **`rag_documents`**: Uploaded documents with lifecycle status (processing/ready/error/reindexing)
- **`rag_chunks`**: Vector-indexed text chunks with pgvector `Vector(1536)` column

### File Storage

Files are stored at `{storage_path}/{user_id}/{space_id}/{uuid_filename}`.
UUID-based filenames prevent path traversal attacks.

---

## Document Processing Pipeline

When a document is uploaded:

1. **Validation**: MIME type, file extension, file size
2. **Storage**: File written to disk with UUID filename
3. **DB record**: Created with `status=processing`
4. **Background task** (via `safe_fire_and_forget`):
   - **Read**: through the one reading door (`rag_spaces/document_reading.py`, ADR-400): the
     format's reader (`rag_spaces/extraction.py`: PyMuPDF, python-docx, …), a PDF judged page by
     page, its scanned pages, pictures of pages and Word files of pasted scans transcribed by the
     `document_ocr` slot — billed to the owner and filed in the register
     (`rag_spaces/ocr_indexing.py`, `ocr_accounting.py`); a reindex re-encodes the passages of a
     document OCR read, never its pictures again
   - **Chunk**: `RecursiveCharacterTextSplitter` with configurable size/overlap
   - **Guard**: Reject if chunk count exceeds `max_chunks_per_document`
   - **Embed**: `TrackedOpenAIEmbeddings.aembed_documents()` in batches of 100
   - **Persist**: Bulk insert `RAGChunk` objects with embeddings
   - **Update**: Document status → `ready`, store chunk count + embedding cost

**Error handling**: On failure, document status is set to `error` with a technical
message (`error_message`, kept for support) **and a code** (`error_code`, the closed
vocabulary `RAGDocumentErrorCode`: `file_missing`, `extraction_failed`,
`inflates_too_far` (a zipped document declaring more than `RAG_SPACES_MAX_INFLATED_MB` once
unzipped: its reader is never started, 2026-11-14), `scanned_pdf_no_text_layer` (written before OCR, never again), `ocr_disabled`,
`ocr_too_many_pages`, `ocr_unreadable`, `no_text_content`, `no_chunks`, `too_many_chunks`,
`retries_exhausted` — the durable job's dead letter, written by
`fail_or_retry_document` when the retry bound is reached). The
frontend translates the code into the person's language under the row
(`spaces.documents.errors.*`, mirror `lib/rag-spaces/document-errors.ts`, both lists held
equal by `test_document_error_codes.py`); a failure without a code stays the badge's
tooltip. Embedding context is always cleared in the `finally` block.

**Scanned documents are read by OCR** (ADR-400, 2026-11-26; refused as
`scanned_pdf_no_text_layer` from 2026-09-17 until then). A PDF is judged page by page: a
page with almost no text layer and a picture is sent to the `document_ocr` slot, one call
per page, the other pages keeping their text in page order. A picture (JPEG, PNG, WEBP,
GIF, HEIC, TIFF, BMP) is read whole, and a Word, PowerPoint, OpenDocument or EPUB file
whose reader found no word has its embedded pictures read in order. A page that could not
be transcribed stands in the text as a line of its own and counts in the row's
`ocr_unread_pages`; a document with more pages of pictures than `DOCUMENT_OCR_MAX_PAGES`
is refused whole (`ocr_too_many_pages`), never indexed in part. A spend ceiling defers the
document; a reading whose every call failed is retried by the durable job. The row shows
`ocr_pages`, `ocr_tokens` and `ocr_cost_eur` beside the embedding's cost.

**A PDF's ruled tables are read as rows** (ADR-400 amendments 2026-12-21 and 2026-12-25). A
page whose drawings can hold a table asks PyMuPDF's table finder
(`document_ocr/page_tables.py`); each plausible table is written as Markdown rows
(`| Item | Qty | Price |`) where it stands, made of the page's own words placed whole in
their cells, the rest of the page kept in its plain reading order. A table is plausible
when its rows relate cells; a merged cell counts as the one cell it is, and a frame around
a paragraph is no table. A page where a single word would be lost reads as
before, and so does a table drawn with no line (not found). A reading someone waits for (a
mail attachment, a Drive file, a document joined to a message) looks for tables for
`PDF_TABLE_WAITED_SECONDS` at most, then reads the remaining pages plain, every word kept;
a space's indexing reads every table. The PDFs indexed before this reading, or before a
change of it, are re-read at deployment, inside the API container:
`python -m scripts.rag.reread_pdf_tables` reports counts and the embedding estimate,
`--apply` puts the selected documents back in the durable queue; a PDF holding a scanned
page keeps its passages, and a second run selects nothing.

---

## Hybrid Search & Retrieval

The `retrieve_rag_context()` function performs:

1. **Active spaces check**: Skip if no active spaces (0 cost)
2. **Generational grouping (AC-001)**: group active spaces by the complete
   model/dimension identities in `embedding_rebuild.serving`, or by the actual
   stored identities outside a rebuild. A legacy `serving_embedding_model` pin
   still restricts its space. Each identity has its own query embedding and
   chunk filter; the new environment configuration never relabels stored vectors.
   See ADR-150.
3. **Query embedding**: `embed_rag_query_cached()` (per served generation), with
   no database session or transaction open. The reader owns its short SQL
   sessions; callers pass no session. After embedding, a repeatable-read snapshot
   revalidates the active spaces and served models and reads their semantic
   candidates and their passages' words together. A generation change rebuilds the completed query
   embedding within `RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS`; continued churn raises a
   failure instead of returning an empty search. Semantic SQL failures also
   propagate rather than becoming a claim that no document matched.
4. **Semantic search**: pgvector cosine similarity (over-fetches 3x limit,
   filtered to the served generation)
5. **Semantic gate (ADR-242)**: drop chunks scoring below `min_score` on the
   **semantic** score alone, before any lexical signal is mixed in. A turn that
   matched nothing stops here — the lexical road is not asked.
6. **Rare words, counted in the database** (ADR-242 amendment 2026-12-21): every
   passage stores its words (`rag_chunks.lexemes`, a `tsvector`) as the
   application's tokenizer reads them (`rag_spaces/lexical_terms.py`:
   `tokenize_text` splits space-less scripts — zh, ja, ko — into character
   bigrams; PostgreSQL's own parser is never used). `bulk_create_chunks` writes
   them with the passage; passages stored before the column are filled by the
   maintenance tick (`rag_spaces/lexical_fill.py`), and until then they are
   neither counted nor scored. In the SAME snapshot, under a savepoint,
   `rag_spaces/lexical.score_lexical` counts each question term in the searched
   scope (one owner's spaces of one generation): a word is rare when at most
   `RAG_LEXICAL_RARE_SHARE` of the scope's passages hold it, never fewer than
   `RAG_LEXICAL_RARE_FLOOR`, so a small account keeps its frequent words. A
   passage's score is the sum of the inverse document frequencies of the rare
   words it holds; a candidate's bonus is that score over the best of the scope.
   A question keeps at most `RAG_LEXICAL_QUERY_MAX_TERMS` terms. A lexical failure
   rolls its savepoint back and leaves the semantic result serving
   (`rag_lexical_scoring_failed`, the error's type only). Nothing is held in a
   worker's memory, and nothing is rebuilt after a publication.
7. **Lexical bonus**: `score = semantic + β × bonus`, β =
   `RAG_SPACES_BM25_BONUS_WEIGHT`. The bonus re-orders what already passed; it
   never admits or evicts a chunk. A weight of zero asks nothing of the database.
   The `rag_retrieval_complete` log line carries `embed_ms`, `database_ms` and
   `lexical_ms`.
8. **Reranking, when a usage asks** (ADR-325 and ADR-242 amendments 2026-12-21 and
   2026-12-24, `docs/technical/JEV_INTEGRATION.md`): `passage_rerank_observation`
   and `passage_rerank`, two JEV usages shipped off, never for the system spaces.
   The search also reads, in the same snapshot, two kinds of candidates no semantic
   gate admitted: the lexical road's best passages outside the semantic pool
   (`RAG_LEXICAL_CANDIDATES`), and the passages nearest to the question in the first
   documents it admitted (`rag_spaces/document_candidates.py`), where the answer to
   a question that names its document often lies. A road whose read fails is rolled
   back to its savepoint and costs the search that road alone
   (`rag_rerank_candidates_failed`: the road and the error's type only). Each
   candidate declares its road
   (`rag_spaces/rerank_offer.py`) and ONE request judges them all, as far as the
   provider's contexts hold them (`rag_spaces/jev_rerank.py`): `answers + useful`
   order them. Under the `useful` floor, a passage is left out of the documents a
   message is given unasked (`retrieve_rag_context(unasked=True)`, declared by that
   caller alone); a search asked for keeps every passage it admitted (the ones the
   request had no room to read follow JEV's, in the shipped order), and a candidate
   no gate admitted enters by the floor alone in both (amendments 2026-12-23). The
   observation serves the shipped order and compares in the background; the
   application serves JEV's order; a failure, the ceiling or an incomplete answer
   serves the shipped order. Two counts say in production whether this shape earns its
   cost: `no_room` on `rag_rerank_completed`, the candidates nobody judged because the
   request was full, and `document_candidates_returned` on `rag_retrieval_complete`, the
   passages returned that only the documents' road brought, counted after the limit and
   the token budget (step 9).
9. **Truncation**: `truncate_to_token_budget()` counts the full rendered context,
   including headers, space names, filenames and separators, through the shared
   external-text tokenizer. Whole chunks remain in relevance order. Literal
   special-token markers are treated as document text; unavailable tokenizer
   assets use a conservative UTF-8 byte bound, including for CJK and emoji.
10. **Coverage** (ADR-428): in the same snapshot, under a savepoint, the sizes of the documents
    and spaces the passages come from (`rag_spaces/coverage.py`). The result says how many passages
    it shows of how many matched (the ones admitted, and the candidates a reranking let in beside
    them), what each space touched holds, and the place of each passage in its document. A failed count leaves the search serving and says only what it counted itself.
11. **Formatting**: Structured prompt context with source citations and that coverage, in ONE
    rendering for the injected block and for the search tool (`rag_spaces/retrieved_context.py`)

**Score semantics**: The repository converts cosine distance to similarity (`1 - distance`), so the semantic score is in `[0, 1]` where higher = more relevant. Ranking retains the full lexical bonus; the published score is capped at `1`. The debug panel draws `min_score` as a tick on the bar.

### Prompt Injection Format

```
## USER KNOWLEDGE SPACES (RAG Documents)

The following information comes from the user's personal document spaces.
Use it to enrich your response when relevant to the question.
Always cite the source document when using this information.

[Space: My Research]
Source: paper.pdf
{chunk content}
---
```

Each passage also states its place in its document, and the block ends on what it covers. The
exact lines are versioned: `prompts/v1/rag_context_format.txt`.

### Whole documents (ADR-428)

A search answers a question some passages settle. A request about what a SET of documents gives
goes further: the documents are listed (`list_user_documents_tool`), then read whole
(`read_user_document_tool`) or transcribed into a dataset checked against them
(`extract_documents_data_tool`), which a page or a generated file reads by its reference. The map of
that chain, its settings and its benches: [WHOLE_DOCUMENTS.md](../technical/WHOLE_DOCUMENTS.md).

---

## Google Drive Sources (ADR-056, ADR-297)

The same section serves OneDrive (ADR-369): a source names its drive in `rag_drive_sources.provider`.
An account connects one drive at a time, so a folder of the other one keeps its documents and waits:
the screen shows it paused, and `POST .../sync` and the preflight answer 409 `drive_source_paused`.

A space follows a **Drive folder**, walked as a **tree**: sub-folders included,
breadth-first, bounded twice (`RAG_DRIVE_MAX_FILES_PER_SYNC`,
`RAG_DRIVE_MAX_FOLDERS_PER_WALK`) with the cut stated (`truncated`). A shortcut
is neither listed nor followed, a folder reached twice is walked once, an
unreadable sub-folder is counted and skipped; only the root being unreadable is
an error (the source is marked `ERROR`). `rag_spaces/drive_walk.py` is the ONE
walk, shared by the synchronisation and by the preflight.

| Act | Trigger | What happens |
|-----|---------|--------------|
| Link | `POST …/drive-sources` | the folder's metadata is read, and the candidate is refused with `409 {code: drive_folder_nested}` when it sits inside an already linked tree or above one (ancestors both ways under `RAG_DRIVE_MAX_ANCESTOR_DEPTH`, plus the linked source's walked set) — two sources deduplicating by `drive_file_id` would steal each other's documents |
| Preflight | `GET …/drive-sources/{id}/preflight` | walks the tree and classifies every file with the ingest's own predicates (`is_supported_drive_file`, `is_unchanged`) under the space's document cap: `new`, `modified`, `unchanged`, `unsupported`, `over_capacity`, `to_index`, `folders`, `unreadable_folders`, `truncated`, the published `threshold` (`RAG_DRIVE_SYNC_CONFIRM_THRESHOLD`, default 10) and bounds, `requires_confirmation` |
| Sync | `POST …/drive-sources/{id}/sync`, background | walks the tree under ONE recorded consultation (`space_read`, section `drive`), ingests the supported files, prunes the documents whose file left the tree, persists the walked folder set in `rag_drive_sources.folder_ids` |
| Push (ADR-261) | Drive changes feed | a change is routed on its file's parents against each source's walked set (the root alone before the first walk); a folder created under the tree joins the set, a trashed one leaves it — the next full sync prunes its documents |

No periodic job walks a linked folder: it re-syncs when linked, on a manual Sync and by push,
which needs `PUSH_CHANNELS_ENABLED` and a public `PUSH_WEBHOOK_URL`.

The frontend asks the preflight **at the click** on Sync: under the threshold the
sync starts at once; past it, an alert dialog states the exact figures (« at
least » when the walk was cut, the new files the space cannot hold named) and
posts the sync only on confirmation; a preflight the API cannot compute starts
nothing. One count runs at a time per source.

**Every read of a space reaches the register.** The consultation register keeps
only what a published collector gathers, and no act of a space (a link from the
settings page, a background sync, a push) publishes one — so `space_read`
(`rag_spaces/consultations.py`) opens a run of its own when
`consultation_sink.collector_is_active()` says nobody did, and joins the turn
otherwise. A refusal of OUR rules (nested link, not a folder) is filed `ok`:
« failed » is the word of a source that refused.

## Gmail Label Sources (ADR-262)

A space follows a **Gmail label**, never the mailbox. The threads carrying
that label become documents; removing the label removes the document at the
next pass. Off by default (`RAG_SPACES_MAIL_SYNC_ENABLED`); the incremental
path also needs `PUSH_WAKE_ENABLED`, because it rides the push wake of
ADR-261 — without it the source is still correct, just no longer incremental.

**Rendering** (`rag_spaces/mail_render.py`, pure): the subject as the title,
one section per message in date order, the plain-text body preferred (HTML
converted by the Gmail client's own extractor — never a second parser),
attachment **names** only, and a hard cap of `RAG_MAIL_MAX_THREAD_CHARS`.
The document's display name is the subject, sanitised: it is written by a
third party and it travels into a `Content-Disposition` header.

**A retrieved passage names its message** (ADR-262 amendment 2026-12-21). Each
message section opens with a header line of a strict form, `## <ISO 8601
instant to the minute with its offset> <sender>`. A passage's date and sender
are those of the header governing its first character — its own when it opens
on one, else the last earlier header whose line it does not hold (overlapping
passages repeat a header) — derived at reading from the thread's stored
header-carrying passages, in the search's snapshot
(`rag_spaces/mail_provenance.governing_header`). Nothing is written: every
passage already indexed is labelled at once. The model reads one more line
under the source, `Message sent <instant> by <sender>`; the document search
tool returns `sent_at` and `sender`; the `rag_retrieval_complete` log line
counts `mail_candidates` and `mail_labelled`. A Markdown heading in a body is
no header; a body line imitating the form is read as one, with the passage's
own trust. Only a document whose source is a mail label is read this way.

**Two ways in, one ingestion** (`rag_spaces/mail_sync.py`):

| Path | Trigger | What it does |
|---|---|---|
| Full sync | link, manual sync, reaper re-drive | reads the history id **before** listing the label's threads (a message arriving mid-listing is replayed by the next pass instead of falling in the gap), ingests each thread, removes the documents whose thread left the label, completes with an EXACT `COUNT(*)` of READY documents |
| Incremental | a Gmail push notification (ADR-261) | replays `history.list` from the source's anchor, page after page (`gmail_history.read_history`, Gmail-sized pages), revisits only the threads the history names (label added/removed, message added to an indexed thread), resumes after the last record a cut read saw — never from the mailbox's current id, never by re-reading the same pages (ADR-185 amendment 2026-11-15) — and falls back to a full sync when the anchor is missing or expired |

**Two independent bounds**: `RAG_SPACES_MAX_DOCS_PER_SPACE` controls the
space's total document capacity; `RAG_MAIL_MAX_THREADS_PER_SYNC` controls
the number of threads a full Gmail label sync lists. Raising the first
does not raise the second. Their accepted ranges live in
`apps/api/src/core/config/rag_spaces.py`. Full listing pagination scales
with the thread budget, allowing sparse provider pages while bounding
non-progressing listings. The incremental history sweep keeps its own page
bound. A truncated full listing reports an incomplete sync, retains unseen
documents and the previous history anchor, and does not resume at its cutoff:
another full sync starts from the first page. To index a larger label, raise
the Gmail bound as well as the space capacity, recreate the API container so
the new environment is applied, then request synchronization again.

While documents index or a source synchronizes, the detail page refreshes
in place. Only the initial load replaces the content with a loading indicator;
background reads preserve the mounted rows, document selection and focus.
An open edit form retains its unsaved text and submits only the fields edited
since it opened. Closing and reopening the form reads the latest space values.

Both call `ingest_thread`, which skips an unchanged thread by its newest
message stamp and replaces a changed one — and both create the PENDING
document through `drive_ingest.create_pending_document`, the step every
synced source shares.

**Durability**: `rag_mail_sources` carries the same lease/heartbeat/attempts/
worker columns as `rag_drive_sources`, and `RAGJobsRepository`'s three source
jobs take the TABLE as a parameter, validated against a two-name allowlist —
so the reaper recovers a crashed label sync exactly like a crashed folder
sync. A PENDING document of a LIVE label sync is excluded from recovery for
the same reason as a Drive one: its sync will claim it.

That exclusion, and the reaper leaving a live sync alone, both rest on the
source's lease staying alive — including while the queued documents embed,
which is the long part of a sync. `process_queued` therefore names its source
and runs the whole batch through `source_worker_runtime.process_source_batch`:
the lease is renewed every `RAG_JOB_HEARTBEAT_INTERVAL_SECONDS`, on a short
session of its own, until the last document has embedded (ADR-129 follow-up
2026-11-10, strengthened 2026-11-21). Each launch carries its own identity
from acquisition to completion. A failed, expired or refused renewal stops
and joins the work; an old worker never renews or settles a successor's claim.

**Endpoints** (space-scoped, ownership hides existence):
`GET /rag-spaces/{space_id}/mail-labels` (the user's own labels — system
labels are never offered), `GET|POST /rag-spaces/{space_id}/mail-sources`,
`DELETE …/mail-sources/{source_id}`, `POST …/mail-sources/{source_id}/sync`,
`GET …/mail-sources/{source_id}/sync-status`.

**Metrics**: `rag_mail_sync_runs_total{status}`,
`rag_mail_sync_threads_total{result}`, `rag_mail_push_index_total{outcome}`,
`rag_mail_sources_total_count` — all on dashboard 18.

## Reindexation & Generational Continuity (ADR-150)

The admin rebuild (`POST /rag-spaces/admin/reindex`) captures the complete
embedding identity: model **and** dimensions. It uses the same non-destructive
path for changes to either setting, both settings, or a refresh of the same pair.

1. A space stores an immutable `embedding_rebuild` attempt: its unique id, target
   identity, and identities that currently serve its passages. Setup commits this
   together with eligible document requeues. Existing document/source owners keep
   their claims; the reaper admits their completed documents after release.
2. Each producer captures that target before embedding and validates the attempt
   again under the parent lock before publication. A changed environment cannot
   relabel already-computed vectors. A document records `embedding_rebuild_id`
   only with its successfully published target passages.
3. Readers use the stored identities, not the new configuration. They close SQL
   before embedding and read the revalidated scope, passages and lexical corpus
   in one repeatable-read snapshot. An underfilled ANN result is checked with an
   exact filtered search: unpublished neighbours cannot make the serving corpus
   appear empty.
4. The space flips only after every remaining document has completed that exact
   attempt. Retiring other identities and clearing the attempt share one commit.
   A provider failure, cache outage, expired drainer or interrupted process keeps
   the serving data. The reaper can finish the persisted target after restart.

A same-target request resumes the attempt; a different target is refused with
`reindex_target_in_progress`. Finish the current attempt before changing it.
A document uploaded during a change of identity is built for the target and
becomes searchable after the flip. A missing original can be re-embedded from its
stored passages, including across dimension changes; downloading still requires
restoring the original (below).

### Storage and deployment

Migration `e92b1c3d7a60` changes `vector(N)` to full-precision `vector` without
purging passages. Dimension-qualified HNSW expression indexes are created only
within `RAG_VECTOR_HNSW_MAX_DIMENSIONS`; larger vectors retain exact search.
Their definitions are migration/runtime-owned, like the previous raw HNSW index,
and checked by populated migration and actual ANN-query tests rather than ORM
reflection. `RAG_VECTOR_MAX_DIMENSIONS` bounds supported storage.

The owner decision recorded in [ADR-150](../architecture/ADR-150-RAG-Generational-Continuity.md)
retains coexistence across dimension changes. Migration `f03c2d4e8b71` adds a
compact B-tree on stored generation identities. Discovery seeks one identity
after another in one SQL snapshot instead of loading the dimensions of every
passage. Both scope reads around query embedding remain: the optimization must
not remove revalidation or serve a stale cached identity. The retrieval-duration
metric includes the initial scope read.

Apply the index migration in the stopped-writer deployment window: ordinary
index creation temporarily blocks writes, although this migration rewrites no
vector and rebuilds no HNSW index. Its downgrade removes only the lookup index.
Coexisting corpora temporarily need additional disk space; unused dimension
indexes are not automatically removed. Dimension-specific HNSW creation, exact
fallback for underfilled results, and search above the HNSW dimensional bound
still require workload-specific capacity checks.

Stop old API workers and background processors before applying this migration,
then start the new version. This is **not** a rolling compatibility contract:
older workers still contain the destructive dimension-change path. Downgrade
refuses an unfinished rebuild, mixed stored dimensions or a width the previous
index cannot represent. Never erase data to bypass that refusal.

Redis holds only token-owned drainer coordination and informational progress.
`get_reindex_status().in_progress` reads durable SQL work even when Redis has no
flag. Do not delete a live owner's Redis key. The operator script's exit status
uses an explicit completion result; launching work or seeing no exception is not
proof that all spaces flipped. Observe `rag_reindex_space_flips_total{outcome}`
and `rag_reindex_runs_total{status}` alongside the endpoint.

### Lost originals (ADR-395 §7)

A knowledge-space document keeps serving the search when its stored file is gone
(its passages are in PostgreSQL), but it can no longer be attached or downloaded.
The RAG admin console (« Lost originals ») reads, on demand, how many personal
documents are affected and how each comes back:

| Source | Way back |
|---|---|
| Drive file, Gmail thread | Asked again of its source by the id its document stored (`drive_push.restore_files`, `mail_sync.restore_threads`) — never by a full sync, which lists a bounded page of the source (a label's newest `RAG_MAIL_MAX_THREADS_PER_SYNC` threads, a tree's first `RAG_DRIVE_MAX_FILES_PER_SYNC` files) |
| Meeting minutes, kept answer | The owning domain projects the record again (reprojectors installed at boot) |
| Upload | Only its owner can add it again |

`POST /rag-spaces/admin/originals/restore` asks each source once for every lost
original it holds — under the checks and the lease of its « Synchronise » button,
for an account that can still act and a connector still connected — and
re-projects each rendering, under the reaper's concurrency bound, in the
background. An item unchanged at its source gets its file back in place (same
document, passages untouched, nothing embedded); one that changed is rendered anew,
its old document retired once the new one exists; one that left its label, or was
deleted or trashed, is removed as a full sync would remove it. One restoration runs
at a time across workers (409 `originals_restoration_running`); any re-embedding is
counted to the account owning the document. The next survey says what came back.
Each document row also tells its owner its own remedy.

---

## Cost Tracking

Embedding costs are tracked through two parallel mechanisms:

1. **Prometheus metrics**: `embedding_tokens_consumed_total`, `embedding_cost_total` (from the embedding client, `GeminiRetrievalEmbeddings`)
2. **Database persistence**: `TokenUsageLog` → `MessageTokenSummary` → `UserStatistics` (via `EmbeddingTrackingContext`)

Additionally, each `RAGDocument` stores what the embedder BILLED for its chunks,
read through `gemini_embeddings.billed_embedding_usage` — the client's own token
estimate and the administered tariff (`llm_model_pricing`), never a second
estimate (an OpenAI tokenizer and price table used here understated every
Gemini-embedded document about sevenfold until 2026-10-03):
- `embedding_tokens`: Total tokens consumed for indexing
- `embedding_cost_eur`: Total cost in EUR, from the pricing cache's own exchange rate

---

## System RAG Spaces (App Self-Knowledge)

### What Are System Spaces?

System spaces are **non-deletable, admin-managed RAG spaces** that serve as the application's built-in FAQ knowledge base. Unlike user-created spaces, system spaces are owned by the platform itself and provide contextual self-knowledge — allowing LIA to answer questions about its own features, capabilities, and usage.

Key characteristics:
- **Non-deletable**: Cannot be removed through the UI or standard API calls
- **Admin-managed**: Only administrators can trigger reindexation or manage content
- **Shared knowledge**: Available to all users when relevant to their queries
- **Zero overhead**: No impact on normal conversation flow (lazy-loaded, query-gated)

### How System Spaces Work

System space content originates from Markdown knowledge files maintained in the repository:

```
docs/knowledge/*.md  →  SystemSpaceIndexer  →  pgvector chunks (rag_chunks)
```

1. **Source files**: Knowledge articles are authored as Markdown files in `docs/knowledge/`. Each file covers a specific topic (e.g., feature overview, how-to guide, FAQ entry).
2. **SystemSpaceIndexer**: At startup (or on-demand via the admin endpoint), the indexer parses every `## ` heading into a Q/A chunk, embeds the batch through `get_rag_embeddings()` (Gemini, `RAG_SPACES_EMBEDDING_MODEL`), and persists the resulting `RAGChunk` records linked to the system space.
3. **Whole-corpus idempotency**: **one** SHA-256 over all knowledge files is stored on the space, and the corpus is rebuilt as a unit — there is no per-file incremental path. Skipping requires that hash to match **and** the stored corpus to be intact (one chunk per parsed entry, exactly one document): a matching hash over the wrong number of rows is a repair, not a no-op. See [ADR-162](../architecture/ADR-162-System-Knowledge-Indexation-Single-Writer.md).
4. **Owned, atomic replacement**: a committed PostgreSQL lease uses the rebuild's unique id and a dedicated expiry. Short transactions renew it while embeddings run without an open transaction. Publication rechecks the owner and atomically replaces the corpus; cancellation, quota refusal, lease loss or invalid vectors keep the previous corpus available. A later invocation may take an expired lease; a stale worker cannot publish or clear its successor.
5. **Budget and accounting**: FAQ batches ask the instance budget; account-owned indexing and cold queries ask both ceilings. Successful calls are accounted even if later work fails. Cache hits and joiners are free. Token counts remain the wrapper's estimates, and quota checks do not reserve concurrent in-flight spend. See [ADR-272](../architecture/ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md).

### Query Detection and Routing

System space retrieval is triggered through a dedicated detection pipeline:

1. **`is_app_help_query` detection**: A lightweight classifier analyzes incoming messages to determine if the user is asking about LIA itself (e.g., "How do I create a space?", "What languages does LIA support?").
2. **RoutingDecider Rule 0**: When `is_app_help_query` returns `true`, the router applies Rule 0 — the highest-priority routing rule — which directs the query to the conversation node with system FAQ context injected.
3. **Response with FAQ context**: The retrieved system space chunks are formatted and injected into the prompt, allowing the LLM to answer accurately about LIA's features without hallucination.

### App Identity Prompt Injection

System space context is injected via **lazy loading** to ensure zero overhead on normal queries:

- The App Identity Prompt is **not loaded** unless `is_app_help_query` triggers
- When triggered, relevant chunks are retrieved from the system space using the same hybrid search (semantic + rare-word bonus) as user spaces
- Context is injected as a dedicated prompt section, separate from user RAG context, so the LLM can distinguish between app knowledge and user documents
- Typical latency: < 50ms for the detection step; retrieval adds standard RAG latency only when needed

### Admin Endpoints

Three dedicated admin endpoints manage system spaces:

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/rag-spaces/admin/system-spaces` | List all system spaces with document counts and indexation status |
| `POST` | `/rag-spaces/admin/system-spaces/{space_name}/reindex` | Rebuild the corpus from `docs/knowledge/*.md` |
| `GET` | `/rag-spaces/admin/system-spaces/{space_name}/staleness` | Compare the stored hash with the current files |

The reindex endpoint answers distinguishable outcomes, because a caller
acting on them needs to tell them apart:

| Outcome | Response |
|---------|----------|
| Corpus rebuilt | `200`, `status: "success"`, `chunks_created > 0` |
| Already current | `200`, `status: "skipped"`, `chunks_created: 0` |
| Another worker holds the claim | `409` — this caller did not index; retry after the owner finishes or its lease expires |
| Instance budget exhausted | `429` — no further batch is sent; the previous corpus stays available |

Before v1.25.26 the last two were indistinguishable from a success: the admin UI
composes its message from `chunks_created`, so a corpus that needed no work
reported "reindexed (0 chunks)".

### Admin UI

System space management is available in the frontend at **Settings > Administration > System RAG admin**. The admin section includes:

- **System Spaces panel**: Read-only list of system spaces with document count, last indexed timestamp, and staleness indicator
- **Reindex button**: Triggers `POST /rag-spaces/admin/system-spaces/{space_name}/reindex`, with a distinct message per outcome (rebuilt / already current / a reindexation is already running)
- **Staleness badge**: Visual indicator (green/amber) showing whether knowledge files are up-to-date or require re-indexation

This panel is displayed alongside the existing user-space reindex controls in the `AdminRAGSpacesSection` component.

### Auto-Indexation at Startup

System spaces are automatically indexed during application startup via the `lifespan` event handler:

- **Single-writer**: every uvicorn worker runs this step, so the space row is claimed with `FOR UPDATE SKIP LOCKED` — exactly one worker indexes and the others return `skipped` immediately rather than queueing behind its embedding call. Without that claim all four workers passed the staleness read and each rebuilt the corpus, whose interleaved inserts accumulated (measured in production 2026-07-27: 807 chunks for 269 distinct contents).
- **Embed before destroying**: every vector is obtained before the first destructive statement, so a provider rejection deletes nothing, holds no lock on `rag_chunks` across a network call, and leaves the previous corpus serving.
- **Idempotent**: skips when the stored hash matches **and** the corpus is intact — see the pipeline note above.
- **Resilient**: failures are logged and never prevent the application from starting. A transient `429`/`5xx` is retried in place, bounded by both `RAG_SPACES_SYSTEM_INDEX_EMBED_MAX_ATTEMPTS` and `RAG_SPACES_SYSTEM_INDEX_EMBED_RETRY_BUDGET_SECONDS` (the retry runs under the claim, so its cost is capped); anything left is retried by the next boot and surfaced by the `SystemKnowledgeIndexationFailing` alert.
- **Observable**: `rag_system_indexation_total{space_name,status}` plus the `system_indexer_*` structured logs. Runbook: [SystemKnowledgeIndexationFailing](../runbooks/alerts/SystemKnowledgeIndexationFailing.md).

### Seed Script

For initial setup or development environments, use the dedicated seed task:

```bash
task db:seed:system-rag
```

This seeds the system space record and indexes all current `docs/knowledge/*.md` files. It is idempotent and can be re-run safely.

---

## Admin Operations

### Reindexation

#### User Space Reindexation

After changing the embedding model or dimensions, or requesting a refresh:

1. `POST /rag-spaces/admin/reindex` triggers reindexation
2. SQL records the immutable model/dimension target and currently served identities with the durable requeue
3. A renewed, token-owned Redis claim coalesces drainers; SQL attempts and document ownership authorize publication
4. Each document is processed in the background, preserving the served identity until its replacement is ready; a refresh of the identical pair swaps each document atomically
5. Each complete space flips in one commit; failures preserve its serving data
6. `GET /rag-spaces/admin/reindex/status` reports durable unfinished work as well as available progress

There is no purge or vector-column alteration when changing dimensions. A new
dimension may require its HNSW index to be built before processing; that DDL can
block writes temporarily. See the storage and deployment limits above. Restoring
a missing original is still necessary for downloads, while existing passages
can supply the re-embedding input.

**Frontend**: The `AdminRAGSpacesSection` component shows current model, reindex button, and progress bar.

#### System Space Reindexation

System spaces can be reindexed independently through
`POST /rag-spaces/admin/system-spaces/{space_name}/reindex`. A stale hash or
inconsistent corpus rebuilds the whole FAQ using one captured model/dimension
pair. A current, intact corpus is skipped; there is no per-file incremental
embedding. `GET /rag-spaces/admin/system-spaces/{space_name}/staleness` compares
the stored hash to the files. The PostgreSQL lease and publication rules above
apply to startup and administrator requests alike.

---

## API Endpoints

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `GET` | `/rag-spaces` | User | List spaces with stats |
| `POST` | `/rag-spaces` | User | Create space |
| `GET` | `/rag-spaces/{id}` | User | Space detail + documents |
| `PATCH` | `/rag-spaces/{id}` | User | Update name/description |
| `DELETE` | `/rag-spaces/{id}` | User | Delete space + files |
| `PATCH` | `/rag-spaces/{id}/toggle` | User | Toggle activation |
| `POST` | `/rag-spaces/{id}/documents` | User | Upload document (multipart) |
| `DELETE` | `/rag-spaces/{id}/documents/{doc_id}` | User | Delete document |
| `GET` | `/rag-spaces/{id}/documents/{doc_id}/status` | User | Processing status |
| `GET` | `/rag-spaces/documents?q=&space_id=&limit=&offset=` | User | The `ready` documents of EVERY space of the caller, active or not, with the space named beside each, or of ONE of them (`space_id`: another account's space lists nothing) — what the composer's « + » lists once a space is chosen or a name typed (ADR-295); page, exact total, `max_limit` published; each says whether its original is still stored (`original_available`, ADR-395) |
| `GET` | `/rag-spaces/{id}/drive-sources/{source_id}/preflight` | User | What one sync WOULD index: exact counts, threshold and bounds (ADR-297) |
| `GET` | `/rag-spaces/{id}/documents/{doc_id}/download` | User | The stored file, named after the upload (ADR-259); 404 `document_file_missing` when the original is no longer stored (ADR-395) |
| `GET` | `/rag-spaces/{id}/documents/archive?ids=a,b` | User | One zip of the selection (original names, `_missing.txt` for files gone); 413 `archive_too_large` |
| `POST` | `/rag-spaces/{id}/documents/move` | User | `{ids, target_space_id}` → `{done, skipped: [{id, code}]}`; row + chunks + file; 409 `reindex_in_progress` |
| `POST` | `/rag-spaces/{id}/documents/bulk-delete` | User | `{ids}` → `{done, skipped}` |
| `POST` | `/rag-spaces/admin/reindex` | Admin | Trigger or resume a durable user-space rebuild; 409 `reindex_target_in_progress` if an unfinished space targets another model/dimension pair |
| `GET` | `/rag-spaces/admin/reindex/status` | Admin | User reindex progress |
| `GET` | `/rag-spaces/admin/originals` | Admin | Survey of lost originals: documents checked, lost by source, accounts, restorable, left to their owners, whether a restoration runs (ADR-395 §7) |
| `POST` | `/rag-spaces/admin/originals/restore` | Admin | 202, what the restoration will attempt (`from_sources`, `from_records`, `left_to_person`); 409 `originals_restoration_running`; 503 `originals_restoration_unavailable` |
| `GET` | `/rag-spaces/admin/system-spaces` | Admin | List system spaces |
| `POST` | `/rag-spaces/admin/system-spaces/{space_name}/reindex` | Admin | Trigger system space reindexation |
| `GET` | `/rag-spaces/admin/system-spaces/{space_name}/staleness` | Admin | Check system space staleness |

---

## Frontend Components

### Pages

- **`/dashboard/spaces`**: Space list with create/edit/delete + grid layout (`SpacesManager`,
  which the library of the world mounts as its workspace too). The settings carry no section
  of their own since 2026-12-18: the page, a destination of the header, is the one screen.
- **`/dashboard/spaces/[id]`**: Space detail with document upload zone + document list

### Components

| Component | Purpose |
|-----------|---------|
| `SpaceCard` | Interactive card in grid (name, stats, toggle, actions) |
| `CreateSpaceDialog` | Dialog with name/description form |
| `EditSpaceDialog` | Pre-filled edit dialog |
| `DeleteSpaceConfirm` | AlertDialog confirmation |
| `DocumentUploadZone` | Drag-and-drop (desktop) / button (mobile) |
| `DocumentRow` | Named checkbox, document info, status badge, `RowActions` (download link, move, delete); a lost original is badged « Original lost » with its remedy, and offers no download (ADR-395) |
| `DocumentsSection` | The rows with their selection, the bar, the move dialog and the confirmed bulk delete (ADR-259) |
| `DocumentSelectionBar` | Count, select-all, archive link of the selection, move, delete (on the shared `ui/selection-bar`) |
| `MoveDocumentsDialog` | The other spaces with their counts; submit refused until one is chosen |
| `DocumentProcessingStatus` | Status badge (processing/ready/error/reindexing) |
| `SpaceActivationToggle` | Switch toggle |
| `ActiveSpacesIndicator` | Chat header badge showing active space count |
| `AdminRAGSpacesSection` | Admin settings with reindex controls |

### Hooks

- `useSpaces()`: Full CRUD with optimistic updates
- `useSpaceDetail(id)`: Single space with documents
- `useActiveSpaces()`: Lightweight hook for chat indicator
- `useSpaceDocuments()`: Upload (XHR with progress), delete, status polling, move and bulk-delete batches, download/archive links

---

## Observability

### Prometheus Metrics

Defined in `src/infrastructure/observability/metrics_rag_spaces.py`:

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `rag_documents_processed_total` | Counter | status | Documents processed |
| `rag_document_processing_duration_seconds` | Histogram | — | Processing pipeline duration |
| `rag_document_chunks_total` | Histogram | — | Chunks per document |
| `rag_document_upload_size_bytes` | Histogram | content_type | Upload file sizes |
| `rag_retrieval_requests_total` | Counter | has_results | Retrieval requests |
| `rag_retrieval_duration_seconds` | Histogram | — | Retrieval latency |
| `rag_retrieval_chunks_returned` | Histogram | — | Chunks returned per query |
| `rag_retrieval_skipped_total` | Counter | reason | Skipped retrievals |
| `rag_embedding_tokens_total` | Counter | operation | RAG embedding tokens |
| `rag_spaces_active_count` | Gauge | — | Account-owned spaces switched on, counted in the database every 30 s |
| `rag_spaces_total_count` | Gauge | — | Account-owned spaces, counted in the database |
| `rag_documents_total_count` | Gauge | status | Documents held by those spaces, by status, counted in the database |
| `rag_reindex_runs_total` | Counter | status | Reindex runs |
| `rag_reindex_documents_total` | Counter | status | Documents reindexed |

### Grafana Dashboard

Dashboard **18 - RAG Spaces / Knowledge Documents** (`18-rag-spaces.json`) with sections:
- **Overview**: Active spaces, processed docs, success rate, retrieval requests, tokens
- **Document Processing Pipeline**: Rate, duration percentiles, chunk distribution, upload sizes
- **Retrieval Performance**: Request rate, latency percentiles, chunks returned, skip reasons
- **Embedding Costs**: Token consumption by operation, API latency, cost in USD
- **Reindexation**: Run history, document success/failure

### Structured Logging

Key log events: `rag_document_processing_started`, `rag_document_processing_complete`,
`rag_retrieval_complete`, `rag_reindexation_started`, `rag_reindexation_complete`.

### Debug Panel

`rag_injection_debug` in response state includes:
- `spaces_searched`: Number of active spaces queried
- `chunks_found`: Total results above threshold
- `chunks_injected`: Final chunks after truncation
- `chunks`: Array of `{space, file, score}` per chunk

---

## Troubleshooting

### Document stuck in "processing"

1. Check logs for `rag_document_processing_failed`
2. Verify file exists at expected path
3. Check OpenAI API key is valid and has embedding permissions
4. Check `rag_spaces_max_chunks_per_document` — large documents may exceed limit

### Retrieval returns no results

1. Verify space is **active** (`is_active = true`)
2. Check documents are in **ready** status (not processing/error)
3. Lower `rag_spaces_retrieval_min_score` (default 0.62; it gates the raw
   semantic cosine, so 0.58-0.60 widens recall at the cost of more off-topic
   chunks — see the calibration table in ADR-242)
4. Read the reindex status endpoint; an absent Redis flag does not mean durable work ended.
5. Verify embedding model matches between indexed chunks and query

### High embedding costs

1. Review `rag_document_chunks_total` histogram — large documents produce many chunks
2. Consider increasing `rag_spaces_chunk_size` to reduce chunk count
3. Set `rag_spaces_max_chunks_per_document` lower to reject oversized documents
4. Monitor `rag_embedding_tokens_total` by operation (index)

### Reindexation fails

1. Check Redis connectivity
2. Look for `rag_reindex_document_failed` in logs
3. Check whether missing originals still have stored passages; restore originals for download/attachment, while reindex can reuse those passages.
4. Read the durable rebuild status; allow token-owned coordination to expire after a stopped worker. Resume the same target instead of deleting a live owner's Redis key.
