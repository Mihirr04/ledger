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
from src.parsing.pdf_extract import (
    _count_anchor_collisions,
    _discover_column_anchors,
    _extract_rows_by_coordinates,
    _group_words_into_rows,
    _split_row_into_segments,
    extract_pdfs,
)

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


def check_sparse_note_column_does_not_displace_a_year():
    """A notes column too sparse to be recognized as a column must not end
    up overwriting the fiscal year column next to it.

    Regression test for a silent-corruption bug found on a real target's
    P&L. Column anchors are only accepted when they recur across a minimum
    fraction of rows; a Schedule III notes column carries a reference on
    real line items but never on subtotals or totals, and on a P&L (mostly
    totals) that puts it under the fraction. The unrecognized note
    references then bucketed into the nearest recognized column, the first
    fiscal year's, and since notes sit to the LEFT of the figures the
    reference reached the cell first and the year's actual figure was the
    one discarded.

    What made it dangerous is that nothing downstream could tell: revenue
    came through as the integer 18, a perfectly well-formed number, so the
    ratio panel reported receivable days in the hundreds of thousands
    instead of flagging anything as unparsed. The assertion that matters
    most here is therefore not just that the figures are right, but that a
    note reference never appears where a figure belongs.
    """
    path = FIXTURES_DIR / "synthetic_unruled_profit_and_loss.pdf"
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        assert page.extract_table() is None  # no ruling lines, same premise as the balance sheet fixture

        # Pin the premise of the fixture itself: under the normal recurrence
        # fraction this page's notes column really is unrecognized, and the
        # resulting contention is what the recovery pass has to resolve. If
        # a future geometry change made this 0, the fixture would still pass
        # its value assertions below while no longer testing anything.
        segments = [_split_row_into_segments(row) for row in _group_words_into_rows(page.extract_words())]
        strict_anchors = _discover_column_anchors(segments)
        assert _count_anchor_collisions(segments, strict_anchors) > 0, (
            "fixture no longer reproduces the sparse-note collision it exists to pin"
        )

        grid = _extract_rows_by_coordinates(page)
        assert grid is not None, "collision recovery failed to find a column layout for this page"

    df = pd.DataFrame(grid, dtype=object)
    sheet = extract_sheet_with_note_detection(df, "Statement of Profit and Loss (PDF)")

    print("\n=== unruled P&L with a sparse notes column ===")
    for item in sheet.line_items:
        print(f"  {item.label:35s} {item.values}")

    by_label = {item.label: item for item in sheet.line_items}

    # The two rows that drive the ratios that first exposed this. Both carry
    # a note reference, so both are rows where a figure could be displaced.
    revenue = by_label["Revenue from Operations"]
    assert 125000000.0 in revenue.values, revenue.values
    assert 98000000.0 in revenue.values, revenue.values

    cogs = by_label["Cost of Materials Consumed"]
    assert 87500000.0 in cogs.values, cogs.values
    assert 69000000.0 in cogs.values, cogs.values

    # The core invariant. Every note reference in this fixture is a small
    # integer in the teens or twenties; every real figure is at least six
    # digits. A note reference standing in for a displaced figure is exactly
    # what the bug produced, and reads as a valid number to everything
    # downstream, so assert on the shape rather than trusting the totals.
    noted_rows = {
        "Revenue from Operations", "Other Income", "Cost of Materials Consumed",
        "Changes in Inventories", "Employee Benefits Expense", "Finance Costs",
        "Depreciation and Amortisation", "Other Expenses",
    }
    for label in noted_rows:
        values = by_label[label].values
        real_figures = [v for v in values if abs(v) >= 100000.0]
        assert len(real_figures) == 2, f"{label}: expected both years' figures, got {values}"

    # A row with no note at all still has to line up under the same columns.
    total_income = by_label["Total Income"]
    assert 126800000.0 in total_income.values, total_income.values
    assert 99200000.0 in total_income.values, total_income.values

    print("\nsparse-note-column checks passed.")


def check_subtitle_variants_are_recognized():
    """Ordinary title phrasings that a narrow subtitle grammar rejected.

    Regression test for a total miss on a real target: every statement type
    on every uploaded file was reported not found, and the document produced
    nothing at all. The statement name patterns were fine. The subtitle
    validator was the problem, an allowlist of two lead-in phrasings and one
    date shape, written to reject auditor report prose that line-wraps
    starting with a statement name. Anything outside that allowlist was
    thrown away with it.

    Two real phrasings it rejected:
      "Balance Sheet as at 31'st March 2026"          punctuation in the ordinal
      "... for the period 1st April 2025 to 31st March 2026"   a span, no "ended"

    The prose rejection has to survive, so the negative cases are asserted
    alongside. Losing that guard would let an auditor's report sentence be
    mistaken for a statement header, which is a worse failure than this one.
    """
    from src.parsing.pdf_extract import _classify_line

    accepted = {
        "Balance Sheet as at 31'st March 2026": "balance_sheet",
        "Provisional Profit and Loss statement for the period 1st April 2025 to 31st March 2026": "profit_and_loss",
        "Statement of Profit and loss for the year ended 31st March 2025": "profit_and_loss",
        "Balance Sheet as at 31-Mar-2025": "balance_sheet",
        "Cash Flow Statement for the year ended 31 March 2024": "cash_flow",
        "Provisional Consolidated Balance sheet as at March 31, 2026": "balance_sheet",
    }
    for line, expected in accepted.items():
        assert _classify_line(line) == expected, f"{line!r} -> {_classify_line(line)}"

    rejected = [
        "the cash flow statement for the year then ended, and notes to the financial statements",
        "We have audited the balance sheet of the Company as at the date mentioned therein",
        "In our opinion the profit and loss account gives a true and fair view of the state",
        "balance sheet items are stated at historical cost unless otherwise disclosed below",
    ]
    for line in rejected:
        assert _classify_line(line) is None, f"prose accepted as a header: {line!r}"

    print("\nsubtitle-variant classification checks passed.")


def check_subtitle_variant_document_parses_end_to_end():
    """The same variants through the whole pipeline, years included.

    Finding the statement is only half of it. On the real document the
    company address line carried a PIN code that extraction split, so a
    fragment parsed as a value and the address became the first line item.
    Year header detection stops at the first line item, so every real year
    header sat below the cutoff and no year was assigned even once the
    statements were found. The fixture keeps a numeric PIN in its address
    for that reason.
    """
    from src.parsing.field_mapping import map_raw
    from src.parsing.year_assignment import assign_years_multi_sheet

    result = extract_pdfs([FIXTURES_DIR / "synthetic_subtitle_variants.pdf"])
    assert "Balance Sheet (PDF)" in result.sheets, result.statement_not_found
    assert "Statement of Profit and Loss (PDF)" in result.sheets, result.statement_not_found

    combined = assign_years_multi_sheet(
        map_raw(result.sheets), result.sheets, "Fixture Co", "INR"
    )
    assert combined.financials is not None, "no fiscal year was assigned"
    years = {y.fiscal_year: y for y in combined.financials.years}
    assert set(years) == {"FY25", "FY26"}, list(years)

    # Values must land under the right year, not merely be present. The
    # current year is the first value column on this layout.
    assert years["FY26"].revenue == 123341546.0, years["FY26"].revenue
    assert years["FY25"].revenue == 127501741.0, years["FY25"].revenue
    assert years["FY26"].profit_before_tax == 48766302.0, years["FY26"].profit_before_tax

    print("\nsubtitle-variant end-to-end checks passed.")


def check_scanned_pdf_is_reported_not_silently_empty():
    """A scan must say so, rather than looking like "statements not found".

    A real audited PDF arrived as page images with no text layer. Every
    later stage found nothing and the file dropped out of the result
    without explanation, which reads as a parsing bug worth chasing. It is
    not: there is nothing to parse, and no amount of pattern work will
    change that. The two cases have to be distinguishable, because only one
    of them is worth an analyst's time.
    """
    result = extract_pdfs([FIXTURES_DIR / "synthetic_scanned_no_text.pdf"])

    assert len(result.scanned_files) == 1, result.scanned_files
    entry = result.scanned_files[0]
    assert entry["file"] == "synthetic_scanned_no_text.pdf"
    assert entry["pages"] > 0, "a scan still has pages, that is the point"
    assert "OCR" in entry["reason"]
    assert result.sheets == {}

    # A text based document must not be swept up by the same check.
    ok = extract_pdfs([FIXTURES_DIR / "synthetic_combined_statements.pdf"])
    assert ok.scanned_files == [], ok.scanned_files
    assert ok.sheets, "text based fixture stopped extracting"

    print("\nscanned-pdf reporting checks passed.")


def main():
    check_combined_statements()
    check_separate_files()
    check_audited_with_front_matter()
    check_unruled_table_coordinate_fallback()
    check_unruled_table_full_pipeline()
    check_sparse_note_column_does_not_displace_a_year()
    check_subtitle_variants_are_recognized()
    check_subtitle_variant_document_parses_end_to_end()
    check_scanned_pdf_is_reported_not_silently_empty()
    print("\nAll PDF extraction checks passed.")


if __name__ == "__main__":
    main()
