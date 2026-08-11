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

from src.parsing.pdf_extract import extract_pdfs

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


def main():
    check_combined_statements()
    check_separate_files()
    check_audited_with_front_matter()
    print("\nAll PDF extraction checks passed.")


if __name__ == "__main__":
    main()
