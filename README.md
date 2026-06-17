# Legal RAG Pipeline

A retrieval-augmented generation system for law firm document Q&A, built to demonstrate how RAG should differ for legal work specifically: clause-aware chunking, hybrid retrieval, pre-filter access control by matter/confidentiality, citation-grounded answers, and an independent hallucination check on every response.

This is a Phase 1 scaffold: a complete, working, tested pipeline on a small sample document set, built with clear extension points rather than every feature a firm might eventually want. See [Scaling beyond Phase 1](#scaling-beyond-phase-1) for what comes next.

## Why this is built the way it is

A handful of decisions here are deliberate and worth calling out, because they're not the first thing a generic RAG tutorial would do.

**Chunking respects document structure, not character counts.** Splitting a contract every 500 tokens routinely cuts a clause in half or separates a defined term from the sentence that relies on it. `app/chunking/chunker.py` detects Article/Section headings and clause numbers first, splits along those boundaries, and only falls back to token-based splitting (with overlap, on sentence boundaries) when a single clause is too long to fit. Every chunk carries a `section_path` breadcrumb (e.g. `Article 4 > Section 4.2`) so a citation in the final answer points to an actual clause, not just "page 3."

**Embeddings run locally; generation can be a hosted API.** This is the single biggest confidentiality decision in the system. Document text is embedded with a local `sentence-transformers` model (`app/embeddings/embedder.py`), so the full content of every contract, memo, and filing never leaves the machine during indexing — regardless of which LLM is used for generation. By the time anything reaches a hosted LLM API, it's only the small set of already-retrieved chunks for one query, not the corpus. The LLM provider itself is swappable (`app/generation/generator.py` supports Anthropic, Ollama, and OpenAI behind one interface) so a firm that later mandates fully offline generation can switch by changing one config value, not rewriting code.

**Retrieval is hybrid, not pure vector search.** A query like "what does Section 8.3 say about indemnification" has an exact token (`8.3`) that semantic embeddings frequently fail to prioritize, since embeddings cluster on meaning, not exact identifiers. `app/retrieval/retriever.py` combines vector similarity with BM25 keyword search, then reranks the combined candidates with a cross-encoder before anything reaches the LLM.

**Access control filters before retrieval, not after.** `app/embeddings/vector_store.py` builds a metadata filter (authorized matter IDs + confidentiality ceiling) and applies it as part of the similarity search itself, not as a check on the results afterward. A chunk a user isn't authorized for is mathematically unreachable for that query — there's no step where it's pulled into memory, scored, and then hopefully filtered out. This is covered by dedicated tests in `tests/test_access_control.py`, since a bug here is a confidentiality breach, not just a software bug.

**Every answer is checked for groundedness independently of the prompt.** The system prompt instructs the model to cite sources and refuse to go beyond context, but prompt instructions reduce hallucination without eliminating it. `app/guardrails/hallucination_check.py` is a second, independent pass: it checks lexical overlap between each sentence of the generated answer and its cited source chunk, and flags low-overlap sentences rather than trusting the model's own claim of being grounded.

**Photographic exhibits are described, not OCR'd.** A scanned signature page and a photograph of property damage are both "image-only PDF pages" with no extractable text, but they need completely different handling — OCR on a photo produces meaningless garbled text, not a useful index. `app/ingestion/parser.py::_classify_image_page` uses a simple, explainable image-statistics heuristic (average color saturation: printed text pages are near-grayscale, photographs have continuous tone and higher saturation) to route scanned text pages to OCR as before, and routes genuine photos/diagrams to a vision-capable LLM call instead, which produces a factual description that gets chunked and indexed like any other text. Every chunk derived this way is tagged `is_visual_exhibit=True` end to end — through the vector store, the retriever, and into the final citation — so a lawyer reviewing an answer can tell "this is a description of a photo" apart from "this is quoted document text," which matters because the two have different evidentiary weight.

**Every query is logged.** `app/guardrails/audit_log.py` appends a JSONL record of who asked what, which matters/documents were touched, and what was returned — the artifact a firm's compliance team will ask for first ("show every query that touched the Acme matter last quarter").

## Architecture

```
                    ┌──────────────────────────────────────────┐
                    │              INGESTION                    │
   raw documents →  │  parse (PDF/DOCX/TXT + OCR) → chunk →     │
   (data/sample_docs)│  embed (local) → store (ChromaDB)        │
                    └──────────────────────────────────────────┘

                    ┌──────────────────────────────────────────┐
                    │                 QUERY                      │
   user question →  │  hybrid retrieve (vector + BM25)           │
                    │  → access-control filter (pre-retrieval)   │
                    │  → rerank (cross-encoder)                  │
                    │  → generate (LLM, citation-grounded)       │
                    │  → groundedness check                      │
                    │  → audit log                                │
   answer + citations + confidence flag ←──────────────────────┘
```

## Project structure

```
backend/
  app/
    core/         # config, shared models, pipeline orchestration
    ingestion/     # PDF/DOCX/TXT parsing + OCR, heading detection
    chunking/      # structure-aware chunker
    embeddings/    # local embedding model, ChromaDB vector store
    retrieval/     # hybrid (vector + BM25) retrieval, reranking
    generation/    # swappable LLM provider, citation-grounded prompt
    guardrails/    # hallucination check, audit logging
    api/           # FastAPI routes, JWT auth
  scripts/
    seed_sample_docs.py   # ingest data/sample_docs into the vector store
    run_eval.py            # measure retrieval/answer quality against data/eval
  tests/
frontend/
  src/
    pages/         # LoginPage, ChatPage
    components/    # CitationTab, ConfidenceBadge
    api/           # typed fetch client
    types/         # TS types mirroring backend Pydantic models
data/
  sample_docs/     # 4 realistic dummy legal documents + metadata manifest
  eval/            # known-answer evaluation question set
k8s/                # Deployment/Service/Ingress manifests
docker-compose.yml  # local multi-container run
```

## Running it

### Option A: Docker Compose (recommended)

```bash
cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY (or switch LLM_PROVIDER=ollama for fully local generation)

docker compose up --build
```

Backend: `http://localhost:8000` (docs at `/docs`). Frontend: `http://localhost:5173`.

The vector store is empty on first run — seed it once the backend container is up:

```bash
docker compose exec backend python -m scripts.seed_sample_docs
```

### Option B: Run locally without Docker

```bash
# Backend
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env   # edit with your API key
python -m scripts.seed_sample_docs
uvicorn app.main:app --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and sign in as one of the three demo users (no real password check in this scaffold — see [Security notes](#security-notes)).

### Evaluating retrieval quality

```bash
cd backend
python -m scripts.run_eval
```

This runs every question in `data/eval/eval_questions.jsonl` through the full pipeline and reports retrieval hit rate (did the expected document get retrieved?) and answer match rate (did the generated answer contain the expected fact?) — the actual evidence that this retrieves the right clause, not just a claim that it does.

### Running tests

```bash
cd backend
pytest tests/ -v --cov=app
```

20 tests cover structure-aware chunking (including a regression test for a real bug found during development — a numbered sentence was briefly misclassified as a heading, which silently broke citation breadcrumbs), the scanned-page-vs-photo classifier, access-control filtering, and the hallucination-check guardrail.

## Demo users (Phase 1 mock auth)

| User ID | Role | Access |
|---|---|---|
| `partner_jane` | Partner | All 3 sample matters, up to privileged docs |
| `associate_raj` | Associate | Matter 001 only, up to confidential |
| `paralegal_amy` | Paralegal | Matter 001 only, up to internal |

Try the same question as different users to see how retrieval scope changes — `paralegal_amy` can't see the privileged litigation memo that `partner_jane` can.

## Configuration

All configuration is environment-variable driven (`backend/app/core/config.py`), with local-first defaults. Key choices and their tradeoffs:

| Setting | Default | Why |
|---|---|---|
| `EMBEDDING_PROVIDER` | `local` | Keeps document content on-machine during indexing. Switch to `openai`/`voyage` only after the firm has reviewed sending document text to that provider. |
| `LLM_PROVIDER` | `anthropic` | Hosted API with clear data-handling terms; swap to `ollama` for fully offline generation if required. |
| `VECTOR_STORE_PROVIDER` | `chroma` | Embedded, no separate server — right for Phase 1 scale. Migrate to Qdrant for multi-tenant/high-volume use (see below). |
| `ENABLE_ACCESS_CONTROL` | `true` | Should never be disabled outside local testing. |
| `LLM_TEMPERATURE` | `0.0` | Deterministic output for legal answers — not the place for creative variance. |

## Security notes

This is a Phase 1 scaffold, not a production-hardened system. Specifically:

- **Auth is a mock directory** (`app/api/auth.py`) with no password verification — it exists to demonstrate the access-control architecture, not as real authentication. Before any non-demo use, wire `get_current_user` to a real identity provider (Azure AD / Okta), which is the one seam designed for that swap.
- **JWT secret default is a placeholder** (`dev-only-change-me`). Always set a real `JWT_SECRET_KEY` via environment variable; never commit one.
- **The audit log is an append-only file**, not a tamper-evident store. For real compliance use, this should write to a database with a write-only role or equivalent immutability guarantee.
- **The hallucination check is a heuristic** (lexical overlap), not a guarantee. It's intentionally built as a swappable function so it can be upgraded to an NLI-style entailment check (a second LLM call asking "is this claim supported by this excerpt") without touching any caller.
- **The scan-vs-photo classifier is a simple heuristic** (average color saturation), not a trained model. It will misclassify some edge cases (e.g. a black-and-white photograph) — the failure mode is falling back to OCR, which is the pre-existing behavior for all image-only pages, not a new regression. It also only applies to image-only PDF pages; images embedded inside DOCX files are not currently extracted or described at all.

## Scaling beyond Phase 1

A few things this scaffold deliberately defers:

- **Vector store**: ChromaDB is embedded and single-node. For multi-tenant scale or high query volume, migrate to Qdrant (the codebase already isolates all vector-store logic behind `app/embeddings/vector_store.py`).
- **BM25 index**: currently rebuilt in-process on ingest, fine for one firm's document set. At larger scale, swap for Elasticsearch/OpenSearch.
- **Multi-worker deployment**: the in-memory chunk registry in `app/core/pipeline.py` assumes a single backend process. Running multiple replicas needs that registry moved to a shared store (e.g. a `documents` table in Postgres).
- **Other use cases**: this scaffold focuses on internal document Q&A. The same pipeline extends to legal research (swap the document set for case law/statutes, add citation-format-aware chunking), contract review/due diligence (add a comparison/redline-generation step after retrieval), and client-facing Q&A (add a stricter, narrower system prompt and a separate, more limited access scope).

## Tech stack

Backend: Python, FastAPI, ChromaDB, sentence-transformers, rank-bm25, PyMuPDF, python-docx, pytesseract, Anthropic/OpenAI/Ollama SDKs.
Frontend: React, TypeScript, Vite, React Router.
Infra: Docker, Docker Compose, Kubernetes manifests, GitHub Actions CI.

## License

MIT — see [LICENSE](LICENSE).
