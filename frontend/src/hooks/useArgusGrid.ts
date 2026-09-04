"use client";

import { useCallback, useState } from "react";
import type { Cell, CellUIState, ColumnDef, UploadedDoc } from "@/types/models";
import { postQuery, ApiError } from "@/lib/api";

function cellKey(rowId: string, colId: string): string {
  return `${rowId}::${colId}`;
}

/**
 * In-memory grid state (Phase 5: no localStorage per spec).
 * Rows = documents, Cols = questions, Cells = Map<rowId::colId, CellUIState>
 * Spreadsheet-native: every column fans out to every row concurrently.
 */
export function useArgusGrid() {
  const [rows, setRows] = useState<UploadedDoc[]>([]);
  const [cols, setCols] = useState<ColumnDef[]>([]);
  const [cells, setCells] = useState<Map<string, CellUIState>>(new Map());

  // Helper to update a single cell
  const updateCell = useCallback((rowId: string, colId: string, patch: Partial<CellUIState>) => {
    setCells((prev) => {
      const next = new Map(prev);
      const k = cellKey(rowId, colId);
      const cur = next.get(k) ?? { status: "queued" as const };
      next.set(k, { ...cur, ...patch } as CellUIState);
      return next;
    });
  }, []);



  // Simpler: expose addRows with cols param, GridWorkspace will call with latest cols
  const appendRows = useCallback(
    (docs: UploadedDoc[], currentCols: ColumnDef[]) => {
      setRows((prev) => [...prev, ...docs]);
      // fan-out
      for (const doc of docs) {
        for (const col of currentCols) {
          const k = cellKey(doc.id, col.id);
          setCells((prev) => {
            const n = new Map(prev);
            n.set(k, { status: "queued" });
            return n;
          });
          const t1 = setTimeout(() => updateCell(doc.id, col.id, { status: "retrieving" }), 260);
          const t2 = setTimeout(() => updateCell(doc.id, col.id, { status: "generating" }), 900);

          postQuery({ document_id: doc.id, question: col.question })
            .then((cell: Cell) => {
              clearTimeout(t1);
              clearTimeout(t2);
              setCells((prev) => {
                const n = new Map(prev);
                n.set(k, { status: cell.status, cell });
                return n;
              });
            })
            .catch((err: unknown) => {
              clearTimeout(t1);
              clearTimeout(t2);
              const msg = err instanceof ApiError ? err.detail : err instanceof Error ? err.message : "Query failed";
              setCells((prev) => {
                const n = new Map(prev);
                n.set(k, { status: "error", error: msg });
                return n;
              });
            });
        }
      }
    },
    [updateCell],
  );

  const addColumn = useCallback(
    (question: string, currentRows: UploadedDoc[]) => {
      const trimmed = question.trim();
      if (!trimmed) return null;
      const col: ColumnDef = { id: crypto.randomUUID(), question: trimmed };
      setCols((prev) => [...prev, col]);

      if (currentRows.length === 0) return col;

      // Fan-out: one POST /query per row, concurrent via Promise.allSettled semantics (each handles its own settle)
      for (const row of currentRows) {
        const k = cellKey(row.id, col.id);
        setCells((prev) => {
          const n = new Map(prev);
          n.set(k, { status: "queued" });
          return n;
        });

        const t1 = setTimeout(() => updateCell(row.id, col.id, { status: "retrieving" }), 240);
        const t2 = setTimeout(() => updateCell(row.id, col.id, { status: "generating" }), 820);

        postQuery({ document_id: row.id, question: trimmed })
          .then((cell: Cell) => {
            clearTimeout(t1);
            clearTimeout(t2);
            setCells((prev) => {
              const n = new Map(prev);
              n.set(k, { status: cell.status, cell });
              return n;
            });
          })
          .catch((err: unknown) => {
            clearTimeout(t1);
            clearTimeout(t2);
            const msg = err instanceof ApiError ? err.detail : err instanceof Error ? err.message : "Query failed";
            setCells((prev) => {
              const n = new Map(prev);
              n.set(k, { status: "error", error: msg });
              return n;
            });
          });
      }

      return col;
    },
    [updateCell],
  );

  const getCell = useCallback(
    (rowId: string, colId: string): CellUIState | undefined => cells.get(cellKey(rowId, colId)),
    [cells],
  );

  const removeColumn = useCallback((colId: string) => {
    setCols((prev) => prev.filter((c) => c.id !== colId));
    setCells((prev) => {
      const n = new Map(prev);
      for (const k of n.keys()) {
        if (k.endsWith(`::${colId}`)) n.delete(k);
      }
      return n;
    });
  }, []);

  const clearGrid = useCallback(() => {
    setRows([]);
    setCols([]);
    setCells(new Map());
  }, []);

  const removeRow = useCallback((rowId: string) => {
    setRows((prev) => prev.filter((r) => r.id !== rowId));
    setCells((prev) => {
      const n = new Map(prev);
      for (const k of n.keys()) {
        if (k.startsWith(`${rowId}::`)) n.delete(k);
      }
      return n;
    });
  }, []);

  return {
    rows,
    cols,
    cells,
    getCell,
    addColumn,
    appendRows,
    removeColumn,
    removeRow,
    clearGrid,
    setRows,
    setCols,
  };
}
