"""
Smoke test for the year assignment layer.

Verifies year headers parse correctly across the formats real statements
use, that column order in the source file doesn't determine year order in
the output (the fixture already lists FY24 before FY23, newest first), and
that a sheet with no parseable year header gets flagged rather than guessed.

No real Nandan data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.raw_extract import extract_raw
from src.parsing.field_mapping import map_raw
from src.parsing.year_assignment import (
    _parse_year_text,
    assign_years,
    assign_years_multi_sheet,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def check_year_text_parsing():
    cases = [
        ("FY24", "FY24", 2024),
        ("FY 2023-24", "FY24", 2024),
        ("FY2023-24", "FY24", 2024),
        ("2023-24", "FY24", 2024),
        ("As at 31 Mar 2024", "FY24", 2024),
        ("31-Mar-2024", "FY24", 2024),
        ("31st March, 2023", "FY23", 2023),
        ("For the year ended 30 Apr 2024", "FY25", 2025),
        ("2024", "FY24", 2024),
        ("Amount", None, None),
        ("Particulars", None, None),
    ]
    for text, expected_label, expected_end_year in cases:
        result = _parse_year_text(text)
        if expected_label is None:
            assert result is None, f"{text!r} should not parse, got {result}"
        else:
            assert result == (expected_label, expected_end_year), f"{text!r} -> {result}, expected ({expected_label}, {expected_end_year})"
    print("Year text parsing checks passed.")


def check_column_order_not_assumed():
    """P&L fixture lists FY24 before FY23 left to right, newest first."""
    raw = extract_raw(FIXTURES_DIR / "synthetic_sme_statements.xlsx")
    mapped = map_raw(raw)

    result = assign_years(mapped["P&L"], raw["P&L"], company_name="Test Co", currency="INR crore")
    assert not result.needs_manual_year_assignment
    assert [y.fiscal_year for y in result.financials.years] == ["FY23", "FY24"], \
        [y.fiscal_year for y in result.financials.years]

    fy23, fy24 = result.financials.years
    assert fy24.revenue == 124500000.0
    assert fy23.revenue == 108000000.0
    print("Column-order-not-assumed check passed.")


def check_no_year_header_flags_for_review():
    raw = extract_raw(FIXTURES_DIR / "synthetic_no_year_header_statement.csv")
    mapped = map_raw(raw)
    sheet_name = "synthetic_no_year_header_statement"

    result = assign_years(mapped[sheet_name], raw[sheet_name], company_name="Test Co", currency="INR crore")
    assert result.financials is None
    assert result.needs_manual_year_assignment
    assert result.unassigned_columns == [1]
    print("No-year-header manual-review check passed.")


def check_multi_sheet_merge():
    """P&L + Balance Sheet share FY24/FY23; fields from both land on the same YearData."""
    raw = extract_raw(FIXTURES_DIR / "synthetic_sme_statements.xlsx")
    mapped = map_raw(raw)

    combined = assign_years_multi_sheet(mapped, raw, company_name="Test Co", currency="INR crore")
    assert combined.financials is not None
    assert not combined.conflicts
    assert [y.fiscal_year for y in combined.financials.years] == ["FY23", "FY24"]

    fy24 = combined.financials.years[1]
    assert fy24.revenue == 124500000.0        # from P&L
    assert fy24.receivables == 11000000.0     # from Balance Sheet
    print("Multi-sheet merge check passed.")


def main():
    check_year_text_parsing()
    check_column_order_not_assumed()
    check_no_year_header_flags_for_review()
    check_multi_sheet_merge()
    print("\nAll year assignment checks passed.")


if __name__ == "__main__":
    main()
