"""
Full pipeline end-to-end test: raw_extract -> field_mapping -> year
assignment -> ratios.compute_all -> flagging.generate_risk_summary.

Unlike tests/test_end_to_end.py, which hand-builds a Financials object to
prove the ratio engine and flagging logic are correct, this test proves the
parsing pipeline actually produces a valid Financials object from files on
disk. It models a realistic upload: an analyst provides a P&L + Balance
Sheet workbook and a separate cash flow CSV for the same company, and the
pipeline has to merge them into one set of years.

No real deal data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.raw_extract import extract_raw
from src.parsing.field_mapping import map_raw
from src.parsing.year_assignment import assign_years_multi_sheet
from src.ratios import compute_all
from src.flagging import generate_risk_summary
from profiles.sample_co import SAMPLE_CO_PROFILE

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def run_pipeline(company_name: str, currency: str):
    raw_statements = extract_raw(FIXTURES_DIR / "synthetic_sme_statements.xlsx")
    raw_cashflow = extract_raw(FIXTURES_DIR / "synthetic_cash_flow.csv")
    raw_sheets = {**raw_statements, **raw_cashflow}

    mapped_sheets = map_raw(raw_sheets)

    combined = assign_years_multi_sheet(mapped_sheets, raw_sheets, company_name, currency)
    return combined


def main():
    combined = run_pipeline("Test D2C Co (parsed)", "INR crore")

    assert not combined.sheets_needing_manual_year_assignment, combined.sheets_needing_manual_year_assignment
    assert not combined.conflicts, combined.conflicts

    financials = combined.financials
    assert financials is not None
    assert [y.fiscal_year for y in financials.years] == ["FY23", "FY24"]

    fy24 = financials.years[1]
    # Merged from three different sheets across two different files.
    assert fy24.revenue == 124500000.0                    # P&L
    assert fy24.receivables == 11000000.0                 # Balance Sheet
    assert fy24.cash_from_operations == 5800000.0          # Cash Flow CSV
    assert fy24.scheduled_principal_repayment == 1800000.0  # Cash Flow CSV

    print(f"\nParsed Financials for {financials.company_name} ({financials.currency})")
    print(f"Years: {[y.fiscal_year for y in financials.years]}")

    computed = compute_all(financials)
    print(f"\nRatios computed for {computed['years_present']}:")
    for year, ratios in computed["by_year"].items():
        print(f"  {year}: {ratios}")

    # A handful of ratios should have made it through the full pipeline.
    fy24_ratios = computed["by_year"]["FY24"]
    assert fy24_ratios["debt_to_ebitda"] is not None
    assert fy24_ratios["inventory_days"] is not None
    assert fy24_ratios["receivable_days"] is not None
    assert fy24_ratios["cash_conversion_cycle"] is not None

    summary = generate_risk_summary(computed, SAMPLE_CO_PROFILE)
    print(f"\nRisk summary for {summary['company_name']} (latest FY: {summary['latest_year']})")
    print(f"Primary risks: {len(summary['primary_risks'])}")
    for risk in summary["primary_risks"]:
        print(f"  [{risk['status'].upper()}] {risk['ratio']} = {risk['value']}")
    print(f"Diligence checklist items: {len(summary['diligence_checklist'])}")

    assert summary["latest_year"] == "FY24"
    assert summary["years_analyzed"] == ["FY23", "FY24"]
    assert len(summary["primary_risks"]) > 0
    assert len(summary["diligence_checklist"]) > 0

    print("\nFull pipeline (raw_extract -> field_mapping -> year_assignment -> "
          "compute_all -> generate_risk_summary) ran end-to-end on parsed data.")


if __name__ == "__main__":
    main()
