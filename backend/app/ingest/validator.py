from pathlib import Path

from app.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB, RAW_DIR


def validate_pdf(file_path: Path) -> tuple[bool, str | None]:
    """Validate a PDF file for type and size constraints.

    Returns (is_valid, error_message).
    """
    if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        return False, f"Invalid file type: {file_path.suffix}. Only PDF files are accepted."

    size_mb = file_path.stat().st_size / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        return False, f"File too large: {size_mb:.1f}MB. Maximum size is {MAX_FILE_SIZE_MB}MB."

    return True, None


def save_raw(file_path: Path, doc_id: str) -> Path:
    """Copy a validated PDF to raw storage. Returns the destination path."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = RAW_DIR / f"{doc_id}.pdf"
    dest.write_bytes(file_path.read_bytes())
    return dest
