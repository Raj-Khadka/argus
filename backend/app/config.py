from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Find the .env at the repo root (two levels up from this file).
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_ENV_FILE = _REPO_ROOT / ".env"

# ── Paths ─────────────────────────────────────────────────────────────────────
BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
QDRANT_DIR = PROCESSED_DIR / "qdrant"
BM25_DIR = PROCESSED_DIR / "bm25"

# ── Upload constraints ────────────────────────────────────────────────────────
MAX_FILE_SIZE_MB = 25
ALLOWED_EXTENSIONS = {".pdf"}

# ── Scanned-PDF guardrail ────────────────────────────────────────────────────
MIN_WORD_COUNT = 100

# ── Chunking ──────────────────────────────────────────────────────────────────
CHUNK_MAX_WORDS = 500
CHUNK_OVERLAP_WORDS = 50


# ── Settings ──────────────────────────────────────────────────────────────────

class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables.

    `APP_ENV` is the master switch: `local` (dev, embedded Qdrant, BGE-M3)
    vs `deployed` (Render, Qdrant Cloud, Google embeddings). Required — no
    default. The app fails fast at startup if it is unset or if a deployed
    credential is missing under `APP_ENV=deployed`.
    """

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["local", "deployed"] = Field(...)

    groq_api_key: SecretStr

    google_api_key: SecretStr | None = None
    google_api_keys: Annotated[list[str], NoDecode] | None = Field(
        default=None,
        description="Google API keys for rotation. Env GOOGLE_API_KEYS as comma-separated list. "
        "Falls back to GOOGLE_API_KEY if unset.",
    )
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = None

    @field_validator("qdrant_url", "qdrant_api_key")
    @classmethod
    def _deployed_credentials_required(cls, v, info):
        """Allow None for local; require non-empty for deployed."""
        if info.data.get("app_env") == "deployed" and not v:
            name = info.field_name
            raise ValueError(
                f"{name.upper()} is required when APP_ENV=deployed. "
                f"Set it in the environment before starting the app."
            )
        return v

    @field_validator("google_api_keys", mode="before")
    @classmethod
    def _parse_google_api_keys(cls, v: str | list[str] | None) -> list[str] | None:
        """Accept list, JSON array string, or comma-separated string. Fail-safe to None."""
        if v is None:
            return None
        if isinstance(v, list):
            cleaned = [s.strip() for s in v if isinstance(s, str) and s.strip()]
            return cleaned if cleaned else None
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return None
            if s.startswith("["):
                import json as _j

                try:
                    parsed = _j.loads(s)
                    if isinstance(parsed, list):
                        cleaned = [str(x).strip() for x in parsed if str(x).strip()]
                        return cleaned if cleaned else None
                except Exception:
                    pass
            cleaned = [x.strip() for x in s.split(",") if x.strip()]
            return cleaned if cleaned else None
        return None

    @model_validator(mode="after")
    def _deployed_google_keys_required(self):
        """Require at least one Google key in deployed mode (single or multi)."""
        if self.app_env == "deployed" and not self.google_api_key and not self.google_api_keys:
            raise ValueError(
                "GOOGLE_API_KEY or GOOGLE_API_KEYS is required when APP_ENV=deployed. "
                "Set it in the environment before starting the app."
            )
        return self

    @property
    def effective_google_api_keys(self) -> list[str] | None:
        """Return the effective list of Google API keys (multi-key or single-key fallback)."""
        if self.google_api_keys:
            return self.google_api_keys
        if self.google_api_key:
            return [self.google_api_key.get_secret_value()]
        return None

    # Phase 3 — Groq generation (swappable without code change per PRD 11.3)
    # Do not hardcode the model string in generation code — select via this setting.
    # Default updated Aug 2026 per https://console.groq.com/docs/deprecations:
    #   llama-3.3-70b-versatile (shutdown 08/16/26) -> openai/gpt-oss-120b -> qwen/qwen3.6-27b (2026-08-30) -> groq/compound (2026-08-31)
    #   Live roster 2026-08-31 confirms groq/compound + groq/compound-mini active (70K TPM vs 8K TPM for qwen/gpt-oss).
    #   Primary now groq/compound (8.75x TPM headroom); fallback groq/compound-mini — directly targets TPM-overflow fallback path.
    #   Override via GROQ_MODEL env (e.g. openai/gpt-oss-20b for lower TPM, openai/gpt-oss-120b as fallback etc.)
    groq_model: str = Field(
        default="groq/compound",
        description="Groq chat model. Env GROQ_MODEL overrides default.",
    )
    groq_fallback_model: str | None = Field(
        default="groq/compound-mini",
        description="Groq fallback chat model if primary exhausts retries. Env GROQ_FALLBACK_MODEL overrides. None disables fallback. Live 2026-08-31: groq/compound-mini confirmed (70K TPM).",
    )
    groq_max_tokens: int = Field(default=1024)
    groq_temperature: float = Field(default=0.0)

    @field_validator("qdrant_url")
    @classmethod
    def _qdrant_url_must_be_https(cls, v: str | None) -> str | None:
        if v and not (v.startswith("https://") or v.startswith("http://")):
            raise ValueError("QDRANT_URL must be a full URL (e.g. https://xxx.qdrant.io).")
        return v

    # CORS — explicit allowlist, env-overridable for Vercel later.
    # Default ["http://localhost:3000"] for local dev; override via
    # CORS_ALLOWED_ORIGINS="http://localhost:3000,https://your-app.vercel.app"
    # NoDecode prevents pydantic-settings from json.loads-ing the raw env string
    # so our validator can handle both JSON array and comma-separated forms.
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        description="CORS allowlist. Env CORS_ALLOWED_ORIGINS as comma-separated or JSON array.",
    )

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, v: str | list[str] | None) -> list[str]:
        """Accept list, JSON array string, or comma-separated string. Fail-safe to default."""
        if v is None:
            return ["http://localhost:3000"]
        if isinstance(v, list):
            cleaned = [s.strip() for s in v if isinstance(s, str) and s.strip()]
            return cleaned if cleaned else ["http://localhost:3000"]
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return ["http://localhost:3000"]
            # try JSON first: '["https://a","https://b"]'
            if s.startswith("["):
                import json as _j

                try:
                    parsed = _j.loads(s)
                    if isinstance(parsed, list):
                        cleaned = [str(x).strip() for x in parsed if str(x).strip()]
                        return cleaned if cleaned else ["http://localhost:3000"]
                except Exception:
                    pass
            # comma-separated
            cleaned = [x.strip() for x in s.split(",") if x.strip()]
            return cleaned if cleaned else ["http://localhost:3000"]
        return ["http://localhost:3000"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton settings accessor. Raises on invalid env."""
    return Settings()  # type: ignore[call-arg]


# ── Mode-derived constants ───────────────────────────────────────────────────

_settings = get_settings()

# Embedding provider: forced by app_env, not by key presence.
EMBEDDING_PROVIDER: Literal["bge_m3", "google"] = (
    "google" if _settings.app_env == "deployed" else "bge_m3"
)

# Per-provider model + dimension.
BGE_M3_MODEL_NAME = "BAAI/bge-m3"
BGE_M3_DIM = 1024
GOOGLE_EMBED_MODEL = "models/gemini-embedding-001"
GOOGLE_EMBED_DIM = 768

EMBEDDING_DIM: int = GOOGLE_EMBED_DIM if EMBEDDING_PROVIDER == "google" else BGE_M3_DIM

# Qdrant collection name is mode-suffixed so local and deployed collections
# can never be confused (their vector sizes differ → schema-incompatible).
QDRANT_COLLECTION = f"argus_chunks_{_settings.app_env}"

# ── Retrieval ─────────────────────────────────────────────────────────────────
# Reciprocal Rank Fusion k (literature default 60).
RRF_K: int = 60

# Retrieval top-k knobs (Phase 2 spec: 20 dense, 20 sparse → 5 final)
RETRIEVAL_DENSE_TOP_K: int = 20
RETRIEVAL_SPARSE_TOP_K: int = 20
RETRIEVAL_FINAL_TOP_N: int = 5

# Low-score threshold surfaced for Phase 3 "not enough information" decision.
# Phase 2 never acts on it — it only surfaces the top fused/reranked score.
# Heuristic: with k=60, a chunk ranked #1 in both lists scores ~0.0328,
# ranked #1 in one list scores ~0.016. 0.02 cleanly separates those cases.
RETRIEVAL_LOW_SCORE_THRESHOLD: float = 0.02

# ── Generation ────────────────────────────────────────────────────────────────
# Fixed string returned when answer is not in context (PRD FR-22). Single
# source of truth — prompt, guardrail, and service all import this.
NOT_ENOUGH_INFO: str = "not enough information"

# Faithfulness thresholds (Phase 3, documented for reporting).
# LLM-as-judge returns a 0-1 score; below threshold => fail.
FAITHFULNESS_THRESHOLD: float = 0.70
FAITHFULNESS_HIGH_CUT: float = 0.85

# Citation snippet length (Phase 3, approved 300 chars).
CITATION_SNIPPET_LEN: int = 300

# Groq generation knobs derived from settings (so callers don't re-read env).
GROQ_MODEL: str = _settings.groq_model
GROQ_FALLBACK_MODEL: str | None = _settings.groq_fallback_model
GROQ_MAX_TOKENS: int = _settings.groq_max_tokens
GROQ_TEMPERATURE: float = _settings.groq_temperature

# Faithfulness failure log — JSONL, consumable by Phase 7 eval pipeline.
# Kept under backend/data/processed so it is gitignored (data/ is ignored).
FAITHFULNESS_LOG_PATH = PROCESSED_DIR / "faithfulness_failures.jsonl"

# Phase 8 — Observability traces (JSONL, gitignored under data/processed).
# Per plan §10-11: spans + per-query aggregates, sync append + lock, no new dep.
TRACE_DIR = PROCESSED_DIR / "traces"
TRACE_SPANS_PATH = TRACE_DIR / "spans.jsonl"
TRACE_QUERIES_PATH = TRACE_DIR / "queries.jsonl"
