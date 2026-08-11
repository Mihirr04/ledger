"""
Smoke test for the PDF extraction layer.

Runs extract_pdfs() against the synthetic fixtures in tests/fixtures and
prints what came out, so extraction accuracy can be eyeballed before any
mapping logic gets built on top of it, the same way test_raw_extraction.py
does for Excel/CSV. Also asserts the three structural patterns the PDF
parsing spec calls out: combined statements in one file, statements split
across separate files, and a signed-audit-style file with front matter
pages and a trailing notes section that must not bleed into the last
statement found.

No real Nandan data is used. Fixture labels, numbers, company names, and
auditor-report boilerplate are all invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import pdfplumber

from src.parsing.grid_extract import extract_sheet_with_note_detection
from src.parsing.pdf_extract import _extract_rows_by_coordinates, extract_pdfs

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def print_result(label, result):
    print(f"\n=== {label} ===")
    print(f"Statements found: {list(result.sheets.keys())}")
    if result.statement_not_found:
        print(f"Statements NOT found (noted, not an error): {result.statement_not_found}")
    if result.unresolved_pages:
        print("Pages flagged for manual review (no table structure detected):")
        for page in result.unresolved_pages:
            print(f"  {page}")

    for name, sheet in result.sheets.items():
        print(f"\n--- {name} ---")
        print(f"{len(sheet.line_items)} line items, {len(sheet.skipped_rows)} skipped rows")
        if sheet.excluded_columns:
            print(f"Excluded columns (note/schedule, header-matched): {sheet.excluded_columns}")
        for item in sheet.line_items:
            print(f"  row {item.row_index:3d}  {item.label:38s}  {item.values}")


def check_combined_statements():
    result = extract_pdfs([FIXTURES_DIR / "synthetic_combined_statements.pdf"])
    print_result("combined statements (one file)", result)

    assert set(result.sheets.keys()) == {
        "Balance Sheet (PDF)", "Statement of Profit and Loss (PDF)", "Cash Flow Statement (PDF)",
    }
    assert result.statement_not_found == []
    assert result.unresolved_pages == []

    bs = result.sheets["Balance Sheet (PDF)"]
    assert bs.excluded_columns == [1]  # Note No. column, header-matched
    receivables = next(i for i in bs.line_items if i.label == "Trade Receivables")
    assert receivables.values == [12500000.0, 9000000.0], receivables.values

    pnl = result.sheets["Statement of Profit and Loss (PDF)"]
    revenue = next(i for i in pnl.line_items if i.label == "Revenue from Operations")
    assert revenue.values == [150000000.0, 125000000.0], revenue.values

    cf = result.sheets["Cash Flow Statement (PDF)"]
    investing = next(i for i in cf.line_items if i.label == "Cash from Investing Activities")
    assert investing.values == [-8000000.0], investing.values  # parenthesized negative

    print("\ncombined-statements checks passed.")


def check_separate_files():
    result = extract_pdfs([
        FIXTURES_DIR / "synthetic_separate_balance_sheet.pdf",
        FIXTURES_DIR / "synthetic_separate_profit_and_loss.pdf",
    ])
    print_result("separate files per statement", result)

    assert set(result.sheets.keys()) == {"Balance Sheet (PDF)", "Statement of Profit and Loss (PDF)"}
    # No Cash Flow Statement was uploaded in either file, must be noted, not treated as an error.
    assert result.statement_not_found == ["cash_flow"]
    assert result.unresolved_pages == []

    bs = result.sheets["Balance Sheet (PDF)"]
    total_assets = next(i for i in bs.line_items if i.label == "Total Assets")
    assert total_assets.values == [22500000.0, 19000000.0], total_assets.values

    pnl = result.sheets["Statement of Profit and Loss (PDF)"]
    ebitda = next(i for i in pnl.line_items if i.label == "EBITDA")
    assert ebitda.values == [4500000.0, 3800000.0], ebitda.values

    print("\nseparate-files checks passed.")


def check_audited_with_front_matter():
    result = extract_pdfs([FIXTURES_DIR / "synthetic_audited_with_front_matter.pdf"])
    print_result("audited financials with front matter", result)

    # Front matter (auditor's report, director's responsibility boilerplate)
    # must be skipped without needing to know the statements start on a
    # particular page.
    assert set(result.sheets.keys()) == {"Balance Sheet (PDF)", "Statement of Profit and Loss (PDF)"}
    assert result.statement_not_found == ["cash_flow"]
    assert result.unresolved_pages == []

    bs = result.sheets["Balance Sheet (PDF)"]
    bs_labels = {item.label for item in bs.line_items}
    assert "Share Capital" in bs_labels
    assert "Total Assets" in bs_labels

    pnl = result.sheets["Statement of Profit and Loss (PDF)"]
    pnl_labels = {item.label for item in pnl.line_items}
    assert "Revenue from Operations" in pnl_labels

    # The trailing "Notes forming part of the financial statements" page
    # (a fixed-asset schedule) must not have bled into the P&L range: none
    # of its labels or its large "Total" figure should show up here.
    assert "Plant and Machinery" not in pnl_labels
    assert "Total" not in pnl_labels
    all_pnl_values = [v for item in pnl.line_items for v in item.values]
    assert 13800000.0 not in all_pnl_values  # the notes schedule's Gross Block total

    print("\naudited-with-front-matter checks passed.")


def check_unruled_table_coordinate_fallback():
    """Calls the coordinate-based fallback directly against a table with
    no ruling lines and tight column gutters, rather than only through the
    three-strategy chain in extract_pdfs(): which of the tied candidate
    strategies the chain happens to pick for this particular fixture isn't
    itself meaningful (see make_synthetic_pdfs.py's comment on this
    fixture), what matters is that the fallback's own output is correct.
    """
    path = FIXTURES_DIR / "synthetic_unruled_balance_sheet.pdf"
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        assert page.extract_table() is None  # no ruling lines at all, confirms this fixture's premise

        grid = _extract_rows_by_coordinates(page)
        assert grid is not None

    df = pd.DataFrame(grid, dtype=object)
    sheet = extract_sheet_with_note_detection(df, "Balance Sheet (PDF)")

    print("\n=== unruled table, coordinate fallback called directly ===")
    for item in sheet.line_items:
        print(f"  {item.label:35s} {item.values}")

    labels = {item.label for item in sheet.line_items}
    assert "Total Equity and Liabilities" in labels  # a widest-figure row, see fixture comment
    assert "Total Assets" in labels

    # Two rows carry no note number on purpose (a missing cell, not just a
    # missing ruling line): their remaining values must still land in the
    # right columns, not shift left into where the note would have been.
    reserves = next(i for i in sheet.line_items if i.label == "Reserves and Surplus")
    assert reserves.values == [31000000.0, 26000000.0], reserves.values

    total_assets = next(i for i in sheet.line_items if i.label == "Total Assets")
    assert total_assets.values == [77300000.0, 62500000.0], total_assets.values

    # A row that does carry a note number must not have it collapsed into
    # the label or lost, whether or not header-based exclusion caught it.
    share_capital = next(i for i in sheet.line_items if i.label == "Share Capital")
    # Both fiscal years are 50,00,000 in this fixture, so a correct read
    # has that value twice; a note number (2) leaking in as a spurious
    # extra value or corrupting the amount would break this count.
    assert share_capital.values.count(5000000.0) == 2, share_capital.values
    assert len(share_capital.values) in (2, 3)  # 2 if note excluded, 3 if not (both are fine here)

    print("\nunruled-table coordinate-fallback checks passed.")


def check_unruled_table_full_pipeline():
    result = extract_pdfs([FIXTURES_DIR / "synthetic_unruled_balance_sheet.pdf"])
    print_result("unruled table, full extract_pdfs() pipeline", result)

    assert result.unresolved_pages == []
    bs = result.sheets["Balance Sheet (PDF)"]
    labels = {item.label for item in bs.line_items}
    assert {"Share Capital", "Reserves and Surplus", "Total Assets"} <= labels

    print("\nunruled-table full-pipeline check passed.")


def main():
    check_combined_statements()
    check_separate_files()
    check_audited_with_front_matter()
    check_unruled_table_coordinate_fallback()
    check_unruled_table_full_pipeline()
    print("\nAll PDF extraction checks passed.")


if __name__ == "__main__":
    main()
