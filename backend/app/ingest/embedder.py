from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from functools import lru_cache

import numpy as np

from app.config import (
    BGE_M3_DIM,
    BGE_M3_MODEL_NAME,
    EMBEDDING_DIM,
    EMBEDDING_PROVIDER,
    GOOGLE_EMBED_DIM,
    GOOGLE_EMBED_MODEL,
    get_settings,
)

logger = logging.getLogger(__name__)


# ── Provider interface ───────────────────────────────────────────────────────

class BaseEmbedder(ABC):
    """Embedding provider interface.

    Downstream code (indexer, future retrieval) must depend on this abstract
    type and the `get_embedder()` factory — never on a concrete provider.
    """

    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> np.ndarray:
        """Embed a list of texts. Returns shape (N, dim), dtype float32."""
        raise NotImplementedError

    @abstractmethod
    def embed_query(self, text: str) -> np.ndarray:
        """Embed a single query string. Returns shape (dim,), dtype float32, L2-normalized."""
        raise NotImplementedError


# ── Local: BGE-M3 (kept in place, not exercised this phase) ─────────────────

class BGE_M3Embedder(BaseEmbedder):
    """Local BGE-M3 embedder via sentence-transformers. Unused in deployed mode."""

    dim = BGE_M3_DIM

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer

        logger.info("Loading embedding model: %s", BGE_M3_MODEL_NAME)
        self._model = SentenceTransformer(BGE_M3_MODEL_NAME)
        pooling = self._model[1]
        logger.info("Model loaded. Pooling config: %s", pooling)

    def embed(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        embeddings = self._model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embeddings.astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        """Embed a single query using BGE-M3 with normalized output."""
        if not text.strip():
            return np.zeros((self.dim,), dtype=np.float32)
        # BGE-M3 query embedding is the same call but on a single string;
        # sentence-transformers handles normalization identically.
        embedding = self._model.encode(
            [text],
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embedding[0].astype(np.float32)


# ── Deployed: Google text-embedding-004 (new google-genai SDK) ──────────────

class GoogleEmbedder(BaseEmbedder):
    """Google `text-embedding-004` (768-dim) via the Google GenAI SDK.

    Uses task_type=RETRIEVAL_DOCUMENT for ingestion. RETRIEVAL_QUERY path
    is deferred to Phase 2 (retrieval) — see TODO below.
    """

    dim = GOOGLE_EMBED_DIM

    _BATCH_SIZE = 100
    _MAX_RETRIES = 3
    _INITIAL_BACKOFF_S = 1.0

    def __init__(self, api_key: str, model: str = GOOGLE_EMBED_MODEL) -> None:
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        logger.info("Initialized Google embedder: %s (dim=%d)", model, self.dim)

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)

        all_vectors: list[list[float]] = []
        for i in range(0, len(texts), self._BATCH_SIZE):
            batch = texts[i : i + self._BATCH_SIZE]
            all_vectors.extend(self._embed_batch_with_retry(batch))

        arr = np.asarray(all_vectors, dtype=np.float32)
        # Normalize rows to unit length so cosine distance == dot product.
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return arr / norms

    def _embed_batch_with_retry(
        self, batch: list[str], task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        from google.genai import types

        backoff = self._INITIAL_BACKOFF_S
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=EMBEDDING_DIM,
        )
        for attempt in range(1, self._MAX_RETRIES + 1):
            try:
                result = self._client.models.embed_content(
                    model=self._model,
                    contents=batch,
                    config=config,
                )
                return self._extract_vectors(result, expected=len(batch))
            except Exception as e:
                if not _is_retryable(e) or attempt == self._MAX_RETRIES:
                    raise
                logger.warning(
                    "Google embed_content retry %d/%d after error: %s",
                    attempt, self._MAX_RETRIES, e,
                )
                time.sleep(backoff)
                backoff *= 2
        raise RuntimeError("unreachable")  # pragma: no cover

    @staticmethod
    def _extract_vectors(result, expected: int) -> list[list[float]]:
        """Parse EmbedContentResponse into a flat list of N vectors.

        Response shape:
            result.embeddings -> list[ContentEmbedding]
            ContentEmbedding.values -> list[float]
        """
        if not hasattr(result, "embeddings") or result.embeddings is None:
            raise RuntimeError(
                f"EmbedContentResponse has no embeddings: {type(result)}"
            )

        vectors = [item.values for item in result.embeddings]
        if len(vectors) != expected:
            raise RuntimeError(
                f"Expected {expected} vectors, got {len(vectors)}"
            )
        for i, v in enumerate(vectors):
            if v is None:
                raise RuntimeError(f"Vector at index {i} is None")
        return vectors

    def embed_query(self, text: str) -> np.ndarray:
        """Embed a single query string with task_type=RETRIEVAL_QUERY.

        Google recommends RETRIEVAL_QUERY for queries vs RETRIEVAL_DOCUMENT
        for indexed chunks. Returns a single normalized vector shape (dim,).
        """
        if not text.strip():
            return np.zeros((self.dim,), dtype=np.float32)
        vectors = self._embed_batch_with_retry([text], task_type="RETRIEVAL_QUERY")
        arr = np.asarray(vectors[0], dtype=np.float32)
        # Already normalized by API + our embed() post-norm, but ensure unit length
        norm = np.linalg.norm(arr)
        if norm == 0:
            return arr
        return (arr / norm).astype(np.float32)


# ── Retryability helper ──────────────────────────────────────────────────────

def _is_retryable(exc: Exception) -> bool:
    """True for transient errors (rate limits, 5xx, network)."""
    name = type(exc).__name__
    if name in {"ResourceExhausted", "DeadlineExceeded", "ServiceUnavailable",
                "InternalServerError", "ConnectionError", "Timeout",
                "TooManyRequests", "ServiceError"}:
        return True
    # google.genai may wrap these; check status_code if present.
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    return False


# ── Factory ──────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def get_embedder() -> BaseEmbedder:
    """Return the active embedder based on APP_ENV.

    Provider selection is forced by APP_ENV (not by which API keys happen to
    be set). `APP_ENV=local` → BGE-M3 (kept but unexercised this phase).
    `APP_ENV=deployed` → Google text-embedding-004.
    """
    settings = get_settings()
    provider = EMBEDDING_PROVIDER

    if provider == "google":
        if settings.google_api_key is None:
            raise RuntimeError(
                "EMBEDDING_PROVIDER=google but GOOGLE_API_KEY is unset. "
                "This is a configuration error; Settings validation should "
                "have caught it at startup."
            )
        return GoogleEmbedder(api_key=settings.google_api_key.get_secret_value())

    if provider == "bge_m3":
        return BGE_M3Embedder()

    raise RuntimeError(f"Unknown EMBEDDING_PROVIDER: {provider}")
