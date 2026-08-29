from __future__ import annotations

import logging
from typing import Protocol, runtime_checkable

from app.config import get_settings
from app.models import Chunk

logger = logging.getLogger(__name__)


@runtime_checkable
class Reranker(Protocol):
    """Reranker abstraction — mirrors BaseEmbedder factory pattern."""

    def rerank(
        self, query: str, candidates: list[Chunk], top_n: int = 5
    ) -> list[Chunk]:
        """Return top_n candidates re-ranked by relevance to query."""
        ...


class RRFPassthroughReranker:
    """Deployed-mode reranker: returns top_n of the already-fused RRF list unchanged.

    No model call, no cross-encoder — intentionally a no-op documenting the
    prod/dev capability gap (PRD §11.5 / Implementation Plan §3).
    """

    def rerank(
        self, query: str, candidates: list[Chunk], top_n: int = 5
    ) -> list[Chunk]:
        from app.observability.tracer import trace_span

        with trace_span(
            "retrieval.rerank",
            {"mode": "passthrough", "top_n": top_n, "input_n": len(candidates), "query_preview": query[:60]},
        ) as span_meta:
            if top_n <= 0:
                span_meta["returned"] = 0
                return []
            result = candidates[:top_n]
            logger.info(
                "RRFPassthroughReranker query=%r top_n=%d input=%d returned=%d (no-op)",
                query[:60],
                top_n,
                len(candidates),
                len(result),
            )
            span_meta["returned"] = len(result)
            return result


class LocalCrossEncoderReranker:
    """Local-mode stub — raises immediately.

    The constructor fails loudly rather than partially initializing, per spec §5.
    Do not attempt to load BAAI/bge-reranker-v2-m3 here.
    """

    def __init__(self) -> None:
        raise NotImplementedError(
            "BGE-reranker-v2-m3 not yet wired — pending tokenizer fix"
        )

    def rerank(
        self, query: str, candidates: list[Chunk], top_n: int = 5
    ) -> list[Chunk]:  # pragma: no cover - never reached
        from app.observability.tracer import trace_span

        with trace_span(
            "retrieval.rerank",
            {"mode": "local_cross_encoder", "top_n": top_n, "input_n": len(candidates)},
        ) as span_meta:
            raise NotImplementedError(
                "BGE-reranker-v2-m3 not yet wired — pending tokenizer fix"
            )


def get_reranker() -> Reranker:
    """Factory selecting reranker by APP_ENV — mirrors embedder factory.

    - APP_ENV=deployed → RRFPassthroughReranker (works)
    - APP_ENV=local    → LocalCrossEncoderReranker (raises NotImplementedError)

    This is expected behaviour under local, not a bug.
    """
    settings = get_settings()
    if settings.app_env == "deployed":
        return RRFPassthroughReranker()
    if settings.app_env == "local":
        # Instantiation will raise — caller should handle / test expects this
        return LocalCrossEncoderReranker()
    raise RuntimeError(f"Unknown APP_ENV: {settings.app_env}")
