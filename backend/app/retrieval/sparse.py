from __future__ import annotations

import json
import logging
import threading
from uuid import UUID

import bm25s

from app.config import BM25_DIR, SAMPLE_DOCUMENT_ID
from app.models import Chunk

logger = logging.getLogger(__name__)

# bm25s tokenization uses same stopwords as indexer
_STOPWORDS = "en"

# Guards the sample-only self-heal rebuild so concurrent first-queries in one
# worker serialize instead of interleaving bm25s file writes. (Single uvicorn
# worker in both modes; cross-process races are idempotent anyway — the merge
# in build_bm25_index dedups by document_id, so a duplicate rebuild converges
# to the same sidecar.)
_HEAL_LOCK = threading.Lock()

# Safety bound on Qdrant scroll pages during a heal (sample has 4 chunks;
# one page of 64 suffices — the cap only guarantees termination).
_HEAL_MAX_SCROLL_PAGES = 10
_HEAL_SCROLL_LIMIT = 64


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


def _fetch_sample_chunks_from_qdrant(sample_doc_id: str) -> list[Chunk]:
    """Scroll Qdrant Cloud/embedded for one document's chunks (sample-only).

    Qdrant is the source of truth here: unlike the ephemeral BM25 dir, the
    Qdrant collection survives Render redeploys. BM25 needs only chunk text,
    so no embedding call is made.

    Terminates when Qdrant returns no next_offset, or after
    _HEAL_MAX_SCROLL_PAGES pages (hard cap — guarantees termination even
    against a misbehaving server).
    """
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    from app.config import QDRANT_COLLECTION
    from app.ingest.indexer import get_qdrant_client
    from app.retrieval.dense import _payload_to_chunk

    client = get_qdrant_client()
    q_filter = Filter(
        must=[
            FieldCondition(
                key="document_id",
                match=MatchValue(value=sample_doc_id),
            )
        ]
    )
    chunks: list[Chunk] = []
    offset = None
    for _ in range(_HEAL_MAX_SCROLL_PAGES):
        points, next_offset = client.scroll(
            collection_name=QDRANT_COLLECTION,
            scroll_filter=q_filter,
            limit=_HEAL_SCROLL_LIMIT,
            with_payload=True,
            with_vectors=False,
            offset=offset,
        )
        for p in points:
            payload = p.payload or {}
            if not payload.get("chunk_id") or not payload.get("text"):
                continue
            try:
                chunks.append(_payload_to_chunk(payload))
            except Exception as e:
                logger.warning("Heal: skipping unhydratable payload %s: %s", p.id, e)
        if next_offset is None:
            break
        offset = next_offset
    return chunks


def _heal_sample_bm25(doc_id_str: str) -> bool:
    """Rebuild local BM25 for the sample doc from Qdrant. Sample-only no-op otherwise.

    Returns True if a rebuild was performed (caller should retry the load
    exactly once). Returns False when no heal applies — non-sample doc, or
    sample chunks already present — so the caller's original error propagates
    unchanged.

    Fail-open by design: any failure (Qdrant unreachable, zero chunks found)
    logs and returns False; the original FileNotFoundError path is preserved.
    """
    if doc_id_str != SAMPLE_DOCUMENT_ID:
        return False
    try:
        with _HEAL_LOCK:
            # Re-check inside the lock: a concurrent query may have healed already.
            try:
                _, existing = _load_bm25_and_chunks()
                if any(str(c.document_id) == doc_id_str for c in existing):
                    return False
            except (FileNotFoundError, RuntimeError):
                pass
            from app.ingest.indexer import build_bm25_index

            fetched = _fetch_sample_chunks_from_qdrant(doc_id_str)
            if not fetched:
                logger.warning(
                    "Heal: Qdrant returned 0 chunks for sample doc=%s — keeping original error",
                    doc_id_str[:8],
                )
                return False
            build_bm25_index(fetched)
            logger.info(
                "Heal: rebuilt BM25 for sample doc=%s from %d Qdrant chunks",
                doc_id_str[:8],
                len(fetched),
            )
            return True
    except Exception as e:
        logger.warning("Heal: sample BM25 rebuild failed for doc=%s: %s", doc_id_str[:8], e)
        return False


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

        try:
            retriever, all_chunks = _load_bm25_and_chunks()
        except FileNotFoundError:
            # Render's disk is ephemeral: after a redeploy the BM25 dir is gone
            # while Qdrant Cloud still holds the chunks. Self-heal sample-only,
            # then retry the load exactly once (retry terminates here — a second
            # failure propagates to the caller unchanged).
            if not _heal_sample_bm25(doc_id_str):
                raise
            retriever, all_chunks = _load_bm25_and_chunks()

        # Sidecar exists but holds no chunks for this doc (e.g. other docs were
        # ingested on a fresh instance after a redeploy). Same sample-only heal,
        # retried exactly once.
        if doc_id_str == SAMPLE_DOCUMENT_ID and not any(
            str(c.document_id) == doc_id_str for c in all_chunks
        ):
            if _heal_sample_bm25(doc_id_str):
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
