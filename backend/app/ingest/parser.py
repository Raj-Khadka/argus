from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import pdfplumber
import pymupdf

from app.models import SectionType, StandaloneConsolidated

logger = logging.getLogger(__name__)

# ── Section detection keywords ────────────────────────────────────────────────

SECTION_KEYWORDS: dict[SectionType, list[str]] = {
    SectionType.INCOME_STATEMENT: [
        "profit and loss", "income statement", "statement of profit",
        "revenue from operations", "total income", "net profit",
        "earning per share", "eps",
    ],
    SectionType.BALANCE_SHEET: [
        "balance sheet", "statement of financial position",
        "assets and liabilities", "shareholders equity",
        "net worth", "capital adequacy",
    ],
    SectionType.CASH_FLOW: [
        "cash flow", "cash generated from", "flow of cash",
    ],
    SectionType.AUDITOR_REPORT: [
        "auditor report", "independent auditor", "auditor opinion",
        "report of the auditors", "statutory auditor",
    ],
    SectionType.MANAGEMENT_DISCUSSION: [
        "management discussion", "management discussion and analysis",
        "mda", "directors report", "board of directors",
    ],
    SectionType.NOTES: [
        "notes to accounts", "notes on financial",
        "significant notes", "schedules to accounts",
    ],
}

STANDALONE_KEYWORDS = ["standalone", "stand alone"]
CONSOLIDATED_KEYWORDS = ["consolidated", "cons."]


def _classify_section(text: str) -> SectionType:
    """Classify text into a SectionType based on keyword matching."""
    lower = text.lower()
    for section_type, keywords in SECTION_KEYWORDS.items():
        for kw in keywords:
            if kw in lower:
                return section_type
    return SectionType.OTHER


def _detect_standalone_consolidated(text: str) -> StandaloneConsolidated:
    """Detect standalone vs consolidated from section text."""
    lower = text.lower()
    for kw in CONSOLIDATED_KEYWORDS:
        if kw in lower:
            return StandaloneConsolidated.CONSOLIDATED
    for kw in STANDALONE_KEYWORDS:
        if kw in lower:
            return StandaloneConsolidated.STANDALONE
    return StandaloneConsolidated.UNSPECIFIED


def _table_to_markdown(table: list[list[str | None]]) -> str:
    """Convert a pdfplumber table (list of rows) to markdown string."""
    if not table or len(table) < 2:
        return ""

    cleaned = [[(cell or "").strip() for cell in row] for row in table]
    header = cleaned[0]
    ncols = len(header)
    separator = ["---"] * ncols

    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for row in cleaned[1:]:
        padded = row + [""] * (ncols - len(row))
        lines.append("| " + " | ".join(padded[:ncols]) + " |")

    return "\n".join(lines)


def _count_words(text: str) -> int:
    """Count words in text (simple whitespace split)."""
    return len(text.split())


@dataclass
class PageContent:
    page_number: int
    text: str
    tables_markdown: list[str] = field(default_factory=list)
    section_type: SectionType = SectionType.OTHER
    standalone_consolidated: StandaloneConsolidated = StandaloneConsolidated.UNSPECIFIED
    word_count: int = 0


def _extract_tables_pdfplumber(pdf_path: str, page_idx: int) -> list[str]:
    """Extract tables from a page using pdfplumber, return as markdown list."""
    tables_md = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[page_idx]
            raw_tables = page.extract_tables()
            for table in raw_tables:
                md = _table_to_markdown(table)
                if md:
                    tables_md.append(md)
    except Exception as e:
        logger.warning("pdfplumber table extraction failed on page %d: %s", page_idx + 1, e)
    return tables_md


def _extract_page_pymupdf(doc: pymupdf.Document, page_idx: int) -> tuple[str, str]:
    """Extract text from a page using PyMuPDF.

    Returns (plain_text, detected_section_header).
    The section header is the first large-font text found on the page.
    """
    page = doc[page_idx]
    plain_text = page.get_text("text")

    # Detect section heading from font sizes
    section_header = ""
    try:
        text_dict = page.get_text("dict")
        max_font_size = 0
        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    font_size = span.get("size", 0)
                    if font_size > max_font_size and font_size >= 12:
                        max_font_size = font_size
                        section_header = span.get("text", "").strip()
    except Exception:
        pass

    return plain_text, section_header


def parse_pdf(pdf_path: str) -> list[PageContent]:
    """Parse a PDF with PyMuPDF + pdfplumber, returning per-page content.

    Falls back to basic text extraction if layout parsing fails on a page.
    """
    results: list[PageContent] = []

    try:
        doc = pymupdf.open(pdf_path)
    except Exception as e:
        logger.error("Failed to open PDF %s: %s", pdf_path, e)
        raise

    total_pages = len(doc)

    for page_idx in range(total_pages):
        page_num = page_idx + 1

        try:
            # PyMuPDF: text + section heading detection
            plain_text, section_header = _extract_page_pymupdf(doc, page_idx)

            # pdfplumber: table extraction
            tables_md = _extract_tables_pdfplumber(pdf_path, page_idx)

            # Combine: text + table markdown blocks
            full_text = plain_text.strip()

            # Classify section from the header or from the page text
            section_text = section_header if section_header else full_text[:500]
            section_type = _classify_section(section_text)
            standalone = _detect_standalone_consolidated(section_text)

            word_count = _count_words(full_text) + sum(
                _count_words(t) for t in tables_md
            )

            results.append(PageContent(
                page_number=page_num,
                text=full_text,
                tables_markdown=tables_md,
                section_type=section_type,
                standalone_consolidated=standalone,
                word_count=word_count,
            ))

        except Exception as e:
            # FR-11: per-page fallback
            logger.warning(
                "Layout parsing failed on page %d, falling back to basic text: %s",
                page_num, e,
            )
            try:
                page = doc[page_idx]
                fallback_text = page.get_text("text")
                word_count = _count_words(fallback_text)
                results.append(PageContent(
                    page_number=page_num,
                    text=fallback_text.strip(),
                    tables_markdown=[],
                    section_type=SectionType.OTHER,
                    standalone_consolidated=StandaloneConsolidated.UNSPECIFIED,
                    word_count=word_count,
                ))
            except Exception as e2:
                logger.error(
                    "Fallback extraction also failed on page %d: %s", page_num, e2
                )
                results.append(PageContent(
                    page_number=page_num,
                    text="",
                    tables_markdown=[],
                    section_type=SectionType.OTHER,
                    standalone_consolidated=StandaloneConsolidated.UNSPECIFIED,
                    word_count=0,
                ))

    doc.close()
    return results
