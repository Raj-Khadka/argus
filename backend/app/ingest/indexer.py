from __future__ import annotations

import logging

import bm25s
import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.config import (
    BM25_DIR,
    EMBEDDING_DIM,
    QDRANT_COLLECTION,
    QDRANT_DIR,
    get_settings,
)
from app.models import Chunk

logger = logging.getLogger(__name__)

# UUID-to-int for Qdrant point IDs (Qdrant needs uint64 or UUID; we use hash-based int)
_UUID_MOD = 2**63 - 1


def _uuid_to_int(uuid_val) -> int:
    """Convert a UUID to a stable integer for Qdrant point IDs."""
    return hash(str(uuid_val)) % _UUID_MOD


def get_qdrant_client() -> QdrantClient:
    """Get a Qdrant client.

    Branches on APP_ENV:
      - `local`  → embedded Qdrant on local disk (`QDRANT_DIR`)
      - `deployed` → Qdrant Cloud via `QDRANT_URL` + `QDRANT_API_KEY`
    """
    settings = get_settings()
    if settings.app_env == "deployed":
        if not settings.qdrant_url or not settings.qdrant_api_key:
            raise RuntimeError(
                "APP_ENV=deployed but QDRANT_URL or QDRANT_API_KEY is unset. "
                "Settings validation should have caught this at startup."
            )
        logger.info("Connecting to Qdrant Cloud at %s", settings.qdrant_url)
        return QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key.get_secret_value(),
        )

    QDRANT_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("Using local embedded Qdrant at %s", QDRANT_DIR)
    return QdrantClient(path=str(QDRANT_DIR))


def ensure_collection(client: QdrantClient) -> None:
    """Create the Qdrant collection if it doesn't exist, and ensure payload index."""
    collections = [c.name for c in client.get_collections().collections]
    if QDRANT_COLLECTION not in collections:
        client.create_collection(
            collection_name=QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=EMBEDDING_DIM,
                distance=Distance.COSINE,
            ),
        )
        logger.info("Created Qdrant collection: %s", QDRANT_COLLECTION)

    # Ensure payload index on document_id for filtered search (required by Qdrant Cloud).
    # This is idempotent — call is no-op if index already exists.
    try:
        client.create_payload_index(
            collection_name=QDRANT_COLLECTION,
            field_name="document_id",
            field_schema="keyword",
        )
        logger.info("Ensured payload index on document_id for %s", QDRANT_COLLECTION)
    except Exception as e:
        # If index already exists, Qdrant returns 400 "already exists" — treat as success.
        msg = str(e).lower()
        if "already exists" in msg or "already indexed" in msg:
            logger.debug("Payload index on document_id already exists")
        else:
            # Log but don't fail ingestion if indexing fails — dense search will still
            # need the index, so warn loudly.
            logger.warning("Failed to create payload index on document_id: %s", e)


def write_vectors(
    client: QdrantClient,
    chunks: list[Chunk],
    embeddings: np.ndarray,
) -> int:
    """Write chunk vectors + metadata to Qdrant. Returns count written."""
    if not chunks:
        return 0

    points = []
    for chunk, embedding in zip(chunks, embeddings):
        point = PointStruct(
            id=_uuid_to_int(chunk.chunk_id),
            vector=embedding.tolist(),
            payload={
                "chunk_id": str(chunk.chunk_id),
                "document_id": str(chunk.document_id),
                "page_number": chunk.page_number,
                "section_type": chunk.section_type.value,
                "table_flag": chunk.table_flag,
                "standalone_consolidated": chunk.standalone_consolidated.value,
                "text": chunk.text,
            },
        )
        points.append(point)

    # Upsert in batches of 100
    batch_size = 100
    for i in range(0, len(points), batch_size):
        client.upsert(
            collection_name=QDRANT_COLLECTION,
            points=points[i : i + batch_size],
        )

    logger.info("Wrote %d points to Qdrant", len(points))
    return len(points)


def build_bm25_index(chunks: list[Chunk]) -> None:
    """Build and persist a BM25 index from chunks.

    Also persists a JSON sidecar with the full chunk payloads so sparse
    retrieval can reconstruct Chunk objects without a Qdrant round-trip.

    Accumulation fix (Task 1): bm25s has no incremental API, so this function
    does load-merge-rebuild — it loads the existing ``chunks.json`` sidecar
    if present, merges the newly-passed chunks with the existing corpus,
    and rebuilds the full index from the merged set.

    Merge semantics:
      - Existing chunks are loaded via the same ``chunks.json`` sidecar that
        ``app/retrieval/sparse.py:_load_bm25_and_chunks`` reads (kept
        intentionally duplicated minimal read to avoid circular import).
      - Union is deduped by ``document_id`` eviction: all existing chunks
        whose ``document_id`` appears in the incoming batch are removed
        before merging. This correctly handles re-ingestion of the same
        document, because ``Chunk.chunk_id`` is a random ``uuid4`` generated
        in ``app/ingest/chunker.py:68-87`` and therefore **different** on each
        ingestion of the same document — deduping solely by ``chunk_id`` would
        duplicate rather than replace. Dedup by ``chunk_id`` is still applied
        as a secondary guard within the merged set for the rare case of
        duplicate ``chunk_id``s inside the incoming batch itself.
        Replacement by ``(document_id, chunk_id)`` is not needed because
        ``chunk_id`` is globally unique; ``document_id`` eviction is the
        correct and sufficient strategy — checked against
        ``app/models.py:63`` (chunk_id default_factory uuid4) and
        ``app/ingest/chunker.py`` construction.
      - After merge, a full ``bm25s.BM25().index()`` + ``save()`` overwrites
        the on-disk index and sidecar (destructive file overwrite is inherent
        to bm25s and is expected — the fix is what goes *into* the rebuild,
        not the overwrite mechanism).
    """
    import json

    if not chunks:
        return

    BM25_DIR.mkdir(parents=True, exist_ok=True)

    # ── Load existing sidecar (if any) ──────────────────────────────────
    # Reuse the minimal read logic from app/retrieval/sparse.py:_load_bm25_and_chunks
    # without importing that module (avoids ingest ↔ retrieval circular dep).
    existing_chunks: list[Chunk] = []
    sidecar = BM25_DIR / "chunks.json"
    if sidecar.exists():
        try:
            raw = json.loads(sidecar.read_text())
            for item in raw:
                try:
                    existing_chunks.append(Chunk.model_validate(item))
                except Exception as e:
                    logger.warning("Skipping invalid chunk sidecar entry %s: %s", item, e)
            logger.info("Loaded %d existing chunks from sidecar %s", len(existing_chunks), sidecar)
        except Exception as e:
            logger.warning("Failed to load existing BM25 sidecar %s — treating as empty: %s", sidecar, e)
            existing_chunks = []

    # ── Merge: document_id eviction + chunk_id dedup ───────────────────
    incoming_doc_ids = {str(c.document_id) for c in chunks}
    # Evict existing chunks belonging to any document being re-ingested
    filtered_existing = [c for c in existing_chunks if str(c.document_id) not in incoming_doc_ids]

    # Secondary dedup by chunk_id within the merged set (handles duplicates
    # inside the incoming batch or rare chunk_id collision with remaining existing)
    seen_ids: set[str] = set()
    merged: list[Chunk] = []
    for c in filtered_existing:
        cid = str(c.chunk_id)
        if cid not in seen_ids:
            seen_ids.add(cid)
            merged.append(c)
    for c in chunks:
        cid = str(c.chunk_id)
        if cid in seen_ids:
            # If duplicate chunk_id somehow remains (incoming duplicate), keep latest
            # by replacing — remove earlier occurrence and append new
            merged = [m for m in merged if str(m.chunk_id) != cid]
            seen_ids.discard(cid)
            # fall through to append
        seen_ids.add(cid)
        merged.append(c)

    logger.info(
        "BM25 merge: existing=%d filtered_existing=%d incoming=%d merged=%d (incoming_doc_ids=%s)",
        len(existing_chunks),
        len(filtered_existing),
        len(chunks),
        len(merged),
        sorted(incoming_doc_ids),
    )

    # ── Rebuild full BM25 index from merged corpus ──────────────────────
    corpus_texts = [chunk.text for chunk in merged]
    corpus_tokens = bm25s.tokenize(corpus_texts, stopwords="en")

    retriever = bm25s.BM25()
    retriever.index(corpus_tokens)

    # Persist BM25 index
    retriever.save(str(BM25_DIR))

    # Persist sidecar: full chunk payloads for query-time hydration.
    # This file is the source of truth for sparse search — it must stay in
    # sync with the bm25s index (same order, same length).
    payload = [c.model_dump(mode="json") for c in merged]
    sidecar.write_text(json.dumps(payload, indent=2))
    logger.info(
        "Built BM25 index with %d chunks at %s (sidecar: %s) [was %d existing + %d incoming]",
        len(merged),
        BM25_DIR,
        sidecar,
        len(existing_chunks),
        len(chunks),
    )


def document_exists(document_id: str | UUID) -> bool:
    """Check whether a document has been ingested.

    Phase 4 existence guard: validate document_id before running retrieval.
    Checks three sources in order (any hit → exists):
      1. Raw file at RAW_DIR/{document_id}.pdf
      2. BM25 sidecar chunks.json contains a chunk with that document_id
      3. Qdrant Cloud/embedded collection has points filtered by document_id

    This covers both local and deployed modes without adding a DB.
    Returns False if none hit or on any read error (treated as missing).
    """
    import json
    from uuid import UUID as _UUID

    from app.config import BM25_DIR, RAW_DIR

    doc_id_str = str(document_id)
    # Validate UUID shape; invalid shape → definitely not exists (caller should 400, not 404)
    try:
        _UUID(doc_id_str)
    except ValueError:
        return False

    # 1. Raw file
    try:
        if (RAW_DIR / f"{doc_id_str}.pdf").exists():
            return True
    except Exception:
        pass

    # 2. BM25 sidecar
    try:
        sidecar = BM25_DIR / "chunks.json"
        if sidecar.exists():
            # Small file (chunks × few KB) — read fully; acceptable for existence check.
            data = json.loads(sidecar.read_text())
            for item in data:
                if str(item.get("document_id", "")) == doc_id_str:
                    return True
    except Exception as e:
        logger.debug("document_exists BM25 check failed for %s: %s", doc_id_str, e)

    # 3. Qdrant count with filter
    try:
        client = get_qdrant_client()
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        q_filter = Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=doc_id_str),
                )
            ]
        )
        count = client.count(collection_name=QDRANT_COLLECTION, count_filter=q_filter, exact=False)
        # qdrant_client count result may be .count or int
        n = getattr(count, "count", count)
        if isinstance(n, int) and n > 0:
            return True
    except Exception as e:
        logger.debug("document_exists Qdrant check failed for %s: %s", doc_id_str, e)

    return False
