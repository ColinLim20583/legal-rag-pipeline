"""
Generation layer: takes retrieved+reranked chunks and a user query,
produces a grounded answer with citations.

Provider is swappable (Anthropic / Ollama / OpenAI) via config -- the
prompt and citation-extraction logic are provider-agnostic. This matters
for the "on-prem vs cloud" requirement: a firm that later mandates fully
offline operation can switch llm_provider to "ollama" without touching
this module's calling code anywhere else in the pipeline.

The system prompt is deliberately strict about refusing to answer beyond
retrieved context -- this is the primary lever against hallucination at
the generation stage (the guardrails module adds a second, independent
check after generation).
"""
import re
from abc import ABC, abstractmethod

from app.core.config import get_settings

SYSTEM_PROMPT = """You are a legal research assistant supporting lawyers at a law firm. \
You answer questions ONLY using the provided context excerpts below. \

Rules you must follow strictly:
1. Only state facts that are directly supported by the provided context.
2. Every factual claim must be followed by a citation marker like [1], [2] referring to the excerpt number it came from.
3. If the context does not contain enough information to answer the question, say so explicitly. Do not guess or rely on outside knowledge.
4. Do not provide definitive legal conclusions or advice -- present what the documents say, and note that a qualified lawyer should review before relying on this.
5. Preserve exact figures, dates, defined terms, and section numbers precisely as they appear in the context -- do not paraphrase numbers or legal terms of art.
"""

USER_PROMPT_TEMPLATE = """Context excerpts:
{context_block}

Question: {query}

Answer the question using only the excerpts above, with citation markers [1], [2] etc. matching the excerpt numbers."""


class LLMProvider(ABC):
    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        ...


class AnthropicProvider(LLMProvider):
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        import anthropic

        settings = get_settings()
        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return "".join(block.text for block in response.content if block.type == "text")


class OllamaProvider(LLMProvider):
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        import httpx

        settings = get_settings()
        response = httpx.post(
            f"{settings.ollama_base_url}/api/chat",
            json={
                "model": settings.ollama_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"temperature": settings.llm_temperature},
            },
            timeout=120.0,
        )
        response.raise_for_status()
        return response.json()["message"]["content"]


class OpenAIProvider(LLMProvider):
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        from openai import OpenAI

        settings = get_settings()
        client = OpenAI()
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content


def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    providers = {
        "anthropic": AnthropicProvider,
        "ollama": OllamaProvider,
        "openai": OpenAIProvider,
    }
    if settings.llm_provider not in providers:
        raise ValueError(f"Unknown llm_provider: {settings.llm_provider}")
    return providers[settings.llm_provider]()


def _build_context_block(chunks_with_meta: list[dict]) -> str:
    lines = []
    for i, c in enumerate(chunks_with_meta, start=1):
        section = f" ({c['section_path']})" if c.get("section_path") else ""
        lines.append(f"[{i}] Source: {c['document_title']}{section}\n{c['text']}")
    return "\n\n".join(lines)


def generate_answer(query: str, chunks_with_meta: list[dict]) -> tuple[str, list[int]]:
    """chunks_with_meta: list of dicts with keys: text, document_title, section_path.
    Returns (answer_text, list_of_citation_indices_used).
    """
    if not chunks_with_meta:
        return (
            "I could not find any relevant documents in the matters you have access to "
            "answer this question. Please rephrase, or verify you have access to the "
            "relevant matter.",
            [],
        )

    context_block = _build_context_block(chunks_with_meta)
    user_prompt = USER_PROMPT_TEMPLATE.format(context_block=context_block, query=query)

    provider = get_llm_provider()
    answer = provider.generate(SYSTEM_PROMPT, user_prompt)

    cited_indices = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer)})
    return answer, cited_indices
