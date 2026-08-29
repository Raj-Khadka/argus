from __future__ import annotations

import json
import logging
from uuid import UUID

import bm25s

from app.config import BM25_DIR
from app.models import Chunk

logger = logging.getLogger(__name__)

# bm25s tokenization uses same stopwords as indexer
_STOPWORDS = "en"


def _load_bm25_and_chunks() -> tuple[bm25s.BM25, list[Chunk]]:
    """Load BM25 retriever and aligned chunk list from disk.

    The sidecar ``chunks.json`` written by ``build_bm25_index`` is the
    ordered corpus: index i corresponds to BM25 doc i.

    Raises:
        FileNotFoundError: if index or sidecar is missing (ingestion required).
    """
    if not BM25_DIR.exists():
        raise FileNotFoundError(
            f"BM25 index dir not found at {BM25_DIR}. Run ingestion first."
        )
    sidecar = BM25_DIR / "chunks.json"
    if not sidecar.exists():
        # Try legacy fallback: bm25s corpus.jsonl if it was saved with corpus=
        corpus_path = BM25_DIR / "corpus.jsonl"
        if corpus_path.exists():
            raise FileNotFoundError(
                f"BM25 sidecar {sidecar} missing but {corpus_path} found. "
                "Re-run ingestion to generate chunks.json sidecar."
            )
        raise FileNotFoundError(
            f"BM25 sidecar not found at {sidecar}. "
            "This file is created by build_bm25_index() — re-ingest the document."
        )

    retriever = bm25s.BM25.load(str(BM25_DIR), load_corpus=False)

    raw = json.loads(sidecar.read_text())
    chunks: list[Chunk] = []
    for item in raw:
        try:
            chunks.append(Chunk.model_validate(item))
        except Exception as e:
            logger.warning("Skipping invalid chunk sidecar entry %s: %s", item, e)
    if len(chunks) == 0:
        raise RuntimeError(f"BM25 sidecar {sidecar} is empty after validation.")

    # Sanity: BM25 params.num_docs should match sidecar length
    try:
        num_docs = retriever.num_docs if hasattr(retriever, "num_docs") else None
        if num_docs is None:
            # fallback via params
            params_path = BM25_DIR / "params.index.json"
            if params_path.exists():
                params = json.loads(params_path.read_text())
                num_docs = params.get("num_docs")
        if num_docs is not None and num_docs != len(chunks):
            logger.warning(
                "BM25 num_docs %s != sidecar len %d — index/sidecar out of sync; re-ingest.",
                num_docs,
                len(chunks),
            )
    except Exception:
        pass

    return retriever, chunks


def bm25_search(
    document_id: str | UUID,
    query: str,
    top_k: int = 20,
) -> list[tuple[Chunk, float]]:
    """Keyword BM25 search scoped to a single document.

    Tokenizes query with the same ``stopwords='en'`` as indexing, retrieves
    ranked doc indices from the persisted bm25s index, then filters to the
    given document_id and returns top_k.

    Returns list of (Chunk, bm25_score) sorted descending by score.
    """
    from app.observability.tracer import trace_span

    with trace_span("retrieval.sparse_search", {"top_k": top_k, "query_preview": query[:80]}) as span_meta:
        doc_id_str = str(document_id)
        try:
            UUID(doc_id_str)
        except ValueError as e:
            span_meta["error"] = str(e)
            span_meta["returned"] = 0
            span_meta["top_score"] = None
            raise ValueError(f"Invalid document_id UUID: {doc_id_str}") from e

        if not query.strip():
            logger.warning("bm25_search: empty query for doc=%s", doc_id_str)
            span_meta["returned"] = 0
            span_meta["top_score"] = None
            return []

        retriever, all_chunks = _load_bm25_and_chunks()

        # Tokenize query — bm25s.tokenize shows progress bar by default
        query_tokens = bm25s.tokenize(
            [query], stopwords=_STOPWORDS, show_progress=False
        )

        # Retrieve full ranking over all docs, then filter to document_id.
        # We request k=len(all_chunks) so filtering never starves us when the
        # target doc's chunks are globally low-ranked. For large corpora this
        # is still cheap (N is number of chunks, not documents × chunks).
        k_all = len(all_chunks)
        # bm25s retrieve expects k <= num_docs; clamp
        k_request = max(1, min(k_all, max(top_k, k_all)))

        results = retriever.retrieve(
            query_tokens, k=k_request, show_progress=False
        )
        # results is a `Results` namedtuple with .documents (indices) and .scores
        # When corpus not supplied, .documents are integer indices.
        try:
            doc_indices = results.documents[0].tolist()
            scores = results.scores[0].tolist()
        except Exception:
            # Fallback: results may be tuple
            doc_indices, scores = results[0].tolist(), results[1].tolist()

        # Pair index → score, hydrate chunk, filter to document_id
        scored: list[tuple[Chunk, float]] = []
        for idx, score in zip(doc_indices, scores):
            if idx < 0 or idx >= len(all_chunks):
                continue
            chunk = all_chunks[idx]
            if str(chunk.document_id) != doc_id_str:
                continue
            scored.append((chunk, float(score)))

        # Already sorted descending by bm25 score because retrieve returns sorted
        # But after filtering, resort to be safe
        scored.sort(key=lambda x: x[1], reverse=True)

        # Filter out zero-score hits if query has no vocab overlap? Keep them if
        # we have fewer than top_k results — but they carry no signal. Keep
        # only positive scores unless we would otherwise return empty for a
        # document that has chunks (fallback).
        positive = [p for p in scored if p[1] > 0]
        if positive:
            scored = positive

        # Truncate to top_k
        scored = scored[:top_k]

        logger.info(
            "bm25_search doc=%s query=%r top_k=%d returned=%d ranking=%s",
            doc_id_str,
            query[:80],
            top_k,
            len(scored),
            [(str(c.chunk_id)[:8], round(s, 4)) for c, s in scored],
        )

        # Also log full global ranking for inspection (first 5)
        try:
            global_preview = [
                (int(doc_indices[i]), round(float(scores[i]), 4))
                for i in range(min(5, len(doc_indices)))
            ]
            logger.info("bm25 global top5 (idx,score) %s", global_preview)
        except Exception:
            pass

        span_meta["returned"] = len(scored)
        span_meta["top_score"] = round(scored[0][1], 4) if scored else None

        return scored
