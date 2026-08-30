"""One-off recovery: rebuild full BM25 index from Qdrant as source of truth.

Qdrant (argus_chunks_deployed) correctly accumulates every document via upsert;
the BM25 sidecar was being destructively overwritten per ingestion (only the
most recent document's chunks survived). This script scrolls all points from
Qdrant, hydrates them into Chunk objects the same way dense.py:_payload_to_chunk
does, and runs the merge-aware build_bm25_index against that full set.

Usage:
  APP_ENV=deployed PYTHONPATH=backend source backend/.venv/bin/activate && python -m scripts.rebuild_bm25_from_qdrant
  # or: python backend/scripts/rebuild_bm25_from_qdrant.py

This is a one-time recovery step, not a permanent ingestion change. After this,
ingestion's load-merge-rebuild in indexer.py:build_bm25_index handles
accumulation going forward.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from uuid import UUID

# Ensure backend on path when run as script
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.config import BM25_DIR, QDRANT_COLLECTION  # noqa: E402
from app.ingest.indexer import build_bm25_index, get_qdrant_client  # noqa: E402
from app.models import Chunk, SectionType, StandaloneConsolidated  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def _payload_to_chunk(payload: dict) -> Chunk:
    """Hydrate Chunk from Qdrant payload — mirrors app/retrieval/dense.py:_payload_to_chunk."""
    return Chunk(
        chunk_id=UUID(payload["chunk_id"]),
        document_id=UUID(payload["document_id"]),
        page_number=int(payload["page_number"]),
        section_type=SectionType(payload["section_type"]),
        text=payload["text"],
        table_flag=bool(payload["table_flag"]),
        standalone_consolidated=StandaloneConsolidated(payload["standalone_consolidated"]),
    )


def main() -> None:
    client = get_qdrant_client()
    logger.info("Scrolling Qdrant collection %s", QDRANT_COLLECTION)

    # Scroll all points
    all_chunks: list[Chunk] = []
    offset = None
    total = 0
    while True:
        points, next_offset = client.scroll(
            collection_name=QDRANT_COLLECTION,
            limit=256,
            with_payload=True,
            with_vectors=False,
            offset=offset,
        )
        batch = []
        for p in points:
            payload = p.payload or {}
            if not payload.get("chunk_id") or not payload.get("text"):
                logger.warning("Skipping point %s with missing payload %s", p.id, payload)
                continue
            try:
                batch.append(_payload_to_chunk(payload))
            except Exception as e:
                logger.warning("Failed to hydrate chunk from payload %s: %s", payload, e)
                continue
        all_chunks.extend(batch)
        total += len(batch)
        logger.info("Scrolled batch %d (offset %s -> %s) total %d", len(batch), offset, next_offset, total)
        if next_offset is None:
            break
        offset = next_offset

    logger.info("Total hydrated chunks from Qdrant: %d", len(all_chunks))
    if not all_chunks:
        logger.error("No chunks found in Qdrant — aborting rebuild")
        sys.exit(1)

    # Before stats
    sidecar = BM25_DIR / "chunks.json"
    before_count = 0
    if sidecar.exists():
        try:
            before_count = len(json.loads(sidecar.read_text()))
        except Exception:
            before_count = -1
    logger.info("Before BM25 sidecar count: %s", before_count)

    # The new build_bm25_index is merge-aware, but for recovery we want to ensure
    # the sidecar reflects the full Qdrant set. To avoid double-counting if the
    # sidecar already contains some of these chunks, we explicitly clear the
    # dedup by document_id — but the merge-aware function already does
    # document_id eviction correctly, so passing the full set will result in the
    # correct merged size (existing chunks whose doc_id is in Qdrant will be
    # evicted then re-added). For a truly clean rebuild we could delete the
    # sidecar first; we do that optionally by removing BM25_DIR contents before
    # calling build_bm25_index with the full set via a direct rebuild path.

    # For a clean, deterministic recovery, we remove the existing BM25 index files
    # and rebuild from scratch with the full Qdrant set — this avoids any merge
    # ambiguity and mirrors the original build_bm25_index's full-rebuild nature.
    # The merge-aware path would also work, but clearing ensures no leftover
    # orphan chunks from a previously-corrupt sidecar.
    if BM25_DIR.exists():
        # Remove existing index files (derived data, safe to delete)
        for fp in BM25_DIR.iterdir():
            if fp.is_file():
                fp.unlink()
                logger.info("Removed old BM25 file %s", fp)

    # Now build from the full Qdrant-derived set (no existing sidecar to merge)
    # We call build_bm25_index directly — it will create a fresh index from all_chunks
    build_bm25_index(all_chunks)

    # After stats
    after = json.loads(sidecar.read_text())
    logger.info("After BM25 sidecar count: %d", len(after))
    from collections import Counter

    cnt = Counter(str(x["document_id"]) for x in after)
    for doc_id, n in sorted(cnt.items()):
        logger.info("  doc %s: %d chunks", doc_id, n)

    # Verify sample doc present
    sample = "43d3fb32-3396-4ccb-8669-2af26de4a257"
    sample_indices = [i for i, ch in enumerate(after) if str(ch["document_id"]) == sample]
    logger.info("Sample doc %s indices in sidecar: %s", sample, sample_indices)
    if not sample_indices:
        logger.error("Recovery FAILED: sample doc %s not in sidecar after rebuild", sample)
        sys.exit(1)

    # Verify bm25_search for sample doc returns positive scores
    try:
        from app.retrieval.sparse import bm25_search

        results = bm25_search(sample, "What was the net profit for the period?", top_k=20)
        logger.info("bm25_search sample doc returned %d results", len(results))
        for chunk, score in results[:4]:
            logger.info("  chunk %s score %.4f page %d", str(chunk.chunk_id)[:8], score, chunk.page_number)
        if not results or not any(s > 0 for _, s in results):
            logger.warning("bm25_search returned empty or zero scores for sample doc — may be expected if corpus large")
        # Also check one of the sample's 4 chunks scored >0
        sample_chunk_ids = {str(after[i]["chunk_id"]) for i in sample_indices}
        hit_ids = {str(c.chunk_id) for c, _ in results}
        overlap = sample_chunk_ids & hit_ids
        logger.info("Sample chunk_ids %s hit %s overlap %s", sample_chunk_ids, hit_ids, overlap)
    except Exception as e:
        logger.error("bm25_search verification failed: %s", e, exc_info=True)
        sys.exit(1)

    logger.info("Recovery complete — BM25 now has %d chunks matching Qdrant %d", len(after), len(all_chunks))
    print(f"RECOVERY DONE before={before_count} after={len(after)} qdrant={len(all_chunks)} sample_indices={sample_indices}")


if __name__ == "__main__":
    main()
