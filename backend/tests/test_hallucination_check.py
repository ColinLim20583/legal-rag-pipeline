from app.guardrails.hallucination_check import check_groundedness, _word_overlap_score


def test_well_grounded_sentence_scores_high_overlap():
    sentence = "the cap on liability is SGD 500,000"
    source = "the receiving party shall indemnify up to a maximum aggregate liability of SGD 500,000"
    score = _word_overlap_score(sentence, source)
    assert score > 0.5


def test_unrelated_sentence_scores_low_overlap():
    sentence = "the company is headquartered in New York"
    source = "the agreement is governed by the laws of Singapore"
    score = _word_overlap_score(sentence, source)
    assert score < 0.3


def test_no_context_returns_no_relevant_context_flag():
    report = check_groundedness("Some answer text.", chunks_with_meta=[])
    assert report["overall_flag"] == "no_relevant_context"


def test_grounded_answer_with_citations_flags_ok():
    chunks = [
        {"text": "The cap on liability is SGD 500,000 for data breach claims.", "document_title": "Doc A"}
    ]
    answer = "The cap on liability for a data breach is SGD 500,000. [1]"
    report = check_groundedness(answer, chunks)
    assert report["overall_flag"] == "ok"


def test_fabricated_claim_is_flagged_per_sentence():
    chunks = [
        {"text": "The cap on liability is SGD 500,000 for data breach claims.", "document_title": "Doc A"}
    ]
    # second sentence introduces a fact (SGD 2 million) absent from the source
    answer = "The cap on liability for a data breach is SGD 500,000. [1] The contract also caps general damages at SGD 2,000,000. [1]"
    report = check_groundedness(answer, chunks)
    flagged_sentences = [s for s in report["sentence_flags"] if s["flagged"]]
    assert len(flagged_sentences) >= 1
