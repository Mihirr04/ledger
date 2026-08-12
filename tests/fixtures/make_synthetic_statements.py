"""
Builds synthetic test fixtures for the raw extraction layer.

All labels are typical Indian SME/mid-market financial statement wording;
all numbers are invented. Nothing here is real Nandan deal data. Run this
script directly to (re)generate the fixture files checked into tests/fixtures.

The fixtures deliberately include the messy formatting raw_extract.py has to
handle: Indian-style comma grouping, parenthesized negatives, a stray note
column, blank-placeholder dashes, section header rows with no numbers, and
fully blank spacer rows.
"""

import csv
from pathlib import Path

import pandas as pd

FIXTURES_DIR = Path(__file__).parent

PNL_ROWS = [
    ["Statement of Profit and Loss", None, None, None],
    ["Particulars", "Note No.", "FY 2023-24", "FY 2022-23"],
    [None, None, None, None],
    ["Revenue from Operations", 3, "12,45,00,000", "10,80,00,000"],
    ["Other Income", 4, "5,00,000", "3,50,000"],
    ["Total Income", None, "12,50,00,000", "10,83,50,000"],
    [None, None, None, None],
    ["Cost of Materials Consumed", 5, "8,20,00,000", "7,10,00,000"],
    ["Employee Benefit Expense", 6, "1,50,00,000", "1,30,00,000"],
    ["Other Expenses", 7, "95,00,000", "88,00,000"],
    ["EBITDA", None, "1,85,00,000", "1,55,50,000"],
    ["Depreciation and Amortisation Expense", 8, "35,00,000", "30,00,000"],
    ["Finance Costs", 9, "42,00,000", "38,00,000"],
    ["Exceptional Items", None, "(6,00,000)", "-"],
    ["Profit Before Tax", None, "1,02,00,000", "87,50,000"],
    ["Tax Expense", None, "27,00,000", "22,00,000"],
    ["Profit for the Year", None, "75,00,000", "65,50,000"],
]

BALANCE_SHEET_ROWS = [
    ["Balance Sheet", None, None, None],
    ["Particulars", "Note No.", "As at 31 Mar 2024", "As at 31 Mar 2023"],
    [None, None, None, None],
    ["EQUITY AND LIABILITIES", None, None, None],
    ["Shareholders Funds", None, None, None],
    ["Share Capital", 2, "50,00,000", "50,00,000"],
    ["Reserves and Surplus", None, "2,10,00,000", "1,80,00,000"],
    [None, None, None, None],
    ["Non-Current Liabilities", None, None, None],
    ["Long Term Borrowings", 10, "1,60,00,000", "1,20,00,000"],
    [None, None, None, None],
    ["Current Liabilities", None, None, None],
    ["Short Term Borrowings", 11, "90,00,000", "70,00,000"],
    ["Trade Payables", 12, "1,05,00,000", "88,00,000"],
    ["Other Current Liabilities", 13, "22,00,000", "-"],
    [None, None, None, None],
    ["Total Equity and Liabilities", None, "6,37,00,000", "5,08,00,000"],
    [None, None, None, None],
    ["ASSETS", None, None, None],
    ["Non-Current Assets", None, None, None],
    ["Fixed Assets", 14, "2,40,00,000", "2,10,00,000"],
    ["Goodwill", None, "8,00,000", "8,00,000"],
    [None, None, None, None],
    ["Current Assets", None, None, None],
    ["Inventories", 15, "1,55,00,000", "1,05,00,000"],
    ["Trade Receivables", 16, "1,10,00,000", "78,00,000"],
    ["Cash and Cash Equivalents", 17, "24,00,000", "7,00,000"],
    [None, None, None, None],
    ["Total Assets", None, "6,37,00,000", "5,08,00,000"],
]

CASHFLOW_CSV_ROWS = [
    ["Cash Flow Statement", None],
    ["Particulars", "FY 2023-24"],
    ["Cash from Operations", "58,00,000"],
    ["Cash from Investing Activities", "(70,00,000)"],
    ["Cash from Financing Activities", "45,00,000"],
    ["Scheduled Principal Repayment", "18,00,000"],
    ["Net Increase in Cash", "33,00,000"],
]

# No header text for the note column (blank middle cell), so header-based
# detection can't fire. Column 1 is still structurally a note column: small
# integers, no comma grouping, no decimals. Exercises the manual-review
# flag path rather than the auto-exclude path.
AMBIGUOUS_NOTE_COLUMN_ROWS = [
    ["Particulars", None, "FY 2023-24"],
    ["Trade Receivables", 4, "1,10,00,000"],
    ["Inventories", 8, "1,55,00,000"],
    ["Trade Payables", 2, "1,05,00,000"],
    ["Cash and Cash Equivalents", 1, "24,00,000"],
]

# Label variants that exercise the mapping layer: an exact alias hit, two
# near-miss spellings that should only succeed through fuzzy fallback, and
# two labels with no reasonable schema field that must land in manual
# review rather than get force-mapped.
ALT_LABELS_ROWS = [
    ["Particulars", "FY 2023-24"],
    ["Sundry Debtors", "1,10,00,000"],
    ["Trade Recievables", "20,00,000"],
    ["Debt (Long + Short Term)", "2,50,00,000"],
    ["Total Borrowing", "1,80,00,000"],
    ["Miscellaneous Expenditure Not Written Off", "5,00,000"],
    ["Loans and Advances (Unsecured)", "12,00,000"],
]

# Header says "Amount", not a fiscal year in any recognizable format. The
# year-assignment layer must flag this sheet for manual year assignment
# rather than guess which year the single column is.
NO_YEAR_HEADER_ROWS = [
    ["Particulars", "Amount"],
    ["Revenue from Operations", "50,00,000"],
    ["Trade Receivables", "8,00,000"],
]


def build_xlsx():
    path = FIXTURES_DIR / "synthetic_sme_statements.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame(PNL_ROWS).to_excel(writer, sheet_name="P&L", header=False, index=False)
        pd.DataFrame(BALANCE_SHEET_ROWS).to_excel(writer, sheet_name="Balance Sheet", header=False, index=False)
    print(f"Wrote {path}")


def build_csv():
    path = FIXTURES_DIR / "synthetic_cash_flow.csv"
    pd.DataFrame(CASHFLOW_CSV_ROWS).to_csv(path, header=False, index=False)
    print(f"Wrote {path}")

    path = FIXTURES_DIR / "synthetic_ambiguous_note_column.csv"
    pd.DataFrame(AMBIGUOUS_NOTE_COLUMN_ROWS).to_csv(path, header=False, index=False)
    print(f"Wrote {path}")

    path = FIXTURES_DIR / "synthetic_alt_labels_statement.csv"
    pd.DataFrame(ALT_LABELS_ROWS).to_csv(path, header=False, index=False)
    print(f"Wrote {path}")

    path = FIXTURES_DIR / "synthetic_no_year_header_statement.csv"
    pd.DataFrame(NO_YEAR_HEADER_ROWS).to_csv(path, header=False, index=False)
    print(f"Wrote {path}")


def build_schedule_iii_no_ebitda_line():
    """A P&L shaped the way Schedule III statements actually are.

    Total Income, then expense lines, then Profit before Tax. There is no
    EBITDA line and no operating profit line, because Schedule III does not
    ask for one, which is the common case on real Indian statements rather
    than an oddity. Nothing here maps to the ebitda field, so every EBITDA
    based ratio depends on it being reconstructed from profit before tax,
    finance costs and depreciation.

    Balance sheet lines are included in the same sheet so debt/EBITDA has a
    numerator, and the figures are chosen so the derived EBITDA lands
    somewhere unambiguous rather than near a threshold boundary:
      PBT 400 + finance costs 300 + depreciation 200 = 900
      debt 1800 / 900 = 2.0x, comfortably inside the good band
      900 / 300 finance costs = 3.0x interest coverage, on the good side
      900 / 6000 revenue = 15% margin, good
    All invented.
    """
    path = FIXTURES_DIR / "synthetic_schedule_iii_no_ebitda.csv"
    rows = [
        ["Particulars", "FY24"],
        ["Revenue from operations", 6000],
        ["Other income", 100],
        ["Total Income", 6100],
        ["Cost of materials consumed", 3600],
        ["Employee benefits expense", 900],
        ["Finance costs", 300],
        ["Depreciation and amortisation expense", 200],
        ["Other expenses", 700],
        ["Total Expenses", 5700],
        ["Profit before Tax", 400],
        ["Profit for the year", 300],
        ["Long-term borrowings", 1200],
        ["Short-term borrowings", 600],
        ["Inventories", 500],
        ["Trade receivables", 700],
        ["Trade payables", 400],
    ]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    print(f"Wrote {path}")


if __name__ == "__main__":
    build_xlsx()
    build_csv()
    build_schedule_iii_no_ebitda_line()
