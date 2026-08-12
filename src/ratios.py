"""
Ratio engine.

Takes a Financials object, returns a dict of computed ratios. Any ratio whose
inputs are missing is returned as None rather than raising. The flagging layer
decides how to handle missing data.

Design principle: this module is pure computation. No thresholds, no flags,
no natural language output. That belongs in flagging.py.
"""

from typing import Optional
from .schema import Financials, YearData


def _safe_div(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    """Divide, returning None if either input is None or denominator is zero/negative.

    Negative denominators produce None for ratios where the sign convention would
    be misleading (e.g. Debt/TNW with negative TNW is a red flag on its own, not
    a ratio to report).
    """
    if numerator is None or denominator is None:
        return None
    if denominator <= 0:
        return None
    return numerator / denominator


def _days(component: Optional[float], base: Optional[float]) -> Optional[float]:
    """Working capital cycle days: (component / base) * 365."""
    ratio = _safe_div(component, base)
    if ratio is None:
        return None
    return ratio * 365


# Ratios that read EBITDA, and so inherit whether it was reported on the
# statement or derived from PBT + finance costs + depreciation. Listed here
# so the flagging layer can mark them without re-deriving that knowledge.
EBITDA_DEPENDENT_RATIOS = ("debt_to_ebitda", "interest_coverage", "dscr", "ebitda_margin")

DERIVED_EBITDA_NOTE = (
    "EBITDA was not stated on the P&L, so it is derived as profit before tax "
    "plus finance costs plus depreciation and amortisation. That assumes no "
    "other non-operating items sit inside the expense lines, so treat ratios "
    "built on it as indicative and confirm against the notes."
)


# Every schema field each ratio can read, including the alternatives it
# will fall back on (total_debt or its two components, a reported EBITDA or
# the three lines it can be rebuilt from). Deliberately a superset: it
# answers "could filling this field in help" and "did a typed-in figure
# reach this ratio", and being generous is right for both. A missing entry
# here would silently under-report both.
RATIO_INPUTS = {
    "debt_to_tnw": ("total_debt", "short_term_debt", "long_term_debt",
                    "shareholders_equity", "intangible_assets", "goodwill"),
    "debt_to_ebitda": ("total_debt", "short_term_debt", "long_term_debt",
                       "ebitda", "profit_before_tax", "interest_expense", "depreciation"),
    "debt_to_assets": ("total_debt", "short_term_debt", "long_term_debt", "total_assets"),
    "interest_coverage": ("ebitda", "profit_before_tax", "interest_expense", "depreciation"),
    "dscr": ("ebitda", "profit_before_tax", "interest_expense", "depreciation",
             "scheduled_principal_repayment"),
    "current_ratio": ("current_assets", "current_liabilities"),
    "quick_ratio": ("current_assets", "inventory", "current_liabilities"),
    "inventory_days": ("inventory", "cogs"),
    "receivable_days": ("receivables", "revenue"),
    "payable_days": ("payables", "cogs"),
    "ebitda_margin": ("ebitda", "profit_before_tax", "interest_expense",
                      "depreciation", "revenue"),
    "roce": ("ebit", "total_assets", "current_liabilities"),
    "cash_conversion_cycle": ("inventory", "cogs", "receivables", "revenue", "payables"),
}


def ratios_unlocked_by(field_name: str) -> list[str]:
    """Which ratios read this field. Drives the "unlocks" hint in the UI."""
    return sorted(name for name, inputs in RATIO_INPUTS.items() if field_name in inputs)


def compute_year_ratios(year: YearData) -> dict:
    """Compute the full ratio panel for a single year."""
    tnw = year.tangible_net_worth()
    total_debt = year.compute_total_debt()
    # Reported where the statement says so, otherwise reconstructed. See
    # schema.effective_ebitda for why a partial reconstruction is refused.
    ebitda = year.effective_ebitda()

    ratios = {
        # Leverage
        "debt_to_tnw": _safe_div(total_debt, tnw),
        "debt_to_ebitda": _safe_div(total_debt, ebitda),
        "debt_to_assets": _safe_div(total_debt, year.total_assets),

        # Coverage
        "interest_coverage": _safe_div(ebitda, year.interest_expense),
        # Debt service is interest plus scheduled principal, and both are
        # required. Falling back to whichever one was mapped used to look
        # forgiving but produced a number that was not DSCR: with only
        # interest known the denominator is the interest bill, so DSCR came
        # out identical to interest coverage above and surfaced as a second
        # finding restating the first. With only principal known it would
        # understate debt service and overstate coverage, which is worse
        # than blank. A missing input here leaves the ratio None, which the
        # flagging layer reports as no data, correctly: the figure was not
        # found on the statement rather than deliberately left unscored.
        "dscr": _safe_div(
            ebitda,
            year.interest_expense + year.scheduled_principal_repayment
            if (year.interest_expense is not None and year.scheduled_principal_repayment is not None)
            else None
        ),

        # Liquidity
        "current_ratio": _safe_div(year.current_assets, year.current_liabilities),
        "quick_ratio": _safe_div(
            (year.current_assets - year.inventory) if (year.current_assets is not None and year.inventory is not None) else None,
            year.current_liabilities
        ),

        # Working capital cycle
        "inventory_days": _days(year.inventory, year.cogs),
        "receivable_days": _days(year.receivables, year.revenue),
        "payable_days": _days(year.payables, year.cogs),

        # Profitability
        "ebitda_margin": _safe_div(ebitda, year.revenue),
        "roce": _safe_div(
            year.ebit,
            (year.total_assets - year.current_liabilities) if (year.total_assets is not None and year.current_liabilities is not None) else None
        ),
    }

    # Cash conversion cycle, derived from the three components
    inv_d = ratios["inventory_days"]
    rec_d = ratios["receivable_days"]
    pay_d = ratios["payable_days"]
    if inv_d is not None and rec_d is not None and pay_d is not None:
        ratios["cash_conversion_cycle"] = inv_d + rec_d - pay_d
    else:
        ratios["cash_conversion_cycle"] = None

    # Sanity flag: negative tangible net worth is a standalone red flag
    ratios["_tnw_negative"] = (tnw is not None and tnw <= 0)
    # "reported" | "derived" | None, so the flagging layer can mark the
    # ratios above that read EBITDA without re-deriving how it was obtained.
    ratios["_ebitda_basis"] = year.ebitda_basis()

    return ratios


def compute_trend_ratios(latest: YearData, prior: YearData) -> dict:
    """Trend deltas, only meaningful with 2+ years of data.

    These are the growth-quality signals: revenue vs receivables, revenue vs
    cash from operations, EBITDA vs CFO. Divergence in any of these is a
    diligence flag on its own.
    """
    trends = {}

    # Revenue growth
    if latest.revenue is not None and prior.revenue is not None and prior.revenue > 0:
        trends["revenue_growth"] = (latest.revenue - prior.revenue) / prior.revenue
    else:
        trends["revenue_growth"] = None

    # Receivables growth
    if latest.receivables is not None and prior.receivables is not None and prior.receivables > 0:
        trends["receivables_growth"] = (latest.receivables - prior.receivables) / prior.receivables
    else:
        trends["receivables_growth"] = None

    # CFO growth
    if latest.cash_from_operations is not None and prior.cash_from_operations is not None and prior.cash_from_operations > 0:
        trends["cfo_growth"] = (latest.cash_from_operations - prior.cash_from_operations) / prior.cash_from_operations
    else:
        trends["cfo_growth"] = None

    # EBITDA-to-CFO conversion for latest year
    latest_ebitda = latest.effective_ebitda()
    if latest_ebitda is not None and latest.cash_from_operations is not None and latest_ebitda > 0:
        trends["ebitda_to_cfo_conversion"] = latest.cash_from_operations / latest_ebitda
    else:
        trends["ebitda_to_cfo_conversion"] = None

    # Working capital cycle trend
    latest_ratios = compute_year_ratios(latest)
    prior_ratios = compute_year_ratios(prior)
    if latest_ratios["cash_conversion_cycle"] is not None and prior_ratios["cash_conversion_cycle"] is not None:
        prior_ccc = prior_ratios["cash_conversion_cycle"]
        if prior_ccc > 0:
            trends["ccc_change_pct"] = (latest_ratios["cash_conversion_cycle"] - prior_ccc) / prior_ccc
        else:
            trends["ccc_change_pct"] = None
    else:
        trends["ccc_change_pct"] = None

    return trends


# Which schema fields each trend needs, for reporting why a trend could not
# be computed. Two fiscal years being present is not the same as those years
# holding the inputs a trend actually reads, and the difference has to reach
# the analyst: a trend panel that silently omits a line looks identical to
# one where the line was computed and happened to be flat.
_TREND_INPUTS = {
    "revenue_growth": ("revenue",),
    "receivables_growth": ("receivables",),
    "cfo_growth": ("cash_from_operations",),
    "ebitda_to_cfo_conversion": ("ebitda", "cash_from_operations"),
    "ccc_change_pct": ("inventory", "cogs", "receivables", "revenue", "payables"),
}


def _input_present(year: YearData, field: str) -> bool:
    """Whether a trend input is available, counting a derivable one as present.

    Reading the raw attribute would report EBITDA as missing on any
    statement that never stated it, even when it was reconstructed and the
    trend could have been computed from it. That would send an analyst
    hunting for a line the parser did not actually need.
    """
    if field == "ebitda":
        return year.effective_ebitda() is not None
    return getattr(year, field, None) is not None


def _trend_coverage(trends: Optional[dict], latest: Optional[YearData], prior: Optional[YearData]) -> dict:
    """Report which trends computed, and name the missing inputs for the rest.

    Kept in the computation layer rather than the flagging layer because it
    is a statement of fact about the parsed data, not a judgment about it.
    """
    if trends is None:
        return {
            "computed": [],
            "unavailable": [],
            "reason": "Fewer than two fiscal years were assigned, so no trend can be computed.",
        }

    computed, unavailable = [], []
    for name, value in trends.items():
        if value is not None:
            computed.append(name)
            continue
        missing = []
        for input_field in _TREND_INPUTS.get(name, ()):
            for year in (latest, prior):
                if year is not None and not _input_present(year, input_field):
                    missing.append(f"{input_field} ({year.fiscal_year})")
        unavailable.append({"trend": name, "missing_inputs": sorted(set(missing))})

    return {"computed": computed, "unavailable": unavailable, "reason": None}


def compute_all(financials: Financials) -> dict:
    """Top-level entry point. Returns:
    {
        "by_year": { "FY24": {...ratios...}, "FY25": {...} },
        "trends": {...} or None,
        "trend_coverage": {"computed": [...], "unavailable": [...]},
        "years_present": [...]
    }
    """
    by_year = {}
    for year in financials.years:
        by_year[year.fiscal_year] = compute_year_ratios(year)

    trends = None
    if financials.has_trend_data():
        trends = compute_trend_ratios(financials.latest(), financials.prior())

    coverage = _trend_coverage(trends, financials.latest(), financials.prior())

    return {
        "by_year": by_year,
        "trends": trends,
        "trend_coverage": coverage,
        "years_present": [y.fiscal_year for y in financials.years],
    }
