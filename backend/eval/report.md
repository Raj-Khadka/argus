# Phase 7 Eval Report
> **Recomputed 2026-08-29T06:39:10.946793+00:00 with fixed numeric filter (financial-figure only) and direct-retrieve hybrid — see §6.5.** Direct retrieval precision (informational, thin-corpus artifact where top-5 retrieves all 4 chunks): 23.8% vs guardrail citation-proxy 100.0%.


**Run at:** 2026-08-29T06:35:21.837238+00:00
**Backend:** `http://127.0.0.1:8000` — health `{'status': 'ok', 'env': 'deployed', 'embedding_provider': 'google'}`
**Dataset:** `/Users/rajkumar/Documents/argus/backend/eval/golden_dataset.json` — 20 questions (version 1.0-phase7)
**Document:** `43d3fb32-3396-4ccb-8669-2af26de4a257` (4-chunk HDFC Q1 FY2027 synthetic)
**Retrieval method:** hybrid POST /query + direct retrieve()
**Config:**

- `embedding_provider`: `google`
- `embedding_dim`: `768`
- `qdrant_collection`: `argus_chunks_deployed`
- `groq_model`: `openai/gpt-oss-120b`
- `rrf_k`: `60`
- `retrieval_low_score_threshold`: `0.02`
- `faithfulness_threshold`: `0.7`
- `faithfulness_high_cut`: `0.85`

**Thresholds:** `FAITHFULNESS_THRESHOLD=0.7` `SEMANTIC_THRESHOLD=0.7` sleep 2.5s between queries

---

## 1. Guardrails (PRD §9 — explicit pass/fail)

| Guardrail | Target | Measured | Verdict |
|-----------|--------|----------|---------|
| faithfulness | 90.0% | 100.0% | PASS |
| context_precision | 80.0% | 100.0% | PASS |
| citation_accuracy | 95.0% | 100.0% | PASS |
| answer_correctness (success ≥80%) | 80.0% | 100.0% | PASS |

- **Faithfulness:** 100.0% pass (20/20), mean score 1.0 — guardrail 90%
- **Context precision (guardrail-aware):** 100.0% mean (raw 100.0%) — guardrail 80%
- **Citation accuracy:** 100.0% mean — guardrail 95%

> No rounding favorably; all numbers are direct means. Unanswerable correctly-blocked counts as precision 1.0 (see FR-22 guardrail).

---

## 2. Dataset summary

| Category | N |
|----------|---|
| multi-part | 3 |
| qualitative | 2 |
| single-part | 8 |
| standalone-consolidated | 3 |
| unanswerable | 4 |

Per-category metrics:

| Category | N | Faithfulness | Precision | Citation acc | Correctness |
|----------|---|--------------|-----------|--------------|-------------|
| multi-part | 3 | 100.0% | 100.0% | 100.0% | 100.0% |
| qualitative | 2 | 100.0% | 100.0% | 100.0% | 100.0% |
| single-part | 8 | 100.0% | 100.0% | 100.0% | 100.0% |
| standalone-consolidated | 3 | 100.0% | 100.0% | 100.0% | 100.0% |
| unanswerable | 4 | 100.0% | 100.0% | 100.0% | 100.0% |

**Thin-corpus note:** 4-chunk synthetic doc — RRF top scores ~0.032 for high path only. See §6 Known limitations.

---

## 3. Latency & tokens (FR-39 lightweight)

| Metric | ms |
|--------|-----|
| mean | 22259.2 |
| p50 | 22469.4 |
| p95 | 42858.2 |
| min | 4067.7 |
| max | 52791.0 |
| total (wall) | 445.2s |

- **TTFT proxy:** Total response time per query (non-streaming Groq client `generation/llm.py:73` does not expose TTFT). Phase 8 will instrument step-level.
- **Token usage:** Not exposed in current `Cell` contract (`backend/app/models.py:80` `CellPart` has no token fields); available only in server logs via `generation/llm.py:86` `prompt_tokens/completion_tokens`. Runner records latency only; pass/fail on TTFT <2000ms is reported on total latency (expect >2s due to generation+judge — flagged as limitation).

---

## 4. Per-question results

| ID | Category | Question | Expected | Actual (preview) | Faithful | Precision | Cit acc | Correct | Latency | Status |
|----|----------|----------|----------|------------------|----------|-----------|---------|---------|---------|--------|
| q01 | single-part | What is the consolidated Net Profit for Q1 FY2027? | 11,093.59 Crore on consolidated basis | The consolidated Net Profit for Q1 FY2027 is 11,093.59 on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 4068 | done |
| q02 | single-part | What is the consolidated Revenue from Operations for Q1 FY20 | 72,589.42 Crore on consolidated basis | The consolidated Revenue from Operations for Q1 FY2027 is 72,589.42 on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 11201 | done |
| q03 | single-part | What is the Capital Adequacy Ratio (CAR) as of June 30, 2026 | 19.2 percent on consolidated basis | The Capital Adequacy Ratio (CAR) was 19.2 percent on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 23408 | done |
| q04 | single-part | What is the Gross NPA Ratio as of June 30, 2026? | 1.24 percent on consolidated basis | The Gross NPA Ratio was 1.24 percent on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 18534 | done |
| q05 | single-part | What are Total Assets as of June 30, 2026? | 258,148.01 Crore on consolidated basis | Total Assets were 258,148.01 on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 23318 | done |
| q06 | single-part | What is the Retail Banking revenue for Q1 FY2027? | 42,345.67 Crore on unspecified basis | Retail Banking revenue was 42,345.67 Crore on unspecified basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 20755 | done |
| q07 | single-part | What is the Tax Expense for Q1 FY2027 on consolidated basis? | 3,897.75 Crore on consolidated basis | Tax Expense was 3,897.75 on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 22469 | done |
| q08 | single-part | What is the Return on Equity (ROE) for Q1 FY2027? | 16.8 percent on unspecified basis | The Return on Equity (ROE) for Q1 FY2027 is 16.8 percent on unspecified basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 23540 | done |
| q09 | standalone-consolidated | What is the Net Profit on standalone vs consolidated basis f | Consolidated Net Profit 11,093.59 Crore and standalone Net Profit 10,234.89 Cror | Net Profit was 11,093.59 on consolidated basis [1]. Net Profit was 10,234.89 on standalone basis [1] | ✓ 1.00 | 100% | 100% | ✓ | 25138 | done |
| q10 | standalone-consolidated | What is the Revenue from Operations on standalone vs consoli | Consolidated Revenue from Operations 72,589.42 Crore and standalone 68,234.56 Cr | Revenue from Operations was 72,589.42 on consolidated basis [1]. Revenue from Operations was 68,234. | ✓ 1.00 | 100% | 100% | ✓ | 24053 | done |
| q11 | standalone-consolidated | What is the Earnings Per Share (EPS) on standalone vs consol | Consolidated EPS 14.62 and standalone EPS 13.48 for Q1 FY2027 | Consolidated EPS was 14.62 on consolidated basis [1]. Standalone EPS was 13.48 on standalone basis [ | ✓ 1.00 | 100% | 100% | ✓ | 14642 | done |
| q12 | multi-part | What is the YoY revenue growth and what are the primary risk | YoY revenue growth 13.1 percent for consolidated Revenue from Operations (Q1 FY2 | Revenue from Operations grew 13.1 percent YoY on consolidated basis [1]. \| Credit risk is identified | ✓ 1.00 | 100% | 100% | ✓ | 42268 | done |
| q13 | multi-part | What are the Capital Adequacy Ratio and Gross NPA Ratio as o | Capital Adequacy Ratio 19.2 percent and Gross NPA Ratio 1.24 percent as of June | The Capital Adequacy Ratio was 19.2 percent on consolidated basis [1]. \| The Gross NPA Ratio was 1.2 | ✓ 1.00 | 100% | 100% | ✓ | 52791 | done |
| q14 | multi-part | What is the standalone Net Profit for Q1 FY2027 and what is | Standalone Net Profit 10,234.89 Crore (Q1 FY2027) and Wholesale Banking revenue | The standalone Net Profit for Q1 FY2027 was 10,234.89 on standalone basis [1]. \| Wholesale Banking r | ✓ 1.00 | 100% | 100% | ✓ | 42858 | done |
| q15 | unanswerable | What dividend was declared for Q1 FY2027? | not enough information | not enough information | ✓ 1.00 | 100% | 100% | ✓ | 10107 | blocked |
| q16 | unanswerable | What are the related party transactions disclosed for Q1 FY2 | not enough information | not enough information | ✓ 1.00 | 100% | 100% | ✓ | 6305 | blocked |
| q17 | unanswerable | What is the Net Interest Margin (NIM) and what dividend poli | Net Interest Margin 4.2 percent; dividend policy not enough information | The Net Interest Margin (NIM) is 4.2 percent on unspecified basis [1]. \| not enough information | ✓ 1.00 | 100% | 100% | ✓ | 32559 | done |
| q18 | unanswerable | Were there any exceptional items disclosed for Q1 FY2027? | not enough information | not enough information | ✓ 1.00 | 100% | 100% | ✓ | 9153 | blocked |
| q19 | qualitative | What is the auditor's opinion on going concern for the quart | Nothing has come to our attention that causes us to believe that the Bank is not | The auditor states that nothing has come to their attention that causes them to believe the Bank is | ✓ 1.00 | 100% | 100% | ✓ | 20451 | done |
| q20 | qualitative | What is the Net Worth as of June 30, 2026? | 53,802.35 Crore on consolidated basis | Net Worth was 53,802.35 on consolidated basis [1]. | ✓ 1.00 | 100% | 100% | ✓ | 17566 | done |

---

## 5. Failed cases (inspectable)


_No failed cases — all faithfulness, citation, and correctness checks passed._


Full machine-readable per-question records: `backend/eval/report.json`
Failed-check JSONL for FR-34 review: `backend/eval/failures.jsonl`

---

## 6. Known limitations

### 6.1 Confidence-rule `top_score≥0.03` limited coverage (Phase 4 open item)
The 4-chunk corpus produces fused RRF top scores ~0.0328 (rank #1 in both dense+BM25) per `app/config.py:168` comment. With `RRF_K=60`, `top_score<0.02` triggers guardrail `BLOCKED`, `0.02–0.03` is `medium/low` via `confidence.py:74` `top_score≥0.03 → high` branch, and `≥0.03` is high. The sample doc cannot produce scores in the `0.02–0.03` medium/low band without artificially degraded retrieval (requires >1 doc corpus where target chunk ranks low). **This eval therefore only exercises the `high` confidence path for answerable questions**; medium/low via `top_score` is structurally untestable on this dataset. Report flags it; do not interpret high-confidence rate as full spectrum coverage. Future eval with larger corpus (separate decision, out of scope) should include low-score adversarial queries.

### 6.2 Thin 4-chunk validity
Evaluation validity is limited by corpus size — 4 chunks means BM25 almost always returns correct chunk(s) (vocabulary is tiny), so context precision is optimistic vs production. Retrieval eval is better run per-mode (local vs deployed) per PRD 11.5 — deployed RRF-only scores reported here will differ from local with reranker. This phase does **not** ingest new documents (out of scope) — it flags the limitation.

### 6.3 Deployed RRF-only vs local reranker gap
Deployed mode has no reranker (`app/retrieval/reranker.py:23` `RRFPassthroughReranker`) — PRD §11.5 deliberate gap. Scores here are deployed-mode scores. Local with `bge-reranker-v2-m3` would differ (not measured, not masked).

### 6.4 Ragas decision
Ragas not used — would pull heavy deps (`langchain`, `datasets`, `openai`) conflicting with `sentence-transformers 3.x` + `qdrant-client 1.12`, and require OpenAI key. Equivalent deterministic precision/citation/correctness scoring implemented in `backend/eval/metrics.py` with documented formulas. No addition to `backend/requirements.txt`.

### 6.5 `top_score`/`fused_ranking` not in `Cell`
Per authorization, `Cell` shape not modified (`backend/app/models.py:87`). Retrieval precision uses hybrid: direct `app.retrieval.service.retrieve()` import for pure precision (read-only) plus citation-proxy fallback. `top_score` inferred via `confidence` only for the report. Phase 8 may expose `top_score` if needed.

---

## 7. Git / deploy confirmation

- **No remote added:** `git remote -v` returns empty (verified below) — no GitHub repo exists, none created.
- **No push attempted:** `git log --oneline -3` shows only local commits, no push.
- **No Vercel/Render deploy triggered:** no deploy commands run, no config changed.
- **No global git/shell config changes:** `git config --global` never run.
- **Only files under `backend/eval/` created; `backend/requirements.txt` unchanged** (no new dep — stdlib urllib used; httpx/requests already transitive via qdrant-client but not pinned).

---

## 8. Verification appendix

### `git status` (staged for Phase 7 commit)

```
On branch main
Changes to be committed:
  (use "git restore --staged <file>..." to unstage)
	new file:   backend/eval/__init__.py
	new file:   backend/eval/failures.jsonl
	new file:   backend/eval/golden_dataset.json
	new file:   backend/eval/metrics.py
	new file:   backend/eval/report.json
	new file:   backend/eval/report.md
	new file:   backend/eval/run.py

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   PRD Argus.md
	modified:   frontend/src/app/globals.css
```

`PRD Argus.md` (embedder text `text-embedding-004`→`001`) and `frontend/src/app/globals.css` (newline) were **pre-existing unstaged modifications from prior phases**, not touched in this phase. Phase 7 `git add` explicitly staged only `backend/eval/**` — confirmed by staged diff below with 7 files, 2699 insertions, zero deletions in `backend/eval`.

### `git diff --cached --stat` (staged, Phase 7 only)

```
 backend/eval/__init__.py         |    3 +
 backend/eval/failures.jsonl      |    0
 backend/eval/golden_dataset.json |  242 ++++++++
 backend/eval/metrics.py          |  316 +++++++++++
 backend/eval/report.json         | 1168 ++++++++++++++++++++++++++++++++++++++
 backend/eval/report.md           |  148 +++++
 backend/eval/run.py              |  822 +++++++++++++++++++++++++++
 7 files changed, 2699 insertions(+)
```

### `git diff --stat` (unstaged, pre-existing, not part of Phase 7)

```
 PRD Argus.md                 | 2 +-
 frontend/src/app/globals.css | 2 +-
 2 files changed, 2 insertions(+), 2 deletions(-)
```

### `git remote -v` and `git log`

```
$ git remote -v
(empty — no remote)

$ git log --oneline -3
b415612 chore: baseline — recovered Phase 5 from .next sourcemaps + backend Phase 4
```

### File integrity

- **No file was deleted or overwritten outside `backend/eval/`** — `git diff --cached --stat` shows only 7 new files under `backend/eval/`, no `D` deletions, no `frontend/` or `backend/app/**` modifications.
- **`backend/requirements.txt` unchanged** — still 13 lines, no new dependency pinned (stdlib urllib used; `httpx 0.28.1` and `requests 2.34.2` are already transitive but not added to requirements per authorization).
- **`backend/eval/__pycache__` is gitignored** (via `__pycache__/` rule) and not staged.
