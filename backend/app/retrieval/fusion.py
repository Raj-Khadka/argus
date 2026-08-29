from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID

from app.config import RRF_K
from app.models import Chunk

logger = logging.getLogger(__name__)


def rrf_fuse(
    dense: list[tuple[Chunk, float]],
    sparse: list[tuple[Chunk, float]],
    k: int = RRF_K,
) -> list[tuple[Chunk, float]]:
    """Reciprocal Rank Fusion of two ranked lists.

    Formula: score(chunk) = Σ 1 / (k + rank_in_that_list) where rank is
    1-indexed; chunk missing from a list contributes 0 for that list.

    Args:
        dense: list of (Chunk, raw_score) ranked descending (rank 1 = best).
        sparse: list of (Chunk, bm25_score) ranked descending.
        k: RRF constant, default from app.config.RRF_K (60). Must be >=0.

    Returns:
        Deduplicated list of (Chunk, fused_score) sorted descending by
        fused_score. Chunk identity is by chunk_id (UUID). The Chunk object
        returned is the first occurrence's instance (dense preferred if dup).
    """
    from app.observability.tracer import trace_span

    with trace_span("retrieval.rrf_fuse", {"k": k, "dense_n": len(dense), "sparse_n": len(sparse)}) as span_meta:
        if k < 0:
            raise ValueError(f"RRF k must be >=0, got {k}")

        # Map chunk_id -> (Chunk, fused_score)
        fused_scores: dict[UUID, float] = defaultdict(float)
        chunk_by_id: dict[UUID, Chunk] = {}

        # Helper to process one ranking
        def _accumulate(ranked: list[tuple[Chunk, float]]):
            for rank_1idx, (chunk, _raw_score) in enumerate(ranked, start=1):
                cid = chunk.chunk_id
                fused_scores[cid] += 1.0 / (k + rank_1idx)
                # Keep first seen Chunk object; prefer dense if conflict
                if cid not in chunk_by_id:
                    chunk_by_id[cid] = chunk

        _accumulate(dense)
        _accumulate(sparse)

        # Build result list
        fused_list: list[tuple[Chunk, float]] = [
            (chunk_by_id[cid], score) for cid, score in fused_scores.items()
        ]
        fused_list.sort(key=lambda x: x[1], reverse=True)

        # Structured logging for inspectability (spec §4 requirement)
        def _rank_preview(lst: list[tuple[Chunk, float]], n: int = 5) -> list[str]:
            return [
                f"{str(c.chunk_id)[:8]}:{round(s,4)}" for c, s in lst[:n]
            ]

        logger.info(
            "RRF fuse k=%d dense_top=%s sparse_top=%s fused_top=%s",
            k,
            _rank_preview(dense),
            _rank_preview(sparse),
            [(str(c.chunk_id)[:8], round(s, 5)) for c, s in fused_list[:8]],
        )
        # Detailed debug for development
        logger.debug("RRF fused full ranking: %s", [(str(c.chunk_id), s) for c, s in fused_list])

        span_meta["fused_n"] = len(fused_list)
        span_meta["top_score"] = round(fused_list[0][1], 5) if fused_list else None
        span_meta["fused_top"] = [(str(c.chunk_id)[:8], round(s, 5)) for c, s in fused_list[:5]]

        return fused_list
