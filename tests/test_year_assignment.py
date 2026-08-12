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


def check_wrapped_header_realigned_to_its_value_column():
    """A year header beside its own figures is matched to them, not dropped.

    Regression test for a whole fiscal year going missing on a real target's
    P&L. A header that wraps across two physical lines ("For Year ended 31"
    / "March 2025") is positioned by its own text while the figures below
    are right-aligned to a different edge, so the header settled one column
    left of its data. Matching on exact column index then discarded the
    entire comparative year even though the parse held every figure, and
    nothing in the output said so: the year still appeared in "Years
    analyzed" because the balance sheet supplied it.
    """
    from src.parsing.year_assignment import _realign_year_headers, ParsedYear

    def parsed(col, fy, end_year):
        return ParsedYear(column_index=col, fiscal_year=fy, end_year=end_year, raw_header=f"March {end_year}")

    # The P&L shape: a title line parsed as a year in the label column, a
    # correctly placed current year, and a comparative year sitting one
    # column left of the figures it names.
    headers = {0: parsed(0, "FY26", 2026), 3: parsed(3, "FY26", 2026), 4: parsed(4, "FY25", 2025)}
    counts = {1: 8, 3: 18, 4: 4, 5: 14}  # col 1 is notes, col 4 is header spill, col 5 is the real data
    final, realigned, discarded = _realign_year_headers(headers, counts)

    assert sorted(final) == [3, 5], final
    assert final[3].fiscal_year == "FY26"
    assert final[5].fiscal_year == "FY25", "comparative year was not recovered onto its value column"
    assert [r["fiscal_year"] for r in realigned] == ["FY25"], realigned
    assert realigned[0]["from_column"] == 4 and realigned[0]["to_column"] == 5
    # The label-column header came from the statement title, not a column.
    assert [d["column_index"] for d in discarded] == [0], discarded

    # A sheet whose headers already sit on its dominant value columns must
    # be left alone rather than shuffled.
    bs_headers = {3: parsed(3, "FY26", 2026), 4: parsed(4, "FY25", 2025)}
    bs_counts = {1: 21, 3: 23, 4: 24}
    bs_final, bs_realigned, _ = _realign_year_headers(bs_headers, bs_counts)
    assert sorted(bs_final) == [3, 4], bs_final
    assert bs_realigned == [], bs_realigned

    # A ragged sheet, where headers cannot be paired with value columns and
    # sit over near-empty ones, must drop them rather than invent a mapping.
    # Guessing here would file figures under a year that cannot be confirmed.
    cf_headers = {1: parsed(1, "FY26", 2026), 3: parsed(3, "FY25", 2025)}
    cf_counts = {2: 16, 3: 2, 4: 27, 5: 19, 6: 2, 7: 2}
    cf_final, _, cf_discarded = _realign_year_headers(cf_headers, cf_counts)
    assert cf_final == {}, cf_final
    assert len(cf_discarded) == 2, cf_discarded

    print("\nwrapped-header realignment checks passed.")


def check_trend_coverage_reports_partial_honestly():
    """Two years present must not be reported as trends being available.

    The summary line said "Trend data available: yes" off the presence of a
    trends dict, so a panel where every trend was None still read as
    healthy. Trend status has to reflect what actually computed.
    """
    from src.schema import Financials, YearData
    from src.ratios import compute_all

    prior = YearData(fiscal_year="FY25", revenue=100.0, receivables=20.0)
    latest = YearData(fiscal_year="FY26", revenue=130.0, receivables=30.0)
    computed = compute_all(Financials(company_name="X", currency="INR", years=[prior, latest]))

    coverage = computed["trend_coverage"]
    assert "revenue_growth" in coverage["computed"]
    assert "receivables_growth" in coverage["computed"]

    unavailable = {u["trend"] for u in coverage["unavailable"]}
    assert "cfo_growth" in unavailable, coverage
    # The missing input has to be named, not just marked absent.
    cfo = next(u for u in coverage["unavailable"] if u["trend"] == "cfo_growth")
    assert any("cash_from_operations" in m for m in cfo["missing_inputs"]), cfo

    print("\ntrend coverage checks passed.")


def main():
    check_year_text_parsing()
    check_column_order_not_assumed()
    check_no_year_header_flags_for_review()
    check_multi_sheet_merge()
    check_wrapped_header_realigned_to_its_value_column()
    check_trend_coverage_reports_partial_honestly()
    print("\nAll year assignment checks passed.")


if __name__ == "__main__":
    main()
