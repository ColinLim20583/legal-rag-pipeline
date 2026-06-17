"""
Embedding generation.

Default provider is local (sentence-transformers), which means the raw
text of every contract/memo/filing is embedded on your own machine and
never transmitted anywhere during indexing. This is the single biggest
confidentiality decision in the pipeline -- it holds even if the LLM
used for the final answer is a hosted API, because by the time anything
reaches the LLM it's just the small set of already-retrieved chunks for
one query, not the full document corpus.

Swap embedding_provider in config.py to "openai" or "voyage" only if
the firm has reviewed and accepted that document text will be sent to
that provider during indexing.
"""
from functools import lru_cache

import numpy as np
from sentence_transformers import SentenceTransformer

from app.core.config import get_settings


@lru_cache()
def _get_local_model() -> SentenceTransformer:
    settings = get_settings()
    return SentenceTransformer(settings.embedding_model_name)


def embed_texts(texts: list[str]) -> list[list[float]]:
    settings = get_settings()

    if settings.embedding_provider == "local":
        model = _get_local_model()
        embeddings = model.encode(
            texts,
            normalize_embeddings=True,  # cosine similarity works cleanly on normalized vectors
            show_progress_bar=False,
        )
        return [e.tolist() for e in embeddings]

    elif settings.embedding_provider == "openai":
        from openai import OpenAI

        client = OpenAI()
        response = client.embeddings.create(model="text-embedding-3-small", input=texts)
        return [item.embedding for item in response.data]

    else:
        raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def embed_query(query: str) -> list[float]:
    """Separate entrypoint for query-time embedding -- some models use
    different instructions/prefixes for queries vs. documents (e.g. BGE
    models recommend prepending an instruction for queries only)."""
    settings = get_settings()
    if settings.embedding_provider == "local" and "bge" in settings.embedding_model_name.lower():
        prefixed = f"Represent this sentence for searching relevant passages: {query}"
        return embed_texts([prefixed])[0]
    return embed_texts([query])[0]
