"""
Pipeline orchestration: the single place that wires ingestion ->
chunking -> embedding -> storage, and query -> retrieval -> rerank ->
generation -> guardrails -> audit log.

Kept deliberately separate from the FastAPI route handlers (api/routes.py)
so the same orchestration logic is callable from a CLI script, a test,
or a future batch-ingestion job -- not just from an HTTP request.
"""
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.models import (
    Chunk,
    Citation,
    DocumentMetadata,
    QueryResponse,
    User,
    AuditEvent,
)
from app.ingestion.parser import parse_document
from app.chunking.chunker import chunk_document
from app.embeddings.embedder import embed_texts
from app.embeddings.vector_store import VectorStore
from app.retrieval.retriever import hybrid_retrieve, rerank, build_bm25_index
from app.generation.generator import generate_answer
from app.guardrails.hallucination_check import check_groundedness
from app.guardrails.audit_log import log_event

# In-memory registry of all chunks ingested this process lifetime, used to
# (re)build the BM25 index and to resolve full DocumentMetadata at query
# time. For Phase 1 single-process scale this is fine; for multi-worker
# production deployment this should move to a shared store (e.g. a
# documents table in Postgres) so every worker sees the same index.
_ALL_CHUNKS: list[Chunk] = []


def ingest_file(file_path: str, metadata: DocumentMetadata) -> list[Chunk]:
    settings = get_settings()

    parsed = parse_document(file_path)
    chunks = chunk_document(
        parsed,
        metadata,
        max_tokens=settings.chunk_size_tokens,
        overlap_tokens=settings.chunk_overlap_tokens,
    )

    embeddings = embed_texts([c.text for c in chunks])

    store = VectorStore()
    store.add_chunks(chunks, embeddings)

    _ALL_CHUNKS.extend(chunks)
    build_bm25_index(_ALL_CHUNKS)

    return chunks


def _resolve_document_title(document_id: str) -> str:
    for c in _ALL_CHUNKS:
        if c.document_id == document_id:
            return c.metadata.title
    return document_id


def answer_query(query: str, user: User, matter_id: str | None = None) -> QueryResponse:
    settings = get_settings()

    candidates = hybrid_retrieve(query, user=user, matter_id=matter_id)
    top_chunks = rerank(query, candidates, top_k=settings.rerank_top_k)

    chunks_with_meta = []
    for stub, score, method in top_chunks:
        chunks_with_meta.append(
            {
                "text": stub["text"],
                "document_title": _resolve_document_title(stub["document_id"]),
                "section_path": stub.get("section_path"),
                "document_id": stub["document_id"],
                "chunk_id": stub["chunk_id"],
                "is_visual_exhibit": stub.get("is_visual_exhibit", False),
            }
        )

    answer_text, cited_indices = generate_answer(query, chunks_with_meta)
    groundedness = check_groundedness(answer_text, chunks_with_meta)

    citations = []
    for idx in cited_indices:
        if 1 <= idx <= len(chunks_with_meta):
            meta = chunks_with_meta[idx - 1]
            citations.append(
                Citation(
                    document_id=meta["document_id"],
                    document_title=meta["document_title"],
                    chunk_id=meta["chunk_id"],
                    section_path=meta.get("section_path"),
                    excerpt=meta["text"][:300],
                    is_visual_exhibit=meta.get("is_visual_exhibit", False),
                )
            )

    confidence_flag = groundedness["overall_flag"] if chunks_with_meta else "no_relevant_context"

    log_event(
        AuditEvent(
            user_id=user.user_id,
            action="query",
            query_text=query,
            matter_ids_accessed=list({c["document_id"] for c in chunks_with_meta}) and [
                matter_id or "multiple"
            ],
            document_ids_retrieved=[c["document_id"] for c in chunks_with_meta],
            response_summary=answer_text[:200],
        )
    )

    return QueryResponse(
        answer=answer_text,
        citations=citations,
        confidence_flag=confidence_flag,
        retrieved_chunk_count=len(chunks_with_meta),
    )


def ingest_directory(directory: str, metadata_lookup: dict[str, DocumentMetadata]) -> int:
    """Bulk-ingest helper for the seed script. metadata_lookup maps
    filename -> DocumentMetadata (built from a sidecar manifest, see
    scripts/seed_sample_docs.py)."""
    total_chunks = 0
    for file_path in Path(directory).glob("*"):
        if file_path.name not in metadata_lookup:
            continue
        chunks = ingest_file(str(file_path), metadata_lookup[file_path.name])
        total_chunks += len(chunks)
    return total_chunks
