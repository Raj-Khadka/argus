from dotenv import load_dotenv

load_dotenv("../../.env")

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.config import EMBEDDING_PROVIDER, get_settings
from app.ingest import IngestionError, ingest_document
from app.models import Document, DocumentStatus

# Settings is instantiated at import time so the process crashes here with a
# readable error if APP_ENV is unset or a deployed credential is missing —
# before FastAPI starts accepting traffic.
settings = get_settings()

import logging

# Ensure app logs are observable at startup even under uvicorn's logging config
logging.basicConfig(level=logging.INFO, force=True)
logger = logging.getLogger(__name__)
# One-line startup log for rotation verification (count only, no key values)
try:
    _kc = len(settings.effective_google_api_keys or [])
    logger.info("Google API keys configured: %d (env=%s, provider=%s)", _kc, settings.app_env, EMBEDDING_PROVIDER)
    # Also print to stdout as fallback for uvicorn capture (redacted, count only)
    print(f"Google API keys configured: {_kc} (env={settings.app_env}, provider={EMBEDDING_PROVIDER})", flush=True)
except Exception:
    pass

app = FastAPI(title="Argus", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,  # explicit list from config, not wildcard
    allow_credentials=False,  # no cookies/auth cross-origin today
    allow_methods=["GET", "POST", "OPTIONS"],  # only methods actually used
    allow_headers=["Content-Type"],  # JSON + multipart (boundary is part of Content-Type value)
)

# Phase 8 — request-id middleware for trace correlation (non-invasive, no logic change)
from app.observability.middleware import RequestIdMiddleware

app.add_middleware(RequestIdMiddleware)

# Phase 4 — query orchestration router
from app.api.query import router as query_router

app.include_router(query_router)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "env": settings.app_env,
        "embedding_provider": EMBEDDING_PROVIDER,
    }


@app.post("/documents/ingest")
async def ingest_pdf(file: UploadFile = File(...)):
    """Upload and ingest a PDF document.

    Validates file type and size, then runs the full ingestion pipeline
    (parse → chunk → embed → index).
    """
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    document = Document(filename=file.filename)

    # Write uploaded file to a temp location
    suffix = Path(file.filename).suffix or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    try:
        result = ingest_document(tmp_path, document)
        return {
            "id": str(result.id),
            "filename": result.filename,
            "status": result.status.value,
            "total_pages": result.total_pages,
            "chunk_count": result.chunk_count,
            "file_size_bytes": result.file_size_bytes,
        }
    except IngestionError as e:
        return {
            "id": str(document.id),
            "filename": document.filename,
            "status": document.status.value,
            "error_message": document.error_message,
        }
    finally:
        tmp_path.unlink(missing_ok=True)
