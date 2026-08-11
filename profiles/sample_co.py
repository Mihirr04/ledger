"""
Sample Co — placeholder company profile.

This is not a real deal. Every number and pointer below is invented for
demo and test purposes so the repo is runnable end-to-end (tests, the
/profiles endpoint, the frontend picker) without any real covenant data
ever being committed. Real company profiles are kept in local files that
match `profiles/*.py` but are individually gitignored (see profiles/__init__.py
and .gitignore) — they never leave the local machine or the deployment.
"""

SAMPLE_CO_PROFILE = {
    "company_name": "Sample Textiles Co",
    "sector_tag": "manufacturing",  # metadata only; not used for logic in v1
    "deal_type": "term_loan",
    "facility_size_inr_lakh": 200,

    # Invented covenant thresholds, illustrative only.
    "covenants": {
        "debt_to_tnw_max": 2.5,
        "inventory_days_max": 180,
        "receivable_days_max": 60,
        "escrow_cash_coverage_min": 1.1,
    },

    "thresholds": {
        "debt_to_tnw": {
            "green_below": 1.5,
            "amber_below": 2.5,   # covenant ceiling
            "source": "covenant",
        },
        "debt_to_ebitda": {
            "green_below": 2.0,
            "amber_below": 3.5,
            "source": "convention",
        },
        "interest_coverage": {
            "red_below": 2.0,
            "amber_below": 3.5,
            "source": "convention",
        },
        "dscr": {
            "red_below": 1.1,   # covenant floor
            "amber_below": 1.3,
            "source": "covenant",
        },
        "current_ratio": {
            "red_below": 0.9,
            "amber_below": 1.3,
            "source": "convention",
        },
        "quick_ratio": {
            "red_below": 0.5,
            "amber_below": 0.8,
            "source": "convention",
        },
        "inventory_days": {
            "green_below": 90,
            "amber_below": 180,   # covenant ceiling
            "source": "covenant",
        },
        "receivable_days": {
            "green_below": 40,
            "amber_below": 60,    # covenant ceiling
            "source": "covenant",
        },
        "roce": {
            "red_below": 0.06,
            "amber_below": 0.12,
            "source": "convention",
        },
    },

    # Generic pointer text, deliberately not tied to any real deal's facts.
    "diligence_pointers": {
        "debt_to_tnw": (
            "Debt/TNW is at or above the covenant ceiling. Verify tangible asset quality "
            "and whether any equity infusion is committed to bring leverage back in range."
        ),
        "inventory_days": (
            "Inventory days approaching or exceeding the covenant ceiling. Request an ageing "
            "bucket breakdown and check whether slow-moving stock is accumulating."
        ),
        "receivable_days": (
            "Receivable days at or above the covenant ceiling. Check customer concentration "
            "and whether recent revenue growth is credit-extended."
        ),
        "dscr": (
            "Debt service coverage at or below the covenant floor. Verify cash buffers and "
            "stress DSCR under a downside EBITDA scenario."
        ),
        "interest_coverage": (
            "Interest coverage is thin. Stress test against a rate rise and check the debt "
            "maturity ladder for near-term refinancing risk."
        ),
        "current_ratio": (
            "Liquidity is tight. Verify supplier credit terms and near-term debt maturities."
        ),
        "quick_ratio": (
            "Non-inventory liquidity is weak relative to the current ratio. Verify inventory "
            "ageing and any recent write-downs."
        ),
        "debt_to_ebitda": (
            "Leverage relative to cash generation is elevated. Verify EBITDA quality for "
            "one-time items or related-party revenue before relying on this ratio."
        ),
        "roce": (
            "Return on capital is below a reasonable cost-of-capital benchmark. Reconsider "
            "whether the deal structure needs stronger covenants."
        ),
        "cash_conversion_cycle": (
            "Working capital cycle is lengthening. Cross-check against receivable and "
            "inventory ageing separately."
        ),
        "revenue_vs_receivables": (
            "Receivables are growing faster than revenue, a sign growth may be funded by "
            "credit extension to customers. Verify collection quality."
        ),
        "revenue_vs_cfo": (
            "Revenue is growing but cash from operations is not keeping pace. Verify revenue "
            "recognition policy and working capital investment."
        ),
    },

    "baseline_ratios_at_close": {},
}
