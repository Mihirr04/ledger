"""
Ratio engine.

Takes a Financials object, returns a dict of computed ratios. Any ratio whose
inputs are missing is returned as None rather than raising — the flagging layer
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


def compute_year_ratios(year: YearData) -> dict:
    """Compute the full ratio panel for a single year."""
    tnw = year.tangible_net_worth()
    total_debt = year.compute_total_debt()

    ratios = {
        # Leverage
        "debt_to_tnw": _safe_div(total_debt, tnw),
        "debt_to_ebitda": _safe_div(total_debt, year.ebitda),
        "debt_to_assets": _safe_div(total_debt, year.total_assets),

        # Coverage
        "interest_coverage": _safe_div(year.ebitda, year.interest_expense),
        "dscr": _safe_div(
            year.ebitda,
            (year.interest_expense or 0) + (year.scheduled_principal_repayment or 0)
            if (year.interest_expense is not None or year.scheduled_principal_repayment is not None)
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
        "ebitda_margin": _safe_div(year.ebitda, year.revenue),
        "roce": _safe_div(
            year.ebit,
            (year.total_assets - year.current_liabilities) if (year.total_assets is not None and year.current_liabilities is not None) else None
        ),
    }

    # Cash conversion cycle — derived from the three components
    inv_d = ratios["inventory_days"]
    rec_d = ratios["receivable_days"]
    pay_d = ratios["payable_days"]
    if inv_d is not None and rec_d is not None and pay_d is not None:
        ratios["cash_conversion_cycle"] = inv_d + rec_d - pay_d
    else:
        ratios["cash_conversion_cycle"] = None

    # Sanity flag: negative tangible net worth is a standalone red flag
    ratios["_tnw_negative"] = (tnw is not None and tnw <= 0)

    return ratios


def compute_trend_ratios(latest: YearData, prior: YearData) -> dict:
    """Trend deltas — only meaningful with 2+ years of data.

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
    if latest.ebitda is not None and latest.cash_from_operations is not None and latest.ebitda > 0:
        trends["ebitda_to_cfo_conversion"] = latest.cash_from_operations / latest.ebitda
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
                if year is not None and getattr(year, input_field, None) is None:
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
