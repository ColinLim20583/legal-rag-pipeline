"""
Central configuration for the legal RAG pipeline.

Design note: every model/provider choice below is read from environment
variables with sane local-first defaults. This means swapping the LLM
provider (Claude -> local Ollama) or the embedding model is a config
change, not a code change -- important for a legal context where a firm
may mandate fully on-prem deployment later even if you start with an API.
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    # --- App ---
    app_name: str = "legal-rag-pipeline"
    environment: str = Field(default="development")  # development | staging | production

    # --- Embeddings (LOCAL by default: raw document text never leaves the
    # machine during indexing, regardless of which LLM provider is used
    # for generation). ---
    embedding_provider: str = Field(default="local")  # local | openai | voyage
    embedding_model_name: str = Field(default="BAAI/bge-base-en-v1.5")
    embedding_dimension: int = Field(default=768)

    # --- Vector store ---
    vector_store_provider: str = Field(default="chroma")  # chroma | qdrant
    chroma_persist_dir: str = Field(default="../data/chroma_db")
    chroma_collection_name: str = Field(default="legal_documents")

    # --- Generation (LLM) ---
    llm_provider: str = Field(default="anthropic")  # anthropic | ollama | openai
    anthropic_api_key: str = Field(default="")
    anthropic_model: str = Field(default="claude-sonnet-4-6")
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama3.1")
    llm_max_tokens: int = Field(default=1024)
    llm_temperature: float = Field(default=0.0)  # deterministic, low-creativity for legal answers

    # --- Retrieval ---
    retrieval_top_k: int = Field(default=8)
    rerank_top_k: int = Field(default=4)
    use_reranker: bool = Field(default=True)
    reranker_model_name: str = Field(default="BAAI/bge-reranker-base")
    hybrid_search_alpha: float = Field(default=0.5)  # 0 = pure keyword, 1 = pure vector

    # --- Chunking ---
    chunk_size_tokens: int = Field(default=400)
    chunk_overlap_tokens: int = Field(default=50)

    # --- Security / Access control ---
    enable_access_control: bool = Field(default=True)
    enable_audit_log: bool = Field(default=True)
    audit_log_path: str = Field(default="../data/audit_log.jsonl")
    jwt_secret_key: str = Field(default="change-me-in-production")
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=480)

    # --- Guardrails ---
    enable_hallucination_check: bool = Field(default=True)
    min_citation_overlap_score: float = Field(default=0.3)

    # --- Paths ---
    # Defaults assume the app is run from the backend/ directory (as the
    # README instructs), with data/ living at the repo root one level up.
    raw_docs_dir: str = Field(default="../data/sample_docs")
    eval_set_path: str = Field(default="../data/eval/eval_questions.jsonl")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache()
def get_settings() -> Settings:
    return Settings()
