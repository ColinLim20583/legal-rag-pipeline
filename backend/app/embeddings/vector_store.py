"""
Vector store interface, backed by ChromaDB.

Critical detail: access control is enforced as a metadata filter at
query time (matter_id / confidentiality `where` clause), not as a
post-retrieval check. Filtering after the fact is a common but unsafe
pattern -- it means unauthorized chunks were already pulled into memory
and scored, and a bug in the post-filter step leaks them. Filtering
*before* the similarity search runs means an unauthorized chunk is
mathematically unreachable for that query, full stop.
"""
import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import get_settings
from app.core.models import Chunk, RetrievedChunk, User, ConfidentialityLevel

_CONFIDENTIALITY_RANK = {
    ConfidentialityLevel.PUBLIC: 0,
    ConfidentialityLevel.INTERNAL: 1,
    ConfidentialityLevel.CONFIDENTIAL: 2,
    ConfidentialityLevel.PRIVILEGED: 3,
}


class VectorStore:
    def __init__(self):
        settings = get_settings()
        self._client = chromadb.PersistentClient(
            path=settings.chroma_persist_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=settings.chroma_collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def add_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        self._collection.add(
            ids=[c.chunk_id for c in chunks],
            embeddings=embeddings,
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "document_id": c.document_id,
                    "matter_id": c.metadata.matter_id,
                    "client_name": c.metadata.client_name,
                    "confidentiality": c.metadata.confidentiality.value,
                    "document_type": c.metadata.document_type.value,
                    "section_path": c.section_path or "",
                    "source_filename": c.metadata.source_filename,
                    "chunk_index": c.chunk_index,
                    "is_visual_exhibit": c.is_visual_exhibit,
                }
                for c in chunks
            ],
        )

    def _build_access_filter(self, user: User, matter_id: str | None) -> dict:
        """Builds a Chroma `where` clause that restricts results to
        matters the user is authorized for, AND to confidentiality
        levels at or below their clearance.
        """
        settings = get_settings()
        if not settings.enable_access_control:
            return {}

        conditions = []

        if matter_id:
            # explicit scope-down still has to be checked against
            # the user's authorized list -- a user can't just pass an
            # arbitrary matter_id in the request and bypass their grant.
            if matter_id not in user.authorized_matter_ids:
                raise PermissionError(
                    f"User {user.user_id} is not authorized for matter {matter_id}"
                )
            conditions.append({"matter_id": {"$eq": matter_id}})
        elif user.authorized_matter_ids:
            conditions.append({"matter_id": {"$in": user.authorized_matter_ids}})
        else:
            # no authorized matters -> no results, not "all results"
            conditions.append({"matter_id": {"$eq": "__no_access__"}})

        allowed_levels = [
            level.value
            for level, rank in _CONFIDENTIALITY_RANK.items()
            if rank <= _CONFIDENTIALITY_RANK[user.max_confidentiality]
        ]
        conditions.append({"confidentiality": {"$in": allowed_levels}})

        return {"$and": conditions} if len(conditions) > 1 else conditions[0]

    def query(
        self,
        query_embedding: list[float],
        user: User,
        top_k: int = 8,
        matter_id: str | None = None,
    ) -> list[RetrievedChunk]:
        where_filter = self._build_access_filter(user, matter_id)

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=where_filter if where_filter else None,
        )

        retrieved = []
        ids = results["ids"][0]
        documents = results["documents"][0]
        metadatas = results["metadatas"][0]
        distances = results["distances"][0]

        for i in range(len(ids)):
            meta = metadatas[i]
            similarity = 1 - distances[i]  # cosine distance -> similarity
            chunk_stub = {
                "chunk_id": ids[i],
                "document_id": meta["document_id"],
                "text": documents[i],
                "chunk_index": meta["chunk_index"],
                "section_path": meta.get("section_path") or None,
                "is_visual_exhibit": meta.get("is_visual_exhibit", False),
                "metadata_summary": meta,  # lightweight; full metadata fetched from doc store if needed
            }
            retrieved.append((chunk_stub, similarity))

        return retrieved  # caller (retriever.py) assembles full RetrievedChunk objects
