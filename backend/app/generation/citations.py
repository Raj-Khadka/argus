from __future__ import annotations

import logging
import re

from app.config import CITATION_SNIPPET_LEN
from app.models import Chunk, Citation

logger = logging.getLogger(__name__)

# Matches [1], [2], ... up to [n]. Also accepts full-width 【1】 as fallback
# (some models produce 【】 despite prompt). Normalized to same chunk mapping.
_CITATION_RE = re.compile(r"[\[【](\d+)[\]】]")


def extract_citations(answer: str, chunks: list[Chunk]) -> list[Citation]:
    """Map inline markers [n] in `answer` to Citation objects.

    Each marker maps to `chunks[n-1]` (1-indexed chunk order from the same
    RetrievalResult used for generation). Invalid markers (e.g. [0], [9] when
    only 5 chunks) are dropped and logged. Deduplicates by chunk_id while
    preserving first-appearance order.

    Args:
        answer: generated answer text (may contain zero or more [n] markers)
        chunks: the same top-5 chunks used for generation (order matters)

    Returns:
        list[Citation] per Cell schema (phase 0): chunk_id, page_number, snippet.
        Snippet is truncated to CITATION_SNIPPET_LEN chars (300) per approved design.
    """
    from app.observability.tracer import trace_span

    with trace_span("generation.citations", {"chunks": len(chunks), "answer_chars": len(answer) if answer else 0}) as span_meta:
        if not answer or not chunks:
            span_meta["markers_found"] = 0
            span_meta["citations_mapped"] = 0
            return []

        # Extract all numeric markers in order of appearance
        raw_indices: list[int] = [int(m.group(1)) for m in _CITATION_RE.finditer(answer)]

        if not raw_indices:
            if answer.strip().lower() != "not enough information":
                logger.warning(
                    "extract_citations: no citation markers found in answer=%r (chunks=%d)",
                    answer[:200],
                    len(chunks),
                )
            span_meta["markers_found"] = 0
            span_meta["citations_mapped"] = 0
            return []

        seen: set = set()
        citations: list[Citation] = []

        for n in raw_indices:
            if n < 1 or n > len(chunks):
                logger.warning(
                    "extract_citations: out-of-range marker [%d] (valid 1..%d) — dropping",
                    n,
                    len(chunks),
                )
                continue
            chunk = chunks[n - 1]
            cid = chunk.chunk_id
            if cid in seen:
                continue
            seen.add(cid)
            snippet = chunk.text[:CITATION_SNIPPET_LEN] if len(chunk.text) > CITATION_SNIPPET_LEN else chunk.text
            citations.append(
                Citation(
                    chunk_id=cid,
                    page_number=chunk.page_number,
                    section_type=chunk.section_type,
                    snippet=snippet,
                )
            )

        logger.info(
            "extract_citations markers=%s -> %d citations (chunks=%d)",
            raw_indices,
            len(citations),
            len(chunks),
        )
        span_meta["markers_found"] = len(raw_indices)
        span_meta["citations_mapped"] = len(citations)
        return citations


def citation_coverage(answer: str, citations: list[Citation]) -> bool:
    """True if answer contains at least one citation marker and we mapped at least one."""
    # PRD FR-27: every answer must include at least one citation, except the fixed fallback.
    if answer.strip().lower() == "not enough information":
        return True
    return len(citations) > 0
