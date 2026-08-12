"""
Year assignment layer.

Decides which value column in a mapped sheet corresponds to which fiscal
year, and builds schema.Financials/YearData objects from mapped line items.
Column position is never trusted on its own: the fiscal year for each
column is read from a header cell above the data, parsed from the formats
Indian SME/mid-market statements actually use ("FY24", "FY 2023-24",
"As at 31 Mar 2024", a bare "2024", ...). Years in the resulting Financials
are ordered by parsed fiscal year end, not by raw column order, so a
statement that lists the most recent year first still comes out
oldest-to-newest.

A sheet with no parseable year header anywhere is not guessed at. It's
flagged for manual year assignment, the same review-not-guess principle
field_mapping.py uses for its confidence threshold.

Design principle: this layer still does no business judgment. It places a
number in the (field, fiscal year) slot the statement says it belongs in,
or it doesn't place it and says why. What that number means to a covenant
is flagging.py's problem, not this one's.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

from .field_mapping import MappedSheet
from .grid_extract import RawSheet
from ..schema import Financials, YearData

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

# "31 Mar 2024", "31-Mar-2024", "31st March, 2024". Checked first: most
# specific and least likely to false-positive on unrelated text.
_DATE_PATTERN = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s/-]+([A-Za-z]+)[\s/,-]+(\d{4})")
# "FY 2023-24", "FY2023-24", "2023-24": a year range, the most common
# heading on Indian comparative statements.
_RANGE_PATTERN = re.compile(r"(?:FY\s*)?(\d{4})\s*[-/]\s*(\d{2,4})", re.IGNORECASE)
# "FY24", "FY 2024", "FY-24": a single year, assumed to be the FY end year.
_SINGLE_FY_PATTERN = re.compile(r"FY\s*(\d{2,4})\b", re.IGNORECASE)
# A bare 4-digit year with nothing else useful nearby. Last resort.
_BARE_YEAR_PATTERN = re.compile(r"\b(20\d{2})\b")


def _parse_year_text(text: str) -> Optional[tuple[str, int]]:
    """Try each known header format, most specific first.

    Returns (standardized fiscal-year label, fiscal-year-end calendar year)
    or None. The end year is the sort key, not the label, since "FY24" as
    text gives no ordering information on its own.
    """
    text = text.strip()

    match = _DATE_PATTERN.search(text)
    if match:
        _day, month_name, year_str = match.groups()
        month = _MONTHS.get(month_name.lower())
        if month is not None:
            year = int(year_str)
            # Indian FY runs Apr-Mar. A Jan-Mar date closes out the FY that
            # started the previous calendar year; Apr-Dec falls inside the
            # FY that will close the following calendar year.
            end_year = year if month <= 3 else year + 1
            return (f"FY{end_year % 100:02d}", end_year)

    match = _RANGE_PATTERN.search(text)
    if match:
        start_str, end_str = match.groups()
        start_year = int(start_str)
        if len(end_str) == 4:
            end_year = int(end_str)
        else:
            end_year = (start_year // 100) * 100 + int(end_str)
            if end_year < start_year:
                end_year += 100
        return (f"FY{end_year % 100:02d}", end_year)

    match = _SINGLE_FY_PATTERN.search(text)
    if match:
        year_str = match.group(1)
        end_year = int(year_str) if len(year_str) == 4 else 2000 + int(year_str)
        return (f"FY{end_year % 100:02d}", end_year)

    match = _BARE_YEAR_PATTERN.search(text)
    if match:
        end_year = int(match.group(1))
        return (f"FY{end_year % 100:02d}", end_year)

    return None


@dataclass
class ParsedYear:
    column_index: int
    fiscal_year: str  # standardized label, e.g. "FY24"
    end_year: int      # calendar year the fiscal year ends in; the sort key
    raw_header: str


@dataclass
class YearAssignmentResult:
    sheet_name: str
    financials: Optional[Financials]
    year_columns: list[ParsedYear] = field(default_factory=list)
    unassigned_columns: list[int] = field(default_factory=list)
    needs_manual_year_assignment: bool = False
    realigned_year_headers: list[dict] = field(default_factory=list)
    discarded_year_headers: list[dict] = field(default_factory=list)


# A value column only counts as one of the statement's real fiscal-year
# columns if it carries at least this share of the values the busiest column
# carries. Set well below 1.0 because a comparative year legitimately has
# fewer filled rows than the current year (prior-year comparatives are often
# partial), but high enough to exclude a note/schedule column and the stray
# columns a ragged multi-page statement leaves behind.
_YEAR_COLUMN_DOMINANCE = 0.5


def _column_value_counts(raw_sheet: RawSheet) -> dict[int, int]:
    """How many line items put a value in each column."""
    counts: dict[int, int] = {}
    for item in raw_sheet.line_items:
        for col in item.value_columns:
            counts[col] = counts.get(col, 0) + 1
    return counts


def _dominant_value_columns(counts: dict[int, int]) -> list[int]:
    """The columns that actually look like the statement's fiscal-year columns."""
    if not counts:
        return []
    busiest = max(counts.values())
    threshold = _YEAR_COLUMN_DOMINANCE * busiest
    return sorted(col for col, n in counts.items() if n >= threshold)


def _realign_year_headers(
    year_by_column: dict[int, ParsedYear],
    counts: dict[int, int],
) -> tuple[dict[int, ParsedYear], list[dict], list[dict]]:
    """Reconcile detected year headers against the columns that hold values.

    Header text and the figures underneath it do not always land in the same
    column. A fiscal-year header that wraps across two physical lines ("For
    Year ended 31" / "March 2025") is the common case: the wrapped fragment
    is positioned by its own text, while the figures below are right-aligned
    to a different edge, so the header can settle one column away from its
    own data. Matching on exact column index then drops that entire year on
    the floor even though the parse holds every figure.

    Three passes, each refusing to guess further than the evidence goes:

    1. Discard headers on columns holding no values at all. These come from
       the statement's own title line ("... for the year ended March 31,
       2026"), which sits in the label column and is not a column header.
    2. If the number of surviving headers exactly equals the number of
       columns that look like real fiscal-year columns, pair them off in
       left-to-right order. Equal counts plus consistent ordering is strong
       evidence, and it repairs the wrapped-header drift without needing to
       know which direction the header drifted.
    3. Discard any header still pointing at a column that is not a real
       fiscal-year column. A header over a near-empty column cannot be
       trusted to name that column's year, and inventing a mapping for it
       would put figures under the wrong year, which is worse than
       reporting the sheet as needing manual assignment.

    Returns the reconciled mapping plus records of what was moved and what
    was discarded, so both are reportable rather than silent.
    """
    realigned: list[dict] = []
    discarded: list[dict] = []

    surviving = {}
    for col, parsed in year_by_column.items():
        if counts.get(col, 0) > 0:
            surviving[col] = parsed
        else:
            discarded.append({
                "fiscal_year": parsed.fiscal_year,
                "column_index": col,
                "raw_header": parsed.raw_header,
                "reason": (
                    "Year text was found in a column that holds no values, so it is a "
                    "title or subtitle line rather than a column header. Ignored."
                ),
            })

    dominant = _dominant_value_columns(counts)

    header_cols = sorted(surviving)
    if header_cols and len(header_cols) == len(dominant) and header_cols != dominant:
        moved = {}
        for old_col, new_col in zip(header_cols, dominant):
            parsed = surviving[old_col]
            if old_col != new_col:
                realigned.append({
                    "fiscal_year": parsed.fiscal_year,
                    "from_column": old_col,
                    "to_column": new_col,
                    "raw_header": parsed.raw_header,
                    "reason": (
                        f"Header {parsed.raw_header!r} sat over column {old_col}, which holds "
                        f"{counts.get(old_col, 0)} value(s), while column {new_col} holds "
                        f"{counts.get(new_col, 0)}. The sheet has exactly as many year headers as "
                        f"value columns, so they were paired in left-to-right order. This is the "
                        f"wrapped-header case, where a header line settles beside its own figures."
                    ),
                })
            moved[new_col] = ParsedYear(
                column_index=new_col,
                fiscal_year=parsed.fiscal_year,
                end_year=parsed.end_year,
                raw_header=parsed.raw_header,
            )
        return moved, realigned, discarded

    final = {}
    for col, parsed in surviving.items():
        if col in dominant:
            final[col] = parsed
        else:
            discarded.append({
                "fiscal_year": parsed.fiscal_year,
                "column_index": col,
                "raw_header": parsed.raw_header,
                "reason": (
                    f"Header sits over column {col}, which holds only {counts.get(col, 0)} "
                    f"value(s) against {max(counts.values()) if counts else 0} in the busiest "
                    f"column, and the sheet's header count does not match its value-column "
                    f"count, so they could not be paired positionally either. Assigning this "
                    f"year would put figures under a year that cannot be confirmed. Assign "
                    f"this sheet's years manually."
                ),
            })
    return final, realigned, discarded


def _detect_year_headers(raw_sheet: RawSheet) -> dict[int, ParsedYear]:
    """Find a fiscal year label for each column, searching only rows above the data.

    Uses skipped_rows (blank/title/header rows already set aside by
    raw_extract) rather than re-reading the source file, so this layer
    never needs the raw grid directly. Restricting to rows above the first
    line item avoids ever mistaking a financial value for a year number.
    """
    # Where the header zone ends. Using the first line item of any kind is
    # too fragile: on a real statement the company address line
    # ("PLOT NO 56 ... NEW DELHI, 110025") was split by extraction so a
    # fragment of the PIN code parsed as a value, which made the address the
    # first "line item" at row 1 and hid every real year header below it.
    # A row carrying a single stray number is far more likely to be title or
    # address text than a statement line, so the boundary is the first row
    # that looks like actual comparative data, meaning two or more values.
    # Statements with only one fiscal year have no such row, so they fall
    # back to the original rule rather than scanning into their data.
    header_limit = min(
        (item.row_index for item in raw_sheet.line_items if len(item.values) >= 2),
        default=min((item.row_index for item in raw_sheet.line_items), default=None),
    )

    year_by_column: dict[int, ParsedYear] = {}
    for row_index, cells in raw_sheet.skipped_rows:
        if header_limit is not None and row_index >= header_limit:
            continue
        for col_idx, cell in enumerate(cells):
            if not isinstance(cell, str) or not cell.strip():
                continue
            parsed = _parse_year_text(cell)
            if parsed is not None:
                label, end_year = parsed
                year_by_column[col_idx] = ParsedYear(
                    column_index=col_idx, fiscal_year=label, end_year=end_year, raw_header=cell.strip(),
                )

    return year_by_column


def assign_years(
    mapped_sheet: MappedSheet,
    raw_sheet: RawSheet,
    company_name: str,
    currency: str,
) -> YearAssignmentResult:
    """Build a Financials object from one mapped sheet.

    Every mapped (schema_field is not None) item's values are placed into
    the YearData for the column they came from, using the sheet's detected
    year headers. A data column with no detected year header is left out
    of financials and reported in unassigned_columns rather than guessed
    into position; a sheet with no year headers at all returns
    financials=None and needs_manual_year_assignment=True.
    """
    year_by_column = _detect_year_headers(raw_sheet)
    year_by_column, realigned, discarded = _realign_year_headers(
        year_by_column, _column_value_counts(raw_sheet)
    )

    data_columns = set()
    for item in mapped_sheet.mapped_items:
        if item.schema_field is not None:
            data_columns.update(item.value_columns)

    if not year_by_column:
        return YearAssignmentResult(
            sheet_name=mapped_sheet.sheet_name,
            financials=None,
            unassigned_columns=sorted(data_columns),
            needs_manual_year_assignment=True,
            realigned_year_headers=realigned,
            discarded_year_headers=discarded,
        )

    ordered_years = sorted(year_by_column.values(), key=lambda y: y.end_year)
    year_data_by_column = {y.column_index: YearData(fiscal_year=y.fiscal_year) for y in ordered_years}

    for item in mapped_sheet.mapped_items:
        if item.schema_field is None:
            continue
        for col_idx, value in zip(item.value_columns, item.values):
            year_obj = year_data_by_column.get(col_idx)
            if year_obj is not None:
                setattr(year_obj, item.schema_field, value)

    financials = Financials(
        company_name=company_name,
        currency=currency,
        years=[year_data_by_column[y.column_index] for y in ordered_years],
    )

    return YearAssignmentResult(
        sheet_name=mapped_sheet.sheet_name,
        financials=financials,
        year_columns=ordered_years,
        unassigned_columns=sorted(c for c in data_columns if c not in year_by_column),
        needs_manual_year_assignment=False,
        realigned_year_headers=realigned,
        discarded_year_headers=discarded,
    )


@dataclass
class CombinedAssignmentResult:
    """Multiple sheets (P&L, Balance Sheet, Cash Flow, ...) merged into one company.

    Merging is required in practice: a single statement sheet rarely has
    every schema field, ratios.compute_all() needs revenue (P&L) and
    receivables (balance sheet) in the same YearData.
    """
    financials: Optional[Financials]
    per_sheet: dict[str, YearAssignmentResult] = field(default_factory=dict)
    conflicts: list[dict] = field(default_factory=list)

    @property
    def sheets_needing_manual_year_assignment(self) -> list[str]:
        return [name for name, r in self.per_sheet.items() if r.needs_manual_year_assignment]


def assign_years_multi_sheet(
    mapped_sheets: dict[str, MappedSheet],
    raw_sheets: dict[str, RawSheet],
    company_name: str,
    currency: str,
) -> CombinedAssignmentResult:
    """Run assign_years per sheet, then merge YearData objects by fiscal year label.

    A field already set from an earlier sheet is never silently overwritten
    by a later one; a differing value for the same (field, fiscal_year) is
    recorded in conflicts instead, since two sheets disagreeing on a number
    is exactly the kind of thing that needs a human, not a coin flip.
    """
    per_sheet = {
        name: assign_years(mapped_sheets[name], raw_sheets[name], company_name, currency)
        for name in mapped_sheets
    }

    years_by_label: dict[str, YearData] = {}
    end_year_by_label: dict[str, int] = {}
    conflicts = []

    for sheet_name, result in per_sheet.items():
        if result.financials is None:
            continue
        for parsed_year in result.year_columns:
            end_year_by_label.setdefault(parsed_year.fiscal_year, parsed_year.end_year)
        for year_data in result.financials.years:
            existing = years_by_label.get(year_data.fiscal_year)
            if existing is None:
                years_by_label[year_data.fiscal_year] = year_data
                continue
            for f in year_data.__dataclass_fields__:
                if f == "fiscal_year":
                    continue
                new_value = getattr(year_data, f)
                if new_value is None:
                    continue
                existing_value = getattr(existing, f)
                if existing_value is None:
                    setattr(existing, f, new_value)
                elif existing_value != new_value:
                    conflicts.append({
                        "field": f,
                        "fiscal_year": year_data.fiscal_year,
                        "sheet": sheet_name,
                        "existing_value": existing_value,
                        "new_value": new_value,
                    })

    financials = None
    if years_by_label:
        ordered = sorted(years_by_label.values(), key=lambda y: end_year_by_label[y.fiscal_year])
        financials = Financials(company_name=company_name, currency=currency, years=ordered)

    return CombinedAssignmentResult(financials=financials, per_sheet=per_sheet, conflicts=conflicts)
