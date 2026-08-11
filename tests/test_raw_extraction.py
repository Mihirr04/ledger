"""
Smoke test for the raw extraction layer.

Runs extract_raw() against the synthetic fixtures in tests/fixtures and
prints what came out, so the output can be eyeballed before any mapping
logic gets built on top of it. Also asserts a few structural properties
that should hold regardless of fixture content: known line items are
found, section headers with no numbers are skipped, and the note-number
column is a known rough edge worth seeing directly rather than hiding.

No real Nandan data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.raw_extract import extract_raw

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def print_sheet(raw_sheet):
    print(f"\n--- Sheet: {raw_sheet.sheet_name} ---")
    print(f"{len(raw_sheet.line_items)} line items, {len(raw_sheet.skipped_rows)} skipped rows")
    if raw_sheet.excluded_columns:
        print(f"Excluded columns (note/schedule, header-matched): {raw_sheet.excluded_columns}")
    if raw_sheet.flagged_columns:
        print("Flagged columns (structural note-column guess, needs manual confirmation):")
        for candidate in raw_sheet.flagged_columns:
            print(f"  column {candidate['column_index']}  confidence={candidate['confidence']}  "
                  f"sample={candidate['sample_values']}")

    print("\nLine items:")
    for item in raw_sheet.line_items:
        print(f"  row {item.row_index:3d}  {item.label:38s}  {item.values}")

    print("\nSkipped rows (not treated as line items):")
    for row_index, cells in raw_sheet.skipped_rows:
        print(f"  row {row_index:3d}  {cells}")


def check_xlsx():
    path = FIXTURES_DIR / "synthetic_sme_statements.xlsx"
    sheets = extract_raw(path)

    assert set(sheets.keys()) == {"P&L", "Balance Sheet"}

    pnl = sheets["P&L"]
    for sheet in sheets.values():
        print_sheet(sheet)

    # Note No. column (column 1) is header-matched and excluded on both sheets.
    assert pnl.excluded_columns == [1]
    assert sheets["Balance Sheet"].excluded_columns == [1]
    assert not pnl.needs_manual_review

    labels = {item.label for item in pnl.line_items}
    assert "Revenue from Operations" in labels
    assert "EBITDA" in labels
    assert "Profit for the Year" in labels

    revenue = next(i for i in pnl.line_items if i.label == "Revenue from Operations")
    assert revenue.values == [124500000.0, 108000000.0], revenue.values  # note number 3 excluded

    exceptional = next(i for i in pnl.line_items if i.label == "Exceptional Items")
    assert exceptional.values == [-600000.0], exceptional.values

    header_labels = {label for _, cells in pnl.skipped_rows for label in cells if isinstance(label, str)}
    assert "Statement of Profit and Loss" in header_labels

    bs = sheets["Balance Sheet"]
    bs_labels = {item.label for item in bs.line_items}
    assert "EQUITY AND LIABILITIES" not in bs_labels  # section header, no numbers, correctly skipped
    assert "Trade Receivables" in bs_labels
    assert "Inventories" in bs_labels

    print("\nxlsx checks passed.")


def check_csv():
    path = FIXTURES_DIR / "synthetic_cash_flow.csv"
    sheets = extract_raw(path)
    sheet = sheets["synthetic_cash_flow"]
    print_sheet(sheet)

    labels = {item.label for item in sheet.line_items}
    assert "Cash from Operations" in labels
    assert "Scheduled Principal Repayment" in labels

    investing = next(i for i in sheet.line_items if i.label == "Cash from Investing Activities")
    assert investing.values == [-7000000.0], investing.values

    print("\ncsv checks passed.")


def check_ambiguous_note_column():
    path = FIXTURES_DIR / "synthetic_ambiguous_note_column.csv"
    sheets = extract_raw(path)
    sheet = sheets["synthetic_ambiguous_note_column"]
    print_sheet(sheet)

    # No header text on the note column, so it must NOT be auto-excluded...
    assert sheet.excluded_columns == []
    receivables = next(i for i in sheet.line_items if i.label == "Trade Receivables")
    assert receivables.values == [4.0, 11000000.0], receivables.values

    # ...but it must be flagged for manual confirmation, not silently ignored.
    assert sheet.needs_manual_review
    assert sheet.flagged_columns[0]["column_index"] == 1

    print("\nambiguous note-column checks passed.")


def main():
    check_xlsx()
    check_csv()
    check_ambiguous_note_column()
    print("\nAll raw extraction checks passed.")


if __name__ == "__main__":
    main()
