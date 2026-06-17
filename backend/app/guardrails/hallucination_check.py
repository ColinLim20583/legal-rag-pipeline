"""
Post-generation guardrail: a lightweight hallucination check.

This is intentionally a SECOND, independent check, separate from the
"only answer from context" instruction in the system prompt. Prompt
instructions reduce hallucination but don't eliminate it -- LLMs still
occasionally state something not actually present in the context, or
miss adding a citation marker. This module checks lexical/semantic
overlap between each sentence of the answer and the cited source chunk,
and flags low-overlap sentences for human review rather than silently
trusting the model's own claim of groundedness.

This is a heuristic, not a guarantee -- for a real production deployment
at a firm, this would be a good place to add a second LLM call asking
"is this claim entailment-supported by this excerpt" (NLI-style check),
which is more accurate than lexical overlap but slower/costlier. The
interface below is built so that swap is contained to this one function.
"""
import re

from app.core.config import get_settings


def _sentence_split(text: str) -> list[str]:
    # Strip citation markers before splitting so they don't interfere with
    # sentence boundaries, but keep track of which marker belonged to which sentence.
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _word_overlap_score(sentence: str, source_text: str) -> float:
    sentence_words = set(re.findall(r"\w+", sentence.lower())) - _STOPWORDS
    source_words = set(re.findall(r"\w+", source_text.lower()))
    if not sentence_words:
        return 1.0  # nothing substantive to check (e.g. a transition phrase)
    overlap = sentence_words & source_words
    return len(overlap) / len(sentence_words)


_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "this", "that", "these", "those",
    "and", "or", "but", "to", "of", "in", "on", "for", "with", "as", "by", "it",
    "be", "has", "have", "had", "will", "would", "should", "may", "can", "not",
}


def check_groundedness(answer: str, chunks_with_meta: list[dict]) -> dict:
    """Returns a report: {
        'overall_flag': 'ok' | 'low_support' | 'no_relevant_context',
        'sentence_flags': [{'sentence': str, 'citation': int|None, 'overlap_score': float, 'flagged': bool}],
    }
    """
    settings = get_settings()
    if not chunks_with_meta:
        return {"overall_flag": "no_relevant_context", "sentence_flags": []}

    sentences = _sentence_split(answer)
    sentence_flags = []
    flagged_count = 0

    for sentence in sentences:
        cited = re.findall(r"\[(\d+)\]", sentence)
        clean_sentence = re.sub(r"\[\d+\]", "", sentence).strip()

        if not cited:
            # Uncited factual-looking sentence -- check against ALL context
            # since we don't know which source it should map to.
            combined_source = " ".join(c["text"] for c in chunks_with_meta)
            score = _word_overlap_score(clean_sentence, combined_source)
            citation_idx = None
        else:
            idx = int(cited[0]) - 1
            if 0 <= idx < len(chunks_with_meta):
                score = _word_overlap_score(clean_sentence, chunks_with_meta[idx]["text"])
            else:
                score = 0.0
            citation_idx = int(cited[0])

        flagged = score < settings.min_citation_overlap_score
        if flagged:
            flagged_count += 1

        sentence_flags.append(
            {
                "sentence": clean_sentence,
                "citation": citation_idx,
                "overlap_score": round(score, 3),
                "flagged": flagged,
            }
        )

    if not sentences:
        overall = "ok"
    elif flagged_count == 0:
        overall = "ok"
    elif flagged_count / len(sentences) > 0.5:
        overall = "low_support"
    else:
        overall = "ok"  # minor isolated flags don't sink the whole answer, but are surfaced in UI

    return {"overall_flag": overall, "sentence_flags": sentence_flags}
