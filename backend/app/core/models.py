"""
Core data models shared across ingestion, retrieval, and the API layer.

These mirror what we described as the required "metadata schema" --
matter ID, client, document type, confidentiality level, etc. This is
the backbone that makes per-user access control possible at retrieval
time, rather than bolted on after the fact.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ConfidentialityLevel(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    PRIVILEGED = "privileged"  # attorney-client privilege -- strictest access


class DocumentType(str, Enum):
    CONTRACT = "contract"
    MEMO = "memo"
    CASE_FILE = "case_file"
    COURT_FILING = "court_filing"
    STATUTE = "statute"
    CORRESPONDENCE = "correspondence"
    OTHER = "other"


class DocumentMetadata(BaseModel):
    """Metadata attached to every ingested document.

    This is intentionally required (not optional) for the fields that
    drive access control -- matter_id and confidentiality -- because a
    document without them can't be safely filtered at query time.
    """
    document_id: str
    title: str
    document_type: DocumentType
    matter_id: str
    client_name: str
    confidentiality: ConfidentialityLevel
    jurisdiction: Optional[str] = None
    practice_area: Optional[str] = None
    date_created: Optional[datetime] = None
    date_ingested: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_filename: str
    author: Optional[str] = None
    tags: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    """A single retrievable unit of text plus its lineage back to the
    source document. Citation in the final answer depends on this
    lineage being preserved end to end."""
    chunk_id: str
    document_id: str
    text: str
    chunk_index: int
    section_path: Optional[str] = None  # e.g. "Article 4 > Section 4.2"
    page_number: Optional[int] = None
    is_visual_exhibit: bool = False  # True if `text` is a vision-model description of a photo/exhibit page, not OCR'd or native text
    metadata: DocumentMetadata


class RetrievedChunk(BaseModel):
    chunk: Chunk
    score: float
    retrieval_method: str  # "vector" | "keyword" | "hybrid" | "reranked"


class UserRole(str, Enum):
    PARTNER = "partner"
    ASSOCIATE = "associate"
    PARALEGAL = "paralegal"
    ADMIN = "admin"


class User(BaseModel):
    user_id: str
    name: str
    role: UserRole
    authorized_matter_ids: list[str] = Field(default_factory=list)
    max_confidentiality: ConfidentialityLevel = ConfidentialityLevel.INTERNAL


class Citation(BaseModel):
    document_id: str
    document_title: str
    chunk_id: str
    section_path: Optional[str] = None
    excerpt: str
    is_visual_exhibit: bool = False


class QueryRequest(BaseModel):
    query: str
    matter_id: Optional[str] = None  # optional scope-down to a single matter
    top_k: Optional[int] = None


class QueryResponse(BaseModel):
    answer: str
    citations: list[Citation]
    confidence_flag: str  # "ok" | "low_support" | "no_relevant_context"
    retrieved_chunk_count: int


class AuditEvent(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    user_id: str
    action: str  # "query" | "ingest" | "login"
    query_text: Optional[str] = None
    matter_ids_accessed: list[str] = Field(default_factory=list)
    document_ids_retrieved: list[str] = Field(default_factory=list)
    response_summary: Optional[str] = None
