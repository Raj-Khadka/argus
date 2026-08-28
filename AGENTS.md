# Argus — Agent Instructions

## Project Structure

Two independent apps in one repo. No shared build system or monorepo tooling.

```
argus/
├── backend/          FastAPI app (Python)
│   ├── .venv/        local venv — all Python packages install here
│   ├── app/
│   │   ├── main.py       FastAPI entrypoint, health + ingest endpoints
│   │   ├── models.py     Pydantic schemas (source of truth for data contracts)
│   │   ├── config.py     APP_ENV mode switch, shared constants (paths, thresholds, model name)
│   │   └── ingest/       Ingestion pipeline package
│   │       ├── __init__.py   Orchestrator (ingest_document)
│   │       ├── validator.py  PDF type + size validation
│   │       ├── parser.py     PyMuPDF + pdfplumber extraction
│   │       ├── chunker.py    Semantic chunking with overlap
│   │       ├── embedder.py   Embedding provider (BGE-M3 local or Google API, selected by APP_ENV)
│   │       └── indexer.py    Qdrant + BM25 index write
│   └── data/         raw uploads + processed indexes (gitignored)
└── frontend/         Next.js 16 app (TypeScript, Tailwind)
    ├── src/
    │   ├── app/      App Router pages
    │   └── types/    TypeScript interfaces (must mirror backend models.py)
    └── node_modules/ local installs only
```

## Running

Backend (from `backend/`):
```bash
source .venv/bin/activate
APP_ENV=local uvicorn app.main:app --reload
```

Frontend (from `frontend/`):
```bash
npm run dev
```

## Environment

Argus runs in two modes selected by the **required** `APP_ENV` variable (`local` | `deployed`). The app fails fast at startup if `APP_ENV` is unset.

### Local Mode (default for dev)

- `.env` at repo root (gitignored) — copy `.env.example` to `.env`
- Backend loads it via `load_dotenv("../../.env")` from `backend/app/main.py`
- Required vars: `APP_ENV=local`, `GROQ_API_KEY`
- Non-local runtime dependency: Groq API call only. Everything else (parsing, embedding, vector search, reranking) is fully local.

### Deployed Mode (portfolio demo)

- Environment variables set on Render (backend) and Vercel (frontend)
- Required vars: `APP_ENV=deployed`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `QDRANT_URL`, `QDRANT_API_KEY`
- Uses Google `text-embedding-004` (768-dim) instead of local BGE-M3 (1024-dim)
- Uses Qdrant Cloud instead of local embedded Qdrant
- **No reranker** — RRF fusion output goes directly to generation (documented capability gap)

## Provider Access Pattern (later phases must follow)

Backend code that touches embeddings or vector search **must** use the abstractions in `app.config` and `app.ingest.embedder`. Hardcoding a provider, a vector size, or a collection name in downstream code is a bug.

- Embeddings: call `get_embedder()` from `app.ingest.embedder`. Never import `BGE_M3Embedder` or `GoogleEmbedder` directly from anywhere except `embedder.py` itself. The factory is the only sanctioned switch.
- Vector size: read `EMBEDDING_DIM` from `app.config`. Never write `768` or `1024` as a literal in retrieval, reranking, or generation code.
- Qdrant collection: read `QDRANT_COLLECTION` from `app.config`. Never hardcode `argus_chunks`.
- Qdrant client: call `get_qdrant_client()` from `app.ingest.indexer`. It branches on `APP_ENV` so callers don't need to know whether they're hitting embedded or Cloud.

## Reranker Gap (deployed mode)

Deployed mode has **no cross-encoder reranker**. RRF-fused retrieval output goes directly to generation. This is a deliberate, documented capability gap — not a TODO to be silently filled in.

**Constraint:** no later phase may add a reranker API call (Cohere, Jina, etc.) without an explicit decision recorded in `Implementation Plan.md`. If a phase needs to address reranking, it must propose it as its own change with cost / latency / quality tradeoffs. Do not "fix" this with a paid API by default.

## Data Models Contract

Backend (`backend/app/models.py`) and frontend (`frontend/src/types/models.ts`) define the same schemas. When adding/changing a model, update both files. The TypeScript types must stay in sync with the Pydantic models.

Key models: `Document`, `Chunk`, `Citation`, `Cell`, `CellPart`, `Query`, `Question`, `EvalResult`

## Constraints

- **No global installs.** Python venv is `backend/.venv`. All npm packages stay in `frontend/node_modules/`.
- **Local mode:** no cloud dependencies except Groq API (Phase 3+). Everything else runs locally.
- **Deployed mode:** cloud dependencies are Groq (generation), Google embeddings (embedding), Qdrant Cloud (vector store). No local reranker available.
- **Python 3.14** is installed on this machine. Do not upgrade Python itself.
- `data/` directory is gitignored — never commit uploaded PDFs or indexes.
- **Embedding dimensionality differs between modes** (BGE-M3: 1024-dim, Google: 768-dim). Local and deployed Qdrant collections are schema-incompatible and never shared or synced.

## Processed Data Layout

Under `backend/data/processed/`, ingestion creates two subdirectories:
- `qdrant/` — Qdrant embedded collection (auto-created on first ingestion)
- `bm25/` — bm25s persisted keyword index (NPZ + JSON, rebuilt after each ingestion)

Both are created automatically by the ingestion code, not pre-created manually.

## Build Order

Phases are defined in `Implementation Plan.md`. Each phase depends on the previous. Current status: **Phase 1 in progress** (ingestion pipeline).

- Phase 0: Data models & contracts ✅
- Phase 1: Ingestion pipeline (PDF parsing, chunking, embedding) 🔄
- Phase 2: Hybrid retrieval & reranking
- Phase 3: Grounded generation & hallucination mitigation
- Phase 4: Query orchestration API
- Phase 5: Grid workspace UI
- Phase 6: Cell detail panel & citation verification
- Phase 7: Evaluation pipeline
- Phase 8: Observability

## Next.js Warning

This repo uses Next.js 16.3.1 which has breaking changes from earlier versions. Before writing Next.js code, check `node_modules/next/dist/docs/` for current conventions — APIs and file structure may differ from training data.
