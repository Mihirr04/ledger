"""
End-to-end smoke test.

Uses synthetic financials for a hypothetical distressed D2C company analyzed
against the sample company profile. The goal is to verify:

1. The ratio engine computes the expected values.
2. The flagging layer correctly labels covenant breaches, red, amber, green.
3. Trend flags fire when receivables outpace revenue and CFO stagnates.
4. Diligence checklist is deduplicated and ordered by severity.

No real deal data is used here. All numbers are invented for the test.
"""

import sys
from pathlib import Path

# Make the project importable
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.schema import Financials, YearData
from src.ratios import compute_all
from src.flagging import generate_risk_summary
from profiles.sample_co import SAMPLE_CO_PROFILE


def build_synthetic_financials() -> Financials:
    """Two years of financials for a stressed D2C retailer.

    Numbers designed to trigger multiple flags so we can verify the logic.
    All figures in INR crore.
    """
    fy24 = YearData(
        fiscal_year="FY24",
        revenue=100.0,
        cogs=70.0,
        gross_profit=30.0,
        ebitda=12.0,
        ebit=8.0,
        interest_expense=4.0,
        profit_after_tax=2.0,

        cash_and_equivalents=3.0,
        receivables=10.0,
        inventory=25.0,
        current_assets=40.0,
        fixed_assets=30.0,
        intangible_assets=2.0,
        goodwill=1.0,
        total_assets=73.0,

        payables=15.0,
        short_term_debt=10.0,
        long_term_debt=20.0,
        current_liabilities=30.0,
        shareholders_equity=15.0,

        cash_from_operations=10.0,
        scheduled_principal_repayment=2.0,
    )

    fy25 = YearData(
        fiscal_year="FY25",
        revenue=110.0,          # 10% revenue growth
        cogs=80.0,
        gross_profit=30.0,
        ebitda=10.0,            # EBITDA declining
        ebit=5.0,
        interest_expense=5.0,   # Interest coverage tightening
        profit_after_tax=0.5,

        cash_and_equivalents=1.5,
        receivables=20.0,       # Receivables doubled — outpacing revenue
        inventory=55.0,         # Inventory ballooned — days will exceed 225
        current_assets=76.5,
        fixed_assets=32.0,
        intangible_assets=2.0,
        goodwill=1.0,
        total_assets=111.5,

        payables=20.0,
        short_term_debt=18.0,
        long_term_debt=30.0,
        current_liabilities=45.0,
        shareholders_equity=15.5,  # Barely any equity accretion

        cash_from_operations=3.0,  # CFO fell despite revenue growth — quality flag
        scheduled_principal_repayment=3.0,
    )

    return Financials(
        company_name="Test D2C Co",
        currency="INR crore",
        years=[fy24, fy25],
    )


def print_summary(summary: dict):
    """Pretty-print the risk summary."""
    print(f"\n{'=' * 70}")
    print(f"RISK SUMMARY — {summary['company_name']} (analyzed as {SAMPLE_CO_PROFILE['company_name']})")
    print(f"Latest FY: {summary['latest_year']}  |  Years analyzed: {', '.join(summary['years_analyzed'])}")
    print(f"Trend data available: {summary['trend_data_available']}")
    print('=' * 70)

    print("\n--- RATIO PANEL ---")
    for ratio_name, data in summary["ratio_panel"].items():
        val = data["value"]
        status = data["status"]
        if val is None:
            val_str = "n/a"
        elif abs(val) < 10:
            val_str = f"{val:.3f}"
        else:
            val_str = f"{val:.1f}"
        marker = {
            "green": "  ",
            "amber": "! ",
            "red": "!!",
            "covenant_breach": "XX",
            "no_data": "  ",
        }.get(status, "  ")
        print(f"  {marker}  {ratio_name:25s}  {val_str:>10s}  [{status}]")

    print(f"\n--- PRIMARY RISKS (ranked by severity) ---")
    for i, risk in enumerate(summary["primary_risks"], 1):
        val = risk["value"]
        if isinstance(val, float):
            val_str = f"{val:.3f}" if abs(val) < 10 else f"{val:.1f}"
        else:
            val_str = str(val)
        print(f"\n  [{i}] {risk['ratio']}  =  {val_str}  ({risk['status'].upper()}, source: {risk['threshold_source']})")
        if risk["pointer"]:
            # Wrap at 66 chars for readability
            words = risk["pointer"].split()
            line = "      "
            for word in words:
                if len(line) + len(word) > 72:
                    print(line)
                    line = "      " + word
                else:
                    line += (" " if line != "      " else "") + word
            if line.strip():
                print(line)

    print(f"\n--- DILIGENCE CHECKLIST ({len(summary['diligence_checklist'])} items) ---")
    for i, item in enumerate(summary["diligence_checklist"], 1):
        print(f"\n  {i}. {item}")

    print(f"\n{'=' * 70}\n")


def main():
    financials = build_synthetic_financials()

    print(f"\nAnalyzing: {financials.company_name}")
    print(f"Currency: {financials.currency}")
    print(f"Years present: {[y.fiscal_year for y in financials.years]}")

    computed = compute_all(financials)

    summary = generate_risk_summary(computed, SAMPLE_CO_PROFILE)
    print_summary(summary)


if __name__ == "__main__":
    main()
