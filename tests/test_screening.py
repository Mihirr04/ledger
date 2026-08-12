"""
Checks for the default screening path.

Screening runs before any deal exists, so it takes no company profile and
judges against general credit convention. The checks below pin the parts
that are easy to regress: that no covenant status can escape into a
screening result, that a ratio deliberately left unscored stays visibly
distinct from one whose value was never parsed, and that the same figure
classifies differently under screening than under a specific company's
covenants, which is the entire reason the two modes are separate.

No real deal data is used. Figures below are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.flagging import generate_risk_summary, generate_screening_summary
from src.ratios import compute_all
from src.schema import Financials, YearData
from src.screening import SCREENING_POINTERS, SCREENING_THRESHOLDS, UNCLASSIFIED_RATIOS


def _financials(*years):
    return Financials(company_name="Target", currency="INR lakh", years=list(years))


def _healthy_year(fiscal_year="FY25", **overrides):
    base = dict(
        revenue=1000.0, cogs=600.0, ebitda=150.0, ebit=120.0,
        interest_expense=30.0, depreciation=30.0, profit_after_tax=60.0,
        receivables=100.0, inventory=80.0, payables=90.0,
        current_assets=400.0, current_liabilities=200.0,
        total_assets=900.0, shareholders_equity=500.0,
        short_term_debt=100.0, long_term_debt=150.0,
        cash_from_operations=140.0,
    )
    base.update(overrides)
    return YearData(fiscal_year=fiscal_year, **base)


def check_screening_needs_no_profile():
    """The default path must run on statements alone."""
    summary = generate_screening_summary(compute_all(_financials(_healthy_year())))

    assert summary["mode"] == "screening"
    assert summary["company_name"] is None or isinstance(summary["company_name"], str)
    assert summary["provisional_note"], "screening must carry the pending review note"

    print("\n=== screening ratio panel ===")
    for name, entry in summary["ratio_panel"].items():
        print(f"  {name:<24} {entry['value']} {entry['status']}")

    print("\nscreening-needs-no-profile check passed.")


def check_no_covenant_status_in_screening():
    """A breach refers to an agreed number, so screening cannot produce one.

    Worth pinning rather than assuming: both modes share the classification
    body, and the only thing stopping a covenant status reaching a screening
    result is that the screening threshold table declares no covenant
    sources. A profile-shaped dict leaking in here would be silent.
    """
    # Deliberately awful figures, to push every classified ratio to its worst.
    bad = _healthy_year(
        ebitda=5.0, ebit=2.0, interest_expense=90.0, receivables=900.0,
        current_assets=80.0, current_liabilities=400.0, inventory=60.0,
        shareholders_equity=20.0, short_term_debt=400.0, long_term_debt=300.0,
        cash_from_operations=1.0,
    )
    summary = generate_screening_summary(compute_all(_financials(bad)))

    statuses = {entry["status"] for entry in summary["ratio_panel"].values()}
    assert "covenant_breach" not in statuses, statuses
    assert statuses <= {"good", "neutral", "bad", "unclassified", "value_missing"}, statuses
    assert {r["status"] for r in summary["primary_risks"]} <= {"neutral", "bad"}

    # Every threshold in the screening table must be convention sourced, which
    # is what keeps real negotiated numbers out of a committed file.
    for name, config in SCREENING_THRESHOLDS.items():
        assert config.get("source") == "convention", f"{name} is not convention sourced"

    print("\nno-covenant-status-in-screening check passed.")


def check_unscored_is_distinct_from_missing():
    """"Not scored" and "no data" must not collapse into each other.

    One is a decision not to judge a ratio without sector context, the other
    is a figure the parser never recovered and should be chased. Rendering
    both as no data would hide a parsing problem behind a design choice.
    """
    year = _healthy_year()
    year.payables = None  # value genuinely missing
    summary = generate_screening_summary(compute_all(_financials(year)))
    panel = summary["ratio_panel"]

    assert panel["inventory_days"]["status"] == "unclassified", panel["inventory_days"]
    assert panel["inventory_days"]["value"] is not None
    assert panel["payable_days"]["status"] == "value_missing", panel["payable_days"]

    # Every deliberately unscored ratio carries its reason, and only when it
    # actually came out unscored rather than merely unparsed.
    for name in summary["unclassified_reasons"]:
        assert panel[name]["status"] == "unclassified", name
        assert name in UNCLASSIFIED_RATIOS
    assert "inventory_days" in summary["unclassified_reasons"]
    assert "payable_days" not in summary["unclassified_reasons"]

    # Unscored ratios are never ranked as something to look at.
    assert all(r["ratio"] != "inventory_days" for r in summary["primary_risks"])

    print("\nunscored-vs-missing check passed.")


def check_trend_flags_apply_without_a_covenant():
    """Trend flags need no covenant, so they carry full weight when screening."""
    prior = _healthy_year("FY24", revenue=1000.0, receivables=100.0, cash_from_operations=140.0)
    latest = _healthy_year("FY25", revenue=1200.0, receivables=260.0, cash_from_operations=140.0)
    summary = generate_screening_summary(compute_all(_financials(prior, latest)))

    flagged = {r["ratio"] for r in summary["primary_risks"]}
    assert "receivables_outpacing_revenue" in flagged, flagged

    trend_risk = next(r for r in summary["primary_risks"] if r["ratio"] == "receivables_outpacing_revenue")
    assert trend_risk["status"] in ("bad", "neutral"), trend_risk
    assert trend_risk["pointer"], "trend flag reached the output with no pointer text"
    assert trend_risk["threshold_source"] == "trend_analysis"

    print("\ntrend-flags-without-covenant check passed.")


def check_same_value_classifies_differently_per_mode():
    """The reason the two modes exist, stated as an assertion.

    A receivable days figure that is unremarkable for a new target can be a
    breach of a specific company's negotiated ceiling. Screening a target
    against another company's covenants would be the wrong judgment, which
    is what keeping the tables separate prevents.
    """
    year = _healthy_year(revenue=1000.0, receivables=126.0)  # about 46 days
    computed = compute_all(_financials(year))

    tight_profile = {
        "company_name": "Fixture Co",
        "thresholds": {
            "receivable_days": {"green_below": 30, "amber_below": 45, "source": "covenant"},
        },
        "diligence_pointers": {"receivable_days": "Check the ageing schedule."},
    }

    screening = generate_screening_summary(computed)["ratio_panel"]["receivable_days"]
    covenant = generate_risk_summary(computed, tight_profile)["ratio_panel"]["receivable_days"]

    assert abs(screening["value"] - covenant["value"]) < 1e-9
    assert screening["status"] == "neutral", screening
    assert covenant["status"] == "covenant_breach", covenant

    print("\nsame-value-differs-per-mode check passed.")


def check_no_em_dashes_in_generated_text():
    """Screening output is analyst-facing copy, and the house style bans em dashes."""
    for name, text in SCREENING_POINTERS.items():
        assert "—" not in text, f"em dash in pointer {name}"
    for name, text in UNCLASSIFIED_RATIOS.items():
        assert "—" not in text, f"em dash in unclassified reason {name}"

    summary = generate_screening_summary(compute_all(_financials(_healthy_year())))
    assert "—" not in summary["provisional_note"]

    print("\nno-em-dashes check passed.")


def main():
    check_screening_needs_no_profile()
    check_no_covenant_status_in_screening()
    check_unscored_is_distinct_from_missing()
    check_trend_flags_apply_without_a_covenant()
    check_same_value_classifies_differently_per_mode()
    check_no_em_dashes_in_generated_text()
    print("\nAll screening checks passed.")


if __name__ == "__main__":
    main()
