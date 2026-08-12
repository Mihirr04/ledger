"""
Smoke test for the label -> schema field mapping layer.

Runs extract_raw() + map_raw() against the synthetic fixtures and prints
what came out, so the mapping can be eyeballed the same way raw extraction
was before this layer got built on top of it. Also asserts the three paths
that matter: exact alias hits, fuzzy fallback on near-miss spellings (with
its confidence score), and manual review for labels that don't have a
reasonable schema field rather than a wrong silent guess.

No real Nandan data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.raw_extract import extract_raw
from src.parsing.field_mapping import map_raw, FUZZY_CONFIDENCE_THRESHOLD

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def print_mapped_sheet(mapped_sheet):
    print(f"\n--- Sheet: {mapped_sheet.sheet_name} ---")
    for item in mapped_sheet.mapped_items:
        field_str = item.schema_field or "UNMAPPED"
        print(f"  row {item.row_index:3d}  {item.raw_label:42s}  ->  {field_str:22s}  "
              f"[{item.method}, confidence={item.confidence:.2f}]  {item.values}")
        if item.review_reason:
            print(f"        review: {item.review_reason}")

    review = mapped_sheet.needs_review
    if review:
        print(f"\n  {len(review)} item(s) need manual review: {[i.raw_label for i in review]}")


def check_sme_statements():
    """Existing statement fixtures should map cleanly via exact aliases."""
    raw = extract_raw(FIXTURES_DIR / "synthetic_sme_statements.xlsx")
    mapped = map_raw(raw)

    for sheet in mapped.values():
        print_mapped_sheet(sheet)

    pnl_fields = {i.raw_label: i.schema_field for i in mapped["P&L"].mapped_items}
    assert pnl_fields["Revenue from Operations"] == "revenue"
    assert pnl_fields["EBITDA"] == "ebitda"
    assert pnl_fields["Finance Costs"] == "interest_expense"
    assert pnl_fields["Profit for the Year"] == "profit_after_tax"

    bs_fields = {i.raw_label: i.schema_field for i in mapped["Balance Sheet"].mapped_items}
    assert bs_fields["Trade Receivables"] == "receivables"
    assert bs_fields["Inventories"] == "inventory"
    assert bs_fields["Trade Payables"] == "payables"
    assert bs_fields["Long Term Borrowings"] == "long_term_debt"
    assert bs_fields["Total Assets"] == "total_assets"

    # Labels with no 1:1 schema field (they're components, not a combined
    # total) should NOT get force-mapped to something that looks close.
    assert bs_fields["Share Capital"] is None
    assert bs_fields["Reserves and Surplus"] is None

    # Regression: "Other Current Liabilities" scores 0.88 against "total
    # current liabilities" on character similarity alone (pure containment),
    # but it's a component, not the aggregate. Must not get auto-mapped.
    other_cl = next(i for i in mapped["Balance Sheet"].mapped_items if i.raw_label == "Other Current Liabilities")
    assert other_cl.schema_field is None
    assert other_cl.method == "manual_review"

    print("\nsynthetic_sme_statements.xlsx mapping checks passed.")


def check_alt_labels():
    """Fixture built specifically to exercise fuzzy fallback + manual review."""
    raw = extract_raw(FIXTURES_DIR / "synthetic_alt_labels_statement.csv")
    mapped = map_raw(raw)
    sheet = mapped["synthetic_alt_labels_statement"]
    print_mapped_sheet(sheet)

    by_label = {i.raw_label: i for i in sheet.mapped_items}

    # Exact alias hits
    assert by_label["Sundry Debtors"].schema_field == "receivables"
    assert by_label["Sundry Debtors"].method == "exact_alias"
    assert by_label["Sundry Debtors"].confidence == 1.0

    assert by_label["Debt (Long + Short Term)"].schema_field == "total_debt"
    assert by_label["Debt (Long + Short Term)"].method == "exact_alias"

    # Fuzzy fallback: near-miss spelling/pluralization, not in the alias table
    recv = by_label["Trade Recievables"]
    assert recv.schema_field == "receivables"
    assert recv.method == "fuzzy"
    assert recv.confidence >= FUZZY_CONFIDENCE_THRESHOLD

    borrowing = by_label["Total Borrowing"]
    assert borrowing.schema_field == "total_debt"
    assert borrowing.method == "fuzzy"
    assert borrowing.confidence >= FUZZY_CONFIDENCE_THRESHOLD

    # Manual review: no reasonable schema field, must not be force-mapped
    misc = by_label["Miscellaneous Expenditure Not Written Off"]
    assert misc.schema_field is None
    assert misc.method == "manual_review"
    assert misc.confidence < FUZZY_CONFIDENCE_THRESHOLD

    loans = by_label["Loans and Advances (Unsecured)"]
    assert loans.schema_field is None
    assert loans.method == "manual_review"

    assert len(sheet.needs_review) == 2

    print("\nsynthetic_alt_labels_statement.csv mapping checks passed.")


def check_cash_flow():
    raw = extract_raw(FIXTURES_DIR / "synthetic_cash_flow.csv")
    mapped = map_raw(raw)
    sheet = mapped["synthetic_cash_flow"]
    print_mapped_sheet(sheet)

    by_label = {i.raw_label: i.schema_field for i in sheet.mapped_items}
    assert by_label["Cash from Operations"] == "cash_from_operations"
    assert by_label["Scheduled Principal Repayment"] == "scheduled_principal_repayment"
    assert by_label["Net Increase in Cash"] is None  # not a schema field, correctly unmapped

    print("\nsynthetic_cash_flow.csv mapping checks passed.")


def check_cash_flow_sections_do_not_cross_map():
    """The three cash flow section lines must never map onto each other.

    Regression test. Adding aliases for the "(A)" suffixed operating line
    made the investing line fuzzy-match cash_from_operations at 0.91 and
    the financing line at 0.87, both over the 0.85 threshold, because the
    three section totals are near-identical strings differing in one word.
    Financing cash flow silently arriving as operating cash flow would feed
    DSCR and the CFO trends a number from the wrong section while looking
    entirely plausible in the output.
    """
    from src.parsing.field_mapping import map_label

    operating = map_label("Net cash (used in) Operating activities (A)")
    assert operating.schema_field == "cash_from_operations", operating
    assert operating.method == "exact_alias", operating

    for label in (
        "Net cash generated from / (used in) Investing activities (B)",
        "Net cash generated from Financing Activities (C)",
        "Net cash used in investing activities",
        "Net cash from financing activities",
    ):
        result = map_label(label)
        assert result.schema_field is None, f"{label!r} mapped to {result.schema_field}"
        assert result.method == "manual_review", f"{label!r} -> {result.method}"
        assert "section" in (result.review_reason or "").lower(), result.review_reason

    # The guard must not fire when both sides name the same section, or the
    # operating aliases themselves would stop working.
    same_section = map_label("Net cash generated from operating activities")
    assert same_section.schema_field == "cash_from_operations", same_section

    print("\ncash-flow section cross-mapping checks passed.")


def main():
    check_sme_statements()
    check_alt_labels()
    check_cash_flow()
    check_cash_flow_sections_do_not_cross_map()
    print("\nAll field mapping checks passed.")


if __name__ == "__main__":
    main()
