"""
Hybrid retrieval: combines semantic (vector) search with BM25 keyword
search, then optionally reranks.

Why hybrid matters specifically for legal queries: a question like
"what does Section 8.3 of the Acme NDA say about indemnification" has
an exact token ("8.3", "Acme") that pure semantic search frequently
fails to prioritize -- embeddings cluster on *meaning*, not on exact
identifiers, so a semantically-similar-but-wrong section can outrank
the literal match. BM25 catches the literal match; vector search catches
paraphrased/conceptual queries ("what happens if the vendor leaks our
data" -> finds the indemnification clause even without using that word).
We combine both with a weighted score rather than picking one.
"""
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from app.core.config import get_settings
from app.core.models import RetrievedChunk, Chunk, User, DocumentMetadata, ConfidentialityLevel, DocumentType
from app.embeddings.embedder import embed_query
from app.embeddings.vector_store import VectorStore


@dataclass
class _BM25Index:
    """In-memory BM25 index built from the same chunk set as the vector
    store. For Phase 1 scale (a single firm's document set) this is fine
    to rebuild on ingest; if this needs to scale to millions of chunks,
    swap for Elasticsearch/OpenSearch BM25 instead of this in-process index.
    """
    bm25: BM25Okapi
    chunk_ids: list[str]
    raw_texts: list[str]
    metadatas: list[dict]


_bm25_index: _BM25Index | None = None


def build_bm25_index(chunks: list[Chunk]) -> None:
    global _bm25_index
    tokenized = [c.text.lower().split() for c in chunks]
    _bm25_index = _BM25Index(
        bm25=BM25Okapi(tokenized),
        chunk_ids=[c.chunk_id for c in chunks],
        raw_texts=[c.text for c in chunks],
        metadatas=[
            {
                "document_id": c.document_id,
                "matter_id": c.metadata.matter_id,
                "confidentiality": c.metadata.confidentiality.value,
                "chunk_index": c.chunk_index,
                "section_path": c.section_path,
                "is_visual_exhibit": c.is_visual_exhibit,
            }
            for c in chunks
        ],
    )


def _bm25_search(query: str, user: User, top_k: int) -> list[tuple[dict, float]]:
    if _bm25_index is None or not _bm25_index.chunk_ids:
        return []

    settings = get_settings()
    scores = _bm25_index.bm25.get_scores(query.lower().split())
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)

    allowed_levels = {
        lvl.value for lvl in ConfidentialityLevel
        if list(ConfidentialityLevel).index(lvl) <= list(ConfidentialityLevel).index(user.max_confidentiality)
    }

    results = []
    for idx, score in ranked:
        if score <= 0:
            continue
        meta = _bm25_index.metadatas[idx]

        if settings.enable_access_control:
            if meta["matter_id"] not in user.authorized_matter_ids:
                continue
            if meta["confidentiality"] not in allowed_levels:
                continue

        chunk_stub = {
            "chunk_id": _bm25_index.chunk_ids[idx],
            "document_id": meta["document_id"],
            "text": _bm25_index.raw_texts[idx],
            "chunk_index": meta["chunk_index"],
            "section_path": meta.get("section_path"),
            "is_visual_exhibit": meta.get("is_visual_exhibit", False),
            "metadata_summary": meta,
        }
        results.append((chunk_stub, float(score)))
        if len(results) >= top_k:
            break

    return results


def _normalize_scores(scored: list[tuple[dict, float]]) -> list[tuple[dict, float]]:
    if not scored:
        return []
    max_score = max(s for _, s in scored) or 1.0
    return [(stub, s / max_score) for stub, s in scored]


def hybrid_retrieve(
    query: str,
    user: User,
    matter_id: str | None = None,
    top_k: int | None = None,
) -> list[tuple[dict, float, str]]:
    """Returns list of (chunk_stub, combined_score, method) tuples,
    deduplicated by chunk_id, sorted descending by score.
    """
    settings = get_settings()
    top_k = top_k or settings.retrieval_top_k
    alpha = settings.hybrid_search_alpha

    store = VectorStore()
    query_embedding = embed_query(query)
    vector_results = store.query(query_embedding, user=user, top_k=top_k, matter_id=matter_id)
    vector_results = _normalize_scores(vector_results)

    keyword_results = _bm25_search(query, user=user, top_k=top_k)
    keyword_results = _normalize_scores(keyword_results)

    combined: dict[str, tuple[dict, float]] = {}
    for stub, score in vector_results:
        combined[stub["chunk_id"]] = (stub, alpha * score)
    for stub, score in keyword_results:
        if stub["chunk_id"] in combined:
            existing_stub, existing_score = combined[stub["chunk_id"]]
            combined[stub["chunk_id"]] = (existing_stub, existing_score + (1 - alpha) * score)
        else:
            combined[stub["chunk_id"]] = (stub, (1 - alpha) * score)

    ranked = sorted(combined.values(), key=lambda x: x[1], reverse=True)[:top_k]
    return [(stub, score, "hybrid") for stub, score in ranked]


def rerank(query: str, candidates: list[tuple[dict, float, str]], top_k: int) -> list[tuple[dict, float, str]]:
    """Cross-encoder reranking: scores (query, chunk_text) pairs jointly
    rather than comparing independently-computed embeddings. Slower per
    pair but materially more accurate at distinguishing close candidates
    -- worth the latency for the smaller top-k set post-retrieval.
    """
    settings = get_settings()
    if not settings.use_reranker or not candidates:
        return candidates[:top_k]

    from sentence_transformers import CrossEncoder

    model = CrossEncoder(settings.reranker_model_name)
    pairs = [(query, stub["text"]) for stub, _, _ in candidates]
    scores = model.predict(pairs)

    rescored = [
        (stub, float(score), "reranked")
        for (stub, _, _), score in zip(candidates, scores)
    ]
    rescored.sort(key=lambda x: x[1], reverse=True)
    return rescored[:top_k]
