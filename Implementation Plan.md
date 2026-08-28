
# Implementation Plan: Argus  
Every build phase below maps to a shippable milestone. Build strictly in order — each phase depends on the one before it.  
  
## 1. Product Summary  
Argus is a grid-based financial document analysis workspace (Hebbia-style): documents as rows, natural-language questions as columns, grounded and cited answers as cells. It is built for equity/credit/IB analysts and finance students who need fast, auditable answers from dense NSE/BSE and 10-K-style filings — not a chatbot wrapper.  
MVP scope: a handful of documents in one grid (not enterprise-volume), independent per-cell answers (no cross-cell formulas), page/section-level citation (bounding-box highlighting is a fast-follow), single-turn Q&A per cell (no autonomous multi-agent workflows).  
  
## 2. System Architecture  
The pipeline has five stages, wrapped end-to-end by evaluation and observability.  
1. **Ingestion** — PDF upload, validation, parsing (text + tables + page/section metadata), semantic chunking, local embedding, hybrid index write (vector + BM25).  
2. **Retrieval** — per grid cell (row × column), dense + sparse hybrid search scoped to that document, fused with Reciprocal Rank Fusion, filtered by a cross-encoder reranker.  
3. **Generation & verification** — context-only grounded generation with inline citation markers, a post-generation faithfulness check against the retrieved chunks, and a confidence score.  
4. **Grid workspace** — the answer populates its cell with a confidence badge; clicking a cell opens a detail panel with the reasoning trace and citation chips that jump to the exact page in an inline PDF viewer.  
5. **Evaluation & observability** — a golden dataset drives automated retrieval/generation evals (faithfulness, context precision, citation accuracy); every pipeline step is traced for latency and token usage.  
## 2.1 Data Flow Diagram  
```
┌──────────────────────────────────────────────────────────────────────────┐
│  STAGE 1 — INGESTION (runs once per uploaded document)                   │
│                                                                          │
│   PDF upload                                                             │
│       │  validate (type, size)                                           │
│       ▼                                                                  │
│   Parse (PyMuPDF + pdfplumber)                                           │
│       │  text, tables → markdown, page numbers, section labels           │
│       ▼                                                                  │
│   Semantic chunk (overlap, table-aware)                                  │
│       │  attach page_number, section_type, standalone/consolidated tag   │
│       ▼                                                                  │
  
```
```
│   Embed (BGE-M3, local)                                                  │
│       │                                                                  │
  
```
```
│       ▼                                                                  │
│   Write to index ──┬── Vector store (local embedded Qdrant)              │
│                     └── BM25 keyword index                               │
└──────────────────────────────────────────────────────────────────────────┘
                                    │
                                    │  document marked "indexed"
                                    ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  STAGE 2 — RETRIEVAL (runs once per grid cell: one row × one column)     │
│                                                                          │
│   Query (question text, scoped to one document)                          │
│       │  embed query with same BGE-M3 model                              │
│       ├────────────────────────────┬──────────────────────────┐          │
│       ▼                            ▼                            │        │
│   Dense search (top 20)      BM25 search (top 20)               │        │
│       └────────────────────────────┴──────────────────────────┘          │
│                                    │  Reciprocal Rank Fusion             │
│                                    ▼                                     │
  
```
```
│                          Cross-encoder rerank (BGE-reranker-v2-m3)       │
│                                    │  → top 5 chunks                     │
  
```
```
└────────────────────────────────────┼─────────────────────────────────────┘
                                      ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  STAGE 3 — GENERATION & VERIFICATION                                     │
│                                                                          │
│   Top 5 chunks + query                                                   │
│       ▼                                                                  │
│   Build context-only prompt → Groq LLM call                              │
│       │  draft answer + inline citation markers                          │
│       ▼                                                                  │
│   Citation mapping (generated span → chunk_id → page_number)             │
│       ▼                                                                  │
│   Faithfulness check (NLI / LLM-as-judge vs. same top 5 chunks)          │
  
```
```
│       │  pass → confidence score        fail → downgrade or block        │
│       ▼                                                                  │
  
```
```
│   Structured cell result: { answer, confidence, citations[], status }    │
└────────────────────────────────────┼─────────────────────────────────────┘
                                      ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  STAGE 4 — GRID WORKSPACE (UI)                                           │
│                                                                          │
│   Grid: documents = rows, questions = columns                            │
│       │  cell status: queued → retrieving → generating → done            │
│       ▼                                                                  │
│   Cell: compact answer + confidence badge                                │
│       │  click                                                           │
│       ▼                                                                  │
│   Detail panel: full answer, reasoning trace, citation chips             │
│       │  click a chip                                                    │
│       ▼                                                                  │
│   Inline PDF viewer → jumps to cited page                                │
└──────────────────────────────────────────────────────────────────────────┘

   ═══════════════════════════════════════════════════════════════════════
   STAGE 5 — EVALUATION & OBSERVABILITY (wraps every stage above)
   ═══════════════════════════════════════════════════════════════════════
   Golden dataset ──▶ Eval runner ──▶ faithfulness / context precision /
                                       citation accuracy scores
   Every stage above ──▶ Tracing (latency, token usage) ──▶ per-query log

```
Read top to bottom: Stage 1 runs once at upload time and produces a durable index. Stages 2–3 run fresh for every row × column cell — this is the unit of work the orchestration API (Phase 4) wraps. Stage 4 is purely a consumer of Stage 3's structured output. Stage 5 is not sequential — it observes and grades every other stage continuously.  
  
## 3. Technology Stack  
Chosen and verified against current (2026) practice. **Argus runs in two modes, selected by an explicit `APP_ENV` variable (`local` | `deployed`) — never inferred from which API keys happen to be present.** Local dev preserves the self-hosted RAG portfolio narrative; deployed mode is a fully free-tier live demo. Application code is provider-agnostic (embedder and Qdrant client selected via factory functions at startup); only configuration differs between modes.

| Layer | Local Dev (`APP_ENV=local`) | Deployed (`APP_ENV=deployed`) | Rationale |
| --- | --- | --- | --- |
| PDF parsing | PyMuPDF + pdfplumber | Same (unchanged) | Fully local, zero API cost either way. LlamaParse was considered and rejected for MVP — unnecessary external dependency at this scope. |
| Chunking | Semantic chunking, table-aware | Same (unchanged) | Runs identically in both modes; no API dependency. |
| Embeddings | BAAI/bge-m3, local via sentence-transformers (1024-dim) | Google `text-embedding-004` API (768-dim) | Local: still the 2026 self-hosted default, MIT-licensed, CPU-compatible, no per-token cost — preserves the portfolio's "self-hosted RAG" narrative. Deployed: BGE-M3's ~2.2GB weights don't fit free-tier host RAM (~512MB); Google's embeddings API free tier is the correct swap. **Dimensionality differs (1024 vs 768) — this is a schema-level difference, not a drop-in swap. Local and deployed Qdrant collections are never interchangeable or syncable.** |
| Reranker | BAAI/bge-reranker-v2-m3 (local cross-encoder) | **None — RRF fusion only** | Local: current default pairing with BGE-M3. Deployed: no free-tier reranking API exists at production quality (Cohere's free trial caps at 1,000 calls/month and explicitly bars production use). RRF-only is the accepted industry-standard fallback when a dedicated reranker isn't available — a documented, deliberate prod/dev capability gap, not an oversight. |
| Vector store | Local embedded Qdrant (on-disk, no server) | Qdrant Cloud (free tier) | Same client, same API, different connection string (`QDRANT_URL` + `QDRANT_API_KEY` vs. local path) — that part of the swap genuinely is config-only. Collection schema itself still differs per mode due to embedding dimensionality (see above). |
| Keyword search | BM25 (`bm25s`, local index) | Same (unchanged) | Ships fine on either host's disk. On Render's ephemeral disk, the index rebuilds from source documents on cold start — acceptable since it's derived data, not source of truth. |
| Fusion | Reciprocal Rank Fusion (RRF) | Same (unchanged) | Standard, cheap, no training required. In deployed mode, RRF output goes straight to generation (no rerank stage). |
| LLM generation | Groq API | Same (unchanged) | Free tier still real in 2026 (no card required, ~30 RPM), fastest TTFT on free tier. Do not hardcode a specific model string — Groq's free-tier roster changes; select the best available instruct model at build time. |
| Hallucination check | NLI-style or LLM-as-judge vs. top-5 chunks | Same (unchanged) | Standard mitigation pattern; no mode dependency. |
| Backend | FastAPI, run locally | FastAPI on **Render** | Render chosen over Railway: Railway's free tier requires usage-based billing from the first minute (a $5/month credit, not a true free tier) and has a documented history of platform reliability issues; Render's free tier (750 hrs/month) is genuinely $0 with better production stability, at the cost of cold starts after 15 min idle — an acceptable tradeoff for a portfolio demo. |
| Frontend | Next.js + Tailwind, run locally | Next.js on **Vercel** | Agreed by both source plans; grid UI (not chat-first) per PRD. Vercel is the standard free-tier pairing for Next.js. |
| PDF viewer | react-pdf, page-level scroll/highlight | Same (unchanged) | Bounding-box precision is explicitly out of MVP scope. |
| Observability | Lightweight tracing (e.g. Langfuse or equivalent) | Same (unchanged) | No mode dependency. |
| Evaluation | Ragas (or equivalent) against golden dataset | Same (unchanged) | Track faithfulness, context precision/relevance, citation accuracy in both modes; deployed-mode scores are expected to run somewhat lower given the RRF-only retrieval gap — this is itself a useful, honest eval result to report. |
| Repo / CI | GitHub | Same (unchanged) | Source of truth for both deploy targets. |

**Mode-switch mechanics:** `APP_ENV` is a required field in `backend/app/config.py` (Pydantic Settings, `Literal["local", "deployed"]`, no default) — the app fails fast at startup if it's unset, or if mode-required credentials are missing (`GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY` for deployed mode), rather than silently falling back. `EMBEDDING_PROVIDER` and the Qdrant client instantiation are both derived from `APP_ENV`, not set independently — this prevents local and deployed configs from silently coexisting or drifting apart.
  
## 4. Build Order  

| Phase | Milestone | Depends On | Purpose | Key Functions |
| ----- | ---------------------------------------------- | ---------------------------------- | ----------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0 | Data models & contracts | — | Define the shapes every later phase builds against, so ingestion, retrieval, and UI don't drift | Document, Chunk, Citation, Cell, Query, EvalResult schemas |
| 1 | Ingestion pipeline | Phase 0 | Turn an uploaded PDF into indexed, retrievable, table-aware chunks | Upload + validate, parse text/tables/pages, semantic chunk, embed, write to vector store + BM25 index |
| 2 | Hybrid retrieval & reranking | Phase 1 | Given a query and a target document, return the 5 chunks most likely to ground a correct answer | Dense search, BM25 search, RRF fusion, cross-encoder rerank |
| 3 | Grounded generation & hallucination mitigation | Phase 2 | Turn retrieved chunks into a cited, faithfulness-checked answer with a confidence score | Prompt construction (context-only), LLM call, citation-to-chunk mapping, faithfulness check, confidence scoring, standalone/consolidated distinction |
| 4 | Query orchestration API | Phase 3 | Expose one endpoint that runs steps 2–3 for a given row × column pair and returns a structured cell result | Row × column query handler, multi-part question splitting, "not enough information" guardrail |
| 5 | Grid workspace UI | Phase 4 | Give the user the spreadsheet-native experience the PRD requires: upload, add columns, watch cells fill in | Upload screen, grid (rows = docs, columns = questions), per-cell status (queued → retrieving → generating → done), confidence badges |
| 6 | Cell detail panel & citation verification | Phase 5 | Let the user verify any answer down to the exact source passage — the trust mechanism the product is built around | Detail panel (full answer, reasoning trace), citation chips, inline PDF viewer with page-level jump |
| 7 | Evaluation pipeline | Phase 4 | Prove the system is accurate and non-hallucinatory with numbers, not vibes | Golden dataset authoring, retrieval eval, generation eval (faithfulness, context precision, citation accuracy), eval report |
| 8 | Observability | Phase 1 (instrument incrementally) | Make every query's pipeline steps inspectable for debugging and portfolio narrative | Step-level tracing, latency + token logging, eval-score logging per query |
  
## 5. Phase Detail  
## Phase 0 — Data Models & Contracts  
Define, before any other code, the schemas that every downstream phase will read/write: Document (id, filename, status), Chunk (chunk_id, document_id, page_number, section_type, text, table_flag), Citation (chunk_id → page_number, snippet), Cell (row/document_id, column/question_id, answer, confidence, citations, status), Query (question text, target document(s)), EvalResult. Getting this right first avoids rework in ingestion, retrieval, and UI simultaneously.  
## Phase 1 — Ingestion Pipeline  
Upload validation (file type, size limit) → PyMuPDF + pdfplumber parse (text, tables as structured markdown, page numbers, section labels, standalone-vs-consolidated tagging where detectable) → semantic chunking with overlap that preserves table integrity → embedding via the provider selected by `APP_ENV` (BGE-M3 locally, Google `text-embedding-004` when deployed) → write vectors + metadata to the Qdrant collection appropriate to that mode (local embedded vs. Qdrant Cloud) → build/update the BM25 index from the same chunk set. Fallback to basic text extraction if layout parsing fails on a page. Persist the index to disk so re-querying doesn't require re-embedding.

**Dual-mode note:** BGE-M3 (local) and Google `text-embedding-004` (deployed) produce different vector dimensionalities (1024 vs 768), so the embedder is implemented behind a common interface with a factory that selects the concrete provider from config — the indexer and all downstream retrieval code are provider-agnostic. `APP_ENV` must be set and valid before ingestion runs; the app fails fast rather than guessing a mode from available credentials. As of this revision, the local BGE-M3 path has a known incomplete download (tokenizer files) and is deprioritized — the deployed (Google embeddings) path is the one being actively built and verified first.  
## Phase 2 — Hybrid Retrieval & Reranking  
Given a query and a document scope: embed the query with the same BGE-M3 model, run dense search (top 20) against that document's chunks, run BM25 search over the same set, fuse via RRF, rerank the fused candidates with the local cross-encoder reranker, return top 5.  
## Phase 3 — Grounded Generation & Hallucination Mitigation  
Build a strict context-only prompt from the top-5 chunks, call the Groq-hosted LLM, require inline citation markers, map generated spans back to chunk_id → page_number. Preserve numeric precision exactly as in source. Explicitly distinguish standalone vs. consolidated figures. Run a post-generation NLI/LLM-judge faithfulness check against the same top-5 chunks; downgrade confidence or block the answer if the check fails. If the answer isn't in context, return the fixed "not enough information" response rather than guessing.  
## Phase 4 — Query Orchestration API  
One endpoint per row × column cell request that runs Phases 2–3 end to end and returns a structured result (answer, confidence, citations, status). Handles multi-part questions by resolving each part with its own citations. This is the seam the grid UI and the eval runner both call into — build it as a clean, testable contract, not an ad hoc handler.  
**Request shape (conceptual, adapt field names to the Phase 0 schemas):**  
```
POST /query
{
  document_id: string,
  question: string          // may be multi-part, e.g. "YoY revenue growth and primary risk factors"
}
  
```
**Response shape:**  
```
{
  cell_id: string,
  status: "done" | "blocked" | "error",
  parts: [                  // one entry even for single-part questions
    {
      answer: string,
      confidence: "high" | "medium" | "low" | "blocked",
      citations: [ { chunk_id, page_number, snippet } ],
      faithfulness_score: number
    }
  ]
}
  
```
This contract is what makes the grid UI (Phase 5) and the eval runner (Phase 7) interchangeable callers — the eval runner is effectively a headless client of this same endpoint, run against the golden dataset instead of live UI clicks.  
## Phase 5 — Grid Workspace UI  
Upload screen (single or multi-document). Grid workspace: documents as rows, user-added questions as columns, added either by typing directly into a new column or via a side chat panel that converts a natural-language question into a column applied across all rows. Each cell shows live status (queued → retrieving → generating → done) so the grid visibly fills in rather than blocking on one spinner, plus a compact answer and a color-coded confidence badge.  
## Phase 6 — Cell Detail Panel & Citation Verification  
Clicking a cell opens a detail panel: full answer, retrieval/reasoning trace, citation chips. Clicking a citation chip opens an inline PDF viewer scrolled to the cited page. This is the product's core trust mechanism — the North Star metric (citation-click rate) is measured here.  
## Phase 7 — Evaluation Pipeline  
Build a golden dataset of question/expected-answer pairs against a real sample filing (e.g. an HDFC Bank report). Automate retrieval and generation evals using Ragas or equivalent, tracking faithfulness, context precision/relevance, and citation accuracy against the guardrails in the PRD (faithfulness ≥ 90%, context precision ≥ 80%, citation accuracy ≥ 95%). Store failed hallucination checks for review.  
## Phase 8 — Observability  
Wrap every pipeline step (parse, retrieve, rerank, generate, verify) in tracing that captures latency and token usage; log eval scores per query for later analysis. This phase can be built incrementally alongside Phases 1–4 rather than strictly after — instrument as you go, formalize the dashboard last.  
  
## 6. Failure Modes & Fallbacks  
A plan that only describes the happy path isn't buildable. These are the failure cases coding agent must handle explicitly, by phase:  

| Failure | Where it's caught | Fallback behavior |
| ---------------------------------------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Scanned / image-only PDF (no extractable text) | Phase 1, post-parse | If extracted text is below a minimum word-count threshold, reject the upload with a clear error ("this document appears to be scanned images; please upload a text-searchable PDF") rather than silently indexing an empty document. Full OCR is out of scope (see Non-Goals). |
| Layout parsing fails on a specific page | Phase 1, per-page | Fall back to basic text extraction for that page only; don't fail the whole document over one malformed page. |
| Query has no relevant match in the document | Phase 2, post-rerank | If the top reranked score falls below a set threshold, skip generation entirely and return the fixed "not enough information" response — this is cheaper and safer than letting the LLM try anyway. |
| Faithfulness check fails | Phase 3, post-generation | Downgrade confidence to "low"/"blocked" rather than silently showing an unverified answer; log the failure for eval review (Phase 7). |
| LLM API rate limit hit (Groq free tier) | Phase 4 | Queue and retry with backoff rather than failing the cell outright; surface a "queued" cell status so the grid doesn't look broken mid-run. |
| Standalone/consolidated ambiguity | Phase 1 tagging + Phase 3 prompt constraint | If section-level tagging can't confidently classify a chunk, the generation prompt must still force the model to state which basis (or "unspecified") the figure came from — never let it guess silently. |
| `APP_ENV` unset or mode-required credentials missing | Phase 1, startup | Fail fast at app startup with a clear error naming the missing variable — never silently default to a mode or fall back to a degraded config. |
| Embedding dimensionality mismatch (e.g. querying a BGE-M3 collection with a Google-embedded query vector, or vice versa) | Phase 1/2, index or query time | Not recoverable at runtime — this is prevented structurally: the Qdrant collection schema is created per-mode and the embedder provider is derived from the same `APP_ENV` value used to select the collection, so the two can't drift apart within a single running instance. Local and deployed collections are never shared or migrated between each other. |
  
## 7. Environment & Local Layout  
Keep this deliberately minimal — enough for coding agent to place things consistently without over-specifying implementation. **This section now covers both modes; see Section 3 for the full dual-mode rationale.**
* All local state (raw uploads, processed chunks, local vector index, BM25 index, caches) lives inside the project folder, not a system-wide path — no global installs, nothing outside the repo. This applies regardless of `APP_ENV`; Qdrant Cloud is the only piece of state that lives outside the project folder in deployed mode, by necessity.  
* Secrets live in a single `.env` file locally (never committed), and in the host's environment variable settings when deployed (Render for backend, Vercel for frontend). An `.env.example` in the repo documents every variable and which mode requires it.  
* Required variables: `APP_ENV` (both modes, always required) · `GROQ_API_KEY` (both modes) · `GOOGLE_API_KEY` (deployed only) · `QDRANT_URL` + `QDRANT_API_KEY` (deployed only). Local mode requires no external credentials beyond Groq.  
* **Local mode** non-local runtime dependency: the Groq API call only. Everything else — parsing, embedding, vector search, reranking, faithfulness-check model calls if run locally — works with no network access once dependencies are installed.  
* **Deployed mode** non-local runtime dependencies: Groq (generation), Google (embeddings), Qdrant Cloud (vector store). No local reranker is available in this mode (see Section 3) — retrieval quality relies on RRF fusion alone, a documented and accepted tradeoff, not a bug to fix by smuggling in a paid API later without a deliberate decision.  
## 8. Product Guardrails (carried from PRD, unchanged)  
* Every answer must include at least one citation with a page/section reference.  
* No answer may use outside knowledge when context is insufficient — respond with the fixed "not enough information" message.  
* Standalone and consolidated figures must never be conflated.  
* Faithfulness ≥ 90%, context precision/relevance ≥ 80%, citation accuracy ≥ 95% on the golden dataset.  
* Time-to-first-token target < 2 seconds.  
* North Star metric: % of generated cells where the user clicks a citation to verify it.  
## 9. Explicit Non-Goals (unchanged from PRD)  
Multi-year cross-document comparison, real-time market data, automated investment recommendations, trading/portfolio management, enterprise SSO/advanced access control, bulk processing at data-room scale, cross-cell computation/formulas, autonomous multi-agent workflows, full OCR for scanned PDFs, pixel-level bounding-box citation highlighting.  
  
## 10. Open Decisions Deferred to Build Time  
* Exact Groq model selection (pick the best available current-generation instruct model at build time — the free-tier roster changes).  
* Golden dataset size beyond the PRD's minimum bar (start at ~20 questions precedent, expand if eval variance is high).  

**Resolved (previously open, closed this revision):**
* ~~Whether to promote local Qdrant to Qdrant Cloud for a deployed demo~~ → **Decided:** deployed mode uses Qdrant Cloud free tier; local dev keeps embedded Qdrant. Confirmed config-only for the vector store client itself, though the collection schema still differs per mode (see Section 3, Embeddings row).
* **Backend host** → **Render**, chosen over Railway for free-tier stability and true $0 cost (see Section 3).
* **Deployed-mode embeddings** → **Google `text-embedding-004`**, chosen over keeping BGE-M3 in production (RAM-infeasible on free tiers).
* **Deployed-mode reranker** → **No reranker; RRF-only.** No production-viable free-tier reranking API exists; this is an explicit, documented capability gap between modes rather than a silent omission.
* **Mode-switch mechanism** → explicit required `APP_ENV` env var (`local` | `deployed`), validated at startup, never inferred from key presence. 
