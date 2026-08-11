"""
Full PDF pipeline end-to-end test: pdf_extract -> field_mapping -> year
assignment -> ratios.compute_all -> flagging.generate_risk_summary.

Mirrors tests/test_pipeline_end_to_end.py (the Excel/CSV version) but
proves the same thing for PDF uploads: a single combined-statements PDF
(Balance Sheet, P&L, and Cash Flow all in one file, in sequence) produces a
valid Financials object and a full risk summary, using the exact same
downstream layers the Excel/CSV path uses. pdf_extract.py's only job is
turning PDF pages into the same RawSheet shape raw_extract.py produces;
everything after that is proven-shared code.

No real deal data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.pdf_extract import extract_pdfs
from src.parsing.field_mapping import map_raw
from src.parsing.year_assignment import assign_years_multi_sheet
from src.ratios import compute_all
from src.flagging import generate_risk_summary
from profiles.sample_co import SAMPLE_CO_PROFILE

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def run_pipeline(company_name: str, currency: str):
    result = extract_pdfs([FIXTURES_DIR / "synthetic_combined_statements.pdf"])
    assert result.statement_not_found == [], result.statement_not_found
    assert result.unresolved_pages == [], result.unresolved_pages

    mapped_sheets = map_raw(result.sheets)
    combined = assign_years_multi_sheet(mapped_sheets, result.sheets, company_name, currency)
    return combined


def main():
    combined = run_pipeline("Test Auditee Co (parsed from PDF)", "INR")

    assert not combined.sheets_needing_manual_year_assignment, combined.sheets_needing_manual_year_assignment
    assert not combined.conflicts, combined.conflicts

    financials = combined.financials
    assert financials is not None
    assert [y.fiscal_year for y in financials.years] == ["FY23", "FY24"]

    fy24 = financials.years[1]
    # Merged from three different statement pages within the one PDF.
    assert fy24.revenue == 150000000.0                       # P&L page
    assert fy24.receivables == 12500000.0                     # Balance Sheet page
    assert fy24.cash_from_operations == 6500000.0              # Cash Flow page
    assert fy24.scheduled_principal_repayment == 2000000.0     # Cash Flow page

    print(f"\nParsed Financials for {financials.company_name} ({financials.currency})")
    print(f"Years: {[y.fiscal_year for y in financials.years]}")

    computed = compute_all(financials)
    print(f"\nRatios computed for {computed['years_present']}:")
    for year, ratios in computed["by_year"].items():
        print(f"  {year}: {ratios}")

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

    print("\nFull PDF pipeline (pdf_extract -> field_mapping -> year_assignment -> "
          "compute_all -> generate_risk_summary) ran end-to-end on parsed data.")


if __name__ == "__main__":
    main()
