from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


# ── Enums ──────────────────────────────────────────────────────────────────────

class DocumentStatus(str, Enum):
    UPLOADED = "uploaded"
    PARSING = "parsing"
    INDEXING = "indexing"
    READY = "ready"
    ERROR = "error"


class SectionType(str, Enum):
    INCOME_STATEMENT = "income_statement"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"
    NOTES = "notes"
    AUDITOR_REPORT = "auditor_report"
    MANAGEMENT_DISCUSSION = "management_discussion"
    OTHER = "other"


class StandaloneConsolidated(str, Enum):
    STANDALONE = "standalone"
    CONSOLIDATED = "consolidated"
    UNSPECIFIED = "unspecified"


class CellStatus(str, Enum):
    QUEUED = "queued"
    RETRIEVING = "retrieving"
    GENERATING = "generating"
    DONE = "done"
    BLOCKED = "blocked"
    ERROR = "error"


class CellConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    BLOCKED = "blocked"


# ── Core Models ────────────────────────────────────────────────────────────────

class Document(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    filename: str
    status: DocumentStatus = DocumentStatus.UPLOADED
    created_at: datetime = Field(default_factory=datetime.utcnow)
    file_size_bytes: int | None = None
    total_pages: int | None = None
    chunk_count: int | None = None
    error_message: str | None = None


class Chunk(BaseModel):
    chunk_id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    page_number: int
    section_type: SectionType = SectionType.OTHER
    text: str
    table_flag: bool = False
    standalone_consolidated: StandaloneConsolidated = StandaloneConsolidated.UNSPECIFIED


class Citation(BaseModel):
    chunk_id: UUID
    page_number: int
    section_type: SectionType = SectionType.OTHER
    snippet: str


class CellPart(BaseModel):
    answer: str
    confidence: CellConfidence = CellConfidence.LOW
    citations: list[Citation] = Field(default_factory=list)
    faithfulness_score: float | None = None


class Cell(BaseModel):
    cell_id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    question_id: UUID
    status: CellStatus = CellStatus.QUEUED
    parts: list[CellPart] = Field(default_factory=list)


class Question(BaseModel):
    question_id: UUID = Field(default_factory=uuid4)
    text: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Query(BaseModel):
    document_id: UUID
    question: str


class EvalResult(BaseModel):
    eval_id: UUID = Field(default_factory=uuid4)
    question_id: UUID
    document_id: UUID
    expected_answer: str
    generated_answer: str
    faithfulness_score: float
    context_precision: float
    citation_accuracy: float
    retrieved_chunk_ids: list[UUID] = Field(default_factory=list)
    latency_ms: float | None = None
