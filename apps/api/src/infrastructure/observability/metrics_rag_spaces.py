"""
Prometheus metrics for the RAG Spaces domain.

Follows RED methodology (Rate, Errors, Duration) pattern
from metrics_attachments.py and metrics_voice.py.

Covers:
- Document processing pipeline (upload → chunk → embed → ready)
- Retrieval performance (semantic + BM25 hybrid search)
- Space lifecycle (create, delete, toggle)

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from typing import Literal, get_args

from prometheus_client import Counter, Gauge, Histogram

from src.core.constants import RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT
from src.infrastructure.observability.series_at_zero import export_at_zero

#: The durable jobs the reapers recover (``domains/rag_spaces/reapers.py``).
RecoveredJobType = Literal["document", "sync", "mail_sync"]
#: What a recovery did with a job.
RecoveryOutcome = Literal["requeued", "failed"]
#: How a system space's indexation ended (``domains/rag_spaces/system_indexer.py``).
SystemIndexationStatus = Literal["success", "error", "skipped"]

# ============================================================================
# Document Processing Metrics
# ============================================================================

rag_documents_processed_total = Counter(
    "rag_documents_processed_total",
    "Total RAG documents processed (chunking + embedding)",
    ["status"],  # status: success|error
)

rag_document_processing_duration_seconds = Histogram(
    "rag_document_processing_duration_seconds",
    "RAG document processing pipeline duration (extract → chunk → embed → persist)",
    buckets=[1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0, 300.0],
)

# Durable-job recovery (audit F001): jobs the reaper requeued or dead-lettered.
rag_jobs_recovered_total = Counter(
    "rag_jobs_recovered_total",
    "RAG durable jobs handled by the recovery reaper",
    ["job_type", "outcome"],
)
# RagSourceRecoveryLoop reads a recovery from the first one (ADR-119).
export_at_zero(
    rag_jobs_recovered_total,
    job_type=get_args(RecoveredJobType),
    outcome=get_args(RecoveryOutcome),
)

rag_document_chunks_total = Histogram(
    "rag_document_chunks_total",
    "Number of chunks produced per document",
    buckets=[1, 5, 10, 25, 50, 100, 200, 500],
)

rag_document_upload_size_bytes = Histogram(
    "rag_document_upload_size_bytes",
    "Size of uploaded RAG documents in bytes",
    ["content_type"],  # content_type: text/plain|application/pdf|...
    buckets=[1024, 10240, 102400, 524288, 1048576, 5242880, 10485760, 20971520],
)

# ============================================================================
# Retrieval Metrics
# ============================================================================

rag_retrieval_requests_total = Counter(
    "rag_retrieval_requests_total",
    "Total RAG retrieval requests",
    ["has_results"],  # has_results: true|false
)

rag_retrieval_duration_seconds = Histogram(
    "rag_retrieval_duration_seconds",
    "RAG retrieval duration (embed query + semantic search + BM25 + fusion)",
    buckets=[0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0],
)

rag_retrieval_chunks_returned = Histogram(
    "rag_retrieval_chunks_returned",
    "Number of chunks returned per retrieval request",
    buckets=[0, 1, 2, 3, 5, 8, 10, 15, 20],
)

rag_retrieval_skipped_total = Counter(
    "rag_retrieval_skipped_total",
    "Total RAG retrieval requests skipped (no active spaces or reindexing)",
    ["reason"],  # reason: no_active_spaces|reindex_in_progress|error
)

# ============================================================================
# Embedding Metrics (RAG-specific, complements tracked_embeddings.py)
# ============================================================================

rag_embedding_tokens_total = Counter(
    "rag_embedding_tokens_total",
    "Total tokens consumed by RAG embedding operations",
    ["operation"],  # operation: index
)

# ============================================================================
# Space Lifecycle Metrics
# ============================================================================

# The counts below (and the two ``*_sources_total_count`` further down) have ONE writer:
# the periodic sync, which reads an aggregate in the database
# (``table_volume_metrics.sync_space_census``, ADR-185). Moved by ``inc()`` / ``dec()`` at
# each event, as they were until 2026-12-04, they restarted from zero with every worker
# and went negative on the deletion of an older row. Every worker sets the same figure,
# so the latest reading is the value (``mostrecent``): ``livesum`` would multiply it by the
# worker count, and ``mostrecent`` refuses ``inc()`` / ``dec()`` — which is the point.

rag_spaces_active_count = Gauge(
    "rag_spaces_active_count",
    "Knowledge spaces owned by an account and switched on, counted in the database",
    multiprocess_mode="mostrecent",
)

rag_spaces_total_count = Gauge(
    "rag_spaces_total_count",
    "Knowledge spaces owned by an account, counted in the database",
    multiprocess_mode="mostrecent",
)

rag_documents_total_count = Gauge(
    "rag_documents_total_count",
    "Documents held by the accounts' knowledge spaces, counted in the database",
    ["status"],  # status: pending|processing|ready|error|reindexing
    multiprocess_mode="mostrecent",
)

# ============================================================================
# Reindex Metrics
# ============================================================================

rag_reindex_runs_total = Counter(
    "rag_reindex_runs_total",
    "Total reindexation runs triggered",
    ["status"],  # status: started|completed|failed
)

rag_reindex_documents_total = Counter(
    "rag_reindex_documents_total",
    "Total documents processed during reindexation",
    ["status"],  # status: success|error
)

# Generational continuity (AC-001): per-space flip outcomes during a
# same-dimension reindex. ``flipped`` = the space switched to the new generation
# and its old chunks were reclaimed; ``deferred`` = still building/failed, kept
# serving the stable old generation; ``failed`` = the flip transaction errored.
rag_reindex_space_flips_total = Counter(
    "rag_reindex_space_flips_total",
    "RAG generational per-space flip outcomes (AC-001 continuity)",
    ["outcome"],  # outcome: flipped|deferred|failed
)

# ============================================================================
# Drive Sync Metrics
# ============================================================================

rag_drive_sync_runs_total = Counter(
    "rag_drive_sync_runs_total",
    "Total Drive folder sync runs by status",
    ["status"],  # status: started|completed|error
)

rag_drive_sync_duration_seconds = Histogram(
    "rag_drive_sync_duration_seconds",
    "Duration of Drive folder sync operations",
    buckets=[5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0],
)

rag_drive_sync_files_total = Counter(
    "rag_drive_sync_files_total",
    "Total files processed during Drive sync by result",
    ["result"],  # result: synced|skipped|failed|deleted
)

# Counted in the database, like the space counts above (ADR-185).
rag_drive_sources_total_count = Gauge(
    "rag_drive_sources_total_count",
    "Drive folders linked to a knowledge space, counted in the database",
    multiprocess_mode="mostrecent",
)

# Mail source (ADR-262): a Gmail label's threads indexed as documents.
rag_mail_sync_runs_total = Counter(
    "rag_mail_sync_runs_total",
    "Total Gmail label sync runs by status",
    ["status"],  # status: started|completed|error
)

rag_mail_sync_threads_total = Counter(
    "rag_mail_sync_threads_total",
    "Total threads processed during a label sync by result",
    ["result"],  # result: synced|skipped|failed|deleted
)

# Counted in the database, like the space counts above (ADR-185).
rag_mail_sources_total_count = Gauge(
    "rag_mail_sources_total_count",
    "Mail labels linked to a knowledge space, counted in the database",
    multiprocess_mode="mostrecent",
)

rag_mail_push_index_total = Counter(
    "rag_mail_push_index_total",
    "Gmail push notifications turned into incremental indexing of label sources",
    ["outcome"],  # outcome: indexed|nothing|no_source|locked|resynced|error
)

# ============================================================================
# Kept answers projected into the knowledge space (2026-09-16 design, part A)
# ============================================================================

bookmark_index_total = Counter(
    "bookmark_index_total",
    "Projections of a kept answer into the « Kept answers » knowledge space, by outcome",
    ["outcome"],  # outcome: indexed|error|deferred|disabled|contended
)

# ============================================================================
# System RAG Spaces Metrics
# ============================================================================

rag_system_indexation_total = Counter(
    "rag_system_indexation_total",
    "Total system RAG space indexations triggered",
    ["space_name", "status"],
)
# The indexation runs at boot, before the first scrape: only a series that already
# existed in the previous life lets SystemKnowledgeIndexationFailing read a failure
# as a rise (ADR-119).
export_at_zero(
    rag_system_indexation_total,
    space_name=(RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT,),
    status=get_args(SystemIndexationStatus),
)

rag_system_indexation_duration_seconds = Histogram(
    "rag_system_indexation_duration_seconds",
    "System RAG space indexation duration",
    buckets=[1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
)

rag_system_retrieval_total = Counter(
    "rag_system_retrieval_total",
    "Total system RAG context retrievals",
    ["has_results"],  # has_results: true|false
)

# ============================================================================
# Datasets: documents transcribed into records
# ============================================================================

rag_dataset_documents_total = Counter(
    "rag_dataset_documents_total",
    "Documents asked to be transcribed into records, by what became of each "
    "(rag_spaces.datasets.transcription.outcome_of): whole (every line of the document "
    "is held), repaired (held after ONE repair), unresolved (no record holds some of its "
    "lines: the data keeps them as written, which the result says), or the reason it was left "
    "untranscribed (empty, failed, refused, usage_limit, out_of_time, too_long). A "
    "rising share of unresolved means documents the transcription does not fit: prose, "
    "or a layout its reading flattens",
    ["outcome"],
)
