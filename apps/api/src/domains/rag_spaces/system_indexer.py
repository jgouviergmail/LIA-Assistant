"""
System RAG Space indexer.

Indexes system knowledge Markdown files (docs/knowledge/*.md) into
system RAG spaces for app self-knowledge (FAQ, help content).

Pipeline: parse markdown → embed → store chunks.
Does NOT reuse process_document() which is designed for user uploads.

Phase: evolution — System RAG Spaces (App Self-Knowledge)
Created: 2026-03-19
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, TypedDict
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    RAG_SPACES_SYSTEM_EMBEDDING_USER_ID,
    RAG_SPACES_SYSTEM_FAQ_DESCRIPTION_DEFAULT,
    RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT,
    RAG_SPACES_SYSTEM_INDEX_EMBED_RETRY_BASE_SECONDS,
)
from src.core.exceptions import BaseAPIException, UsageLimitExceededError
from src.domains.rag_spaces.embedding import get_rag_embeddings
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation
from src.domains.rag_spaces.models import RAGChunk, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.repository import (
    RAGChunkRepository,
    RAGDocumentRepository,
)
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.rag_spaces.source_worker_runtime import source_worker_external
from src.domains.rag_spaces.system_index_claim import SystemIndexClaim
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.llm.embedding_batches import embedding_document_batches
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    restore_embedding_context,
    set_embedding_context,
)
from src.infrastructure.llm.embedding_errors import (
    embedding_retry_reason as _retry_reason,
)
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_system_indexation_duration_seconds,
    rag_system_indexation_total,
)

if TYPE_CHECKING:
    from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings

logger = get_logger(__name__)


class FAQChunk(TypedDict):
    """The parsed FAQ entry shared by rendering, embedding and persistence."""

    question: str
    answer: str
    section: str
    metadata: dict[str, str]


class _CorpusVerdict(NamedTuple):
    """Outcome of judging a stored corpus against the knowledge files.

    ``stored_chunks`` and ``stored_documents`` are None when the content hash
    already settled the question, so the counts were never queried — which is
    also how the caller tells "the files changed" apart from "the files did not
    change but the corpus is wrong".
    """

    is_current: bool
    stored_chunks: int | None
    stored_documents: int | None


class SystemSpaceIndexer:
    """Indexes system knowledge Markdown files into system RAG spaces.

    Uses RAGSpaceService for space lifecycle (create, update hash) and
    repositories directly for bulk chunk operations.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.service = RAGSpaceService(db)
        # Direct repo access for bulk operations not covered by service
        self.doc_repo = RAGDocumentRepository(db)
        self.chunk_repo = RAGChunkRepository(db)

    async def index_faq_space(self) -> dict:
        """Parse docs/knowledge/*.md, embed, and store chunks.

        Every worker may enter at boot. A short ``FOR UPDATE SKIP LOCKED``
        transaction commits a unique owner and a renewable deadline. Network
        calls hold no SQL transaction; publication checks that same owner under
        a row lock before atomically replacing the complete corpus. A stopped
        or superseded worker cannot overwrite its successor (ADR-162).

        The previous corpus keeps serving throughout embedding and on failure.
        Quotas are checked before every batch attempt; completed earlier batches
        remain accounted even when a later batch is refused.

        Returns:
            Dict with keys: status, chunks_created, content_hash, space_id, and
            "reason" when skipped. status is one of: "success", "skipped",
            "error".
        """
        # monotonic, not wall clock: this measures a duration that is observed
        # into a Prometheus histogram, and a clock step during boot (NTP settling
        # on the production host) would otherwise record a negative one.
        start_time = time.monotonic()
        space_name = RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT
        generation = configured_generation()
        claim: SystemIndexClaim | None = None

        try:
            knowledge_dir = self._resolve_knowledge_dir()
            if not knowledge_dir.is_dir():
                logger.warning(
                    "system_indexer_knowledge_dir_missing",
                    path=str(knowledge_dir),
                )
                rag_system_indexation_total.labels(space_name=space_name, status="error").inc()
                return {
                    "status": "error",
                    "error": f"Knowledge directory not found: {knowledge_dir}",
                    "chunks_created": 0,
                    "content_hash": "",
                }

            # 1. Compute content hash
            current_hash = self.compute_content_hash(knowledge_dir)

            # 2. Get or create system space
            space = await self.service.space_repo.get_system_space_by_name(space_name)
            if not space:
                space = await self._create_or_adopt_space(space_name)

            space_id = space.id

            # 3. Parse before claiming. Local file I/O, and the hash above already
            #    read every byte — but it gives us the expected corpus size, which
            #    the staleness check needs.
            all_chunks = self._parse_all_markdown(knowledge_dir)
            if not all_chunks:
                logger.warning("system_indexer_no_chunks_parsed", space_name=space_name)
                rag_system_indexation_total.labels(space_name=space_name, status="error").inc()
                return {
                    "status": "error",
                    "error": "No chunks parsed from knowledge files",
                    "chunks_created": 0,
                    "content_hash": current_hash,
                }

            # 4. Staleness check on the row we just read. It is what makes a
            #    no-op boot report "up_to_date" on every worker instead of
            #    three of them reporting a contended claim over no work at all.
            if (
                space.embedding_rebuild is None
                and (await self._assess_corpus(space, current_hash, len(all_chunks))).is_current
            ):
                return self._skipped(space_name, space_id, current_hash, "up_to_date")

            # 5. Claim the re-indexation. A worker that loses this does nothing.
            claim = await SystemIndexClaim.take(self.db, space_id, generation)
            if claim is None:
                logger.info(
                    "system_indexer_claim_declined",
                    space_name=space_name,
                    space_id=str(space_id),
                )
                rag_system_indexation_total.labels(space_name=space_name, status="skipped").inc()
                return {
                    "status": "skipped",
                    "reason": "claimed_by_another_worker",
                    "chunks_created": 0,
                    "content_hash": current_hash,
                    "space_id": str(space_id),
                }

            # 6. Re-check under the claim: the winner of a previous round may have
            #    committed between our read at step 4 and our claim at step 5.
            claimed = await claim.require(self.db)
            verdict = await self._assess_corpus(claimed, current_hash, len(all_chunks))
            await self.db.commit()
            if verdict.is_current:
                return self._skipped(space_name, space_id, current_hash, "up_to_date")

            # Reported once, here, by the single worker that will act on it: an
            # unchanged hash over the wrong number of rows is a repair, not a
            # routine refresh, and a silent self-repair would hide a recurring
            # cause.
            if verdict.stored_chunks is not None:
                logger.warning(
                    "system_indexer_corpus_diverged",
                    space_name=space_name,
                    stored_chunks=verdict.stored_chunks,
                    expected_chunks=len(all_chunks),
                    stored_documents=verdict.stored_documents,
                    expected_documents=1,
                    remediation="re-indexing to restore exactly one chunk per parsed entry",
                )

            # 7. Build the candidate without any SQL transaction or serving-row
            #    mutation. Renewal failure cancels and joins this operation.
            vectors = await source_worker_external(
                partial(self._embed_corpus, all_chunks, generation), renewal=claim.renew
            )

            chunks_created = await self._publish_corpus(claim, current_hash, all_chunks, vectors)

            duration = time.monotonic() - start_time
            rag_system_indexation_total.labels(space_name=space_name, status="success").inc()
            rag_system_indexation_duration_seconds.observe(duration)

            logger.info(
                "system_indexer_complete",
                space_name=space_name,
                chunks_created=chunks_created,
                content_hash=current_hash,
                duration_seconds=round(duration, 2),
            )

            return {
                "status": "success",
                "chunks_created": chunks_created,
                "content_hash": current_hash,
                "space_id": str(space_id),
            }

        except UsageLimitExceededError:
            await self.db.rollback()
            rag_system_indexation_total.labels(space_name=space_name, status="skipped").inc()
            raise
        except Exception as e:
            rag_system_indexation_total.labels(space_name=space_name, status="error").inc()
            logger.error(
                "system_indexer_failed",
                space_name=space_name,
                error_type=type(e).__name__,
            )
            logger.debug("system_indexer_failure_details", exc_info=e)
            raise

        finally:
            if claim is not None:
                await finish_owned_task(asyncio.create_task(self._release_claim(claim)))

    async def _release_claim(self, claim: SystemIndexClaim) -> None:
        """Release local SQL before the joined attempt closes on its own transaction."""
        await self.db.rollback()
        await claim.close()

    async def _publish_corpus(
        self,
        claim: SystemIndexClaim,
        content_hash: str,
        chunks: list[FAQChunk],
        vectors: list[list[float]],
    ) -> int:
        """Swap a complete corpus and release its exact owner in one transaction."""
        space = await claim.require(self.db)
        await self.chunk_repo.delete_by_space(claim.space_id)
        for document in await self.doc_repo.get_all_for_space(claim.space_id):
            await self.doc_repo.delete(document)
        await self.db.flush()
        system_doc = await self.doc_repo.create(
            {
                "space_id": claim.space_id,
                "user_id": None,
                "filename": f"{RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT}.md",
                "original_filename": f"{RAG_SPACES_SYSTEM_FAQ_NAME_DEFAULT}.md",
                "file_size": 0,
                "content_type": "text/markdown",
                "status": RAGDocumentStatus.READY,
                "chunk_count": len(chunks),
                "embedding_model": claim.rebuild.target.model,
            }
        )
        count = await self._store_chunks(
            chunks, vectors, claim.space_id, system_doc.id, claim.rebuild.target
        )
        space.embedding_rebuild = None
        space.system_index_lease_expires_at = None
        space.serving_embedding_model = None
        await self.service.update_system_space_hash(claim.space_id, content_hash)
        return count

    async def _embed_corpus(
        self, all_chunks: list[FAQChunk], generation: EmbeddingGeneration
    ) -> list[list[float]]:
        """Attribute and validate a complete candidate before any serving row is changed."""
        previous_context = get_embedding_context()
        set_embedding_context(
            user_id=RAG_SPACES_SYSTEM_EMBEDDING_USER_ID,
            session_id="system_rag_index",
        )
        try:
            vectors = await self._embed_chunk_texts(self._chunk_texts(all_chunks), generation)
        finally:
            restore_embedding_context(previous_context)

        if len(vectors) != len(all_chunks) or any(
            len(vector) != generation.dimensions for vector in vectors
        ):
            raise ValueError("System embedding result does not match the captured generation")

        return vectors

    async def _assess_corpus(
        self, space: RAGSpace, current_hash: str, expected_chunks: int
    ) -> _CorpusVerdict:
        """Judge whether the stored corpus is both up to date *and* intact.

        A matching hash is not sufficient, and assuming it was is what would have
        frozen the production damage in place: the space carried the correct hash
        over 807 chunks and 3 documents for 269 parsed entries — the residue of
        four workers indexing concurrently — so a hash-only check skipped every
        boot and the triplicated corpus would have served for good. Counting what
        is actually stored turns the next boot into the repair.

        It also covers an insert that died halfway: fewer chunks than entries is
        just as wrong as more, and equally invisible to a hash.

        Deliberately silent. This runs twice per indexation — once before the
        claim, once under it — so reporting from here would file the same
        divergence up to five times across four workers for a single event. The
        caller reports once, where the repair is decided.

        Args:
            space: Space to inspect.
            current_hash: Hash of the knowledge files on disk.
            expected_chunks: Number of entries parsed from those files.

        Returns:
            The verdict, with the observed counts when they were consulted.
        """
        if space.content_hash != current_hash:
            return _CorpusVerdict(is_current=False, stored_chunks=None, stored_documents=None)

        stored_chunks = await self.chunk_repo.count_for_space(space.id)
        stored_documents = await self.doc_repo.count_for_space(space.id)
        return _CorpusVerdict(
            is_current=stored_chunks == expected_chunks and stored_documents == 1,
            stored_chunks=stored_chunks,
            stored_documents=stored_documents,
        )

    async def _create_or_adopt_space(self, space_name: str) -> RAGSpace:
        """Create the system space, adopting a concurrent creator's row instead.

        On a brand new database every worker finds no space and tries to create
        one. The partial unique index ``uq_rag_spaces_system_name`` lets exactly
        one succeed and the service turns the others' ``IntegrityError`` into a
        409 — which, left alone, made three of four workers log a failure for a
        benign race on the very first boot. The winner's row is what they wanted
        anyway.

        The outcome is re-read rather than inferred from the error's status code:
        if the space still does not exist, the failure was real and must surface.

        Args:
            space_name: Name of the system space.

        Returns:
            The created space, or the one a concurrent worker just created.

        Raises:
            BaseAPIException: When creation failed for any reason other than the
                row already existing.
        """
        try:
            return await self.service.create_system_space(
                name=space_name,
                description=RAG_SPACES_SYSTEM_FAQ_DESCRIPTION_DEFAULT,
            )
        except BaseAPIException:
            existing = await self.service.space_repo.get_system_space_by_name(space_name)
            if existing is None:
                raise
            logger.info(
                "system_indexer_adopted_concurrent_space",
                space_name=space_name,
                space_id=str(existing.id),
            )
            return existing

    @staticmethod
    def _skipped(space_name: str, space_id: UUID, content_hash: str, reason: str) -> dict:
        """Build the "nothing to do" result and record it.

        Args:
            space_name: System space name.
            space_id: System space identifier.
            content_hash: Hash of the current knowledge files.
            reason: Machine-readable cause, surfaced to the caller.

        Returns:
            The skipped result dict.
        """
        logger.info(
            "system_indexer_up_to_date",
            space_name=space_name,
            content_hash=content_hash,
        )
        rag_system_indexation_total.labels(space_name=space_name, status="skipped").inc()
        return {
            "status": "skipped",
            "reason": reason,
            "chunks_created": 0,
            "content_hash": content_hash,
            "space_id": str(space_id),
        }

    def compute_content_hash(self, knowledge_dir: Path) -> str:
        """SHA-256 hash of sorted concatenated markdown files."""
        md_files = sorted(knowledge_dir.glob("*.md"))
        hasher = hashlib.sha256()
        for f in md_files:
            hasher.update(f.read_bytes())
        return hasher.hexdigest()

    def parse_faq_markdown(self, file_path: Path) -> list[FAQChunk]:
        """Parse a single markdown file into Q/A chunks.

        Each ## heading is treated as a question, with the following text
        as the answer. Returns a list of dicts with keys:
        question, answer, section, metadata.
        """
        content = file_path.read_text(encoding="utf-8")
        lines = content.split("\n")

        # Extract section title from first # heading
        section_title = file_path.stem
        for line in lines:
            if line.startswith("# ") and not line.startswith("## "):
                section_title = line[2:].strip()
                break

        chunks: list[FAQChunk] = []
        current_question: str | None = None
        current_answer_lines: list[str] = []

        for line in lines:
            if line.startswith("## "):
                # Save previous Q/A if any
                self._flush_chunk(
                    chunks,
                    current_question,
                    current_answer_lines,
                    section_title,
                    file_path.name,
                )
                current_question = line[3:].strip()
                current_answer_lines = []
            elif current_question is not None:
                current_answer_lines.append(line)

        # Don't forget the last Q/A
        self._flush_chunk(
            chunks,
            current_question,
            current_answer_lines,
            section_title,
            file_path.name,
        )

        return chunks

    async def check_staleness(self, space_name: str) -> dict:
        """Compare stored hash vs current file hash.

        Returns:
            Dict with keys: is_stale, current_hash, stored_hash.
        """
        knowledge_dir = self._resolve_knowledge_dir()
        current_hash = self.compute_content_hash(knowledge_dir) if knowledge_dir.is_dir() else ""

        space = await self.service.space_repo.get_system_space_by_name(space_name)
        stored_hash = space.content_hash if space else None

        return {
            "is_stale": current_hash != stored_hash,
            "current_hash": current_hash,
            "stored_hash": stored_hash,
        }

    # ========================================================================
    # Private helpers
    # ========================================================================

    @staticmethod
    def _resolve_knowledge_dir() -> Path:
        """Resolve the knowledge directory path.

        Tries the configured path first (absolute or relative to CWD).
        Falls back to project-root-relative resolution for dev environments
        where CWD is apps/api/ but docs/ is at the monorepo root.
        """
        configured = Path(settings.rag_spaces_system_knowledge_dir)
        if configured.is_dir():
            return configured

        # Fallback: resolve relative to project root
        # __file__ = apps/api/src/domains/rag_spaces/system_indexer.py → 6 parents = project root
        project_root = Path(__file__).resolve().parent.parent.parent.parent.parent.parent
        fallback = project_root / settings.rag_spaces_system_knowledge_dir
        if fallback.is_dir():
            return fallback

        # Return configured path (will trigger "not found" error in caller)
        return configured

    @staticmethod
    def _flush_chunk(
        chunks: list[FAQChunk],
        question: str | None,
        answer_lines: list[str],
        section_title: str,
        filename: str,
    ) -> None:
        """Append a parsed Q/A chunk if both question and answer are present."""
        if not question or not answer_lines:
            return
        answer = "\n".join(answer_lines).strip()
        if not answer:
            return
        chunks.append(
            {
                "question": question,
                "answer": answer,
                "section": section_title,
                "metadata": {
                    "section": section_title,
                    "source": "faq",
                    "question": question,
                    "file": filename,
                },
            }
        )

    def _parse_all_markdown(self, knowledge_dir: Path) -> list[FAQChunk]:
        """Parse all markdown files in the knowledge directory."""
        all_chunks: list[FAQChunk] = []
        for md_file in sorted(knowledge_dir.glob("*.md")):
            chunks = self.parse_faq_markdown(md_file)
            all_chunks.extend(chunks)
        return all_chunks

    @staticmethod
    def _chunk_texts(parsed_chunks: list[FAQChunk]) -> list[str]:
        """Render the text that gets embedded for each parsed chunk.

        Args:
            parsed_chunks: Chunks from :meth:`_parse_all_markdown`.

        Returns:
            One ``"Q: ...\\nA: ..."`` string per chunk, in the same order.
        """
        return [f"Q: {c['question']}\nA: {c['answer']}" for c in parsed_chunks]

    async def _embed_chunk_texts(
        self, texts: list[str], generation: EmbeddingGeneration
    ) -> list[list[float]]:
        """Embed every chunk text, batching and retrying transient failures.

        The retry budget is a single deadline shared by all batches, so the
        worst case is bounded by one setting instead of multiplying attempts by
        batches. The renewable claim bounds ownership independently; its
        heartbeat uses short transactions while the candidate is built.

        Args:
            texts: Texts to embed, in chunk order.
            generation: Immutable model and width captured before the operation's first await.

        Returns:
            One vector per input text, in the same order.

        Raises:
            Exception: The last embedding failure, once the attempts or the time
                budget are exhausted, or immediately for a permanent error.
        """
        embeddings = get_rag_embeddings(generation)
        deadline = time.monotonic() + settings.rag_spaces_system_index_embed_retry_budget_seconds

        all_embeddings: list[list[float]] = []
        for batch in embedding_document_batches(texts):
            all_embeddings.extend(await self._embed_batch(embeddings, batch, deadline))
        return all_embeddings

    @staticmethod
    async def _embed_batch(
        embeddings: GeminiRetrievalEmbeddings,
        batch: list[str],
        deadline: float,
    ) -> list[list[float]]:
        """Embed one batch, retrying only what is worth retrying.

        The Gemini SDK is configured with no retry options, which selects its
        "never retry" strategy — so without this loop a single 429 aborts the
        whole indexation. The original exception is re-raised rather than wrapped:
        its status code is the diagnosis.

        Since ADR-254 this is the OUTER of two layers, and they have different
        jobs. The embedding client retries fast (a second or so) to absorb a
        blip inside one call — except a quota refusal naming a longer delay,
        which it no longer retries and hands to this loop at once (ADR-254
        amendment 2026-11-10); this loop is the patient one, backing off
        exponentially against a shared deadline so a long indexation survives a
        provider that is busy for minutes. Attempts therefore multiply, bounded
        by ``deadline`` — the resource that actually matters here is wall-clock,
        not a call count. What must NOT be lost across the two is the reason:
        the inner retry chains its cause, so ``_retry_reason`` still reads the
        provider's status code through the wrapper rather than the words in it.

        Args:
            embeddings: Embedding client.
            batch: Texts of this batch.
            deadline: ``time.monotonic()`` value past which no further attempt is
                made.

        Returns:
            One vector per text in ``batch``.

        Raises:
            Exception: The failure of the final attempt.
        """
        max_attempts = settings.rag_spaces_system_index_embed_max_attempts
        attempt = 0
        while True:
            attempt += 1
            try:
                return await embeddings.aembed_documents(batch)
            except UsageLimitExceededError:
                raise
            except Exception as exc:
                reason = _retry_reason(exc)
                remaining = deadline - time.monotonic()
                if attempt >= max_attempts or reason is None or remaining <= 0:
                    raise
                delay = min(
                    RAG_SPACES_SYSTEM_INDEX_EMBED_RETRY_BASE_SECONDS * 2 ** (attempt - 1),
                    remaining,
                )
                logger.warning(
                    "system_indexer_embed_retry",
                    attempt=attempt,
                    max_attempts=max_attempts,
                    reason=reason,
                    batch_size=len(batch),
                    delay_seconds=round(delay, 2),
                    budget_remaining_seconds=round(remaining, 2),
                )
                await asyncio.sleep(delay)

    async def _store_chunks(
        self,
        parsed_chunks: list[FAQChunk],
        all_embeddings: list[list[float]],
        space_id: UUID,
        document_id: UUID,
        generation: EmbeddingGeneration,
    ) -> int:
        """Persist already-embedded chunks.

        Args:
            parsed_chunks: Chunks from :meth:`_parse_all_markdown`.
            all_embeddings: Vectors from :meth:`_embed_chunk_texts`, same order.
            space_id: Owning space.
            document_id: Owning system document.
            generation: The exact identity supplied to the embedding client.

        Returns:
            Number of chunks written.
        """
        model_name = generation.model

        chunk_objects: list[RAGChunk] = []
        for idx, (parsed, embedding) in enumerate(zip(parsed_chunks, all_embeddings, strict=True)):
            chunk_objects.append(
                RAGChunk(
                    id=uuid4(),
                    document_id=document_id,
                    space_id=space_id,
                    user_id=None,
                    chunk_index=idx,
                    content=f"Q: {parsed['question']}\nA: {parsed['answer']}",
                    embedding=embedding,
                    embedding_model=model_name,
                    metadata_=parsed["metadata"],
                )
            )

        count = await self.chunk_repo.bulk_create_chunks(chunk_objects)
        await self.db.flush()

        return count
