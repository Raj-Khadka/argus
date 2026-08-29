from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

_lock = threading.Lock()


def _get_paths() -> tuple[Path, Path]:
    """Resolve trace file paths lazily to avoid import-cycle at module load."""
    from app.config import TRACE_QUERIES_PATH, TRACE_SPANS_PATH

    return TRACE_SPANS_PATH, TRACE_QUERIES_PATH


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def append_span(record: dict[str, Any]) -> None:
    """Append a single span record as JSONL. Thread-safe, sync (<<1ms)."""
    spans_path, _ = _get_paths()
    _ensure_parent(spans_path)
    line = json.dumps(record, ensure_ascii=False, default=str)
    # defensive: strip any secret-looking keys before write — never log credentials
    # (extra guard beyond callers not including secrets)
    # We do a simple key check; caller already ensures not to include secrets.
    forbidden_substrings = ("api_key", "apikey", "secret", "groq_api", "google_api", "qdrant_api")
    lower_line = line.lower()
    for substr in forbidden_substrings:
        if substr in lower_line and "token" not in substr:
            # If we ever see a secret substring, do not write the raw line — redact
            # This is a safety net; normal spans never contain these keys.
            record_redacted = {k: ("[REDACTED]" if any(s in k.lower() for s in forbidden_substrings) else v) for k, v in record.items()}
            # also redact inside metadata dict
            if isinstance(record_redacted.get("metadata"), dict):
                record_redacted["metadata"] = {
                    k: ("[REDACTED]" if any(s in k.lower() for s in forbidden_substrings) else v)
                    for k, v in record_redacted["metadata"].items()
                }
            line = json.dumps(record_redacted, ensure_ascii=False, default=str)
            break
    with _lock:
        with spans_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def append_query_log(record: dict[str, Any]) -> None:
    """Append a per-query aggregate record (FR-41) as JSONL."""
    _, queries_path = _get_paths()
    _ensure_parent(queries_path)
    line = json.dumps(record, ensure_ascii=False, default=str)
    forbidden_substrings = ("api_key", "apikey", "secret", "groq_api", "google_api", "qdrant_api")
    lower_line = line.lower()
    for substr in forbidden_substrings:
        if substr in lower_line and "token" not in substr:
            # redact similarly
            record_redacted = {k: ("[REDACTED]" if any(s in k.lower() for s in forbidden_substrings) else v) for k, v in record.items()}
            line = json.dumps(record_redacted, ensure_ascii=False, default=str)
            break
    with _lock:
        with queries_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
