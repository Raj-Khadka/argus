const MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024; // 25 MB per PRD FR-2

export type ValidationError = {
  fileName: string;
  message: string;
};

export function validatePdfFile(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    return "Only PDF files are accepted.";
  }
  // Double-check MIME where available, but filename is the source of truth per backend
  if (file.type && file.type !== "application/pdf" && !file.type.includes("pdf")) {
    // Some OS report empty type; don't block on MIME alone
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `File too large: ${(file.size / (1024 * 1024)).toFixed(1)} MB. Maximum is 25 MB.`;
  }
  if (file.size === 0) {
    return "File is empty.";
  }
  return null;
}

export function validatePdfFiles(files: File[]): { valid: File[]; errors: ValidationError[] } {
  const valid: File[] = [];
  const errors: ValidationError[] = [];
  for (const f of files) {
    const msg = validatePdfFile(f);
    if (msg) errors.push({ fileName: f.name, message: msg });
    else valid.push(f);
  }
  return { valid, errors };
}

export const MAX_FILE_SIZE_MB = 25;
