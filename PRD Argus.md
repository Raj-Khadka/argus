# Product Requirements Document: Argus

## 1. Product Vision

Build a grid-based financial document analysis workspace that allows analysts, investors, and students to run questions across one or many financial reports (NSE/BSE and general 10-K/annual-report style filings) and receive accurate, cited, grounded answers — populated cell by cell, the way a spreadsheet-native analyst already thinks.

The product should feel like an AI analyst workspace — an analytical engine built for verification, not a chatbot wrapper.

## 2. Problem Statement

Financial reports are long, dense, and table-heavy. Analysts spend hours manually cross-referencing:

- Profit and loss figures
- Segment revenue
- NPA ratios
- Capital adequacy ratios
- Auditor commentary
- Related party or subsidiary disclosures
- Exceptional items
- Management and governance notes
- Year-over-year trends and risk factors

Manual search is slow. Generic LLM chatbots and standard RAG wrappers fail on tabular data, lack auditability, and hallucinate quantitative metrics — making them unusable for rigorous finance workflows.

## 3. Target Users

### Primary User

- Equity research analyst
- Investment banking analyst
- Credit analyst
- Finance student building an AI portfolio

### User Needs

- Fast extraction of financial figures
- Exact, verifiable citations
- Table-aware answers
- Low hallucination risk
- Ability to verify source text quickly, down to the exact passage

## 4. Product Goals

### MVP Goals

- User can upload a financial PDF.
- System parses and indexes the PDF, preserving table structure.
- User can ask natural-language questions, including multi-part questions (e.g., "What is the YoY revenue growth and what are the primary risk factors?").
- System returns grounded answers with citations.
- Citations show page/section references and, where feasible, link to the exact source passage.
- System detects and mitigates hallucinations, surfacing a confidence signal.
- Product includes an evaluation pipeline with tracked quality metrics.

### Portfolio Goals

Demonstrate that the builder understands:

- AI product management
- RAG architecture and hybrid retrieval
- Retrieval quality and reranking
- AI evaluation methodology
- Hallucination mitigation
- Financial document constraints (standalone vs. consolidated, table semantics)
- UX for trust and verification
- Pipeline observability

## 5. Non-Goals for MVP

The MVP will not include:

- Multi-year cross-document comparison
- Real-time market data
- Automated investment recommendations
- Trading or portfolio management
- Enterprise SSO
- Advanced access control
- Bulk processing at Hebbia's scale (hundreds/thousands of documents in one grid) — MVP grid targets a handful of documents at once, not enterprise-volume data rooms
- Cross-cell computation or formulas (e.g., summing a column, comparing cells) — MVP cells are independent generated answers, not a live spreadsheet engine
- Autonomous multi-agent workflows
- Full OCR for scanned low-quality PDFs
- Exact pixel-level bounding-box citation highlighting (page/section-level citation is MVP; bounding box is a fast-follow)

## 6. Core User Flow

1. User lands on upload screen.
2. User uploads one or more financial report PDFs.
3. System validates file type and size.
4. System parses each PDF into text, tables, and metadata (page numbers, section labels).
5. System chunks content semantically, preserving table integrity, and generates embeddings.
6. User enters the grid workspace: each uploaded document becomes a **row**.
7. User adds a question as a new **column** (e.g., "Net profit for FY24", "Primary risk factors"), either by typing a single question or asking a natural-language question in the side chat panel that gets applied as a column across all rows.
8. For each row × column pair, the system runs hybrid retrieval (vector + BM25) scoped to that document.
9. System fuses results via reciprocal rank fusion and reranks.
10. System generates an answer using only retrieved context, with citation markers, and populates the corresponding **cell**.
11. System runs a post-generation faithfulness/hallucination check per cell.
12. User sees each cell populate with its answer and a confidence indicator; the grid fills in as processing completes across all documents.
13. User clicks a cell to open a detail panel showing the full answer, its reasoning/retrieval trace, and citation chips.
14. User clicks a citation chip to jump to and inspect the exact source passage in an inline PDF viewer.

## 7. Functional Requirements

### 7.1 Document Upload

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | User can upload PDF only | P0 |
| FR-2 | Max file size for MVP: 25 MB | P0 |
| FR-3 | System stores document locally in `data/raw` | P0 |
| FR-4 | System assigns unique document ID | P0 |
| FR-5 | System shows parsing/indexing status in real time | P0 |

### 7.2 Parsing and Ingestion

| ID | Requirement | Priority |
|---|---|---|
| FR-6 | Parse text and tables from PDF using `PyMuPDF` + `pdfplumber` | P0 |
| FR-7 | Preserve tables as structured markdown where possible | P0 |
| FR-8 | Store page number and section metadata per chunk | P0 |
| FR-9 | Detect standalone vs. consolidated sections | P1 |
| FR-10 | Chunk semantically with overlap to preserve table and context integrity | P0 |
| FR-11 | Fallback to basic PDF text extraction if layout parsing fails on a page | P1 |

### 7.3 Embedding and Storage

| ID | Requirement | Priority |
|---|---|---|
| FR-12 | Generate embeddings locally using `BAAI/bge-m3` | P0 |
| FR-13 | Store vectors and metadata (`page_number`, `chunk_id`, `section_type`) in a local FAISS index | P0 |
| FR-14 | Persist index to disk so re-querying a document doesn't require re-embedding | P1 |

### 7.4 Retrieval

| ID | Requirement | Priority |
|---|---|---|
| FR-15 | Use FAISS dense vector search over chunks (top 20 candidates) | P0 |
| FR-16 | Use BM25 keyword search for exact financial terms and figures | P0 |
| FR-17 | Combine dense and BM25 results using reciprocal rank fusion (RRF) | P0 |
| FR-18 | Rerank fused candidates locally using `BAAI/bge-reranker-base` | P0 |
| FR-19 | Return top 5 reranked chunks for generation | P0 |

### 7.5 Answer Generation

| ID | Requirement | Priority |
|---|---|---|
| FR-20 | Answer must use only retrieved context (no outside knowledge) | P0 |
| FR-21 | Answer must include inline citation markers | P0 |
| FR-22 | If answer is not found in context, respond "not enough information" | P0 |
| FR-23 | Preserve numeric precision exactly as in source, e.g. `19059.72` | P0 |
| FR-24 | Distinguish standalone vs. consolidated figures in the answer | P0 |
| FR-25 | Support multi-part questions by addressing each part with its own citations | P1 |
| FR-26 | Use a free-tier-compatible LLM API (e.g., Groq) for generation, optimized for low latency | P0 |

### 7.6 Citations

| ID | Requirement | Priority |
|---|---|---|
| FR-27 | Every answer must include at least one citation | P0 |
| FR-28 | Citation includes page number or section label | P0 |
| FR-29 | Citation includes source snippet | P1 |
| FR-30 | UI allows clicking a citation chip (within a cell's detail panel) to jump to source location in PDF viewer | P1 |
| FR-31 | Citation-to-source mapping is tracked from generated span → `chunk_id` → `page_number`, and remains addressable per row × column cell | P1 |

### 7.7 Hallucination Mitigation

| ID | Requirement | Priority |
|---|---|---|
| FR-32 | Run a post-generation faithfulness check (NLI-style or LLM-as-judge) against the top 5 context chunks | P0 |
| FR-33 | If check fails, downgrade confidence score or block the answer | P0 |
| FR-34 | Store failed hallucination checks for evaluation review | P1 |
| FR-35 | Surface a confidence score/badge to the user alongside every answer | P1 |

### 7.8 Evaluation

| ID | Requirement | Priority |
|---|---|---|
| FR-36 | Maintain a golden dataset of questions and expected answers | P0 |
| FR-37 | Run automated evals on retrieval and generation quality | P0 |
| FR-38 | Track faithfulness, context precision/relevance, and citation accuracy (e.g., via Ragas) | P0 |
| FR-39 | Track latency (time-to-first-token) and token usage per query | P1 |

### 7.9 Observability

| ID | Requirement | Priority |
|---|---|---|
| FR-40 | Trace all pipeline steps (parsing, retrieval, generation, eval) for latency and token usage | P1 |
| FR-41 | Log eval scores per query for later analysis | P1 |

## 8. UX Requirements

Argus follows a **grid-first workspace**, in the style of Hebbia's Matrix: documents as rows, questions as columns, answers as cells — not a linear chat thread. Financial analysts already think in spreadsheets; the interface should match that mental model rather than force one document and one question at a time.

| ID | Requirement | Priority |
|---|---|---|
| UX-1 | Simple upload screen supporting single or multi-document upload | P0 |
| UX-2 | Grid workspace: uploaded documents as rows, user-added questions as columns | P0 |
| UX-3 | Show per-cell parsing/indexing/generation status (e.g., queued → retrieving → generating → done) so the grid visibly fills in rather than blocking on a single spinner | P0 |
| UX-4 | User can add a new column by typing a question, applying it across all current rows at once | P0 |
| UX-5 | User can add a new row (upload another document) and existing columns auto-populate for it | P1 |
| UX-6 | Each cell shows a compact answer plus a confidence badge (color-coded: high/medium/low or blocked) | P0 |
| UX-7 | Clicking a cell opens a detail panel showing the full answer, retrieval/reasoning trace, and citation chips — surfacing the AI's steps rather than a black-box answer | P0 |
| UX-8 | Citation chips are inline within the cell's detail view | P0 |
| UX-9 | Clicking a citation chip opens an inline PDF viewer scrolled/highlighted to the exact source passage | P1 |
| UX-10 | Side chat panel lets the user phrase a question in natural language, which the system converts into a new column definition applied across all rows | P1 |
| UX-11 | User can sort/filter rows by a column's answer or confidence score | P2 |
| UX-12 | Show thumbs up/down feedback per cell | P1 |

## 9. Product Metrics

- **North Star Metric:** % of generated cells where the user clicks a citation to verify it in the PDF (proxy for trust and perceived accuracy).
- **Quality Guardrails:**
  - Faithfulness score ≥ 90% on golden dataset (hallucination rate < 10%).
  - Context precision/relevance ≥ 80% (measured via Ragas or equivalent).
  - Citation accuracy ≥ 95% (citation actually supports the claim).
- **Performance:** Time-to-first-token (TTFT) target < 2 seconds.
- **Engagement:** Average queries per uploaded document.

## 10. Success Criteria

MVP is successful if:

- User can upload a sample financial report (e.g., HDFC Bank annual report) and ask questions.
- System answers at least 80% of golden dataset questions correctly.
- Faithfulness score is at least 90% on golden dataset.
- All answers include citations.
- No answer uses outside knowledge when source context is missing.
- Local setup works entirely with local components (embedded Qdrant, local embeddings, local reranker) plus one external LLM API call — no other global/cloud dependency required. A separate, fully free-tier **deployed** configuration exists for a live portfolio demo — see Section 11.5.

## 11. System Architecture

Argus runs in two modes, switched by an explicit `APP_ENV` setting (`local` | `deployed`) rather than inferred from which credentials happen to be present. Local dev preserves a fully self-hosted RAG stack for the portfolio narrative; deployed mode trades some retrieval quality for a live, zero-cost, publicly shareable demo. Sections 11.1–11.4 describe local dev; Section 11.5 describes what changes when deployed.

### 11.1 Ingestion Pipeline

- **Parser:** `PyMuPDF` + `pdfplumber` — extracts text, retains table structure, extracts page numbers and section metadata. (Same in both modes.)
- **Chunker:** Semantic chunking with overlap, preserving table and financial-context integrity. (Same in both modes.)
- **Embedder:** `BAAI/bge-m3`, run locally (CPU-compatible). *Local mode only — see 11.5 for the deployed equivalent.*
- **Storage:** Local embedded Qdrant, storing vectors plus metadata (`page_number`, `chunk_id`, `section_type`). *Local mode only — see 11.5.*

### 11.2 Retrieval Pipeline

- **Query Embedding:** Same local BGE-M3 model. *Local mode only.*
- **Dense Retrieval:** Qdrant vector search (top 20 candidates).
- **Sparse Retrieval:** BM25 over the same chunk set for exact term/figure matches. (Same in both modes.)
- **Fusion:** Reciprocal rank fusion (RRF) combines dense + sparse results. (Same in both modes.)
- **Reranking:** `BAAI/bge-reranker-v2-m3` (local cross-encoder) filters fused candidates to top 5. *Local mode only — see 11.5, this stage does not exist in deployed mode.*

### 11.3 Generation & Mitigation Pipeline

- **LLM:** Groq API, a current-generation open-weight instruct model selected at build time (model roster changes; do not hardcode a specific model string). (Same in both modes.)
- **Hallucination Check:** Post-generation NLI-style or LLM-as-judge check verifying each claim against the top 5 context chunks. (Same in both modes.)
- **Citation Mapping:** Maps generated text spans back to `chunk_id` → `page_number`. (Same in both modes.)

### 11.4 Observability

- Lightweight tracing (e.g., Langfuse or equivalent) wraps all pipeline steps to capture latency, token usage, and eval scores per query. (Same in both modes.)

### 11.5 Deployed Mode — What Changes

Deployed mode targets a fully free-tier live demo (Vercel frontend, Render backend, Qdrant Cloud, Groq) with no local model weights, since free-tier hosts don't have the RAM to run BGE-M3 (~2.2GB) or a local cross-encoder reranker.

| Component | Local dev | Deployed |
|---|---|---|
| Embedder | BGE-M3 (local, 1024-dim) | Google `text-embedding-004` API (768-dim) |
| Vector store | Embedded Qdrant (on-disk) | Qdrant Cloud (free tier) |
| Reranker | `bge-reranker-v2-m3` (local cross-encoder) | **None — RRF fusion output goes directly to generation** |
| Backend host | Local process | Render |
| Frontend host | Local process | Vercel |

**Known, deliberate gap:** deployed mode has no reranking stage. No production-viable free-tier reranking API exists (Cohere's free trial is capped at 1,000 calls/month and barred from production use). Retrieval quality in deployed mode relies on RRF fusion alone — this is an accepted, documented tradeoff for a zero-cost live demo, not a defect to silently patch. Eval scores (Section 9) are expected to differ between modes as a result, and that difference is itself a legitimate, reportable eval finding.

**Note on data portability:** because BGE-M3 and Google's embeddings produce different vector dimensionalities, local and deployed Qdrant collections are schema-incompatible and are never shared, synced, or migrated between each other. Each mode maintains its own independent index built from the same source PDFs.

## 12. Implementation Plan

- **Phase 1 — Setup & Scaffolding:** Local environment, repo init, FAISS setup.
- **Phase 2 — Backend Core:** API server, PDF parsing, chunking, embedding, and FAISS ingestion.
- **Phase 3 — Advanced RAG & Evals:** Hybrid retrieval (BM25 + dense + RRF), reranking, LLM generation, golden dataset + automated eval integration.
- **Phase 4 — Frontend UI:** Grid workspace (rows/columns/cells), cell detail panel, inline PDF viewer, citation highlighting, confidence badges.
- **Phase 5 — Observability & Deployment:** Pipeline tracing, containerize backend, deploy frontend and backend.

## 13. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| PDF tables parse incorrectly | High | `PyMuPDF` + `pdfplumber` combo, preserve markdown tables, dedicate eval questions to table extraction |
| Standalone vs. consolidated confusion | High | Section metadata tagging + prompt constraints enforcing distinction |
| LLM hallucinates numbers | High | Faithfulness/NLI check, strict "context-only" prompt, mandatory citation enforcement |
| Free-tier API limits | Medium | Cache embeddings and responses; in local dev keep embeddings + reranker fully local (no API dependency); in deployed mode, batch Google embedding calls and rely on Groq's generous free-tier throughput |
| No reranker in deployed mode | Medium | Documented, accepted gap (see 11.5) — RRF-only fusion is the standard fallback; monitored via per-mode eval scores rather than masked |
| Citation-to-source mapping imprecise | Medium | MVP uses page/section-level citation; bounding-box precision is a fast-follow, not MVP-blocking |
| Latency too high | Medium | Use Groq for generation, cache embeddings, cap rerank candidate count at 20 |

## 14. Definition of Done

- Local setup works with no cloud dependency other than the LLM API call.
- Deployed setup runs entirely on free-tier infrastructure (Vercel, Render, Qdrant Cloud, Google embeddings, Groq) with no paid tier required, and its capability gap versus local (no reranker) is documented, not hidden.
- `APP_ENV` is required and validated at startup in both modes; the app fails fast with a clear error if the mode or its required credentials are missing, rather than silently defaulting.
- Sample PDF can be uploaded and indexed.
- User can ask single- and multi-part questions.
- All answers include citations with page/section references.
- Hallucination/faithfulness check runs on every generated answer.
- Eval script runs against the golden dataset and reports faithfulness, context precision, and citation accuracy — ideally run and reported for both modes so the retrieval-quality gap is quantified rather than assumed.
- Architecture and metrics documentation is complete.
- No global dependency is required for local development beyond the LLM API key.
