from __future__ import annotations

import logging
from uuid import UUID

from qdrant_client.models import FieldCondition, Filter, MatchValue

from app.config import QDRANT_COLLECTION
from app.ingest.embedder import get_embedder
from app.ingest.indexer import get_qdrant_client
from app.models import Chunk

logger = logging.getLogger(__name__)


def _payload_to_chunk(payload: dict) -> Chunk:
    """Hydrate a Chunk from Qdrant payload."""
    from app.models import SectionType, StandaloneConsolidated

    return Chunk(
        chunk_id=UUID(payload["chunk_id"]),
        document_id=UUID(payload["document_id"]),
        page_number=int(payload["page_number"]),
        section_type=SectionType(payload["section_type"]),
        text=payload["text"],
        table_flag=bool(payload["table_flag"]),
        standalone_consolidated=StandaloneConsolidated(
            payload["standalone_consolidated"]
        ),
    )


def dense_search(
    document_id: str | UUID,
    query: str,
    top_k: int = 20,
) -> list[tuple[Chunk, float]]:
    """Dense vector search scoped to a single document.

    Embeds query via the active embedder (factory-selected by APP_ENV) and
    queries the mode-appropriate Qdrant collection filtered by document_id.

    Returns list of (Chunk, score) sorted by cosine similarity descending.
    Score is the Qdrant cosine score (higher = more similar).
    """
    from app.observability.tracer import trace_span

    with trace_span("retrieval.dense_search", {"top_k": top_k, "query_preview": query[:80]}) as span_meta:
        doc_id_str = str(document_id)
        # Validate UUID format early so mis-typed IDs fail loudly
        try:
            UUID(doc_id_str)
        except ValueError as e:
            span_meta["error"] = str(e)
            span_meta["returned"] = 0
            span_meta["top_score"] = None
            raise ValueError(f"Invalid document_id UUID: {doc_id_str}") from e

        if not query.strip():
            logger.warning("dense_search: empty query for doc=%s", doc_id_str)
            span_meta["returned"] = 0
            span_meta["top_score"] = None
            return []

        embedder = get_embedder()
        # Use embed_query for retrieval-time semantics (RETRIEVAL_QUERY task type)
        query_vector = embedder.embed_query(query)

        # Qdrant expects list[float]
        qvec = query_vector.tolist()

        client = get_qdrant_client()

        q_filter = Filter(
            must=[
                FieldCondition(
                    key="document_id",
                    match=MatchValue(value=doc_id_str),
                )
            ]
        )

        # Use query_points (current Qdrant client API)
        response = client.query_points(
            collection_name=QDRANT_COLLECTION,
            query=qvec,
            query_filter=q_filter,
            limit=top_k,
            with_payload=True,
            with_vectors=False,
        )

        results: list[tuple[Chunk, float]] = []
        for point in response.points:
            payload = point.payload or {}
            # Defensive: skip if payload missing required fields
            if not payload.get("chunk_id") or not payload.get("text"):
                continue
            try:
                chunk = _payload_to_chunk(payload)
            except Exception as e:
                logger.warning("Failed to hydrate chunk from payload %s: %s", payload, e)
                continue
            score = float(point.score) if point.score is not None else 0.0
            results.append((chunk, score))

        # query_points already returns sorted descending by score, but ensure it
        results.sort(key=lambda x: x[1], reverse=True)

        logger.info(
            "dense_search doc=%s query=%r top_k=%d returned=%d ranking=%s",
            doc_id_str,
            query[:80],
            top_k,
            len(results),
            [(str(c.chunk_id)[:8], round(s, 4)) for c, s in results],
        )

        span_meta["returned"] = len(results)
        span_meta["top_score"] = round(results[0][1], 5) if results else None

        return results
