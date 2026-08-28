// Reconstructed from backend/app/models.py — flagged as reconstructed, not verbatim extracted.
// Phase 5 original was types-only and erased at build, so no sourcemap content exists.
// This file is the minimal faithful mirror required by all recovered consumers
// (Grid, Cell, Badge, useArgusGrid, GridWorkspace, UploadScreen, api).
// See backend/app/models.py:1-116 for ground truth.

export type DocumentStatus = "uploaded" | "parsing" | "indexing" | "ready" | "error";
export type SectionType =
  | "income_statement"
  | "balance_sheet"
  | "cash_flow"
  | "notes"
  | "auditor_report"
  | "management_discussion"
  | "other";
export type StandaloneConsolidated = "standalone" | "consolidated" | "unspecified";
export type CellStatus = "queued" | "retrieving" | "generating" | "done" | "blocked" | "error";
export type CellConfidence = "high" | "medium" | "low" | "blocked";

export interface Citation {
  chunk_id: string;
  page_number: number;
  section_type: SectionType;
  snippet: string;
}

export interface CellPart {
  answer: string;
  confidence: CellConfidence;
  citations: Citation[];
  faithfulness_score: number | null;
}

export interface Cell {
  cell_id: string;
  document_id: string;
  question_id: string;
  status: CellStatus;
  parts: CellPart[];
}

export interface QueryRequest {
  document_id: string;
  question: string;
}

// Frontend-only helpers (not in backend contract, but used by GridWorkspace)
export interface UploadedDoc {
  id: string;
  filename: string;
  status: DocumentStatus | string;
  file_size_bytes?: number | null;
  total_pages?: number | null;
  chunk_count?: number | null;
  error_message?: string | null;
  created_at?: string;
}

export interface ColumnDef {
  id: string;
  question: string;
}

// UI state per cell — queued/retrieving/generating are client-simulated (Phase 5)
// See frontend/src/hooks/useArgusGrid.ts and frontend/src/components/Cell.tsx
// Flat shape (not strict discriminated union) matches original Phase 5 build that
// compiled with `state.error` accessed after `status==="error"` check. Using a
// flat type avoids the CellStatus "error" vs UI "error" discriminant collision.
export type CellUIState = {
  status: CellStatus | "queued" | "retrieving" | "generating" | "error";
  cell?: Cell;
  error?: string;
};

// Optional extras mirroring backend for completeness (not directly used in Phase 5 UI)
export interface Chunk {
  chunk_id: string;
  document_id: string;
  page_number: number;
  section_type: SectionType;
  text: string;
  table_flag: boolean;
  standalone_consolidated: StandaloneConsolidated;
}

export interface Question {
  question_id: string;
  text: string;
  created_at: string;
}

export interface Document {
  id: string;
  filename: string;
  status: DocumentStatus;
  created_at: string;
  file_size_bytes?: number | null;
  total_pages?: number | null;
  chunk_count?: number | null;
  error_message?: string | null;
}
