"""Observability report — summary over queries.jsonl / spans.jsonl.

Analogous to backend/eval/run.py report generation: read local JSONL, print aggregates.
No live dashboard, no alerting — passive log analysis for portfolio narrative.

Usage:
    python -m app.observability.report --path backend/data/processed/traces/queries.jsonl
    python -m app.observability.report --spans backend/data/processed/traces/spans.jsonl
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
DEFAULT_QUERIES = BACKEND_DIR / "data" / "processed" / "traces" / "queries.jsonl"
DEFAULT_SPANS = BACKEND_DIR / "data" / "processed" / "traces" / "spans.jsonl"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def summarize_queries(records: list[dict[str, Any]]) -> None:
    if not records:
        print("No query records found.")
        return
    total = len(records)
    latencies = [float(r.get("total_latency_ms", 0) or 0) for r in records]
    total_tokens = [int(r.get("total_tokens", 0) or 0) for r in records]
    prompt_tokens = [int(r.get("total_prompt_tokens", 0) or 0) for r in records]
    completion_tokens = [int(r.get("total_completion_tokens", 0) or 0) for r in records]
    confidences = Counter(r.get("confidence", "unknown") for r in records)
    statuses = Counter(r.get("status", "unknown") for r in records)
    faithful_scores = [float(r.get("faithfulness_score", 0) or 0) for r in records if r.get("faithfulness_score") is not None]
    citation_counts = [int(r.get("citation_count", 0) or 0) for r in records]

    lat_sorted = sorted(latencies)
    def pct(p: float) -> float:
        if not lat_sorted:
            return 0.0
        k = int(round(p * (len(lat_sorted) - 1)))
        return lat_sorted[min(k, len(lat_sorted) - 1)]

    print(f"Queries: {total}")
    print(f"  latency mean={sum(latencies)/len(latencies):.0f}ms p50={pct(0.5):.0f}ms p95={pct(0.95):.0f}ms min={min(latencies):.0f}ms max={max(latencies):.0f}ms")
    print(f"  tokens total mean={sum(total_tokens)/len(total_tokens):.0f} prompt mean={sum(prompt_tokens)/len(prompt_tokens):.0f} completion mean={sum(completion_tokens)/len(completion_tokens):.0f}")
    print(f"  statuses: {dict(statuses)}")
    print(f"  confidences: {dict(confidences)}")
    if faithful_scores:
        print(f"  faithfulness mean={sum(faithful_scores)/len(faithful_scores):.2f} min={min(faithful_scores):.2f} max={max(faithful_scores):.2f}")
    print(f"  citation_count mean={sum(citation_counts)/len(citation_counts):.1f} min={min(citation_counts)} max={max(citation_counts)}")
    # per-doc
    docs = Counter(r.get("document_id", "?") for r in records)
    print(f"  docs: {dict(docs)}")

    # recent 3 queries detail
    print("\nRecent queries (last 3):")
    for r in records[-3:]:
        print(f"  {r.get('timestamp','?')[:19]} q={str(r.get('question_preview',''))[:80]!r} status={r.get('status')} conf={r.get('confidence')} faith={r.get('faithfulness_score')} tokens={r.get('total_tokens')} latency={r.get('total_latency_ms'):.0f}ms")


def summarize_spans(records: list[dict[str, Any]]) -> None:
    if not records:
        print("No span records found.")
        return
    by_stage: dict[str, list[float]] = defaultdict(list)
    for r in records:
        by_stage[str(r.get("stage", "unknown"))].append(float(r.get("duration_ms", 0) or 0))
    print(f"\nSpans: {len(records)} total, stages: {len(by_stage)}")
    # sort by mean duration descending
    stage_stats = []
    for stage, durs in by_stage.items():
        stage_stats.append((stage, len(durs), sum(durs) / len(durs) if durs else 0, max(durs) if durs else 0))
    stage_stats.sort(key=lambda x: x[2], reverse=True)
    print(f"  {'stage':40s} {'count':>5s} {'mean_ms':>8s} {'max_ms':>8s}")
    for stage, cnt, mean_ms, max_ms in stage_stats[:30]:
        print(f"  {stage:40s} {cnt:5d} {mean_ms:8.1f} {max_ms:8.1f}")
    # token totals across llm spans
    llm_spans = [r for r in records if r.get("stage") == "generation.llm"]
    if llm_spans:
        prompt_sum = sum(int((r.get("metadata") or {}).get("prompt_tokens") or 0) for r in llm_spans)
        comp_sum = sum(int((r.get("metadata") or {}).get("completion_tokens") or 0) for r in llm_spans)
        total_sum = sum(int((r.get("metadata") or {}).get("total_tokens") or 0) for r in llm_spans)
        print(f"\nLLM spans: {len(llm_spans)} prompt_tokens={prompt_sum} completion_tokens={comp_sum} total={total_sum}")
        # show ttft note present
        sample = llm_spans[0].get("metadata", {})
        if "ttft_note" in sample:
            print(f"  TTFT note: {sample.get('ttft_note')} (ttft_ms={sample.get('ttft_ms')})")


def main() -> None:
    p = argparse.ArgumentParser(description="Observability report — summarize traces")
    p.add_argument("--path", type=Path, default=DEFAULT_QUERIES, help="queries.jsonl path")
    p.add_argument("--spans", type=Path, default=DEFAULT_SPANS, help="spans.jsonl path")
    p.add_argument("--since", type=str, default=None, help="unused placeholder for future filtering")
    args = p.parse_args()

    queries = _load_jsonl(args.path)
    print(f"=== Queries ({args.path}) ===")
    summarize_queries(queries)

    spans = _load_jsonl(args.spans)
    print(f"\n=== Spans ({args.spans}) ===")
    summarize_spans(spans)


if __name__ == "__main__":
    main()
