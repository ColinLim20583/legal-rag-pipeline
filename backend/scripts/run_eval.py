"""
Evaluation script: runs every question in data/eval/eval_questions.jsonl
through the pipeline and reports:
  - retrieval hit rate (did the expected document appear in retrieved chunks?)
  - answer containment (did the generated answer include the expected fact?)
  - groundedness flag distribution

This is the artifact that turns "I built a RAG pipeline" into "I built a
RAG pipeline and can show you it retrieves the right clause 90% of the
time" -- the second claim is the one that actually matters in an
interview or to a firm deciding whether to trust this in production.

Run from backend/ with:
    python -m scripts.run_eval
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.models import User, UserRole, ConfidentialityLevel
from app.core.pipeline import answer_query

# Eval is run as a partner so the user has access to every sample matter --
# this measures retrieval/generation quality, not access control (access
# control has its own dedicated tests in tests/test_access_control.py).
_EVAL_USER = User(
    user_id="eval_runner",
    name="Eval Runner",
    role=UserRole.PARTNER,
    authorized_matter_ids=["matter_001", "matter_002", "matter_003"],
    max_confidentiality=ConfidentialityLevel.PRIVILEGED,
)


def load_eval_set(path: str) -> list[dict]:
    items = []
    with open(path) as f:
        for line in f:
            if line.strip():
                items.append(json.loads(line))
    return items


def run_eval():
    settings = get_settings()
    eval_set = load_eval_set(settings.eval_set_path)

    results = []
    for item in eval_set:
        response = answer_query(item["question"], user=_EVAL_USER, matter_id=item.get("matter_id"))

        retrieved_doc_ids = {c.document_id for c in response.citations}
        retrieval_hit = item["expected_document_id"] in retrieved_doc_ids

        answer_lower = response.answer.lower()
        answer_contains_expected = any(
            phrase.lower() in answer_lower for phrase in item["expected_answer_contains"]
        )

        results.append(
            {
                "question": item["question"],
                "retrieval_hit": retrieval_hit,
                "answer_contains_expected": answer_contains_expected,
                "confidence_flag": response.confidence_flag,
                "answer_preview": response.answer[:150],
            }
        )

    total = len(results)
    retrieval_hits = sum(r["retrieval_hit"] for r in results)
    answer_hits = sum(r["answer_contains_expected"] for r in results)

    print("\n=== Evaluation Results ===\n")
    for r in results:
        status = "PASS" if r["retrieval_hit"] and r["answer_contains_expected"] else "CHECK"
        print(f"[{status}] {r['question']}")
        print(f"         retrieval_hit={r['retrieval_hit']}  answer_match={r['answer_contains_expected']}  flag={r['confidence_flag']}")
        print(f"         answer: {r['answer_preview']}...\n")

    print("=== Summary ===")
    print(f"Retrieval hit rate:  {retrieval_hits}/{total}  ({100*retrieval_hits/total:.0f}%)")
    print(f"Answer match rate:   {answer_hits}/{total}  ({100*answer_hits/total:.0f}%)")


if __name__ == "__main__":
    run_eval()
