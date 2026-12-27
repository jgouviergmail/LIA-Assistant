# ADR-150: RAG generational continuity during reindexing

**Status**: ✅ IMPLEMENTED (2026-07-25)
**Date**: 2026-07-25
**Deciders**: jgouvier + Claude
**Current decision (owner approval, 2026-11-21)**: retain coexistence of full-precision model/dimension generations, with measured lookup-performance correction. The fixed-dimension maintenance policy below is historical. The generation lookup index is a forward migration; production deployment and end-to-end capacity qualification are separate from local validation.
**Technical Story**: Quality audit 2026-07-24, finding AC-001. `retrieval.py` read the global Redis flag `rag_reindex_in_progress` and returned `None` for every user-space search during reindexing. Changing the embedding model therefore suspended document search globally.

## Historical context (2026-07-25)

At the time, `start_reindexation` replayed each document through `process_document` after a model change. Publication replaced its chunks atomically: delete, then insert, in one transaction. Each completed document retained only its new generation.

Simply filtering searches to the old model would therefore make each rebuilt document disappear: its old chunks had been removed and its new ones would be filtered out. Global suspension avoided this progressive gap at the cost of full unavailability.

Two storage facts shaped the original decision:

- No uniqueness constraint on `(document_id, chunk_index)` prevented keeping two generations.
- The column was `vector(N)`, whose fixed type modifier forbids mixed dimensions. This is a restriction of that column declaration, not of an unbounded pgvector `vector` column.

## Decision (2026-07-25; dimension policy superseded below)

**Side-by-side generations with a durable serving pointer per space, for equal dimensions:**

- `rag_spaces.serving_embedding_model` ([migration `c1d2e3f4a5b6`](../../apps/api/alembic/versions/2026_07_25_0700-c1d2e3f4a5b6_add_rag_space_serving_model.py)) named the model used both for query embeddings and passage filtering. `NULL` meant steady state, with no model filter.
- Admission pinned the old model in the same transaction as the durable requeue. Processing deleted only target-generation chunks, retaining the serving ones. Both the drainer and reaper read the persisted pointer.
- Once every document was ready on the target, one transaction cleared the pointer and removed old chunks. Writer atomicity was proven; the later real-reader amendment below closes the separate read-snapshot gap.
- A failed or interrupted rebuild retained its serving data. The reaper rebuilt queued documents and completed a pending flip after restart.
- Retrieval grouped active spaces by serving model, embedded the query with each model, filtered its passages and merged the results. The initial steady-state path used one group with no model filter; current readers instead resolve and filter complete stored identities.

**Accepted temporary invisibility for new uploads during a transition:** a newly uploaded document was built with the target model and became searchable after the flip. Reindex status exposed the transition; no additional rebuild at the flip was needed.

**Dimension changes explicitly required maintenance (AC-001b).** The original decision retained the destructive path: delete chunks, alter the fixed-width column and rebuild HNSW, with a durable requeue for recovery. Side-by-side continuity applied only when the dimensions matched. This was an intentional operating policy, superseded by the owner's 2026-11-21 decision below; it is no longer the procedure to execute.

## Consequences

### Amendment 2026-11-21 — the real reader crosses the embedding wait safely

The repository proofs did not exercise a whole request whose query embedding was
in flight during a flip. A real PostgreSQL interleaving showed an old serving
pointer read before embedding and no old chunks after it, despite the atomic
writer. PostgreSQL also observed the reader idle in transaction during embedding.

The reader now owns short sessions. It closes the initial scope read before any
provider wait, completes the embeddings, then revalidates scope and reads chunks
and the lexical corpus in one repeatable-read snapshot. A flip before that
snapshot causes a bounded rebuild with the newly served model; a flip after the
snapshot leaves its old rows visible for that read. The bound is
`RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS`. Continued changes and semantic SQL failures
raise, rather than being presented as empty results. A `NULL` serving pointer is
resolved from actual stored model/dimension identities, and every search filters to its complete identity.

The real-reader proofs are in
[`test_retrieval_continuity.py`](../../apps/api/tests/integration/domains/rag_spaces/test_retrieval_continuity.py).
The dimension-change policy is superseded by the next amendment.

### Historical consequences (2026-07-25; dimension limitation superseded)

- User search stayed available during same-dimension model transitions, with no global suspension.
- Native PostgreSQL tests covered serving during construction, flip and reclamation, deferred flip after failure, reaper recovery and repository transitions: [test_reindex_generational.py](../../apps/api/tests/integration/domains/rag_spaces/test_reindex_generational.py).
- Processing read the space's serving pointer; `rag_reindex_space_flips_total{outcome}` exposed flips.
- Dimension changes still required maintenance. System-space indexing remained a separate producer.


### Amendment 2026-11-21 — dimensions coexist, and a rebuild has durable authority

The general coordinator deleted every passage before a dimension change and
held only an ownerless expiring Redis flag. Native PostgreSQL reproductions
showed destruction of the last good copy, including an owned source document,
and a stale coordinator clearing another serving pin. Separate cache tests
proved that model-only identities reused vectors at the wrong dimensionality.

`generations.py` defines the immutable model/dimension pair and `SpaceRebuild`.
`generation_repository.py` persists the target and serving identities under the
shared account-before-space fence. `embedding_rebuild_id` on a document proves
publication by that exact attempt, including a same-model refresh. Processing
captures the target before the provider wait and revalidates it at publication.
Configuration changes cannot relabel an in-flight vector or alter a persisted
target. A live source owner is never reset by admission; the reaper queues its
result only after ownership ends. A stale flip cannot clear a different attempt.

Migration `e92b1c3d7a60` removes the vector type modifier without deleting data.
Old and new dimensions coexist at full precision, with dimension-qualified
partial HNSW indexes within the provider-independent pgvector index bound and
exact search above it. Those runtime-owned expression indexes cannot round-trip
through ORM metadata; the schema-drift policy recognizes their bounded dimension
family on `rag_chunks` only. Populated migration tests retain actual vector/text
values through upgrade and refuse unfinished, mixed-width or oversized downgrade.
The ordinary migration replay and structural-equivalence gate still apply.

The provider's ANN scan applies SQL filters after scanning neighbours. A real
HNSW execution returned no serving passage when closer shadow vectors consumed
its scan. An underfilled result now executes an exact filtered ordering within
the reader's same snapshot. This keeps the fast approximate path for a full
candidate page and prevents unrelated generations/accounts from proving a false
empty result. It does not claim perfect recall for a full approximate page.

Redis coalesces drainers using the shared token-owned `held_claim`, renewed during
the whole provider wait; progress writes compare that same owner. Losing it stops
the drainer and cannot clear successor state. SQL attempts and document leases
remain the publication authority if Redis is unavailable. Status reads unfinished
work from SQL. The CLI receives an explicit completion verdict.

The deployment transition stops old workers before the migration and restarts the
new version afterward: old code still has the destructive path, so mixed-version
rolling execution is unsupported. The independent system-FAQ indexer remains a
separate producer; these changes do not certify its spend or transaction lifetime.

Proofs: `test_generation_rebuild_journey.py`, `test_reindex_preserves_serving.py`,
`test_generation_migration.py`, `test_retrieval_continuity.py` and
`test_embedding_generation_identity.py`. They cover native SQL/Redis boundaries;
external embedding providers are replaced at their client boundary.

### Owner decision 2026-11-21 — retain coexistence, correct metadata lookup cost

The owner reviewed the alternatives and chose to retain mixed-dimensional
coexistence with a performance correction. Same-dimension continuity was already
this ADR's decision; the earlier review had extended the dimension policy without
prior approval. This amendment records the explicit decision, rather than
retroactively treating the extension as an existing requirement.

**Measured defect.** Enumerating stored generations used `DISTINCT` over
`vector_dims(embedding)`. Each retrieval performed that read twice, before the
provider wait and inside the validated snapshot. Two read-only production plans
on 2026-11-21 examined 38,301 passages for four metadata rows and took 507.240 ms
and 673.375 ms, with no shared disk reads. These are individual SQL samples,
not API latency percentiles. Removing snapshot revalidation would trade away
correctness; caching identities separately would add invalidation duties.

**Correction.** Migration `f03c2d4e8b71` adds the compact B-tree expression index
`ix_rag_chunks_generation` on `(space_id, embedding_model, vector_dims(embedding))`.
`RAGGenerationRepository.stored_generations` uses a recursive SQL query to seek
the next strictly greater identity, skipping duplicate passages. Both query terms
carry the same requested spaces. All identities come from one database statement
and snapshot, including uncommitted changes visible to the owning transaction.
There is no second registry, trigger, provider call or cache. PostgreSQL maintains
the derived index on insert, update and delete. The two reader snapshots remain;
the retrieval-duration histogram now includes the initial scope read as well.

An index alone was tested and rejected: PostgreSQL still scanned the synthetic
corpus. Seeking distinct identities uses work proportional to the number of
identities and index traversal, rather than detoasting every passage. The native
regression test executes the repository's actual SQL, checks the complete result
and counts rows visited in `EXPLAIN ANALYZE` at two corpus sizes. It does not
force a planner path or assert a noisy wall-clock deadline. It also exercises
mixed dimensions for one model, quoted names, duplicate/empty scopes, inserts,
updates and removals. The populated migration round-trips without changing the
vectors or rewriting the table. Proof:
[`test_generation_metadata.py`](../../apps/api/tests/integration/domains/rag_spaces/test_generation_metadata.py).

**Local before/after measurement (2026-11-21).** On the same disposable
PostgreSQL/pgvector instance, 40,000 synthetic, non-compressible full-precision
vectors produced four identities. Five `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON,
TIMING OFF)` samples per variant measured the old query and the statement
actually emitted by the corrected repository. Other validation tasks were
running on the host; these are comparative SQL measurements, not a production
latency guarantee or a whole-request benchmark.

| Measurement | Previous discovery | Indexed identity discovery |
|---|---:|---:|
| SQL execution, five samples | 301.040–397.318 ms | 0.161–0.272 ms |
| Median SQL execution | 325.788 ms | 0.178 ms |
| Sum of rows processed across plan nodes | 80,004 | 30 |

The actual forward migration built the additional index in 315.856 ms; its
size was 303,104 bytes on this corpus. Every passage remained present and the
repository returned the same four identities. The experiment rolled back its
schema and data. These figures do not predict index-build time on a larger or
busier deployment; the automated regression gate holds actual work, not time.
It bounds fetched rows, not B-tree page visits or traversal of dead index
entries. A second measurement at one tenth of the corpus size still fetched
the same rows but touched fewer index/storage buffers; constant-time execution
for every corpus is not claimed.

**Consequences and operating limits.**

Production verification on 2026-11-21: the deployment task completed with exit
0, migrated through `f03c2d4e8b71` to `a14d3e5f9c82`, and retained 40,977
passages with all seven RAG indexes valid. Five read-only query-plan samples
over the deployment's 22 spaces returned 18 stored identities through
`ix_rag_chunks_generation`: median SQL execution 3.233 ms, range 2.873–16.926 ms.
This scope differs from the four-identity local experiment above; it is not an
end-to-end RAG latency or an exact production speedup ratio. The four API workers
became ready in approximately 131 seconds, with no restart or startup failure
observed. FAQ ownership and spend corrections are recorded separately in
[ADR-162](ADR-162-System-Knowledge-Indexation-Single-Writer.md) and
[ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md).

- Serving data stays available while a different identity is built. A refresh
  of the identical model/dimension pair still replaces passages atomically per
  document; it is not a second immutable whole-space snapshot.
- Coexistence temporarily retains both corpora and their indexes. Storage and
  write amplification remain real costs; unused dimension indexes are not
  automatically retired. Removing rows does not immediately return all disk
  space to the operating system.
- The metadata index adds a small derived entry per passage. Its ordinary,
  transactional build blocks table writes while building, so apply it in the
  deployment's stopped-writer window. It neither rewrites the vector column nor
  rebuilds HNSW. Downgrade removes only this index and leaves every generation.
  Serial index construction is transaction-local; it does not change the
  instance's global parallel-maintenance setting.
- Dynamic HNSW creation is also ordinary DDL and may block writes. Larger
  dimensions beyond the HNSW bound keep exact search. An underfilled approximate
  result may trigger an exact scan. Those costs are not eliminated by faster
  metadata discovery, and need capacity measurements for the intended corpus.
- A search embeds once per distinct served identity, subject to its existing
  identity-aware query cache. The correction adds no model calls or token use.
  A cold multi-generation request can still cost more than a single-generation
  request. The system-FAQ producer and overall spend qualification remain separate.

**Alternatives considered.** Return to fixed dimensions and explicit dimension
maintenance: simpler indexing, but the owner chose continuous serving through
dimension transitions. A persisted generation registry/cache: cheaper lookup,
but every writer and deleter would acquire another consistency obligation. A
stored generated dimension column: possible, but a table rewrite and extra row
storage are unnecessary for the measured problem. Separate generation tables or
partitions: useful only with a demonstrated scale need; they add routing and
retirement machinery. None is introduced by this correction.

The query follows PostgreSQL's documented
[loose index scan pattern](https://wiki.postgresql.org/wiki/Loose_indexscan).
An expression index does not automatically make `DISTINCT` an index-only scan;
see [PostgreSQL's index-only scan limitations](https://www.postgresql.org/docs/16/indexes-index-only-scans.html).

### Owner decision 2026-11-21 — cache lexical indices by SQL corpus revision

> **Superseded 2026-12-21** (ADR-242 amendment 2026-12-21): the lexical road reads the
> passages' words in the database, so no in-memory index remains to keep fresh. Migration
> `22910f87dbba` drops `rag_corpus_revisions`, its two functions and five triggers (its
> downgrade restores them as `b25e4f6a0d93` created them); the proofs named below were
> retired with the code they covered, `test_corpus_revision_retirement.py` proves the drop
> and the way back. The text below records the decision as it stood.

The load qualification showed that a warm BM25 index still reloaded every passage text on
every query. The owner approved a SQL revision per space, advanced in the same transaction
as passage changes, to remove that work while retaining coexistence and access controls.

Migration `b25e4f6a0d93` adds `rag_corpus_revisions`, one row identified by its space. A
separate row avoids taking the parent space lock after a document/chunk writer has acquired
its own locks. Statement-level PostgreSQL triggers advance affected spaces on INSERT,
UPDATE (both sides of a move), DELETE and TRUNCATE. New spaces get an initial revision;
existing spaces are seeded during the additive migration. Revision rows cascade with their
space. Batch statements advance once per space, with revision locks taken in UUID order.
Rollback reverts both contents and revision. The migration briefly excludes concurrent
space/chunk writes while installing that authority; it neither rewrites nor removes passages.

The real reader still authenticates the active scope and captures generation identities,
revisions and semantic candidates in one repeatable-read snapshot after embedding. It
then closes SQL before lexical work. An exact cached revision needs no corpus text query.
On a miss, one in-process single-flight loader owns another short snapshot, verifies those
same revisions and reads the matching model/dimension corpus. It closes SQL before index
construction; construction and scoring run outside the event loop. Scores normalize over
the whole corpus, with bonuses allocated only for already admitted semantic candidates.

If a cold loader finds that its revision has changed, the original semantic snapshot is
kept with no lexical bonus, following the existing lexical-unavailability policy. It never
mixes indices from different snapshots or restarts a paid embedding merely to refresh a
bonus. A warm old revision remains usable by the already captured old snapshot. Every new
request revalidates ownership and active spaces before looking at the cache.

The existing bounded BM25 LRU is reused, with one entry per owner/generation; scope and SQL
revisions form the exact identity. A new version replaces the previous entry. Concurrent
readers share cold loading within one worker; independent workers each own their bounded
index. Per-space revisions deliberately invalidate all cached generations of a changed
space, including when a shadow generation changes. More selective revision granularity is
not introduced. No full-text re-read or content hash is needed on an unchanged warm hit.

Native proofs: `test_bm25_revision_cache.py`, `test_bm25_revision_lifecycle.py`,
`test_corpus_revision_migration.py`, and the
existing unchanged continuity assertions in `test_retrieval_continuity.py`. They cover warm
SQL work, committed invalidation, rollback, concurrent readers/writers, owner/active scope,
populated upgrade, bulk changes, moves, cascades and downgrade. A cancelled cold waiter
leaves its sibling's shared build usable; actual `pg_stat_activity` shows no transaction
held during the paused CPU build. Concurrent chunk writing and space deletion exercise
the real blocking relationship and finish without reversing the lock order.

Local capacity comparison on 2026-11-22: the same 40,000 synthetic passages, two served
generations, four API processes (4 CPU / 6 GiB) and isolated PostgreSQL (2 CPU / 2 GiB),
with 32 concurrent readers. Provider latency is synthetic; the installed SDK, SQL, Redis
and accounting are real. Both runs produced exactly 128 successful SDK requests and 128
ledger rows, without foreign-account passages.

| Query phase | Before p95 | After p95 | Before requests/s | After requests/s |
|---|---:|---:|---:|---:|
| Cold query embedding | 14.371 s | 5.113 s | 2.22 | 6.25 |
| Cached query embedding | 12.114 s | 3.898 s | 2.62 | 8.19 |
| Distinct queries | 10.451 s | 4.466 s | 3.03 | 7.13 |

The phase labels describe the query-embedding cache; the lexical index stays warm after
its first build. Separate SQL-observed tests prove zero corpus-text reads on warm hits.
These are bounded local stress measurements, not a production SLA or a provider-latency
measurement. Exact vector-search fallbacks, per-worker index memory and coarse invalidation
remain real costs. The full migration replay, parent downgrade/upgrade, structural ORM
comparison and Alembic check passed on a disposable database. Current-snapshot global
gates remain open at this checkpoint; the feature is not declared production-qualified here.
