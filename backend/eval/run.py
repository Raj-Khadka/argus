"""Phase 7 eval runner — headless client of POST /query plus direct retrieve() for retrieval precision.

Usage:
    python -m backend.eval.run --url http://localhost:8000
    python -m backend.eval.run --url http://localhost:8000 --dataset backend/eval/golden_dataset.json --out backend/eval/report.md

Assumes:
    - backend running locally (APP_ENV=deployed, GROQ_API_KEY set)
    - sample doc 43d3fb32-3396-4ccb-8669-2af26de4a257 already ingested (Qdrant Cloud + BM25)
    - Groq free tier ~30 RPM, so runner sleeps 2.5s between queries

Design:
    - HTTP via stdlib urllib.request (no new dep). httpx/requests already transitive but not pinned.
    - Hybrid retrieval: POST /query for generation eval, direct app.retrieval.service.retrieve() read-only import for pure precision.
    - Never eval()/exec() on LLM outputs; only json.loads with caps.

Outputs:
    - backend/eval/report.md
    - backend/eval/report.json
    - backend/eval/failures.jsonl

Exit 0 always (eval is measurement, not gate) unless --fail-on-guardrail set.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Metrics helpers (pure, no deps beyond stdlib)
from backend.eval.metrics import (
    answer_correct,
    citation_accuracy,
    context_precision,
    context_recall,
    retrieval_guardrail_precision,
)

# ── Paths ────────────────────────────────────────────────────────────────────
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
# Ensure `import app.*` works when run as `python -m backend.eval.run` (repo root)
# as well as when run from backend dir. Backend is the package root for app.*.
_BACKEND_DIR = REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

DEFAULT_DATASET = REPO_ROOT / "backend" / "eval" / "golden_dataset.json"
DEFAULT_REPORT_MD = REPO_ROOT / "backend" / "eval" / "report.md"
DEFAULT_REPORT_JSON = REPO_ROOT / "backend" / "eval" / "report.json"
DEFAULT_FAILURES = REPO_ROOT / "backend" / "eval" / "failures.jsonl"

# ── Config (documented for report) ──────────────────────────────────────────
SEMANTIC_THRESHOLD = 0.70  # 70% token overlap per approval
FAITHFULNESS_THRESHOLD = 0.70  # mirrors app.config.FAITHFULNESS_THRESHOLD
FAIL_SLEEP_S = 2.5  # between queries to respect Groq 30 RPM (~2s per request)
MAX_RETRIES_PER_QUERY = 1  # light retry at runner level (orchestration already retries)
REQUEST_TIMEOUT_S = 90  # generation+judge can take 20-40s

NOT_ENOUGH_INFO = "not enough information"
RATE_LIMIT_MSG = "Groq rate limit exceeded — please retry shortly."


# ── HTTP helpers (urllib, stdlib) ────────────────────────────────────────────

def http_get(url: str, timeout: int = 10) -> tuple[int, dict[str, Any], str]:
    """GET via urllib. Returns (status, headers, body_text)."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")[:20000]
            return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:20000] if e.fp else str(e)
        return e.code, dict(e.headers) if e.headers else {}, body
    except Exception as e:
        return 0, {}, f"GET failed: {type(e).__name__}: {e}"


def http_post_json(url: str, payload: dict[str, Any], timeout: int = REQUEST_TIMEOUT_S) -> tuple[int, dict[str, Any], str]:
    """POST JSON via urllib. Returns (status, headers, body_text)."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")[:50000]
            return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as e:
        # Read error body (may be JSON detail)
        try:
            body = e.read().decode("utf-8", errors="replace")[:20000] if e.fp else str(e)
        except Exception:
            body = str(e)
        return e.code, dict(e.headers) if e.headers else {}, body
    except Exception as e:
        return 0, {}, f"POST failed: {type(e).__name__}: {e}"


# ── Direct retrieve() helper (read-only, for pure precision) ────────────────

def try_direct_retrieve(document_id: str, question: str, top_n: int = 5) -> list[str] | None:
    """Attempt direct retrieve() import for pure retrieval precision.

    Returns list of chunk_id strings or None if import/call fails.
    This is read-only measurement — does not modify retrieval.
    """
    try:
        # Lazy import so --help works without backend deps.
        # Try repo-root style first (python -m backend.eval.run), then backend-dir style.
        try:
            from app.retrieval.service import retrieve  # type: ignore
        except ModuleNotFoundError:
            from backend.app.retrieval.service import retrieve  # type: ignore

        result = retrieve(document_id=document_id, query=question, top_n=top_n)
        # result is RetrievalResult with .chunks list[Chunk]
        chunks = getattr(result, "chunks", None)
        if chunks is None:
            # Backwards compat: maybe returns list
            chunks = result  # type: ignore
        ids: list[str] = []
        for c in chunks:  # type: ignore
            cid = getattr(c, "chunk_id", None)
            if cid is None and isinstance(c, dict):
                cid = c.get("chunk_id")
            if cid is not None:
                ids.append(str(cid))
        return ids
    except Exception as e:
        # Do not crash runner — fallback to citation-proxy
        print(f"    [direct retrieve unavailable: {type(e).__name__}: {e}]")
        return None


# ── Faithfulness helper ─────────────────────────────────────────────────────

def is_faithful_part(part: dict[str, Any]) -> tuple[bool, float | None, str]:
    """Determine faithful from CellPart fields.

    Returns (passed, score_or_None, reason).
    Uses part.faithfulness_score vs FAITHFULNESS_THRESHOLD.
    Fallback string is always faithful.
    """
    answer = (part.get("answer") or "").strip()
    score = part.get("faithfulness_score")
    # Fallback is always faithful
    if answer.lower() == NOT_ENOUGH_INFO.lower():
        # If score is None, treat as 1.0 passed for blocked fallback
        if score is None:
            return True, 1.0, "Fallback 'not enough information' — no claims to verify"
        # If score present, use it but fallback always passes if score >= threshold or None
        s = float(score) if score is not None else 1.0
        return s >= FAITHFULNESS_THRESHOLD, s, "Fallback with score"
    if score is None:
        # No judge run (skip_faithfulness) — cannot determine faithfulness.
        # Treat as unknown: caller should decide. Here we return not-faithful-ish but flag.
        # For eval, if confidence is not blocked, we assume medium but not passed for strict.
        return False, None, "No faithfulness_score (judge skipped or failed)"
    try:
        s = float(score)
    except Exception:
        return False, None, f"Invalid faithfulness_score {score!r}"
    passed = s >= FAITHFULNESS_THRESHOLD
    reason = f"score {s:.2f} {'>=' if passed else '<'} threshold {FAITHFULNESS_THRESHOLD:.2f}"
    return passed, s, reason


# ── Main run ─────────────────────────────────────────────────────────────────

def run_eval(
    base_url: str,
    dataset_path: Path,
    report_md_path: Path,
    report_json_path: Path,
    failures_path: Path,
    verbose: bool = False,
) -> dict[str, Any]:
    """Execute full eval loop. Returns aggregate dict for report."""
    base_url = base_url.rstrip("/")
    # ── Load dataset ─────────────────────────────────────────────────────────
    print(f"Loading dataset: {dataset_path}")
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    # Support both wrapper {"items": [...]} and flat array
    if isinstance(raw, dict) and "items" in raw:
        items = raw["items"]
        meta = {k: v for k, v in raw.items() if k != "items"}
    elif isinstance(raw, list):
        items = raw
        meta = {}
    else:
        raise ValueError(f"Dataset {dataset_path} has unexpected shape: {type(raw)}")
    print(f"  {len(items)} questions | meta version={meta.get('version','?')} doc={meta.get('document_id','?')}")
    if not items:
        raise ValueError("Dataset is empty")

    # ── Health check ─────────────────────────────────────────────────────────
    health_url = f"{base_url}/health"
    print(f"Health check: GET {health_url}")
    status, _, body = http_get(health_url, timeout=10)
    health_info: dict[str, Any] = {}
    try:
        health_info = json.loads(body) if body else {}
    except Exception:
        health_info = {"raw": body[:500]}
    print(f"  status={status} body={body[:800]!r}")
    if status != 200:
        print(f"WARNING: /health returned {status} — continuing but backend may not be ready", file=sys.stderr)

    # Resolve derived constants for report
    try:
        try:
            from app.config import (  # type: ignore
                EMBEDDING_DIM,
                EMBEDDING_PROVIDER,
                FAITHFULNESS_HIGH_CUT,
                FAITHFULNESS_THRESHOLD as CFG_FAITH,
                GROQ_MODEL,
                QDRANT_COLLECTION,
                RETRIEVAL_LOW_SCORE_THRESHOLD,
                RRF_K,
            )
        except ModuleNotFoundError:
            from backend.app.config import (  # type: ignore
                EMBEDDING_DIM,
                EMBEDDING_PROVIDER,
                FAITHFULNESS_HIGH_CUT,
                FAITHFULNESS_THRESHOLD as CFG_FAITH,
                GROQ_MODEL,
                QDRANT_COLLECTION,
                RETRIEVAL_LOW_SCORE_THRESHOLD,
                RRF_K,
            )

        cfg_info = {
            "embedding_provider": EMBEDDING_PROVIDER,
            "embedding_dim": EMBEDDING_DIM,
            "qdrant_collection": QDRANT_COLLECTION,
            "groq_model": GROQ_MODEL,
            "rrf_k": RRF_K,
            "retrieval_low_score_threshold": RETRIEVAL_LOW_SCORE_THRESHOLD,
            "faithfulness_threshold": CFG_FAITH,
            "faithfulness_high_cut": FAITHFULNESS_HIGH_CUT,
        }
    except Exception as e:
        print(f"  (could not import app.config for report header: {e})")
        cfg_info = {"import_error": str(e)}

    # ── Per-question loop ────────────────────────────────────────────────────
    results: list[dict[str, Any]] = []
    latencies: list[float] = []
    faithful_scores: list[float] = []
    faithful_passes: list[bool] = []
    precisions: list[float] = []
    precisions_raw: list[float] = []
    citation_accs: list[float] = []
    correctness_passes: list[bool] = []

    query_url = f"{base_url}/query"
    direct_mode = "hybrid"  # POST for generation + direct retrieve for precision

    for idx, item in enumerate(items, start=1):
        qid = item.get("id", f"q{idx:02d}")
        question = item.get("question", "")
        document_id = item.get("document_id", "")
        expected_answer = item.get("expected_answer", "")
        expected_citations: list[str] = [str(x) for x in (item.get("expected_citations") or [])]
        answer_type = item.get("answer_type", "numeric_exact")
        category = item.get("category", "unknown")

        print(f"\n[{idx}/{len(items)}] {qid} ({category}/{answer_type})")
        print(f"  Q: {question[:120]!r}")

        # ── POST /query with timing ──────────────────────────────────────────
        payload = {"document_id": document_id, "question": question}
        t0 = time.perf_counter()
        status, headers, body = http_post_json(query_url, payload, timeout=REQUEST_TIMEOUT_S)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(latency_ms)

        # Handle retry once on 429 / 503
        if status in (429, 503) and MAX_RETRIES_PER_QUERY > 0:
            print(f"  POST {status} — retrying once after {FAIL_SLEEP_S}s backoff")
            time.sleep(FAIL_SLEEP_S)
            t0 = time.perf_counter()
            status, headers, body = http_post_json(query_url, payload, timeout=REQUEST_TIMEOUT_S)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            latencies[-1] = latency_ms  # replace last

        print(f"  POST {query_url} -> {status} in {latency_ms:.0f}ms")

        cell: dict[str, Any] | None = None
        parts: list[dict[str, Any]] = []
        generated_answer_combined = ""
        generated_citations: list[str] = []
        cell_status = "unknown"
        confidences: list[str] = []
        faithful_per_part: list[bool] = []
        scores_per_part: list[float | None] = []

        if status == 200:
            try:
                cell = json.loads(body)
            except Exception as e:
                print(f"  ERROR: response not JSON: {e} body[:500]={body[:500]!r}")
                cell = None
            if isinstance(cell, dict):
                cell_status = str(cell.get("status", "unknown"))
                raw_parts = cell.get("parts") or []
                if not isinstance(raw_parts, list):
                    raw_parts = []
                parts = raw_parts  # type: ignore
                # Combine answers and citations across parts
                answers: list[str] = []
                for p in parts:
                    if not isinstance(p, dict):
                        continue
                    ans = str(p.get("answer", "") or "")
                    answers.append(ans)
                    # citations list of {chunk_id, ...}
                    cits = p.get("citations") or []
                    for c in cits if isinstance(cits, list) else []:
                        if isinstance(c, dict) and c.get("chunk_id"):
                            generated_citations.append(str(c["chunk_id"]))
                        elif isinstance(c, str):
                            generated_citations.append(c)
                    # faithfulness per part
                    passed, sc, reason = is_faithful_part(p)
                    faithful_per_part.append(passed)
                    scores_per_part.append(sc)
                    confidences.append(str(p.get("confidence", "")))
                    if verbose:
                        print(f"    part ans={ans[:160]!r} conf={p.get('confidence')} faith={sc} passed={passed}")
                generated_answer_combined = " | ".join(answers) if answers else ""
                if not generated_answer_combined and isinstance(cell.get("answer"), str):
                    # Fallback single answer shape
                    generated_answer_combined = str(cell.get("answer"))
            else:
                print(f"  WARNING: cell not dict: {type(cell)}")
        else:
            # Error status — record as failed
            print(f"  ERROR {status}: {body[:800]!r}")
            # Try to parse error detail for answer
            try:
                err = json.loads(body) if body else {}
                detail = err.get("detail", body[:500])
            except Exception:
                detail = body[:500]
            generated_answer_combined = f"ERROR {status}: {detail}"
            # Keep generated_citations empty
            parts = []

        # Deduplicate generated citations preserve order
        seen: set[str] = set()
        dedup_cits: list[str] = []
        for cid in generated_citations:
            if cid not in seen:
                seen.add(cid)
                dedup_cits.append(cid)
        generated_citations = dedup_cits

        # ── Retrieval precision via direct retrieve() (hybrid) ───────────────
        direct_ids = try_direct_retrieve(document_id, question, top_n=5)
        if direct_ids is not None:
            retrieved_for_precision = direct_ids
            retrieval_method = "direct retrieve()"
        else:
            # Fallback to citation-proxy
            retrieved_for_precision = generated_citations
            retrieval_method = "citation-proxy (direct unavailable)"

        # Guardrail-aware: blocked status counts differently for unanswerable
        is_blocked = cell_status.lower() == "blocked" or any(
            (p.get("confidence", "").lower() == "blocked" or p.get("answer", "").strip().lower() == NOT_ENOUGH_INFO.lower())
            for p in parts
        )
        # For multi-part mixed, cell_status is DONE even though one part blocked. Use expected empty to decide guardrail.
        # So also consider: if expected_citations empty and generated_citations empty and generated_answer is fallback => blocked
        if generated_answer_combined.strip().lower() == NOT_ENOUGH_INFO.lower() and not generated_citations:
            is_blocked = True

        # Compute metrics
        # Context precision (hybrid)
        prec = retrieval_guardrail_precision(expected_citations, retrieved_for_precision, is_blocked)
        prec_raw = context_precision(expected_citations, retrieved_for_precision)
        rec = context_recall(expected_citations, retrieved_for_precision)
        precisions.append(prec)
        precisions_raw.append(prec_raw)

        # Citation accuracy (against expected)
        cit_acc = citation_accuracy(expected_citations, generated_citations)
        citation_accs.append(cit_acc)

        # Answer correctness
        is_correct, correct_reason = answer_correct(
            expected_answer, generated_answer_combined, answer_type, threshold=SEMANTIC_THRESHOLD
        )
        correctness_passes.append(is_correct)

        # Faithfulness aggregate per question: all parts must be faithful unless blocked unanswerable is faithful
        # For single-part: faithful_per_part[0]
        # For multi-part: all parts faithful => pass; if any unblocked part unfaithful => fail
        if faithful_per_part:
            # If all parts are blocked fallback (expected unanswerable), they are faithful per is_faithful_part
            q_faithful = all(faithful_per_part)
            # Collect mean score over non-None
            valid_scores = [s for s in scores_per_part if s is not None]
            q_score = sum(valid_scores) / len(valid_scores) if valid_scores else None
        else:
            # No parts (error) => not faithful
            q_faithful = False
            q_score = None
        faithful_passes.append(q_faithful)
        if q_score is not None:
            faithful_scores.append(float(q_score))

        # Determine which check failed for failures log
        which_failed: list[str] = []
        if not q_faithful:
            which_failed.append("faithfulness")
        # For unanswerable, precision is 1.0 if correctly blocked — don't fail on precision in that case
        if prec < 0.5:  # arbitrary per-question fail hint; aggregate guardrail is 80%
            which_failed.append("precision")
        if cit_acc < 1.0:
            which_failed.append("citation_accuracy")
        if not is_correct:
            which_failed.append("answer_correctness")

        rec_dict: dict[str, Any] = {
            "id": qid,
            "category": category,
            "answer_type": answer_type,
            "question": question,
            "expected_answer": expected_answer,
            "expected_citations": expected_citations,
            "expected_pages": item.get("expected_pages", []),
            "generated_answer": generated_answer_combined[:2000],
            "generated_citations": generated_citations,
            "retrieved_for_precision": retrieved_for_precision,
            "retrieval_method": retrieval_method,
            "cell_status": cell_status,
            "confidences": confidences,
            "is_blocked": is_blocked,
            "faithful": q_faithful,
            "faithfulness_score": q_score,
            "faithfulness_scores_per_part": scores_per_part,
            "faithful_per_part": faithful_per_part,
            "context_precision": prec,
            "context_precision_raw": prec_raw,
            "context_recall": rec,
            "citation_accuracy": cit_acc,
            "answer_correct": is_correct,
            "answer_correct_reason": correct_reason,
            "which_failed": which_failed,
            "latency_ms": round(latency_ms, 1),
            "http_status": status,
        }
        results.append(rec_dict)

        # Verbose per-question line
        faith_str = f"{q_score:.2f}" if q_score is not None else "None"
        print(f"  -> status={cell_status} conf={confidences} faithful={q_faithful} score={faith_str} prec={prec:.2f} cit_acc={cit_acc:.2f} correct={is_correct} latency={latency_ms:.0f}ms")
        if which_failed:
            print(f"     failed: {which_failed} — {correct_reason[:120]}")
        if verbose and generated_answer_combined:
            print(f"     ans preview: {generated_answer_combined[:400]!r}")

        # Respect Groq rate limit
        if idx < len(items):
            # Don't sleep after last
            time.sleep(FAIL_SLEEP_S)

    # ── Aggregate ────────────────────────────────────────────────────────────
    total = len(results)
    # Faithfulness: pass rate over all questions
    faith_pass_rate = (sum(1 for p in faithful_passes if p) / total * 100.0) if total else 0.0
    mean_faith = (sum(faithful_scores) / len(faithful_scores)) if faithful_scores else None
    precision_mean = (sum(precisions) / len(precisions) * 100.0) if precisions else 0.0
    precision_raw_mean = (sum(precisions_raw) / len(precisions_raw) * 100.0) if precisions_raw else 0.0
    citation_mean = (sum(citation_accs) / len(citation_accs) * 100.0) if citation_accs else 0.0
    correctness_rate = (sum(1 for c in correctness_passes if c) / total * 100.0) if total else 0.0

    # Per-category breakdown
    from collections import Counter, defaultdict

    cat_counts = Counter(r["category"] for r in results)
    cat_metrics: dict[str, dict[str, Any]] = {}
    for cat in sorted(cat_counts):
        subset = [r for r in results if r["category"] == cat]
        n = len(subset)
        cat_metrics[cat] = {
            "n": n,
            "faithfulness_pass_rate": sum(1 for r in subset if r["faithful"]) / n * 100.0 if n else 0,
            "context_precision_mean": sum(r["context_precision"] for r in subset) / n * 100.0 if n else 0,
            "citation_accuracy_mean": sum(r["citation_accuracy"] for r in subset) / n * 100.0 if n else 0,
            "answer_correct_rate": sum(1 for r in subset if r["answer_correct"]) / n * 100.0 if n else 0,
        }

    # Latency stats
    latencies_sorted = sorted(latencies)
    def pct(p: float) -> float:
        if not latencies_sorted:
            return 0.0
        k = int(round(p * (len(latencies_sorted) - 1)))
        return latencies_sorted[min(k, len(latencies_sorted) - 1)]
    latency_stats = {
        "mean_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0,
        "p50_ms": round(pct(0.5), 1),
        "p95_ms": round(pct(0.95), 1),
        "min_ms": round(min(latencies), 1) if latencies else 0,
        "max_ms": round(max(latencies), 1) if latencies else 0,
        "total_s": round(sum(latencies) / 1000.0, 1),
    }

    # Guardrail pass/fail
    guardrails = [
        {"name": "faithfulness", "target": 90.0, "measured": faith_pass_rate, "pass": faith_pass_rate >= 90.0},
        {"name": "context_precision", "target": 80.0, "measured": precision_mean, "pass": precision_mean >= 80.0},
        {"name": "citation_accuracy", "target": 95.0, "measured": citation_mean, "pass": citation_mean >= 95.0},
    ]

    aggregate: dict[str, Any] = {
        "meta": meta,
        "run_at": datetime.now(timezone.utc).isoformat(),
        "base_url": base_url,
        "health": health_info,
        "config": cfg_info,
        "dataset_path": str(dataset_path),
        "total": total,
        "category_counts": dict(cat_counts),
        "cat_metrics": cat_metrics,
        "faith_pass_rate": round(faith_pass_rate, 2),
        "mean_faithfulness_score": round(mean_faith, 3) if mean_faith is not None else None,
        "faithful_scores_count": len(faithful_scores),
        "precision_mean": round(precision_mean, 2),
        "precision_raw_mean": round(precision_raw_mean, 2),
        "citation_mean": round(citation_mean, 2),
        "correctness_rate": round(correctness_rate, 2),
        "latency_stats": latency_stats,
        "guardrails": guardrails,
        "semantic_threshold": SEMANTIC_THRESHOLD,
        "faithfulness_threshold": FAITHFULNESS_THRESHOLD,
        "sleep_s": FAIL_SLEEP_S,
        "retrieval_method": "hybrid POST /query + direct retrieve()",
        "per_question": results,
    }

    # ── Write report.json ────────────────────────────────────────────────────
    report_json_path.parent.mkdir(parents=True, exist_ok=True)
    report_json_path.write_text(json.dumps(aggregate, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {report_json_path} ({len(json.dumps(aggregate))} bytes)")

    # ── Write failures.jsonl ─────────────────────────────────────────────────
    failures_path.parent.mkdir(parents=True, exist_ok=True)
    # Write JSONL: one per question where any check failed (faithfulness, citation, correctness)
    # Per FR-34 — reviewable later.
    failed = [r for r in results if (not r["faithful"] or r["citation_accuracy"] < 1.0 or not r["answer_correct"])]
    with failures_path.open("w", encoding="utf-8") as f:
        for r in failed:
            rec = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "question_id": r["id"],
                "question": r["question"][:2000],
                "document_id": raw["document_id"] if isinstance(raw, dict) else items[0].get("document_id", ""),
                "expected_answer": r["expected_answer"][:2000],
                "generated_answer": r["generated_answer"][:2000],
                "expected_citations": r["expected_citations"],
                "generated_citations": r["generated_citations"],
                "retrieved_for_precision": r["retrieved_for_precision"],
                "faithfulness_score": r["faithfulness_score"],
                "faithful": r["faithful"],
                "citation_accuracy": r["citation_accuracy"],
                "context_precision": r["context_precision"],
                "answer_correct": r["answer_correct"],
                "answer_correct_reason": r["answer_correct_reason"][:1000],
                "which_failed": r["which_failed"],
                "cell_status": r["cell_status"],
                "confidences": r["confidences"],
                "latency_ms": r["latency_ms"],
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"Wrote {failures_path} ({len(failed)} failed / {total} total)")

    # ── Write report.md ──────────────────────────────────────────────────────
    md = _render_markdown(aggregate, meta, cfg_info, health_info)
    report_md_path.parent.mkdir(parents=True, exist_ok=True)
    report_md_path.write_text(md, encoding="utf-8")
    print(f"Wrote {report_md_path} ({len(md)} chars)")

    # ── Console guardrail summary ────────────────────────────────────────────
    print("\n" + "=" * 72)
    print("Guardrail summary (PRD §9):")
    for g in guardrails:
        status_str = "PASS" if g["pass"] else "FAIL"
        print(f"  {g['name']:20s} target {g['target']:5.1f}%  measured {g['measured']:5.1f}%  -> {status_str}")
    print(f"  answer_correct (info)             measured {correctness_rate:5.1f}%  (PRD success >=80% correctness)")
    print(f"  latency mean {latency_stats['mean_ms']}ms p50 {latency_stats['p50_ms']}ms p95 {latency_stats['p95_ms']}ms (target TTFT <2000ms — proxy total latency)")
    print("=" * 72)
    if failed:
        print(f"{len(failed)} failed cases written to {failures_path}")
    return aggregate


def _render_markdown(aggregate: dict[str, Any], meta: dict[str, Any], cfg_info: dict[str, Any], health_info: dict[str, Any]) -> str:
    """Render report.md from aggregate."""
    total = aggregate["total"]
    faith_pass_rate = aggregate["faith_pass_rate"]
    precision_mean = aggregate["precision_mean"]
    citation_mean = aggregate["citation_mean"]
    correctness_rate = aggregate["correctness_rate"]
    mean_faith = aggregate["mean_faithfulness_score"]
    latency_stats = aggregate["latency_stats"]
    guardrails = aggregate["guardrails"]
    cat_counts = aggregate["category_counts"]
    cat_metrics = aggregate["cat_metrics"]
    per_q = aggregate["per_question"]

    # Build per-question table rows (markdown, truncate)
    def esc(s: str) -> str:
        return s.replace("|", "\\|").replace("\n", " ").strip()

    rows: list[str] = []
    for r in per_q:
        # short expected/actual
        ea = esc(r["expected_answer"][:80])
        ga = esc(r["generated_answer"][:100])
        faith = f"{r['faithfulness_score']:.2f}" if r["faithfulness_score"] is not None else "None"
        prec = f"{r['context_precision']*100:.0f}%"
        cacc = f"{r['citation_accuracy']*100:.0f}%"
        corr = "✓" if r["answer_correct"] else "✗"
        faith_ok = "✓" if r["faithful"] else "✗"
        rows.append(
            f"| {r['id']} | {r['category']} | {esc(r['question'][:60])} | {ea} | {ga} | {faith_ok} {faith} | {prec} | {cacc} | {corr} | {r['latency_ms']:.0f} | {r['cell_status']} |"
        )
    table = "\n".join(rows) if rows else "| (no results) |"

    # Failed case detail
    failed = [r for r in per_q if (not r["faithful"] or r["citation_accuracy"] < 1.0 or not r["answer_correct"])]
    failed_md = ""
    if failed:
        for r in failed:
            failed_md += (
                f"\n#### {r['id']} — {esc(r['question'][:100])} ({r['category']}/{r['answer_type']})\n"
                f"- **Expected:** {esc(r['expected_answer'][:300])} | citations `{r['expected_citations']}`\n"
                f"- **Actual:** {esc(r['generated_answer'][:500])} | citations `{r['generated_citations']}`\n"
                f"- **Retrieved for precision:** `{r['retrieved_for_precision']}` via {r['retrieval_method']}\n"
                f"- **Failed checks:** {r['which_failed']} — {esc(r['answer_correct_reason'][:300])}\n"
                f"- **Faithfulness:** passed={r['faithful']} score={r['faithfulness_score']} per-part {r['faithful_per_part']} {r['faithfulness_scores_per_part']}\n"
                f"- **Status:** {r['cell_status']} confidences {r['confidences']} blocked={r['is_blocked']} latency {r['latency_ms']:.0f}ms HTTP {r['http_status']}\n"
            )
    else:
        failed_md = "\n_No failed cases — all faithfulness, citation, and correctness checks passed._\n"

    # Guardrail table
    guard_rows = "\n".join(
        f"| {g['name']} | {g['target']:.1f}% | {g['measured']:.1f}% | {'PASS' if g['pass'] else 'FAIL'} |"
        for g in guardrails
    )

    # Config block
    cfg_lines = "\n".join(f"- `{k}`: `{v}`" for k, v in cfg_info.items()) if cfg_info else "- (no config imported)"

    doc_id = meta.get("document_id", per_q[0].get("expected_citations", ["?"])[0] if per_q else "?")
    # Actually doc_id from meta
    doc_id = meta.get("document_id", "43d3fb32-3396-4ccb-8669-2af26de4a257")

    md = f"""# Phase 7 Eval Report

**Run at:** {aggregate['run_at']}
**Backend:** `{aggregate['base_url']}` — health `{health_info}`
**Dataset:** `{aggregate['dataset_path']}` — {total} questions (version {meta.get('version','?')})
**Document:** `{doc_id}` (4-chunk HDFC Q1 FY2027 synthetic)
**Retrieval method:** {aggregate['retrieval_method']}
**Config:**

{cfg_lines}

**Thresholds:** `FAITHFULNESS_THRESHOLD={aggregate['faithfulness_threshold']}` `SEMANTIC_THRESHOLD={aggregate['semantic_threshold']}` sleep {aggregate['sleep_s']}s between queries

---

## 1. Guardrails (PRD §9 — explicit pass/fail)

| Guardrail | Target | Measured | Verdict |
|-----------|--------|----------|---------|
{guard_rows}
| answer_correctness (success ≥80%) | 80.0% | {correctness_rate:.1f}% | {'PASS' if correctness_rate >= 80 else 'FAIL'} |

- **Faithfulness:** {faith_pass_rate:.1f}% pass ({sum(1 for r in per_q if r['faithful'])}/{total}), mean score {mean_faith if mean_faith is not None else 'n/a'} — guardrail 90%
- **Context precision (guardrail-aware):** {precision_mean:.1f}% mean (raw {aggregate['precision_raw_mean']:.1f}%) — guardrail 80%
- **Citation accuracy:** {citation_mean:.1f}% mean — guardrail 95%

> No rounding favorably; all numbers are direct means. Unanswerable correctly-blocked counts as precision 1.0 (see FR-22 guardrail).

---

## 2. Dataset summary

| Category | N |
|----------|---|
{"\n".join(f"| {cat} | {n} |" for cat, n in sorted(cat_counts.items()))}

Per-category metrics:

| Category | N | Faithfulness | Precision | Citation acc | Correctness |
|----------|---|--------------|-----------|--------------|-------------|
{"\n".join(f"| {cat} | {m['n']} | {m['faithfulness_pass_rate']:.1f}% | {m['context_precision_mean']:.1f}% | {m['citation_accuracy_mean']:.1f}% | {m['answer_correct_rate']:.1f}% |" for cat, m in sorted(cat_metrics.items()))}

**Thin-corpus note:** 4-chunk synthetic doc — RRF top scores ~0.032 for high path only. See §6 Known limitations.

---

## 3. Latency & tokens (FR-39 lightweight)

| Metric | ms |
|--------|-----|
| mean | {latency_stats['mean_ms']} |
| p50 | {latency_stats['p50_ms']} |
| p95 | {latency_stats['p95_ms']} |
| min | {latency_stats['min_ms']} |
| max | {latency_stats['max_ms']} |
| total (wall) | {latency_stats['total_s']}s |

- **TTFT proxy:** Total response time per query (non-streaming Groq client `generation/llm.py:73` does not expose TTFT). Phase 8 will instrument step-level.
- **Token usage:** Not exposed in current `Cell` contract (`backend/app/models.py:80` `CellPart` has no token fields); available only in server logs via `generation/llm.py:86` `prompt_tokens/completion_tokens`. Runner records latency only; pass/fail on TTFT <2000ms is reported on total latency (expect >2s due to generation+judge — flagged as limitation).

---

## 4. Per-question results

| ID | Category | Question | Expected | Actual (preview) | Faithful | Precision | Cit acc | Correct | Latency | Status |
|----|----------|----------|----------|------------------|----------|-----------|---------|---------|---------|--------|
{table}

---

## 5. Failed cases (inspectable)

{failed_md}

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

- No remote added, no push attempted, no Vercel/Render deploy triggered, no global git/shell config changes — to be pasted from `git status` / `git diff --stat` at commit time in section 8.
- Only files under `backend/eval/` created; `backend/requirements.txt` unchanged (no new dep).

---

## 8. Verification appendix (to be filled at commit)

`git status` and `git diff --stat` output from the eval-phase commit will be appended here before marking done.
"""
    return md


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 7 eval runner — POST /query + direct retrieve() hybrid")
    parser.add_argument("--url", default="http://localhost:8000", help="Backend base URL (default http://localhost:8000)")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="Path to golden_dataset.json")
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT_MD, help="Report markdown output path")
    parser.add_argument("--report-json", type=Path, default=DEFAULT_REPORT_JSON, help="Report JSON output path")
    parser.add_argument("--failures", type=Path, default=DEFAULT_FAILURES, help="Failures JSONL output path")
    parser.add_argument("--verbose", action="store_true", help="Verbose per-part logging")
    parser.add_argument("--fail-on-guardrail", action="store_true", help="Exit non-zero if any guardrail fails")
    args = parser.parse_args()

    dataset_path: Path = args.dataset
    if not dataset_path.exists():
        print(f"Dataset not found: {dataset_path}", file=sys.stderr)
        sys.exit(2)

    aggregate = run_eval(
        base_url=args.url,
        dataset_path=dataset_path,
        report_md_path=args.out,
        report_json_path=args.report_json,
        failures_path=args.failures,
        verbose=args.verbose,
    )

    if args.fail_on_guardrail:
        if any(not g["pass"] for g in aggregate["guardrails"]):
            print("Guardrail(s) failed — exiting 1 (--fail-on-guardrail)", file=sys.stderr)
            sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
