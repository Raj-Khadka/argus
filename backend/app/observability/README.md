# Observability — Phase 8

Lightweight, structured tracing for every pipeline stage. No external service, no new pip dependency.

## Why custom logger, not Langfuse

| Criterion | Langfuse | Custom JSONL (chosen) |
|---|---|---|
| New external service / API key | Yes — Langfuse Cloud or self-hosted instance | None |
| New outbound network call | Yes — trace ingest to Langfuse endpoint (beyond the three already approved: Groq, Google embeddings, Qdrant Cloud) — would require explicit justification per Hard Constraints | None |
| Dependencies | `langfuse>=2.x` + transitive `openai`, OTEL | Zero — uses stdlib `json`, `time`, `contextvars`, `threading` (same additive-dependency discipline as Phase 7 skipping Ragas) |
| Cost / free-tier risk | Langfuse Cloud free tier exists but adds another hosted account to a portfolio demo that currently has none beyond the three listed; self-host adds ops | No cost |
| Portfolio narrative | Hosted dashboard hides local inspectability | JSONL under `backend/data/processed/traces/` is gitignored, `jq`-queryable, trivially inspectable for interview narrative |
| Overhead | OTEL batching still adds latency | Sync append ~0.2ms per span; per-query ~14 spans << 22s mean latency |

Decision: custom JSONL, document skip rationale here. If a future phase wants hosted traces, propose Langfuse as its own RFC with cost/latency tradeoffs — do not silently add.

## What is traced

Every span record includes `request_id` (or `cell_id`), `stage`, `start_ts`/`end_ts` (ISO-8601 UTC), `duration_ms`, and stage-specific `metadata`.

| Pipeline | Stage (`stage`) | File:line | Key metadata |
|---|---|---|---|
| Ingestion | `ingest.ingest_document` | `app/ingest/__init__.py:31` | document_id, filename, file_size_bytes, total_pages, chunk_count, status |
| Ingestion | `ingest.validate` | `app/ingest/__init__.py:42` | is_valid |
| Ingestion | `ingest.save_raw` | `app/ingest/__init__.py:53` | raw_path |
| Ingestion | `ingest.parse` | `app/ingest/__init__.py:60` | total_pages, total_words |
| Ingestion | `ingest.chunk` | `app/ingest/__init__.py:75` | chunk_count |
| Ingestion | `ingest.embed` | `app/ingest/__init__.py:85` | embedding_provider (`app/config.py:141`), embedding_dim (`EMBEDDING_DIM`), dim |
| Ingestion | `ingest.index_write` | `app/ingest/__init__.py:97` | qdrant_collection (`QDRANT_COLLECTION`), vectors_written |
| Retrieval | `retrieval.retrieve` | `app/retrieval/service.py:45` | top_score, dense_n, sparse_n, fused_n, returned, query_preview |
| Retrieval | `retrieval.dense_search` | `app/retrieval/dense.py:33` | top_k, returned, top_score, query_preview |
| Retrieval | `retrieval.sparse_search` | `app/retrieval/sparse.py:78` | top_k, returned, top_score, query_preview |
| Retrieval | `retrieval.rrf_fuse` | `app/retrieval/fusion.py:13` | k, dense_n, sparse_n, fused_n, top_score, fused_top |
| Retrieval | `retrieval.rerank` | `app/retrieval/reranker.py:30` / `58` | mode=passthrough (deployed) or local_cross_encoder, top_n, returned, input_n |
| Generation | `generation.generate` | `app/generation/service.py:210` | query_preview, status, top_score, parts |
| Generation | `generation.generate_from_chunks` | `app/generation/service.py:64` | top_score, chunk_count, guardrail_triggered, confidence, faithfulness_score, citation_count |
| Generation | `generation.build_prompt` | `app/generation/prompt.py:47` | chunk_count, top_used, prompt_chars, has_context |
| Generation | `generation.llm` | `app/generation/llm.py:29` | model, temperature, max_tokens, prompt_tokens/completion_tokens/total_tokens, latency_ms, ttft_ms, ttft_note, status, attempts |
| Generation | `generation.citations` | `app/generation/citations.py:16` | chunks, markers_found, citations_mapped |
| Generation | `generation.faithfulness` | `app/generation/faithfulness.py:98` | threshold, faithfulness_score, passed, reason |
| Generation | `generation.confidence` | `app/generation/confidence.py:49` | top_score, faithfulness_score, faithfulness_passed, rule_version, confidence |
| Orchestration | `orchestration.query_document` | `app/orchestration/service.py:81` | document_id, query_preview, sub_questions, parts, status, confidences, citation_counts |
| Orchestration | `orchestration.split_question` | `app/orchestration/splitter.py:35` | query_preview, sub_questions, mode=heuristic_single/llm_split/validation_fallback/error_fallback |
| Orchestration | `orchestration.part` | `app/orchestration/service.py:151` | part, sub_question, confidence, faithfulness_score, citation_count |
| API | `api.post_query` | `app/api/query.py:33` | document_id, query_preview, status, parts, latency_ms |

Request correlation: `RequestIdMiddleware` (`app/observability/middleware.py:9`) assigns `X-Request-ID` (incoming header or `uuid4`), stores in `contextvars` (`app/observability/tracer.py:8`), echoed in response header, propagated to all spans. `orchestration.query_document` also sets `cell_id` contextvar so downstream `generation.*` spans carry `cell_id` for direct correlation without joining.

## Where logs are stored

- `backend/data/processed/traces/spans.jsonl` — one JSON line per span (append-only, sync write + `threading.Lock` per `app/observability/store.py:11`)
- `backend/data/processed/traces/queries.jsonl` — one JSON line per `POST /query` (FR-41), with `request_id`, `cell_id`, `timestamp`, `status`, `confidences[]`, `faithfulness_scores[]`, `citation_counts[]`, `total_latency_ms`
- Both under `app/config.py:195` `TRACE_DIR = PROCESSED_DIR / "traces"` (`PROCESSED_DIR` is gitignored via `backend/data/`). Auto-created on first log; no pre-creation needed. File perms 644 (not executable).

## How to inspect

```bash
# tail recent spans for a request
cat backend/data/processed/traces/spans.jsonl | jq -s 'sort_by(.start_ts) | .[-20:] | .[] | {stage, duration_ms, metadata}'

# filter LLM calls with token usage
cat backend/data/processed/traces/spans.jsonl | jq 'select(.stage=="generation.llm") | {request_id, duration_ms, metadata: {prompt_tokens, completion_tokens, total_tokens, model, ttft_note}}'

# per-query eval scores
cat backend/data/processed/traces/queries.jsonl | jq '{timestamp, question_preview, status, confidences, faithfulness_scores, citation_counts, total_latency_ms}'

# summary report (analogous to backend/eval/run.py)
python -m app.observability.report --path backend/data/processed/traces/queries.jsonl --spans backend/data/processed/traces/spans.jsonl
# or from backend dir:
python -m app.observability.report
```

## Two known limitations (carried forward, not fixed this phase)

1. **TTFT not separable from total latency.** Groq client at `app/generation/llm.py:73` is non-streaming (`client.chat.completions.create` without `stream=True`). Each `generation.llm` span reports `ttft_ms: null` and `ttft_note: "non-streaming Groq client — total latency reported, TTFT not separable without streaming (see backend/app/observability/README.md)"`. Total `latency_ms` is honest; do not interpret as TTFT. Streaming would change `call_groq` return semantics (chunked vs full text) and is proposal-only, not implemented without separate approval.

2. **Token usage is log-only, not in the API response.** `prompt_tokens`/`completion_tokens`/`total_tokens` captured from `resp.usage` at `app/generation/llm.py:85` into `generation.llm` spans and aggregated via `spans.jsonl`. `Cell`/`CellPart` at `app/models.py:80` has no token fields — response contract deliberately unchanged per Req 2 Out-of-Scope (would require frontend change). Queryable separately via `spans.jsonl` and `queries.jsonl` (tokens summed across `generation.llm` spans per `request_id`), not in `POST /query` response body.

## Overhead

Sync append + lock ~0.2ms per span. Per-query ~14 spans ⇒ ~3ms added to ~4–53s per-query latency (`backend/eval/report.json` mean 22.2s p50 22.4s) ⇒ <0.02% overhead. No async batching, no network, no buffering delay. Tracing never crashes pipeline: `trace_span` catches `append_span` exceptions and logs warning only.

## Security

- No `eval`/`exec` on LLM output — stored as data via `json.dumps`.
- No secrets logged: `GROQ_API_KEY`, `GOOGLE_API_KEY`, `QDRANT_API_KEY` never appear in span/query metadata. Verified via `grep -R -i "groq_api_key\|google_api_key\|qdrant_api_key" backend/data/processed/traces/` → empty. `store.py` also redacts any key containing `api_key`/`secret` if it ever appears.
- Log files are data, not executable (644).

## Implementation notes

- Instrumentation is non-invasive: `with trace_span(...) as meta:` and `@traced` decorator wrap existing functions; retrieval/generation/orchestration logic, prompts, thresholds, control flow unchanged. If a bug is found, fix minimally and report as deviation (Phase 4 precedent).
- Provider abstraction preserved: stages read `EMBEDDING_PROVIDER`/`EMBEDDING_DIM`/`QDRANT_COLLECTION` from `app/config.py`, never hardcode `768`/`1024`/`argus_chunks`.
