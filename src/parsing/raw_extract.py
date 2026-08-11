"""
Raw extraction layer.

Reads an Excel or CSV file and pulls out (label, values) pairs, one per row
that looks like a financial statement line item. This layer does no semantic
interpretation: no mapping to schema fields, no assigning value columns to
fiscal years. It only answers "what text labels and numbers are on this
sheet, structurally." Normalization against the schema is a later layer that
consumes this output.

Design principle: uploaded statements are messy (Indian numbering with commas,
parenthesized negatives, note-number columns, blank/dash placeholders, stray
header and section rows). This layer's job is to be a permissive, honest
grid reader: extract what looks like a line item, and put everything else
in skipped_rows for manual review rather than guessing.

Note/schedule columns get the same treatment. A column whose header says
"Note", "Note No.", "Sch." etc. is excluded from value extraction outright,
since those numbers are references, not financial values. A column that
looks like a note column structurally (small integers, no comma grouping,
no decimals) but has no matching header is NOT auto-excluded, since that's
a guess rather than a read. It's surfaced on the sheet as a flagged column
for a human to confirm.
"""

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import pandas as pd


_BLANK_TOKENS = {"", "-", "--", "—", "–", "na", "n.a.", "n/a", "nil", "nan"}

# Column headers that mark a note/schedule reference column, matched by
# prefix after normalization (so "Note No.", "Note Ref", "Notes" and
# "Sch.", "Schedule" all match).
NOTE_HEADER_PREFIXES = ("note", "sch")

# A column is flagged as a structural note-column candidate when at least
# this fraction of its non-blank values look like note references.
NOTE_STRUCTURAL_RATIO = 0.7
# Structural detection needs a minimum sample size, otherwise a 2-row sheet
# with one small number in column 2 would trip the ratio check by accident.
NOTE_STRUCTURAL_MIN_SAMPLES = 3
# Note references are small reference numbers, not financial values.
NOTE_STRUCTURAL_MAX_VALUE = 100


def _is_blank(cell) -> bool:
    if cell is None:
        return True
    if isinstance(cell, float) and math.isnan(cell):
        return True
    if isinstance(cell, str) and cell.strip() == "":
        return True
    return False


def _parse_number(cell) -> Optional[float]:
    """Parse a single cell into a float, or None if it isn't a usable number.

    Handles the formats seen in Indian SME/mid-market statements: thousands
    commas (Indian or international grouping), parenthesized negatives,
    currency prefixes, and common blank placeholders (-, NA, Nil).
    """
    if cell is None:
        return None
    if isinstance(cell, bool):
        return None
    if isinstance(cell, (int, float)):
        if isinstance(cell, float) and math.isnan(cell):
            return None
        return float(cell)

    text = str(cell).strip()
    if text.lower() in _BLANK_TOKENS:
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    for prefix in ("₹", "Rs.", "Rs", "INR"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()

    text = text.replace(",", "")

    if text.endswith("%"):
        return None

    try:
        value = float(text)
    except ValueError:
        return None

    return -value if negative else value


def _first_nonblank_index(cells: list) -> Optional[int]:
    """Index of the first cell in the row that isn't empty/NaN/whitespace."""
    for i, cell in enumerate(cells):
        if not _is_blank(cell):
            return i
    return None


def _detect_note_column_from_headers(df: pd.DataFrame) -> Optional[int]:
    """Find a note/schedule column by its header text.

    Looks for a row that reads like a column header (several filled cells,
    not just a lone section title) containing a cell whose normalized text
    starts with "note" or "sch". Returns the first match found, scanning
    top to bottom since headers appear early in real statements.
    """
    for _, row in df.iterrows():
        cells = list(row)
        nonblank_count = sum(1 for c in cells if not _is_blank(c))
        if nonblank_count < 3:
            continue  # not header-shaped; a lone title row won't false-match

        for col_idx, cell in enumerate(cells):
            if _is_blank(cell) or not isinstance(cell, str):
                continue
            normalized = cell.strip().lower().rstrip(".")
            if normalized.startswith(NOTE_HEADER_PREFIXES):
                return col_idx

    return None


def _looks_like_note_value(cell) -> bool:
    """True if a cell looks like a note reference rather than a financial value.

    Parses through _parse_number first rather than pattern-matching the raw
    text, since CSV round-tripping can turn an integer cell like 4 into the
    string "4.0" (still a note number) while Excel keeps it a native int.
    Comma-grouped values are excluded before parsing, a note column never
    uses thousands separators even when the number is small.
    """
    if isinstance(cell, bool):
        return False
    if isinstance(cell, str) and "," in cell:
        return False

    value = _parse_number(cell)
    if value is None or not value.is_integer():
        return False
    return 0 <= value < NOTE_STRUCTURAL_MAX_VALUE


def _detect_note_columns_structurally(df: pd.DataFrame, exclude_cols: set) -> list[dict]:
    """Find columns that look like note columns by content, not header text.

    Only ever returns candidates for manual confirmation, never an
    exclusion decision, since content alone can't distinguish a genuine
    note column from a statement with unusually small financial figures.
    """
    candidates = []
    n_cols = df.shape[1]

    for col_idx in range(1, n_cols):
        if col_idx in exclude_cols:
            continue

        col_cells = df.iloc[:, col_idx].tolist()
        nonblank = [c for c in col_cells if not _is_blank(c)]
        if len(nonblank) < NOTE_STRUCTURAL_MIN_SAMPLES:
            continue

        note_like = [c for c in nonblank if _looks_like_note_value(c)]
        ratio = len(note_like) / len(nonblank)
        if ratio >= NOTE_STRUCTURAL_RATIO:
            candidates.append({
                "column_index": col_idx,
                "confidence": round(ratio, 2),
                "sample_values": nonblank[:5],
                "reason": (
                    "Column is mostly small integers with no comma grouping or "
                    "decimals, consistent with a note/schedule reference column, "
                    "but no header matched 'Note'/'Sch.' patterns. Not excluded "
                    "automatically, confirm before treating this as a note column."
                ),
            })

    return candidates


@dataclass
class RawLineItem:
    """One row that looks like a financial statement line item.

    values holds every number found to the right of the label, left to
    right, in whatever columns the sheet used (excluding any column
    identified as a note/schedule reference column). value_columns holds
    the original column index for each entry in values, same order, so a
    later layer can match columns to fiscal years without assuming
    position is meaningful on its own. Which value belongs to which fiscal
    year is not decided here.
    """
    row_index: int
    label: str
    values: list[float]
    value_columns: list[int] = field(default_factory=list)
    raw_cells: list = field(default_factory=list)


@dataclass
class RawSheet:
    """Everything extracted from one sheet, plus what didn't fit the pattern."""
    sheet_name: str
    line_items: list[RawLineItem] = field(default_factory=list)
    skipped_rows: list[tuple[int, list]] = field(default_factory=list)
    excluded_columns: list[int] = field(default_factory=list)
    flagged_columns: list[dict] = field(default_factory=list)

    @property
    def needs_manual_review(self) -> bool:
        return len(self.flagged_columns) > 0


def extract_sheet(df: pd.DataFrame, sheet_name: str, excluded_columns: Optional[set] = None) -> RawSheet:
    """Walk a raw grid and split rows into line items vs. skipped rows.

    A row becomes a line item when its first non-blank cell is text (the
    label) and at least one later cell, outside excluded_columns, parses as
    a number. Everything else (fully blank rows, section headers with no
    numbers, rows whose first cell is itself numeric like a stray note
    column) goes to skipped_rows so a human can check nothing important
    was dropped.
    """
    excluded_columns = excluded_columns or set()
    line_items = []
    skipped = []

    for row_index, row in df.iterrows():
        cells = list(row)
        first_idx = _first_nonblank_index(cells)

        if first_idx is None:
            continue

        label_cell = cells[first_idx]
        if _parse_number(label_cell) is not None:
            skipped.append((row_index, cells))
            continue

        label = str(label_cell).strip()
        values = []
        value_columns = []
        for col_idx, c in enumerate(cells[first_idx + 1:], start=first_idx + 1):
            if col_idx in excluded_columns:
                continue
            v = _parse_number(c)
            if v is not None:
                values.append(v)
                value_columns.append(col_idx)

        if not values:
            skipped.append((row_index, cells))
            continue

        line_items.append(RawLineItem(
            row_index=row_index,
            label=label,
            values=values,
            value_columns=value_columns,
            raw_cells=cells,
        ))

    return RawSheet(
        sheet_name=sheet_name,
        line_items=line_items,
        skipped_rows=skipped,
        excluded_columns=sorted(excluded_columns),
    )


def _extract_sheet_with_note_detection(df: pd.DataFrame, sheet_name: str) -> RawSheet:
    note_col = _detect_note_column_from_headers(df)
    excluded = {note_col} if note_col is not None else set()

    raw_sheet = extract_sheet(df, sheet_name, excluded_columns=excluded)
    raw_sheet.flagged_columns = _detect_note_columns_structurally(df, exclude_cols=excluded)
    return raw_sheet


def extract_raw(path: Union[str, Path]) -> dict[str, RawSheet]:
    """Top-level entry point. Returns one RawSheet per sheet in the file.

    CSVs are treated as a single sheet named after the file stem.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix in (".xlsx", ".xls"):
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object)
        return {name: _extract_sheet_with_note_detection(df, name) for name, df in sheets.items()}

    if suffix == ".csv":
        df = pd.read_csv(path, header=None, dtype=object)
        return {path.stem: _extract_sheet_with_note_detection(df, path.stem)}

    raise ValueError(f"Unsupported file type: {suffix}")
