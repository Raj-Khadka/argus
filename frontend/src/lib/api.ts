import type { Cell, QueryRequest } from "@/types/models";

const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export type IngestResponse = {
  id: string;
  filename: string;
  status: string;
  total_pages?: number | null;
  chunk_count?: number | null;
  file_size_bytes?: number | null;
  error_message?: string | null;
};

export async function ingestPdf(file: File): Promise<IngestResponse> {
  const form = new FormData();
  form.append("file", file);

  const res = await fetch(`${API_URL}/documents/ingest`, {
    method: "POST",
    body: form,
  });

  // Backend returns 200 even on IngestionError with status=error; only 400 for non-PDF.
  const json = (await res.json().catch(() => null)) as IngestResponse | { detail?: string } | null;

  if (!res.ok) {
    const detail =
      json && typeof json === "object" && "detail" in json && typeof (json as { detail: string }).detail === "string"
        ? (json as { detail: string }).detail
        : `Ingest failed with ${res.status}`;
    throw new ApiError(res.status, detail);
  }

  if (!json || typeof json !== "object" || !("id" in json) || !("status" in json)) {
    throw new ApiError(500, "Unexpected ingest response shape");
  }

  return json as IngestResponse;
}

export async function postQuery(req: QueryRequest): Promise<Cell> {
  const res = await fetch(`${API_URL}/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });

  const json = (await res.json().catch(() => null)) as unknown;

  if (!res.ok) {
    let detail = `Query failed with ${res.status}`;
    if (json && typeof json === "object" && "detail" in json) {
      const d = (json as { detail: unknown }).detail;
      if (typeof d === "string") detail = d;
      else if (Array.isArray(d)) detail = JSON.stringify(d);
    }
    throw new ApiError(res.status, detail);
  }

  // Sanitize shape before returning — treat as untrusted
  if (!json || typeof json !== "object") throw new ApiError(500, "Unexpected query response");
  const obj = json as Record<string, unknown>;
  if (!("status" in obj) || !("parts" in obj) || !Array.isArray(obj.parts)) {
    throw new ApiError(500, "Malformed Cell response");
  }
  return json as Cell;
}

export function getApiUrl(): string {
  return API_URL;
}
