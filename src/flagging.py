"""
Flagging logic.

Takes:
  - ratios dict from ratios.compute_all()
  - company profile dict

Returns:
  - Structured risk summary with color-coded flags, primary risks (ranked by
    severity), and diligence checklist.

Design principle: this is deterministic and templated. No LLM calls, no
free-form generation. Every pointer in the output can be traced back to a
threshold breach and a template string in the profile.
"""

from typing import Optional


# Severity ordering — used to rank primary risks in the summary output.
# Higher number = more severe.
SEVERITY_RANK = {
    "green": 0,
    "amber": 1,
    "red": 2,
    "covenant_breach": 3,
}


def _classify(ratio_name: str, value: Optional[float], thresholds: dict) -> str:
    """Classify a single ratio value against its threshold config.

    Returns one of: 'green', 'amber', 'red', 'covenant_breach', 'no_data'.

    Threshold configs come in two shapes depending on ratio direction:
      - 'higher is worse' (leverage, days): green_below / amber_below defined
      - 'lower is worse' (coverage, liquidity, profitability): red_below /
        amber_below defined
    """
    if value is None:
        return "no_data"

    config = thresholds.get(ratio_name)
    if config is None:
        return "no_data"

    is_covenant = config.get("source") == "covenant"

    # Higher-is-worse ratios
    if "green_below" in config:
        if value < config["green_below"]:
            return "green"
        if value < config["amber_below"]:
            return "amber"
        # At or above amber_below threshold
        return "covenant_breach" if is_covenant else "red"

    # Lower-is-worse ratios
    if "red_below" in config:
        if value < config["red_below"]:
            return "covenant_breach" if is_covenant else "red"
        if value < config["amber_below"]:
            return "amber"
        return "green"

    return "no_data"


def _classify_year(year_ratios: dict, thresholds: dict) -> dict:
    """Classify every ratio in a single year against the profile thresholds."""
    classifications = {}
    for ratio_name, value in year_ratios.items():
        if ratio_name.startswith("_"):
            continue  # internal flags like _tnw_negative
        classifications[ratio_name] = {
            "value": value,
            "status": _classify(ratio_name, value, thresholds),
        }
    return classifications


def _extract_trend_flags(trends: Optional[dict], pointers: dict) -> list[dict]:
    """Turn trend deltas into flag entries with diligence pointers."""
    if trends is None:
        return []

    flags = []

    # Receivables growing faster than revenue = credit-extended growth
    rev_g = trends.get("revenue_growth")
    rec_g = trends.get("receivables_growth")
    if rev_g is not None and rec_g is not None:
        # Flag if receivables grow >1.5x revenue growth (and revenue is growing)
        if rev_g > 0 and rec_g > 1.5 * rev_g:
            flags.append({
                "flag": "receivables_outpacing_revenue",
                "status": "red",
                "detail": f"Receivables grew {rec_g:.1%} vs revenue {rev_g:.1%}",
                "pointer": pointers.get("revenue_vs_receivables", ""),
            })

    # Revenue growing but CFO stagnant/declining = revenue quality flag
    cfo_g = trends.get("cfo_growth")
    if rev_g is not None and cfo_g is not None:
        if rev_g > 0.10 and cfo_g < 0:
            flags.append({
                "flag": "revenue_up_cfo_down",
                "status": "red",
                "detail": f"Revenue grew {rev_g:.1%} but CFO fell {cfo_g:.1%}",
                "pointer": pointers.get("revenue_vs_cfo", ""),
            })

    # EBITDA-to-CFO conversion — persistent gap flags aggressive accounting
    conv = trends.get("ebitda_to_cfo_conversion")
    if conv is not None and conv < 0.6:
        flags.append({
            "flag": "poor_ebitda_cfo_conversion",
            "status": "amber",
            "detail": f"CFO is only {conv:.0%} of EBITDA",
            "pointer": pointers.get("revenue_vs_cfo", ""),
        })

    # Cash conversion cycle worsening by >20% YoY
    ccc_change = trends.get("ccc_change_pct")
    if ccc_change is not None and ccc_change > 0.20:
        flags.append({
            "flag": "ccc_lengthening",
            "status": "red",
            "detail": f"Cash conversion cycle lengthened by {ccc_change:.1%} YoY",
            "pointer": pointers.get("cash_conversion_cycle", ""),
        })

    return flags


def generate_risk_summary(computed_ratios: dict, profile: dict) -> dict:
    """
    Main entry point. Takes output of ratios.compute_all() plus a company
    profile, returns the full risk summary the analyst sees.
    """
    thresholds = profile.get("thresholds", {})
    pointers = profile.get("diligence_pointers", {})

    # Classify latest year
    years_present = computed_ratios["years_present"]
    if not years_present:
        return {"error": "No fiscal year data present"}

    latest_year = years_present[-1]
    latest_ratios = computed_ratios["by_year"][latest_year]
    latest_classification = _classify_year(latest_ratios, thresholds)

    # Collect primary risks — all amber, red, and covenant_breach items
    primary_risks = []
    for ratio_name, classified in latest_classification.items():
        status = classified["status"]
        if status in ("amber", "red", "covenant_breach"):
            primary_risks.append({
                "ratio": ratio_name,
                "value": classified["value"],
                "status": status,
                "severity": SEVERITY_RANK[status],
                "pointer": pointers.get(ratio_name, ""),
                "threshold_source": thresholds.get(ratio_name, {}).get("source", "convention"),
            })

    # Sanity-flag: negative TNW is always a red flag
    if latest_ratios.get("_tnw_negative"):
        primary_risks.append({
            "ratio": "tangible_net_worth",
            "value": "negative",
            "status": "red",
            "severity": SEVERITY_RANK["red"],
            "pointer": "Tangible net worth is negative — intangibles and goodwill exceed equity. "
                      "Verify whether recent write-downs or accumulated losses have eroded book value. "
                      "This changes the Debt/TNW analysis fundamentally — leverage cannot be assessed "
                      "against tangible equity.",
            "threshold_source": "sanity_check",
        })

    # Trend flags (only if 2+ years)
    trend_flags = _extract_trend_flags(computed_ratios.get("trends"), pointers)
    for tf in trend_flags:
        primary_risks.append({
            "ratio": tf["flag"],
            "value": tf["detail"],
            "status": tf["status"],
            "severity": SEVERITY_RANK[tf["status"]],
            "pointer": tf["pointer"],
            "threshold_source": "trend_analysis",
        })

    # Rank by severity, highest first
    primary_risks.sort(key=lambda r: -r["severity"])

    # Build diligence checklist — deduplicated set of pointers from top risks
    diligence_checklist = []
    seen_pointers = set()
    for risk in primary_risks:
        p = risk["pointer"]
        if p and p not in seen_pointers:
            diligence_checklist.append(p)
            seen_pointers.add(p)

    # Two fiscal years being assigned does not mean the trends those years
    # feed could actually be computed. Reporting a bare "yes" off the
    # presence of a trends dict told the analyst the growth-quality signals
    # were available when every one of them could be None for want of
    # inputs, which is the failure this reports honestly instead:
    # "none" when nothing computed, "partial" when only some did.
    coverage = computed_ratios.get("trend_coverage") or {}
    computed_trends = coverage.get("computed", [])
    unavailable_trends = coverage.get("unavailable", [])
    if not computed_trends:
        trend_status = "none"
    elif unavailable_trends:
        trend_status = "partial"
    else:
        trend_status = "full"

    return {
        "company_name": profile.get("company_name"),
        "latest_year": latest_year,
        "years_analyzed": years_present,
        "ratio_panel": latest_classification,
        "primary_risks": primary_risks,
        "diligence_checklist": diligence_checklist,
        "trend_data_available": bool(computed_trends),
        "trend_status": trend_status,
        "trend_coverage": coverage,
    }
