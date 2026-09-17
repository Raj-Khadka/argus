# Argus — Grid-Based Financial Document Analysis Workspace

> Documents as rows, questions as columns, cited AI answers as cells — like a spreadsheet built for verification.

**Status:** 8 phases complete, verified locally. No deployment yet — local-only at this stage by design. Latest: `4352abb` (Phase 8 observability + subsequent UI polish; see `git log`).

---

## What Argus is

Argus is a grid-based workspace for financial document analysis, inspired by Hebbia's Matrix: you upload filings, each document becomes a row, each natural-language question becomes a column, and every row × column intersection is populated by a grounded, cited answer in its own cell.

Built for equity/credit/IB analysts and finance students who need fast, auditable answers from dense NSE/BSE and 10-K-style filings. It solves the failure mode of generic RAG/chatbots on quantitative, table-heavy reports — slow manual lookup, hallucinated figures, and no citation trail — by combining hybrid retrieval, strict context-only generation, and per-cell faithfulness checks with clickable citations back to the source passage.

---

## Architecture at a glance

### Five-stage pipeline + two wrapping layers

Top-to-bottom data flow (see `Implementation Plan.md` §2 for full diagram). Stage 1 runs once per upload; stages 2–3 run fresh per grid cell; stage 4 consumes stage 3 output; stage 5 observes/grades all stages.

```
┌─ STAGE 1: INGESTION (once per document) ─────────────────────────────┐
│  PDF upload → validate (type .pdf, ≤25 MB)                           │
│       ↓                                                              │
│  Parse (PyMuPDF + pdfplumber) → text, tables→markdown, page/section  │
│       ↓                                                              │
│  Semantic chunk (overlap, table-aware) → page_number, section_type   │
│       ↓                                                              │
│  Embed (provider selected by APP_ENV) ─┬─ Vector store (Qdrant)      │
│                                        └─ BM25 keyword index          │
└───────────────────────────────────────┼──────────────────────────────┘
                                        │ document marked "indexed"
                                        ▼
┌─ STAGE 2: RETRIEVAL (per cell: one document × one question) ─────────┐
│  Query → embed → Dense top 20  +  BM25 top 20  →  RRF fusion (k=60)  │
│                                    ↓                                 │
│                         Rerank (local) or passthrough (deployed) → top 5 │
└───────────────────────────────────────┼──────────────────────────────┘
                                        ▼
┌─ STAGE 3: GENERATION & VERIFICATION ─────────────────────────────────┐
│  Top 5 chunks + query → context-only prompt → Groq LLM               │
│       ↓ citation mapping (span → chunk_id → page_number)             │
│  Faithfulness check (LLM-as-judge, threshold 0.7) → confidence score │
│       ↓                                                              │
│  Structured cell result: { answer, confidence, citations[], status }  │
└───────────────────────────────────────┼──────────────────────────────┘
                                        ▼
┌─ STAGE 4: GRID WORKSPACE (UI) ───────────────────────────────────────┐
│  Grid: rows = documents, columns = questions                         │
│  Cell: queued → retrieving → generating → done | blocked | error     │
│  Cell: compact answer + confidence badge → click → detail panel      │
│  Detail panel: full answer, reasoning trace, citation chips → PDF viewer (page jump) │
└──────────────────────────────────────────────────────────────────────┘

════════════ STAGE 5: EVALUATION & OBSERVABILITY (wraps every stage) ═══
 Golden dataset (20 Q/A) → Eval runner → faithfulness / context precision / citation accuracy
 Every stage above → Tracing (latency, token usage) → spans.jsonl + queries.jsonl → report
```

Source: `Implementation Plan.md` §2–2.1 and `backend/app/observability/README.md`.

### Dual-mode architecture

Argus runs in two modes selected by the **required** `APP_ENV` variable (`local` | `deployed`). The app fails fast at startup if `APP_ENV` is unset. Provider and collection are derived from `APP_ENV` — never hard-coded downstream (`app/config.py`, `app/ingest/embedder.py`, `app/ingest/indexer.py`).

| Component | Local dev (`APP_ENV=local`) | Deployed (`APP_ENV=deployed`) |
|---|---|---|
| Embedder | BAAI/bge-m3, local via sentence-transformers (1024-dim) | Google `text-embedding-004` (`models/gemini-embedding-001`, 768-dim) |
| Vector store | Local embedded Qdrant (on-disk, `backend/data/processed/qdrant/`) | Qdrant Cloud (free tier, `argus_chunks_deployed`) |
| Reranker | `bge-reranker-v2-m3` (local cross-encoder) | **None — RRF fusion output goes directly to generation** |
| Backend host | Local process | Render (planned) |
| Frontend host | Local process | Vercel (planned) |

> **Known, deliberate gap:** deployed mode has no reranker. No production-viable free-tier reranking API exists at portfolio scale — RRF-only is the accepted fallback. Difference is documented, not hidden, and eval scores are expected to differ between modes.

Table reused from `PRD Argus.md` §11.5 and `Implementation Plan.md` §3. BM25 (`bm25s`), RRF, Groq LLM, and parsing are identical in both modes. Local and deployed Qdrant collections are schema-incompatible (different vector sizes) and never shared or synced.

---

## Tech stack

One line per layer — actual library used (not aspirational).

| Layer | Tool / library |
|---|---|
| **Backend** | FastAPI + Uvicorn, Python 3.14, Pydantic v2 |
| **Frontend** | Next.js 16.3.1, React 19.2.8, Tailwind CSS 4, TypeScript 5 |
| **PDF parsing** | PyMuPDF + pdfplumber (tables → markdown) |
| **Chunking** | Semantic, table-aware, overlap (500 words / 50 overlap) |
| **Vector store** | Qdrant (embedded local / Cloud deployed, via `qdrant-client`) |
| **Keyword search** | BM25 via `bm25s` (NPZ + JSON, rebuilt per ingestion) |
| **Embeddings (local)** | BAAI/bge-m3, 1024-dim (`sentence-transformers`) |
| **Embeddings (deployed)** | Google `gemini-embedding-001` / `text-embedding-004`, 768-dim (`google-genai`) |
| **LLM generation** | Groq API, `qwen/qwen3.8-27b` (fallback `openai/gpt-oss-20b`; swappable via `GROQ_MODEL`, `app/config.py:125`) |
| **Retrieval fusion** | Reciprocal Rank Fusion, k=60 (`app/config.py:RRF_K`) |
| **Reranker** | `bge-reranker-v2-m3` local (deployed: `RRFPassthroughReranker`, no call) |
| **Hallucination check** | LLM-as-judge vs. top-5 chunks (threshold 0.7, `app/generation/faithfulness.py`) |
| **Evaluation** | Custom deterministic metrics (`backend/eval/metrics.py`) — Ragas not used (see eval report §6.4) |
| **Observability** | Custom JSONL tracer, no Langfuse (`backend/app/observability/`, `spans.jsonl` + `queries.jsonl`) |
| **PDF viewer** | `react-pdf` (page-level scroll/highlight; bounding-box is out of scope) |

Source: `Implementation Plan.md` §3, `backend/requirements.txt`, `backend/app/config.py`, `frontend/package.json`, `backend/app/observability/README.md`, `backend/eval/report.md` §6.4.

---

## Setup & running locally

All state lives inside the repo (no global installs). `backend/data/` is gitignored. Verified path is **deployed mode** — that is the run that produced the Phase 7/8 reports.

### Prerequisites

| Requirement | Version / value | Where to get it |
|---|---|---|
| Python | **3.14** (do not upgrade per `AGENTS.md`) | installed on this machine (`python3 --version` → 3.14.6) |
| Node | 18+ (tested on 22.17.0) · npm 10.9.2 | `node --version` |
| `GROQ_API_KEY` | required in both modes | https://console.groq.com/keys |
| `GOOGLE_API_KEY` | required only when `APP_ENV=deployed` | https://aistudio.google.com/apikey |
| `QDRANT_URL` + `QDRANT_API_KEY` | required only when `APP_ENV=deployed` | Qdrant Cloud dashboard |
| `APP_ENV` | **required**, `local` \| `deployed` | `.env` at repo root (see `.env.example`) |

Copy env template:

```bash
cp .env.example .env   # edit .env and set APP_ENV + required keys
# .env lives at repo root; backend loads via load_dotenv("../../.env") from backend/app/main.py:3
```

Deployment source: backup remote `argus-backup` (private) exists; this public repo (`argus`) is the deployment source for live targets Render (backend) + Vercel (frontend) + Qdrant Cloud per `Implementation Plan.md` §7. No live URL is active yet — deployment is the next step after this commit. This runs locally for now by design (`backend/eval/report.md` §7).

### Backend

From `backend/` (commands pulled from `AGENTS.md` and the Phase 7 live run):

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Verified mode (the one that produced report.md/report.json — provider google, collection argus_chunks_deployed)
APP_ENV=deployed uvicorn app.main:app --reload
# Alternative: APP_ENV=local uvicorn app.main:app --reload  (requires only GROQ_API_KEY)

# Health check (after boot, should match eval report header)
curl http://127.0.0.1:8000/health
# → {"status":"ok","env":"deployed","embedding_provider":"google"}
```

- Ingest: `POST /documents/ingest` (multipart PDF, 25 MB limit, `app/main.py:51`).
- Query (per cell): `POST /query` → `Cell` with `parts[]` (see `backend/app/models.py:80` and `backend/app/api/query.py`).
- Backend runs at `http://localhost:8000` by default.

### Frontend

From `frontend/`:

```bash
cd frontend
npm install
npm run dev
```

Runs at `http://localhost:3000`. The grid workspace (`frontend/src/components/GridWorkspace.tsx`) calls the backend query endpoint per cell.

### Eval suite

Requires a running backend (`APP_ENV=deployed`) and the ingested sample doc `43d3fb32-3396-4ccb-8669-2af26de4a257` (4-chunk HDFC Q1 FY2027 synthetic). Do not re-run to generate "fresh" numbers — figures below are from the committed artifacts (`backend/eval/report.md` / `report.json`, run 2026-08-29). Commands are for reproducibility only.

```bash
# From repo root (stdlib urllib — no new pip dep):
python -m backend.eval.run --url http://127.0.0.1:8000
# With explicit paths (as in backend/eval/run.py:3):
python -m backend.eval.run --url http://127.0.0.1:8000 --dataset backend/eval/golden_dataset.json --out backend/eval/report.md
```

Outputs: `backend/eval/report.md`, `backend/eval/report.json`, `backend/eval/failures.jsonl` (FR-34, inspectable).

### Observability report

No external service — JSONL under `backend/data/processed/traces/` (gitignored, auto-created per `app/config.py:TRACE_DIR`, `backend/app/observability/README.md`).

```bash
# From repo root (default paths):
python -m app.observability.report --path backend/data/processed/traces/queries.jsonl --spans backend/data/processed/traces/spans.jsonl
# Or from backend dir:
python -m app.observability.report

# Ad-hoc inspection:
cat backend/data/processed/traces/spans.jsonl | jq -s 'sort_by(.start_ts) | .[-20:] | .[] | {stage, duration_ms, metadata}'
cat backend/data/processed/traces/spans.jsonl | jq 'select(.stage=="generation.llm") | {request_id, duration_ms, metadata: {prompt_tokens, completion_tokens, total_tokens, model, ttft_note}}'
cat backend/data/processed/traces/queries.jsonl | jq '{timestamp, question_preview, status, confidences, faithfulness_scores, citation_counts, total_latency_ms}'
```

See `backend/app/observability/README.md` for stage table (`ingest.*`, `retrieval.*`, `generation.*`, `orchestration.*`, `api.post_query`) and `RequestIdMiddleware` correlation.

---

## What's implemented — phase-by-phase summary

Pulled from `Implementation Plan.md` §4 Build Order and verified against `git log` (`4352abb` latest at time of fix; see `git log` for current HEAD) and each phase's on-disk artifacts. One row per phase.

| Phase | Milestone | Status |
|---|---|---|
| **0** | Data models & contracts | **Done** — `backend/app/models.py` (`Document`, `Chunk`, `Citation`, `Cell`/`CellPart`, `Query`, `EvalResult`) + `frontend/src/types/models.ts` mirror. |
| **1** | Ingestion pipeline | **Done** — validate → parse (PyMuPDF+pdfplumber) → semantic chunk → embed (BGE-M3/Google via `get_embedder()`) → Qdrant + BM25 write (`backend/app/ingest/`). `APP_ENV` fails fast if unset. |
| **2** | Hybrid retrieval & reranking | **Done** — dense top 20 + BM25 top 20 → RRF fusion (k=60) → cross-encoder rerank (`bge-reranker-v2-m3`) local / passthrough deployed → top 5 (`backend/app/retrieval/`). |
| **3** | Grounded generation & hallucination mitigation | **Done** — context-only prompt → Groq (`qwen/qwen3.8-27b`, fallback `openai/gpt-oss-20b`; eval report 2026-08-29 used `openai/gpt-oss-120b`) → citation mapping → faithfulness check (LLM-as-judge, 0.7) → confidence (`high`/`medium`/`low`/`blocked`) (`backend/app/generation/`). `NOT_ENOUGH_INFO` guardrail enforced. |
| **4** | Query orchestration API | **Done** — `POST /query` per row × column cell, multi-part splitting, per-part sequential `generate()`, structured `Cell` response (`backend/app/api/query.py`, `backend/app/orchestration/`). |
| **5** | Grid workspace UI | **Done** — upload screen, grid (rows = docs, columns = questions), per-cell status `queued → retrieving → generating → done`, confidence badges (`frontend/src/components/`, `frontend/src/hooks/useArgusGrid.ts`). |
| **6** | Cell detail panel & citation verification | **Done** — click cell → detail panel (full answer, reasoning trace, citation chips) → click chip → inline PDF viewer page jump. |
| **7** | Evaluation pipeline | **Done** — golden dataset (20 Q/A, `backend/eval/golden_dataset.json`) → runner (`backend/eval/run.py`) → metrics (`backend/eval/metrics.py`) → `report.md`/`report.json`/`failures.jsonl`. |
| **8** | Observability | **Done** — non-invasive `trace_span`/`@traced` + `RequestIdMiddleware` across `ingest.*`, `retrieval.*`, `generation.*`, `orchestration.*`, `api.*`; `spans.jsonl` + `queries.jsonl` + `report.py`; docs in `backend/app/observability/README.md`. |

---

## Evaluation results

Measured on the **4-chunk HDFC Q1 FY2027 synthetic filing** (`43d3fb32-3396-4ccb-8669-2af26de4a257`), 20 questions (single-part 8, standalone-consolidated 3, multi-part 3, unanswerable 4, qualitative 2), backend `APP_ENV=deployed` (`embedding_provider=google`, `embedding_dim=768`, `qdrant_collection=argus_chunks_deployed`, `groq_model=openai/gpt-oss-120b` at eval time — current default is `qwen/qwen3.8-27b` (fallback `openai/gpt-oss-20b`) per `backend/app/config.py:125`, `rrf_k=60`, `retrieval_low_score_threshold=0.02`, `faithfulness_threshold=0.7`). Run `2026-08-29T06:35:21+00:00`, total wall 445.2s, sleep 2.5s between queries (Groq 30 RPM).

### Guardrails (PRD §9 — explicit pass/fail)

| Guardrail | Target | Measured | Verdict |
|---|---|---|---|
| Faithfulness | 90.0% | **100.0%** (20/20 pass, mean score 1.0) | PASS |
| Context precision (guardrail-aware, citation-proxy) | 80.0% | **100.0%** (raw 100.0%, mean) | PASS |
| Citation accuracy | 95.0% | **100.0%** mean | PASS |
| Answer correctness (PRD success ≥80%) | 80.0% | **100.0%** | PASS |

Direct-retrieve precision (informational, pure `retrieve()` import): **23.8%** — artifact of the thin 4-chunk corpus where top-5 retrieves all 4 chunks; see caveat below. Guardrail precision uses the citation-proxy definition documented in the metric and flags unanswerable correctly-blocked as 1.0 (FR-22).

### Per-category breakdown

| Category | N | Faithfulness | Precision | Citation acc | Correctness |
|---|---|---|---|---|---|
| Multi-part | 3 | 100.0% | 100.0% | 100.0% | 100.0% |
| Qualitative | 2 | 100.0% | 100.0% | 100.0% | 100.0% |
| Single-part | 8 | 100.0% | 100.0% | 100.0% | 100.0% |
| Standalone-consolidated | 3 | 100.0% | 100.0% | 100.0% | 100.0% |
| Unanswerable | 4 | 100.0% | 100.0% | 100.0% | 100.0% |

### Latency (FR-39) — TTFT proxy

Reported as total response time because the Groq client is non-streaming (`app/generation/llm.py:73` — `ttft_ms: null`, see limitations).

| Metric | ms |
|---|---|
| Mean | 22259.2 |
| p50 | 22469.4 |
| p95 | 42858.2 |
| Min | 4067.7 |
| Max | 52791.0 |

Target TTFT < 2000 ms is **not met on total latency** — flagged as limitation, not hidden. PRD target applies to first-token latency, which requires streaming to measure separately.

Token usage is log-only in `generation.llm` spans (`prompt_tokens`/`completion_tokens` at `app/generation/llm.py:85`), not in the `Cell` API response (`backend/app/models.py:80` has no token fields).

### How to read these numbers — honest caveat

**Weak signal, not strong.** All 100% scores were measured on a 4-chunk synthetic document where vocabulary is tiny and BM25 almost always finds the correct chunk. Context precision is optimistic vs production, and the confidence rule's `top_score ≥ 0.03 → high` path is the only one exercised (RRF top ~0.032 for rank #1 in both dense+BM25; `0.02–0.03` medium/low band is structurally untestable without a larger corpus). PRD §11.5 notes deployed RRF-only scores will differ from local with reranker — these are deployed-mode scores. Treat results as **directional** (pipeline correctness, not benchmark).

Source: `backend/eval/report.md` §§1–4, `backend/eval/report.json` (faith_pass_rate, precision_mean, citation_mean, correctness_rate, latency_stats), recomputed note 2026-08-29 with financial-figure numeric filter and hybrid direct-retrieve.

---

## Known limitations / honest gaps

Presenting rigor, not apologizing — every gap below is documented in a committed report and has a defined owner/future path. No gap is silently patched.

1. **Deployed mode has no reranker (RRF-only).** Documented tradeoff (`PRD §11.5`, `Implementation Plan.md` §3, `backend/eval/report.md` §6.3). `app/retrieval/reranker.py:23` is `RRFPassthroughReranker` in deployed. Adding a reranker API (Cohere/Jina etc.) requires a new decision in `Implementation Plan.md` with cost/latency tradeoffs — not a silent fix.

2. **Confidence rule `top_score ≥ 0.03` branch untested against real medium/low cases.** 4-chunk corpus produces RRF top ~0.0328 (rank #1 in both lists) per `app/config.py:168`; `0.02–0.03` medium/low band cannot be produced without a larger corpus. This eval only exercises the `high` path for answerable questions (`report.md` §6.1).

3. **TTFT not separable from total latency (non-streaming Groq client).** `app/generation/llm.py:73` calls `client.chat.completions.create` without `stream=True`; each `generation.llm` span emits `ttft_ms: null` + `ttft_note`. Total latency (mean ~22s) is honest; do not interpret as TTFT. Streaming would change return semantics — proposal-only (`backend/app/observability/README.md` limitation 1).

4. **Token usage is log-only, not exposed in the API response.** Captured from `resp.usage` at `app/generation/llm.py:85` into `generation.llm` spans and aggregated via `spans.jsonl`/`queries.jsonl`. `Cell`/`CellPart` (`backend/app/models.py:80`) has no token fields — response contract deliberately unchanged per Phase 8 scope (`observability/README.md` limitation 2).

5. **Small eval corpus (4 chunks, ~20 golden questions) — eval scores are directional, not conclusive.** BM25 precision is artificially high on 4 chunks; direct precision 23.8% vs guardrail-proxy 100.0% illustrates the artifact (`report.md` §§6.2, 6.5, `report.json:direct_precision_mean`).

6. **No deployment yet — local-only at this stage.** `git remote -v` is empty, no Vercel/Render deploy triggered, no push (`report.md` §7, `Implementation Plan.md` §3). This is intentional for the current build milestone.

---

## Project structure

Top two levels only (not an exhaustive file listing).

```
argus/
├── backend/                 FastAPI app (Python)
│   ├── app/
│   │   ├── main.py          FastAPI entrypoint (health + /documents/ingest + /query router)
│   │   ├── models.py        Pydantic schemas (Document, Chunk, Citation, Cell, Query, EvalResult)
│   │   ├── config.py        APP_ENV switch, EMBEDDING_DIM, QDRANT_COLLECTION, thresholds
│   │   ├── ingest/          validator, parser (PyMuPDF+pdfplumber), chunker, embedder, indexer
│   │   ├── retrieval/       dense, sparse (BM25), RRF fusion, reranker, service
│   │   ├── generation/      prompt, llm (Groq), citations, faithfulness, confidence, service
│   │   ├── orchestration/   splitter (multi-part), service (per-cell orchestration)
│   │   ├── observability/   tracer, middleware, store (JSONL), report.py, README.md
│   │   └── api/             query.py (POST /query router)
│   ├── eval/                golden_dataset.json, metrics.py, run.py, report.md/json, failures.jsonl
│   ├── data/                raw/ + processed/ (qdrant/, bm25/, traces/ — gitignored)
│   ├── requirements.txt     pinned deps (FastAPI, qdrant-client, bm25s, groq, etc.)
│   └── .venv/               local venv (no global installs)
├── frontend/                Next.js 16 app (TypeScript, Tailwind)
│   ├── src/
│   │   ├── app/             App Router pages (layout, page, globals.css)
│   │   ├── components/      GridWorkspace, Grid, Cell, Badge, UploadScreen
│   │   ├── hooks/           useArgusGrid
│   │   ├── lib/             api, validators
│   │   └── types/           models.ts (mirrors backend models.py)
│   └── package.json
├── PRD Argus.md             Product requirements (vision, guardrails, architecture §11)
├── Implementation Plan.md   5-stage pipeline, tech stack, phases 0–8, failure modes
├── .env.example             Documents all env vars and which mode requires them
├── .gitignore               Ignores backend/.venv, frontend/node_modules, backend/data/, .env
└── README.md                This file
```

Portions of `AGENTS.md` document provider-access rules (`get_embedder()`, `get_qdrant_client()`, `EMBEDDING_DIM`/`QDRANT_COLLECTION` from `app/config.py`) and the reranker-gap constraint.

---

*All claims above are traceable to committed artifacts: `PRD Argus.md`, `Implementation Plan.md`, `backend/app/config.py`, `backend/app/models.py`, `backend/eval/report.md` + `report.json`, `backend/app/observability/README.md`, and the local `git log` (`4352abb`, `9b8db0c`, `b415612` — `4352abb` is HEAD at time of this fix; see `git log` for current HEAD). If a number cannot be sourced from an existing artifact it is omitted or flagged as unverified — this README adds no re-measured figures and makes no outbound calls.*
