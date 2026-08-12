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

Real audited statements frequently have no per-row ruling lines at all
(confirmed against an actual Nandan target's financials, not a hypothetical
edge case): pdfplumber's line-based table detection then either finds
nothing, or worse, finds a degenerate table that merges several line
items' figures into one shared multi-line cell. Three extraction
strategies are tried per page: ruled-line table detection, whitespace-
aligned table detection, and coordinate-based word clustering, which
rebuilds the grid from each word's (x, y) position rather than relying on
pdfplumber's own table-structure inference. All three are scored by
actually running their output through
grid_extract.extract_sheet_with_note_detection and counting how many real
values survived, rather than just checking a strategy returned something
non-empty: a "found" table can still be structurally useless (values
collapsed into one shared cell), or worse, quietly plausible but wrong
(observed on a real page: whitespace-aligned detection produced a clean-
looking row shape while actually capturing a note-reference number as if
it were the line item's value). See _extract_page_rows for exactly how
that scoring and the margin required to prefer one strategy over another
work. Only if every strategy scores zero does the page get flagged under
pdf_unresolved_pages, the same safety net as before, just with two more
attempts ahead of it.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import pandas as pd
import pdfplumber

from .currency import parse_currency_declaration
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
# An ordinal suffix, optionally with punctuation wedged in front of it.
# Real statements write "31'st March 2026" (seen on an actual provisional
# balance sheet), and a stray apostrophe should not decide whether a
# statement is found at all.
_ORDINAL_SUFFIX = r"(?:\s*['‘’`]?\s*(?:st|nd|rd|th))?"
# Day and month may be separated by space, hyphen, slash or dot, since
# "31-Mar-2025" and "31 March 2025" are both ordinary on Indian statements.
_DATE_TAIL = (
    rf"(?:\d{{1,2}}{_ORDINAL_SUFFIX}[\s/.-]+[A-Za-z]+|[A-Za-z]+[\s/.-]+\d{{1,2}}{_ORDINAL_SUFFIX})"
    r"[\s,/.-]*\d{4}"
)
# Statements covering a span write it as a range rather than a closing
# date: "for the period 1st April 2025 to 31st March 2026".
_RANGE_SEPARATOR = r"(?:to|through|till|until|[-–—])"
_DATE_OR_RANGE = rf"{_DATE_TAIL}(?:\s*{_RANGE_SEPARATOR}\s*{_DATE_TAIL})?"
# "ended" is optional because a range subtitle does not use it. Dropping it
# does not loosen the guard below: whichever lead-in matches, a real date
# still has to follow, which is what rejects prose.
_SUBTITLE_LEAD_IN = r"(?:as\s+(?:at|on)|for\s+the\s+(?:year|period)(?:\s+then)?(?:\s+ended)?)"
_QUALIFIER_WORD = r"(?:Provisional|Consolidated|Standalone|Unaudited|Audited|Draft|Reviewed|Restated)"
_QUALIFIER_GROUP = rf"\(\s*{_QUALIFIER_WORD}(?:\s*,\s*{_QUALIFIER_WORD})*\s*\)"
_SUBTITLE_PATTERN = re.compile(
    rf"{_SUBTITLE_LEAD_IN}\s+{_DATE_OR_RANGE}(?:\s*{_QUALIFIER_GROUP})?",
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


# --- Coordinate-based fallback for tables with no per-row ruling lines ----
#
# Gap (points) below which two adjacent words are glued into one token with
# no separator. pdfplumber occasionally splits a single number into two
# word objects at a font/kerning boundary (e.g. "1" and ".00", touching or
# ~0pt apart); rejoining them without a space is what keeps them parseable
# as one number instead of two.
_TOKEN_GLUE_GAP = 1.0
# Gap (points) above which two words belong to different table cells
# rather than being two words of the same label or two fragments of one
# number, used for a first, purely local pass that joins each row's words
# into segments before any cross-row column logic runs. Calibrated against
# two real documents: normal within-label word spacing measured 2-3pt on
# both; the tightest real column gap measured was 12pt (a long number
# crowding a narrow, but real, gutter on one row of one fixture), and a
# real audited statement with generous spacing measured 60pt+. 6pt sits
# comfortably below the tightest real column gap seen and comfortably
# above the widest intra-label gap seen. A wider threshold (15pt) was
# tried first and rejected: it let that 12pt column gap through, silently
# merging two fiscal years' values into one cell.
_COLUMN_SPLIT_GAP = 6.0
# y-coordinate (points) tolerance for treating two words as being on the
# same visual row, allowing for the small sub-point variation between
# words actually rendered on one line.
_ROW_Y_TOLERANCE = 3.0


def _cluster_1d(values: list[float], tolerance: float) -> list[list[float]]:
    """Max-spread-bounded clustering: a value joins the current cluster
    only if doing so keeps the cluster's full width (max - min) within
    tolerance; otherwise it starts a new one.

    Deliberately not single-linkage (chain to the nearest neighbor only):
    that lets a cluster drift arbitrarily far by accumulating a run of
    merely-close consecutive points, none more than `tolerance` from the
    last, but the first and last far more than `tolerance` apart. Bounding
    the whole cluster's width keeps every member within tolerance of every
    other member, not just its immediate neighbor.
    """
    if not values:
        return []
    ordered = sorted(values)
    clusters = [[ordered[0]]]
    for v in ordered[1:]:
        if v - clusters[-1][0] <= tolerance:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return clusters


def _group_words_into_rows(words: list[dict]) -> list[list[dict]]:
    """Cluster words into visual rows by y-coordinate (top)."""
    ordered = sorted(words, key=lambda w: w["top"])
    rows: list[list[dict]] = []
    for w in ordered:
        if rows and w["top"] - rows[-1][-1]["top"] <= _ROW_Y_TOLERANCE:
            rows[-1].append(w)
        else:
            rows.append([w])
    return rows


@dataclass
class _Segment:
    text: str
    x0: float
    x1: float


def _split_row_into_segments(row_words: list[dict]) -> list[_Segment]:
    """Split one row's words into segments (candidate grid cells) by
    horizontal gap: a gap under _TOKEN_GLUE_GAP glues two word-fragments of
    the same number with no separator, a gap under _COLUMN_SPLIT_GAP keeps
    two words of the same label together (joined with a space), anything
    wider starts a new segment.
    """
    ordered = sorted(row_words, key=lambda w: w["x0"])
    segments: list[_Segment] = []
    for w in ordered:
        if segments:
            gap = w["x0"] - segments[-1].x1
            if gap <= _COLUMN_SPLIT_GAP:
                sep = "" if gap <= _TOKEN_GLUE_GAP else " "
                segments[-1].text += sep + w["text"]
                segments[-1].x1 = w["x1"]
                continue
        segments.append(_Segment(text=w["text"], x0=w["x0"], x1=w["x1"]))
    return segments


# Tolerance for recognizing that two *segments* (not raw words) from
# different rows start or end the same column. A genuine column's edge
# repeats near-identically row to row (measured: sub-point variation), and
# a segment is already a whole label or a whole number rather than one
# short word, so there's far less room left for two different segments to
# land this close by pure chance the way individual label words did (see
# the module docstring and _extract_page_rows for that failure mode, which
# splitting into segments before this step is what avoids).
_SEGMENT_ANCHOR_TOLERANCE = 3.0
# A candidate cluster only becomes a recognized column boundary if it
# recurs across at least this fraction of the page's rows. A genuine
# column (Particulars, Notes, each fiscal year) appears in nearly every
# row.
_MIN_COLUMN_ANCHOR_FRACTION = 0.5
# A column can genuinely exist and still fall below that fraction. The
# canonical case is a Schedule III "Notes" column, which carries a
# reference only on real line items and is blank on every subtotal, total
# and section-header row: on a P&L, which is mostly totals, notes can
# appear on well under half the rows while still being a real column.
# Relaxing the fraction for every page would manufacture columns out of
# coincidental alignment, so this looser value is only ever used on a
# second pass, and only when the first pass produced a provable collision.
# See _extract_rows_by_coordinates.
_SPARSE_COLUMN_ANCHOR_FRACTION = 0.25


def _discover_anchors_from_positions(per_row_positions: list[list[float]], min_rows: int) -> list[float]:
    """Cluster one edge's positions (all segment starts, or all segment
    ends) across every row and keep only clusters that recur on at least
    min_rows distinct rows.
    """
    all_positions = sorted(x for positions in per_row_positions for x in positions)
    raw_clusters = _cluster_1d(all_positions, _SEGMENT_ANCHOR_TOLERANCE)

    anchors = []
    for cluster in raw_clusters:
        low, high = min(cluster), max(cluster)
        rows_hit = sum(1 for positions in per_row_positions if any(low <= x <= high for x in positions))
        if rows_hit >= min_rows:
            anchors.append(sum(cluster) / len(cluster))
    return anchors


def _discover_column_anchors(
    row_segments: list[list[_Segment]],
    min_fraction: float = _MIN_COLUMN_ANCHOR_FRACTION,
) -> list[float]:
    """Find x-positions that recur across enough distinct rows to be a
    real column boundary, using each row's already-locally-joined segments
    (see _split_row_into_segments) rather than individual words.

    Both the start (x0) and end (x1) of each segment are searched
    separately, then merged: a label column is reliably left-aligned (same
    x0 every row), but a real accounting statement's numeric columns are
    frequently right-aligned instead (confirmed on an actual Nandan
    target's financials), where a 3-digit and a 7-digit figure share the
    same x1 but start at very different x0. Using only x0 would miss those
    columns' anchor entirely.

    The recurrence fraction is measured against rows with 2+ segments
    only, not every visual row on the page. A real page mixes table rows
    with title/subtitle/CIN-line/header text that happens to land in the
    same y-clustering pass but can only ever contribute one segment each
    (there's nothing to split), so counting them in the denominator
    understates how often a real column actually recurs across the rows
    that could show it at all: measured on a real fixture, a genuine note
    column hit 22 of 24 multi-segment rows (92%) but only 22 of 48 total
    visual rows (46%), enough to wrongly fail a threshold measured against
    every row on the page.
    """
    data_rows = [segments for segments in row_segments if len(segments) >= 2]
    min_rows = max(2, round(min_fraction * len(data_rows)))
    left = _discover_anchors_from_positions(
        [sorted(seg.x0 for seg in segments) for segments in data_rows], min_rows
    )
    right = _discover_anchors_from_positions(
        [sorted(seg.x1 for seg in segments) for segments in data_rows], min_rows
    )

    merged = sorted(left + right)
    anchors: list[float] = []
    for x in merged:
        if anchors and x - anchors[-1] <= _SEGMENT_ANCHOR_TOLERANCE:
            anchors[-1] = (anchors[-1] + x) / 2  # same column found from both edges, collapse to one
        else:
            anchors.append(x)
    return anchors


def _nearest_anchor_index(seg: _Segment, anchors: list[float]) -> int:
    """Index of the column anchor closest to either edge of the segment."""
    return min(
        range(len(anchors)),
        key=lambda i: min(abs(anchors[i] - seg.x0), abs(anchors[i] - seg.x1)),
    )


def _count_anchor_collisions(row_segments: list[list[_Segment]], anchors: list[float]) -> int:
    """How many segments would lose their cell to an earlier segment in the
    same row under this anchor set.

    A collision is never a benign tie-break. Two segments in one row are two
    distinct cells by construction (_split_row_into_segments only breaks on
    a real gap), so if both resolve to one anchor, the anchor set is missing
    a column that the page actually has, and assigning under it would
    discard a real figure. Counting collisions is therefore the signal used
    to decide whether the discovered columns describe the page at all,
    rather than something to silently absorb.
    """
    dropped = 0
    for segments in row_segments:
        occupied: set[int] = set()
        for seg in segments:
            idx = _nearest_anchor_index(seg, anchors)
            if idx in occupied:
                dropped += 1
            else:
                occupied.add(idx)
    return dropped


def _assign_segments_to_columns(segments: list[_Segment], anchors: list[float]) -> list[Optional[str]]:
    """Bucket one row's segments by whichever column anchor is closest to
    either edge of the segment, so a row missing one cell (e.g. a "Total"
    line with no note number) still lines its other values up under the
    right column instead of shifting them left.

    Callers must clear collisions with _count_anchor_collisions before
    relying on this: a segment whose nearest anchor is already taken is
    dropped here, which is only safe once the anchor set is known to give
    every segment its own column.
    """
    cells: list[Optional[str]] = [None] * len(anchors)
    for seg in segments:
        col_idx = _nearest_anchor_index(seg, anchors)
        if cells[col_idx] is None:
            cells[col_idx] = seg.text
    return cells


def _extract_rows_by_coordinates(page: "pdfplumber.page.Page") -> Optional[list[list]]:
    """Rebuild a grid from word coordinates for a statement table with no
    per-row ruling lines, instead of relying on pdfplumber's own
    line/whitespace table-structure inference.

    Real Schedule III-style statements without ruling lines still place
    each column (Particulars, Notes, each fiscal year's values) at a
    consistent position row after row, even though nothing is drawn to
    mark the boundary. This clusters words into rows by y-position, joins
    each row's words into segments by local gap (a multi-word label
    becomes one segment, not several), discovers the page's recurring
    column positions from those segments, then buckets each row's segments
    by the nearest one, so a row missing one cell still lines its other
    values up under the right column instead of shifting them left.

    Returns None if fewer than two column positions were found at all
    (a single column can't hold both a label and a value), the same
    "nothing usable" signal _extract_page_rows treats as this strategy
    failing outright. It also returns None when no anchor set can seat
    every segment in its own column, rather than emitting a grid with
    figures quietly missing from it: see the collision recovery below.
    """
    words = page.extract_words()
    if not words:
        return None

    rows = _group_words_into_rows(words)
    row_segments = [_split_row_into_segments(row) for row in rows]

    anchors = _discover_column_anchors(row_segments)
    if len(anchors) < 2:
        return None

    # A collision means two of a row's cells resolved to one column, so the
    # page has a column the normal recurrence fraction was too strict to
    # find. The observed case is a Notes column on a P&L: notes sit on only
    # the real line items, not the subtotals, so the column can appear on
    # ~38% of rows, miss the 50% cut, and then have its note references
    # bucket into the adjacent fiscal-year column. Because notes are to the
    # left of the figures, the note reference claims the cell first and the
    # actual year's figure is the one dropped, turning e.g. revenue into the
    # integer 19. That reads as a valid number all the way to the ratio
    # panel, so it has to be caught structurally here rather than by a
    # plausibility check downstream.
    #
    # Retry once at the sparse fraction, and only accept the relaxed set if
    # it genuinely resolves the contention. Relaxing on evidence of a
    # specific collision keeps this from inventing columns on pages that
    # never had a problem.
    if _count_anchor_collisions(row_segments, anchors):
        relaxed = _discover_column_anchors(row_segments, _SPARSE_COLUMN_ANCHOR_FRACTION)
        if len(relaxed) > len(anchors) and not _count_anchor_collisions(row_segments, relaxed):
            anchors = relaxed
        else:
            # No column layout explains this page without losing a figure.
            # Fail the strategy so a different one is scored, or the page is
            # reported under needs_review, consistent with the rest of this
            # module preferring an explicit flag over a confident guess.
            return None

    return [_assign_segments_to_columns(segments, anchors) for segments in row_segments]


# A later strategy must score at least this many times higher than the
# current best to replace it (see the margin explanation in
# _extract_page_rows's docstring). 1.2 was picked by checking it against
# every margin observed so far: it rejects a one-value accidental edge
# (21 vs 20, a 1.05x margin) while still accepting every real rescue (a
# ruled-line strategy that found ~0 usable values losing to one that found
# dozens, margins of 2x or more in every such case measured).
_SCORE_MARGIN = 1.2


def _extract_page_rows(page: "pdfplumber.page.Page", label: str) -> tuple[Optional[list[list]], str]:
    """Try three strategies for getting usable (label, values) rows from one
    page (ruled-line table, whitespace-aligned table, coordinate-based
    word clustering) and keep whichever recovers the most real data.

    All three are tried and scored rather than stopping at the first one
    that produces *something*, because "produced at least one row" isn't
    enough of a bar: on a real unruled statement, whitespace-aligned table
    detection reliably finds rows shaped like (label, values), but was
    observed (against an actual Nandan target's financials used for local
    validation only) silently capturing just the tiny note-reference number
    as if it were the line item's value and truncating multi-word labels
    ("Reserves and su" / "rplus" landing in different cells), while
    coordinate-based clustering on the same page recovered the full label
    and every value column. A candidate is scored by the total count of
    values across all its line items, a direct measure of how much of the
    real grid survived.

    A later candidate only replaces the current best if it scores at least
    _SCORE_MARGIN times higher, not merely higher: a raw ">" comparison was
    tried first and rejected, because whitespace-aligned table detection
    can misparse one stray subtitle line (e.g. "for the year ended 31
    March 2024") into an extra bogus one-value "row", and that single
    accidental value was enough to edge out a ruled-line or coordinate-
    based result that was otherwise strictly better (fully correct labels,
    same real values) on a page where ruled lines worked fine and
    shouldn't have been overridden at all. Requiring a real margin means
    only a substantially more complete result (recovering whole missing
    columns, the kind of gap this fallback chain exists for) can override
    an earlier strategy, not one incidental extra value.
    """
    candidates = [
        ("ruled_lines", page.extract_table),
        ("whitespace_aligned", lambda: page.extract_table(table_settings={
            "vertical_strategy": "text",
            "horizontal_strategy": "text",
        })),
        ("coordinate_clustering", lambda: _extract_rows_by_coordinates(page)),
    ]
    best_rows, best_strategy, best_score = None, "none", 0
    for strategy_name, extractor in candidates:
        rows = extractor()
        if not rows:
            continue
        df = pd.DataFrame(rows, dtype=object)
        sheet = extract_sheet_with_note_detection(df, label)
        score = sum(len(item.values) for item in sheet.line_items)
        if score > best_score * _SCORE_MARGIN:
            best_rows, best_strategy, best_score = rows, strategy_name, score
    return best_rows, best_strategy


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
    scanned_files: list[dict] = field(default_factory=list)
    currency_declarations: list[dict] = field(default_factory=list)


# Below this many extractable characters across the whole document, a PDF
# is treated as having no text layer. Not zero, because a scan often still
# carries a few stray characters from a digital stamp, a page number or a
# signature overlay, and a file that yields three characters across twelve
# pages is a scan by any useful definition.
_SCANNED_TEXT_CHAR_THRESHOLD = 40


def _describe_if_scanned(pdf: "pdfplumber.PDF", path: Path) -> Optional[dict]:
    """Report a PDF that carries no usable text layer, or None if it does.

    Distinguishing this from "statements not found" matters to whoever
    reads the result. Both look identical in the output otherwise, but one
    is a parsing gap worth investigating and the other is a file that
    cannot be parsed by any amount of pattern work, because the page is a
    picture of a statement rather than a statement.
    """
    total_chars = sum(len((page.extract_text() or "").strip()) for page in pdf.pages)
    if total_chars > _SCANNED_TEXT_CHAR_THRESHOLD:
        return None
    return {
        "file": path.name,
        "pages": len(pdf.pages),
        "extractable_characters": total_chars,
        "reason": (
            "This PDF has pages but effectively no selectable text, so it is a scan "
            "rather than a text based PDF. Nothing can be read from it without OCR, "
            "which this version does not do. Re-export the statements as a text PDF "
            "if the source allows, or enter these figures manually."
        ),
    }


def extract_pdfs(paths: list[Union[str, Path]]) -> PdfExtractionResult:
    """Top-level entry point. Scans one or more PDF files for Balance Sheet,
    P&L, and Cash Flow pages and returns one merged RawSheet per statement
    type found, in the same shape extract_raw() produces for Excel/CSV.
    """
    paths = [Path(p) for p in paths]
    rows_by_statement: dict[str, list[list]] = {key: [] for key in STATEMENT_LABELS}
    unresolved_pages: list[dict] = []
    scanned_files: list[dict] = []
    currency_declarations: list[dict] = []
    # Tracks which (file, page) pairs actually contributed rows to each
    # statement type, so a statement whose table extracted but produced no
    # usable line items (see below) can be flagged with real page numbers
    # rather than a vague "somewhere in this file".
    contributing_pages: dict[str, list[dict]] = {key: [] for key in STATEMENT_LABELS}

    for file_index, path in enumerate(paths):
        with pdfplumber.open(path) as pdf:
            # A scanned PDF has pages but no text layer, so every later step
            # finds nothing and the file drops out of the result without
            # explanation. Reported explicitly instead: "no statements
            # found" invites the analyst to hunt for a parsing bug, when the
            # honest answer is that there is no text here to parse and the
            # file needs OCR, which is out of scope for v1 (see CLAUDE.md).
            scanned = _describe_if_scanned(pdf, path)
            if scanned is not None:
                scanned_files.append(scanned)
                continue

            for page_number, page in enumerate(pdf.pages, start=1):
                unit = parse_currency_declaration(page.extract_text() or "")
                if unit is not None:
                    currency_declarations.append({
                        "file": path.name,
                        "page": page_number,
                        "unit": unit,
                    })
                    break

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
                    label = STATEMENT_LABELS[boundary.kind]
                    rows, _strategy = _extract_page_rows(page, label)
                    if rows is None:
                        unresolved_pages.append({
                            "file": path.name,
                            "page": page_index + 1,
                            "statement_type": boundary.kind,
                            "reason": (
                                "No usable rows could be extracted from this page: "
                                "ruled-line table detection, whitespace-aligned table "
                                "detection, and coordinate-based word clustering all "
                                "failed to produce a table with at least one row split "
                                "into a label and one or more values. Check this page "
                                "manually."
                            ),
                        })
                        continue
                    rows_by_statement[boundary.kind].extend(rows)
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
        scanned_files=scanned_files,
        currency_declarations=currency_declarations,
    )
