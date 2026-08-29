from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from app.config import (
    RETRIEVAL_DENSE_TOP_K,
    RETRIEVAL_FINAL_TOP_N,
    RETRIEVAL_SPARSE_TOP_K,
    RRF_K,
)
from app.models import Chunk
from app.retrieval.dense import dense_search
from app.retrieval.fusion import rrf_fuse
from app.retrieval.reranker import get_reranker
from app.retrieval.sparse import bm25_search

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    """Return value for retrieve() — chunks plus the top fused/reranked score.

    Spec §6: this function does NOT decide whether to short-circuit on a low
    top score. It returns whatever it has (even empty). Phase 3 will use
    top_score vs RETRIEVAL_LOW_SCORE_THRESHOLD.

    chunks: top_n reranked chunks (may be fewer than top_n if only few exist).
    top_score: fused RRF score of the top chunk, or None if no candidates.
    fused_ranking: full fused ranking before rerank (for observability).
    """

    chunks: list[Chunk]
    top_score: float | None
    # Full fused ranking before reranking — useful for Phase 3 / eval
    fused_ranking: list[tuple[Chunk, float]] | None = None

    # Convenience: allow unpacking as list[Chunk] where caller ignores scores
    def __len__(self) -> int:
        return len(self.chunks)


def retrieve(
    document_id: str | UUID,
    query: str,
    top_k_dense: int = RETRIEVAL_DENSE_TOP_K,
    top_k_sparse: int = RETRIEVAL_SPARSE_TOP_K,
    top_n: int = RETRIEVAL_FINAL_TOP_N,
    rrf_k: int = RRF_K,
) -> RetrievalResult:
    """Orchestrate full retrieval pipeline for a single query + document.

    Steps:
      1. dense_search(document_id, query, top_k=20)
      2. bm25_search(document_id, query, top_k=20)
      3. rrf_fuse(dense, sparse, k=60)
      4. reranker.rerank(query, fused, top_n=5)
      5. return reranked + top_score

    Scoped to a single document_id — never searches across documents.
    Returns RetrievalResult with chunks and top_score. Does NOT apply
    low-score threshold blocking (Phase 3 concern).

    Raises:
        ValueError: if document_id is not a valid UUID.
        NotImplementedError: if APP_ENV=local (LocalCrossEncoderReranker stub).
        FileNotFoundError: if BM25 or Qdrant index missing (ingestion required).
    """
    from app.observability.tracer import trace_span

    with trace_span(
        "retrieval.retrieve",
        {"top_k_dense": top_k_dense, "top_k_sparse": top_k_sparse, "top_n": top_n, "rrf_k": rrf_k, "query_preview": query[:80]},
    ) as span_meta:
        doc_id_str = str(document_id)
        # Validate UUID format early
        try:
            UUID(doc_id_str)
        except ValueError as e:
            span_meta["error"] = str(e)
            span_meta["top_score"] = None
            raise ValueError(f"Invalid document_id UUID: {doc_id_str}") from e

        if not query or not query.strip():
            logger.warning("retrieve: empty query for doc=%s", doc_id_str)
            span_meta["returned"] = 0
            span_meta["top_score"] = None
            return RetrievalResult(chunks=[], top_score=None, fused_ranking=[])

        logger.info("retrieve start doc=%s query=%r", doc_id_str, query[:80])

        # 1. Dense
        dense_results = dense_search(doc_id_str, query, top_k=top_k_dense)

        # 2. Sparse
        sparse_results = bm25_search(doc_id_str, query, top_k=top_k_sparse)

        # 3. Fusion
        fused = rrf_fuse(dense_results, sparse_results, k=rrf_k)
        # Log intermediate rankings side-by-side (spec §4 requirement)
        logger.info(
            "retrieve fusion doc=%s dense_n=%d sparse_n=%d fused_n=%d",
            doc_id_str,
            len(dense_results),
            len(sparse_results),
            len(fused),
        )
        # Detailed side-by-side at info level for inspectability
        dense_preview = [(str(c.chunk_id)[:8], round(s, 4)) for c, s in dense_results[:5]]
        sparse_preview = [(str(c.chunk_id)[:8], round(s, 4)) for c, s in sparse_results[:5]]
        fused_preview = [(str(c.chunk_id)[:8], round(s, 5)) for c, s in fused[:5]]
        logger.info(
            "retrieve rankings doc=%s\n  dense: %s\n  bm25:  %s\n  fused: %s",
            doc_id_str,
            dense_preview,
            sparse_preview,
            fused_preview,
        )

        top_fused_score: float | None = fused[0][1] if fused else None
        span_meta["top_score"] = round(top_fused_score, 5) if top_fused_score is not None else None
        span_meta["dense_n"] = len(dense_results)
        span_meta["sparse_n"] = len(sparse_results)
        span_meta["fused_n"] = len(fused)

        if not fused:
            logger.info("retrieve no fused candidates for doc=%s query=%r", doc_id_str, query[:60])
            span_meta["returned"] = 0
            return RetrievalResult(chunks=[], top_score=None, fused_ranking=[])

        # 4. Rerank — factory derived from APP_ENV
        reranker = get_reranker()
        # Reranker expects list[Chunk] ordered by fused relevance
        fused_chunks = [c for c, _ in fused]
        reranked = reranker.rerank(query, fused_chunks, top_n=top_n)

        # For passthrough, top_score stays fused top; for future cross-encoder,
        # reranked scores would differ but we still surface fused top for now.
        # If reranked is shorter (fewer chunks than fused), still surface same top_score.
        result = RetrievalResult(
            chunks=reranked,
            top_score=top_fused_score,
            fused_ranking=fused,
        )

        logger.info(
            "retrieve done doc=%s query=%r returned=%d top_score=%s",
            doc_id_str,
            query[:60],
            len(reranked),
            round(top_fused_score, 5) if top_fused_score is not None else None,
        )

        span_meta["returned"] = len(reranked)

        return result


# Backwards-compatible alias: some callers may expect list[Chunk] directly
def retrieve_chunks(
    document_id: str | UUID, query: str
) -> list[Chunk]:
    """Thin wrapper returning just the chunk list (ignores top_score)."""
    return retrieve(document_id, query).chunks
