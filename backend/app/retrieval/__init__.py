"""Hybrid retrieval — dense + BM25 + RRF + reranker.

Exposes the public Phase 2 API: `retrieve()`.
"""

from app.retrieval.dense import dense_search
from app.retrieval.fusion import rrf_fuse
from app.retrieval.reranker import (
    LocalCrossEncoderReranker,
    Reranker,
    RRFPassthroughReranker,
    get_reranker,
)
from app.retrieval.service import RetrievalResult, retrieve, retrieve_chunks
from app.retrieval.sparse import bm25_search

__all__ = [
    "retrieve",
    "retrieve_chunks",
    "RetrievalResult",
    "dense_search",
    "bm25_search",
    "rrf_fuse",
    "get_reranker",
    "Reranker",
    "RRFPassthroughReranker",
    "LocalCrossEncoderReranker",
]
