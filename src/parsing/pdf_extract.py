"""
Raw extraction layer: text-based PDFs.

Scanned/image PDFs are out of scope for v1, this only handles PDFs whose
statement pages have real, selectable text and ruled or whitespace-aligned
tables. Two upload patterns have to work: one PDF with Balance Sheet, P&L,
and Cash Flow in sequence (e.g. a full audited financials pack), and the
statements split across separate PDFs uploaded together. Both end up in the
same place, one RawSheet per statement type, merged across however many
pages and files contributed rows to it.

The three statement types are found by scanning each page's text for a
header line ("Balance Sheet", "Statement of Profit and Loss", "Cash Flow
Statement", optionally prefixed "Consolidated"/"Standalone"/"Provisional").
A statement's pages run from its header page up to (but not including)
whichever comes first: the next statement's header, a "Notes to/forming
part of the financial statements" section header, or the end of the file.
That last boundary is what keeps a long notes/schedules section (out of
scope, see CLAUDE.md) from being vacuumed into the last statement found,
and what makes signed audit reports with several pages of front matter work
without assuming statements start on page 1: pages before the first header
in a file are never in anyone's range, so they're skipped by construction.

Once a page range is settled, this module extracts each page's table with
pdfplumber and hands the resulting grid to grid_extract.py, the same
row-classification and note-column logic raw_extract.py uses for Excel/CSV.
That call is where numeric parsing and the (label, values) row shape come
from; this module's only job is deciding which pages belong to which
statement and turning them into a grid.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import pandas as pd
import pdfplumber

from .grid_extract import RawSheet, extract_sheet_with_note_detection

# Human-readable sheet names for the three statement types this module
# understands. Suffixed "(PDF)" so a PDF-derived sheet can never collide
# with an Excel/CSV sheet of the same underlying statement uploaded
# alongside it (extract_uploaded_files in src/api/main.py rejects duplicate
# sheet names across files).
STATEMENT_LABELS = {
    "balance_sheet": "Balance Sheet (PDF)",
    "profit_and_loss": "Statement of Profit and Loss (PDF)",
    "cash_flow": "Cash Flow Statement (PDF)",
}

# Real statement titles often stack more than one qualifier before the
# noun ("Provisional Consolidated Balance Sheet"), not just one, so this
# repeats the single-word alternation rather than matching it once.
_PREFIX = r"(?:(?:consolidated|standalone|provisional)\s+){1,3}"
# Strips a leading enumeration like "1." or "II)" some audit packs put in
# front of section headings, before the header regexes below get a look.
_ENUMERATION_PREFIX = re.compile(r"^[ivxlcIVXLC0-9]{1,4}[.\)]\s+")

_HEADER_PATTERNS = {
    "balance_sheet": re.compile(rf"^(?:{_PREFIX})?balance\s*sheet\b", re.IGNORECASE),
    "profit_and_loss": re.compile(
        rf"^(?:{_PREFIX})?(?:statement\s+of\s+)?profit\s*(?:and|&)\s*loss"
        rf"(?:\s+(?:account|statement))?\b",
        re.IGNORECASE,
    ),
    "cash_flow": re.compile(
        rf"^(?:{_PREFIX})?(?:statement\s+of\s+)?cash\s*flow(?:s)?(?:\s+statement)?\b",
        re.IGNORECASE,
    ),
}

# Marks the start of a notes/schedules section, out of scope (see
# CLAUDE.md). Treated as a boundary that ends whatever statement's range is
# open, not as a statement of its own, so a trailing notes section doesn't
# get vacuumed into the last statement found in a file.
_NOTES_SECTION_PATTERN = re.compile(
    r"^notes?\s+(?:to|forming\s+part\s+of)\b", re.IGNORECASE
)

# What follows a matched header phrase must be nothing, or a subtitle that
# looks like this grammar: an "as at"/"as on"/"for the year ended" lead-in,
# a date, and an optional parenthesized qualifier list drawn from a small
# known vocabulary ("(Provisional, Consolidated, Unaudited)"). A plain
# length cap was tried first and rejected: it either let prose through or
# rejected genuine long-but-legitimate subtitles like the qualifier example
# above. Matching the actual subtitle grammar instead means it doesn't
# matter how long the qualifier list gets, as long as it's actually a date
# and known words, not prose. This is what rejects auditor's-report
# boilerplate that happens to line-wrap starting with the same words as a
# statement title (e.g. "...the cash flow statement for the year then
# ended, and notes to..." matches "cash flow statement" at the start, but
# "then ended, and notes to..." isn't a date and fails the subtitle match).
_DATE_TAIL = (
    r"(?:\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+|[A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?)"
    r"\s*,?\s*\d{4}"
)
_QUALIFIER_WORD = r"(?:Provisional|Consolidated|Standalone|Unaudited|Audited|Draft|Reviewed|Restated)"
_QUALIFIER_GROUP = rf"\(\s*{_QUALIFIER_WORD}(?:\s*,\s*{_QUALIFIER_WORD})*\s*\)"
_SUBTITLE_PATTERN = re.compile(
    rf"(?:as\s+(?:at|on)|for\s+the\s+(?:year|period)(?:\s+then)?\s+ended)\s+{_DATE_TAIL}"
    rf"(?:\s*{_QUALIFIER_GROUP})?",
    re.IGNORECASE,
)


def _normalize_line(text: str) -> str:
    return " ".join(text.strip().split())


def _classify_line(text: str) -> Optional[str]:
    """Return a statement-type key, "notes_boundary", or None for one line of page text."""
    normalized = _normalize_line(text)
    if not normalized:
        return None
    normalized = _ENUMERATION_PREFIX.sub("", normalized)

    if _NOTES_SECTION_PATTERN.match(normalized):
        return "notes_boundary"

    for statement_type, pattern in _HEADER_PATTERNS.items():
        match = pattern.match(normalized)
        if not match:
            continue
        remainder = normalized[match.end():].strip()
        if remainder and not _SUBTITLE_PATTERN.fullmatch(remainder):
            continue
        return statement_type

    return None


@dataclass
class _Boundary:
    file_index: int
    page_index: int  # 0-based within the file
    kind: Optional[str]  # statement type, or None for a notes-section boundary


def _find_boundaries(pdf: "pdfplumber.PDF", file_index: int) -> list[_Boundary]:
    boundaries = []
    for page_index, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        for line in text.split("\n"):
            classification = _classify_line(line)
            if classification == "notes_boundary":
                boundaries.append(_Boundary(file_index, page_index, None))
                break
            if classification is not None:
                boundaries.append(_Boundary(file_index, page_index, classification))
                break
    return boundaries


def _extract_page_table(page: "pdfplumber.page.Page") -> Optional[list[list]]:
    """Best-effort table extraction for one page: ruled lines first, then
    whitespace/text alignment for statements with no visible borders.
    Returns None if neither strategy finds a table, the page is then
    flagged for manual review rather than guessed at.
    """
    table = page.extract_table()
    if table:
        return table

    table = page.extract_table(table_settings={
        "vertical_strategy": "text",
        "horizontal_strategy": "text",
    })
    if table:
        return table

    return None


@dataclass
class PdfExtractionResult:
    """Mirrors extract_raw()'s dict[str, RawSheet] shape, plus what a plain
    file-format dispatch doesn't need to report: statement types that were
    never found in any uploaded file, and pages that were in a statement's
    range but couldn't be turned into rows.
    """
    sheets: dict[str, RawSheet] = field(default_factory=dict)
    statement_not_found: list[str] = field(default_factory=list)
    unresolved_pages: list[dict] = field(default_factory=list)


def extract_pdfs(paths: list[Union[str, Path]]) -> PdfExtractionResult:
    """Top-level entry point. Scans one or more PDF files for Balance Sheet,
    P&L, and Cash Flow pages and returns one merged RawSheet per statement
    type found, in the same shape extract_raw() produces for Excel/CSV.
    """
    paths = [Path(p) for p in paths]
    rows_by_statement: dict[str, list[list]] = {key: [] for key in STATEMENT_LABELS}
    unresolved_pages: list[dict] = []
    # Tracks which (file, page) pairs actually contributed rows to each
    # statement type, so a statement whose table extracted but produced no
    # usable line items (see below) can be flagged with real page numbers
    # rather than a vague "somewhere in this file".
    contributing_pages: dict[str, list[dict]] = {key: [] for key in STATEMENT_LABELS}

    for file_index, path in enumerate(paths):
        with pdfplumber.open(path) as pdf:
            boundaries = _find_boundaries(pdf, file_index)
            if not boundaries:
                continue

            for i, boundary in enumerate(boundaries):
                if boundary.kind is None:
                    continue  # a notes-section boundary only closes the previous range
                range_start = boundary.page_index
                range_end = (
                    boundaries[i + 1].page_index - 1
                    if i + 1 < len(boundaries)
                    else len(pdf.pages) - 1
                )

                for page_index in range(range_start, range_end + 1):
                    page = pdf.pages[page_index]
                    table = _extract_page_table(page)
                    if table is None:
                        unresolved_pages.append({
                            "file": path.name,
                            "page": page_index + 1,
                            "statement_type": boundary.kind,
                            "reason": (
                                "No table structure could be detected on this page "
                                "(neither ruled lines nor whitespace-aligned columns). "
                                "Data on this page was not extracted, check it manually."
                            ),
                        })
                        continue
                    rows_by_statement[boundary.kind].extend(table)
                    contributing_pages[boundary.kind].append({"file": path.name, "page": page_index + 1})

    sheets: dict[str, RawSheet] = {}
    statement_not_found: list[str] = []
    for statement_type, label in STATEMENT_LABELS.items():
        rows = rows_by_statement[statement_type]
        if not rows:
            statement_not_found.append(statement_type)
            continue

        df = pd.DataFrame(rows, dtype=object)
        sheet = extract_sheet_with_note_detection(df, label)
        sheets[label] = sheet

        if not sheet.line_items:
            # A table was found (rows is non-empty) but not one row could be
            # split into a label plus values, e.g. the PDF has no per-row
            # ruling lines and several line items' figures collapsed into a
            # single multi-line cell alongside the label. Flag it the same
            # way a missing table structure is flagged, rather than
            # reporting a clean-looking but empty statement.
            for page in contributing_pages[statement_type]:
                unresolved_pages.append({
                    "file": page["file"],
                    "page": page["page"],
                    "statement_type": statement_type,
                    "reason": (
                        "A table was detected but no row could be split into a label "
                        "and one or more values, likely because this statement has no "
                        "per-row ruling lines and multiple line items' figures collapsed "
                        "into shared cells. Check this statement manually."
                    ),
                })

    return PdfExtractionResult(
        sheets=sheets,
        statement_not_found=statement_not_found,
        unresolved_pages=unresolved_pages,
    )
