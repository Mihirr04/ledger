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

from .ratios import DERIVED_EBITDA_NOTE, EBITDA_DEPENDENT_RATIOS, RATIO_INPUTS

from .screening import (
    PROVISIONAL_NOTE,
    SCREENING_POINTERS,
    SCREENING_THRESHOLDS,
    UNCLASSIFIED_RATIOS,
)


# Severity ordering, used to rank primary risks in the summary output.
# Higher number means more severe. Screening statuses (good/neutral/bad) and
# covenant statuses (green/amber/red/covenant_breach) rank on the same scale
# so the ranking and checklist code is shared between the two modes. Only
# covenant mode can produce covenant_breach, since a breach is meaningless
# before terms have been agreed.
SEVERITY_RANK = {
    "green": 0,
    "good": 0,
    "amber": 1,
    "neutral": 1,
    "red": 2,
    "bad": 2,
    "covenant_breach": 3,
}

# Statuses that carry no judgment, and so are never ranked or surfaced as a
# risk. Kept distinct from each other on purpose: "no value could be parsed"
# and "deliberately not scored" look identical to an analyst if both render
# as no data, but the first is a parsing problem to chase and the second is
# a considered decision not to judge.
_NON_RANKING_STATUSES = ("value_missing", "unclassified")

# Screening presents good/neutral/bad rather than the traffic light wording,
# because at screening time there is no covenant for a colour to refer to.
_SCREENING_STATUS = {"green": "good", "amber": "neutral", "red": "bad"}


def _classify(ratio_name: str, value: Optional[float], thresholds: dict) -> str:
    """Classify a single ratio value against its threshold config.

    Returns one of: 'green', 'amber', 'red', 'covenant_breach',
    'value_missing', 'unclassified'.

    Threshold configs come in two shapes depending on ratio direction:
      - 'higher is worse' (leverage, days): green_below / amber_below defined
      - 'lower is worse' (coverage, liquidity, profitability): red_below /
        amber_below defined

    Screening configs use good_below/neutral_below and bad_below/
    neutral_below for the same two shapes; both spellings are accepted so a
    threshold table reads in the vocabulary of the mode it belongs to.
    """
    if value is None:
        return "value_missing"

    config = thresholds.get(ratio_name)
    if config is None:
        return "unclassified"

    is_covenant = config.get("source") == "covenant"

    upper_good = config.get("green_below", config.get("good_below"))
    lower_bad = config.get("red_below", config.get("bad_below"))
    middle = config.get("amber_below", config.get("neutral_below"))

    # Higher-is-worse ratios
    if upper_good is not None:
        if value < upper_good:
            return "green"
        if middle is not None and value < middle:
            return "amber"
        # At or above the middle threshold
        return "covenant_breach" if is_covenant else "red"

    # Lower-is-worse ratios
    if lower_bad is not None:
        if value < lower_bad:
            return "covenant_breach" if is_covenant else "red"
        if middle is not None and value < middle:
            return "amber"
        return "green"

    return "unclassified"


def _classify_year(
    year_ratios: dict,
    thresholds: dict,
    screening: bool = False,
    manual_fields: Optional[set] = None,
) -> dict:
    """Classify every ratio in a single year against the threshold table.

    Ratios reading a reconstructed EBITDA are marked basis="derived". The
    number is real and worth showing, but it rests on an assumption the
    statement did not make (that nothing non-operating is buried in the
    expense lines), and an analyst comparing two targets should be able to
    see which of them stated EBITDA and which had it inferred.
    """
    ebitda_basis = year_ratios.get("_ebitda_basis")
    manual_fields = manual_fields or set()

    classifications = {}
    for ratio_name, value in year_ratios.items():
        if ratio_name.startswith("_"):
            continue  # internal flags like _tnw_negative
        status = _classify(ratio_name, value, thresholds)
        if screening:
            status = _SCREENING_STATUS.get(status, status)
        entry = {"value": value, "status": status}
        if ratio_name in EBITDA_DEPENDENT_RATIOS and value is not None and ebitda_basis:
            entry["basis"] = ebitda_basis
        # Which typed-in figures this ratio actually read. Kept separate
        # from basis rather than folded into it: a ratio can rest on a
        # derived EBITDA whose profit before tax was typed in, and both
        # facts matter to whoever reads the number later.
        if value is not None and manual_fields:
            used = sorted(manual_fields & set(RATIO_INPUTS.get(ratio_name, ())))
            if used:
                entry["manual_inputs"] = used
        classifications[ratio_name] = entry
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

    # EBITDA to CFO conversion, a persistent gap flags aggressive accounting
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


def _summarize(
    computed_ratios: dict,
    thresholds: dict,
    pointers: dict,
    screening: bool,
    company_name: Optional[str],
    manual_fields_by_year: Optional[dict] = None,
) -> dict:
    """Shared body of both modes.

    Screening and covenant checking differ only in which threshold table and
    pointer text they read, and in whether a breach status can be produced at
    all. The ranking, deduplication and trend handling are identical, so they
    live here once rather than being forked and drifting apart.
    """
    years_present = computed_ratios["years_present"]
    if not years_present:
        return {"error": "No fiscal year data present"}

    latest_year = years_present[-1]
    latest_ratios = computed_ratios["by_year"][latest_year]
    manual_fields_by_year = manual_fields_by_year or {}
    latest_classification = _classify_year(
        latest_ratios, thresholds, screening=screening,
        manual_fields=set(manual_fields_by_year.get(latest_year, [])),
    )

    worst_status = "bad" if screening else "red"

    # Collect primary risks: everything carrying a judgment worse than good.
    primary_risks = []
    for ratio_name, classified in latest_classification.items():
        status = classified["status"]
        if status in _NON_RANKING_STATUSES or SEVERITY_RANK.get(status, 0) < 1:
            continue
        risk = {
            "ratio": ratio_name,
            "value": classified["value"],
            "status": status,
            "severity": SEVERITY_RANK[status],
            "pointer": pointers.get(ratio_name, ""),
            "threshold_source": thresholds.get(ratio_name, {}).get("source", "convention"),
        }
        # Carried onto the finding too, not just the ratio table, since the
        # findings list is what an analyst reads first and acts on.
        if classified.get("basis"):
            risk["basis"] = classified["basis"]
        if classified.get("manual_inputs"):
            risk["manual_inputs"] = classified["manual_inputs"]
        primary_risks.append(risk)

    # Sanity flag: negative tangible net worth stands on its own, with no
    # threshold behind it, so it is added directly rather than classified.
    if latest_ratios.get("_tnw_negative"):
        primary_risks.append({
            "ratio": "tangible_net_worth",
            "value": "negative",
            "status": worst_status,
            "severity": SEVERITY_RANK[worst_status],
            "pointer": pointers.get(
                "tangible_net_worth",
                "Tangible net worth is negative, meaning intangibles and goodwill exceed "
                "equity. Verify whether write downs or accumulated losses eroded book "
                "value. Leverage measured against tangible equity cannot be interpreted "
                "until this is resolved.",
            ),
            "threshold_source": "sanity_check",
        })

    # Trend flags (only if 2+ years). These need no threshold table and no
    # covenant, which is exactly why they carry their full weight during
    # screening: they read the direction the business is moving, which is
    # available from the statements alone.
    trend_flags = _extract_trend_flags(computed_ratios.get("trends"), pointers)
    for tf in trend_flags:
        status = _SCREENING_STATUS.get(tf["status"], tf["status"]) if screening else tf["status"]
        primary_risks.append({
            "ratio": tf["flag"],
            "value": tf["detail"],
            "status": status,
            "severity": SEVERITY_RANK[status],
            "pointer": tf["pointer"],
            "threshold_source": "trend_analysis",
        })

    # Rank by severity, highest first
    primary_risks.sort(key=lambda r: -r["severity"])

    # Build diligence checklist, deduplicated set of pointers from top risks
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

    # Counts for the status strip at the top of the screening result, so the
    # shape of the answer is readable before any individual ratio is.
    status_counts: dict[str, int] = {}
    for classified in latest_classification.values():
        status_counts[classified["status"]] = status_counts.get(classified["status"], 0) + 1

    ebitda_basis = latest_ratios.get("_ebitda_basis")

    return {
        "company_name": company_name,
        "mode": "screening" if screening else "covenant",
        "ebitda_basis": ebitda_basis,
        "ebitda_basis_note": DERIVED_EBITDA_NOTE if ebitda_basis == "derived" else None,
        "latest_year": latest_year,
        "years_analyzed": years_present,
        "ratio_panel": latest_classification,
        "status_counts": status_counts,
        "primary_risks": primary_risks,
        "diligence_checklist": diligence_checklist,
        "trend_data_available": bool(computed_trends),
        "trend_status": trend_status,
        "trend_coverage": coverage,
    }


def generate_screening_summary(
    computed_ratios: dict,
    company_name: Optional[str] = None,
    manual_fields_by_year: Optional[dict] = None,
) -> dict:
    """Default entry point. First pass screening with no company profile.

    This is what Nandan does first, when a business arrives for
    consideration and no deal or covenant exists yet. Ratios are judged
    against general credit convention, the trend flags apply unchanged
    because none of them reference a covenant, and the output ranks which
    areas need scrutiny before proceeding.

    Deliberately takes no profile argument. Requiring one would imply terms
    exist, and screening happens before that is true.
    """
    summary = _summarize(
        computed_ratios,
        thresholds=SCREENING_THRESHOLDS,
        pointers=SCREENING_POINTERS,
        screening=True,
        company_name=company_name,
        manual_fields_by_year=manual_fields_by_year,
    )
    if "error" in summary:
        return summary

    summary["provisional_note"] = PROVISIONAL_NOTE
    # Ratios shown but deliberately not scored, with the reason attached, so
    # an unscored ratio reads as a decision rather than as a gap.
    summary["unclassified_reasons"] = {
        name: reason
        for name, reason in UNCLASSIFIED_RATIOS.items()
        if summary["ratio_panel"].get(name, {}).get("status") == "unclassified"
    }
    return summary


def generate_risk_summary(
    computed_ratios: dict,
    profile: dict,
    manual_fields_by_year: Optional[dict] = None,
) -> dict:
    """Secondary entry point. Checks against a company's finalized covenants.

    Only meaningful once Nandan has actually negotiated terms for this
    company: the thresholds and pointer text come from that company's term
    sheet, and a covenant_breach status refers to a specific agreed number.
    Running this during initial screening would judge a target against
    another company's deal.
    """
    return _summarize(
        computed_ratios,
        thresholds=profile.get("thresholds", {}),
        pointers=profile.get("diligence_pointers", {}),
        screening=False,
        company_name=profile.get("company_name"),
        manual_fields_by_year=manual_fields_by_year,
    )
