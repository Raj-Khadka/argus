"""Sample-only lazy BM25 self-heal verification for app/retrieval/sparse.py.

No real network calls — Qdrant scroll is mocked via
_callers fetch stub (_fetch_sample_chunks_from_qdrant). The bm25s index
itself is real, built into a temp dir (both sparse.BM25_DIR and
indexer.BM25_DIR are patched, since build_bm25_index reads its own reference).

Covers:
  1. Missing BM25 dir + sample doc  -> heal runs once, search returns hits.
  2. Missing BM25 dir + other doc   -> FileNotFoundError, fetch never called.
  3. Sidecar without sample chunks   -> heal runs, search returns sample hits.
  4. Heal fetch raises               -> original FileNotFoundError propagates.
  5. Heal fetch returns []            -> original FileNotFoundError propagates.

Run via:  .venv/bin/python -m unittest discover -s backend/tests -v
(from repo root: .venv/bin/python -m unittest discover -s backend/tests -v
 adjusted to your venv path; this repo uses backend/.venv)
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

from app.config import SAMPLE_DOCUMENT_ID
from app.models import Chunk, SectionType, StandaloneConsolidated


def _make_chunk(document_id: str, text: str, page: int = 1) -> Chunk:
    return Chunk(
        chunk_id=uuid4(),
        document_id=document_id,  # type: ignore[arg-type]
        page_number=page,
        section_type=SectionType.INCOME_STATEMENT,
        text=text,
        table_flag=False,
        standalone_consolidated=StandaloneConsolidated.CONSOLIDATED,
    )


_SAMPLE_CHUNKS = [
    ("net profit for the quarter rose to rupees five thousand crore on strong consolidated revenue", 1),
    ("total income for the most recent period includes interest earned and other income streams", 2),
]
_OTHER_DOC = str(uuid4())


class SampleHealTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.bm25_dir = Path(self._tmp.name) / "bm25"
        # Patch BOTH references: sparse reads its own, build_bm25_index reads indexer's.
        p1 = mock.patch("app.retrieval.sparse.BM25_DIR", self.bm25_dir)
        p2 = mock.patch("app.ingest.indexer.BM25_DIR", self.bm25_dir)
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        p1.start()
        p2.start()

    def tearDown(self):
        self._tmp.cleanup()

    def _sample_chunks(self):
        return [_make_chunk(SAMPLE_DOCUMENT_ID, text, page) for text, page in _SAMPLE_CHUNKS]

    def test_sample_heals_when_bm25_dir_missing(self):
        from app.retrieval import sparse

        self.assertFalse(self.bm25_dir.exists())
        with mock.patch.object(
            sparse, "_fetch_sample_chunks_from_qdrant", return_value=self._sample_chunks()
        ) as fetch:
            results = sparse.bm25_search(SAMPLE_DOCUMENT_ID, "net profit for the period", top_k=20)
        self.assertEqual(fetch.call_count, 1)
        self.assertTrue(len(results) > 0)
        for chunk, score in results:
            self.assertEqual(str(chunk.document_id), SAMPLE_DOCUMENT_ID)
            self.assertGreater(score, 0)
        # Heal persisted: second call needs no fetch.
        with mock.patch.object(
            sparse, "_fetch_sample_chunks_from_qdrant", return_value=self._sample_chunks()
        ) as fetch2:
            results2 = sparse.bm25_search(SAMPLE_DOCUMENT_ID, "total income", top_k=20)
        self.assertEqual(fetch2.call_count, 0)
        self.assertTrue(len(results2) > 0)

    def test_non_sample_still_raises_without_fetch(self):
        from app.retrieval import sparse

        with mock.patch.object(sparse, "_fetch_sample_chunks_from_qdrant") as fetch:
            with self.assertRaises(FileNotFoundError):
                sparse.bm25_search(_OTHER_DOC, "net profit", top_k=20)
        fetch.assert_not_called()

    def test_sidecar_without_sample_chunks_heals(self):
        from app.ingest.indexer import build_bm25_index
        from app.retrieval import sparse

        # Fresh instance where another doc was ingested after a redeploy.
        build_bm25_index([_make_chunk(_OTHER_DOC, "unrelated operating expenses disclosure text here", 1)])
        with mock.patch.object(
            sparse, "_fetch_sample_chunks_from_qdrant", return_value=self._sample_chunks()
        ) as fetch:
            results = sparse.bm25_search(SAMPLE_DOCUMENT_ID, "net profit", top_k=20)
        self.assertEqual(fetch.call_count, 1)
        hit_ids = {str(c.document_id) for c, _ in results}
        self.assertEqual(hit_ids, {SAMPLE_DOCUMENT_ID})

    def test_heal_fetch_error_fails_open(self):
        from app.retrieval import sparse

        with mock.patch.object(
            sparse, "_fetch_sample_chunks_from_qdrant", side_effect=RuntimeError("qdrant down")
        ):
            with self.assertRaises(FileNotFoundError):
                sparse.bm25_search(SAMPLE_DOCUMENT_ID, "net profit", top_k=20)

    def test_heal_fetch_empty_fails_open(self):
        from app.retrieval import sparse

        with mock.patch.object(sparse, "_fetch_sample_chunks_from_qdrant", return_value=[]):
            with self.assertRaises(FileNotFoundError):
                sparse.bm25_search(SAMPLE_DOCUMENT_ID, "net profit", top_k=20)


if __name__ == "__main__":
    unittest.main()
