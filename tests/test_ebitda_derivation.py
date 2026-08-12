"""
Checks for deriving EBITDA, and for refusing partial coverage maths.

Schedule III does not ask for an EBITDA or operating profit line, so real
Indian statements routinely have neither: Total Income, expense lines, then
Profit before Tax. Nothing on such a P&L maps to the ebitda field, which
left every EBITDA based ratio blank even though the figures needed to
reconstruct it were all parsed and sitting there.

The checks below pin the two halves of that. The derivation has to fire
when its inputs are all present and unlock the ratios that read EBITDA, and
it has to refuse when any input is missing, because an understated EBITDA
reads as worse leverage and thinner coverage rather than as an error.
Derived figures also have to stay distinguishable from reported ones, since
a reconstruction assumes nothing non-operating is buried in the expenses.

No real deal data. Every figure is invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.flagging import generate_screening_summary
from src.parsing.field_mapping import map_label, map_raw
from src.parsing.raw_extract import extract_raw
from src.parsing.year_assignment import assign_years_multi_sheet
from src.ratios import EBITDA_DEPENDENT_RATIOS, compute_all
from src.schema import Financials, YearData

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def check_derives_when_all_inputs_present():
    year = YearData(
        fiscal_year="FY24",
        profit_before_tax=400.0,
        interest_expense=300.0,
        depreciation=200.0,
    )
    assert year.ebitda is None
    assert year.effective_ebitda() == 900.0, year.effective_ebitda()
    assert year.ebitda_basis() == "derived"

    print("\nderives-when-all-inputs-present check passed.")


def check_reported_ebitda_wins_and_is_marked_reported():
    """A stated EBITDA is never overridden by the reconstruction."""
    year = YearData(
        fiscal_year="FY24",
        ebitda=1000.0,
        profit_before_tax=400.0,
        interest_expense=300.0,
        depreciation=200.0,
    )
    assert year.effective_ebitda() == 1000.0, "reported figure must win over the derivation"
    assert year.ebitda_basis() == "reported"

    print("\nreported-wins check passed.")


def check_refuses_partial_derivation():
    """Any missing input means no EBITDA, not a smaller one.

    This is the assertion that matters most. Dropping a term rather than
    refusing would understate EBITDA, and an understated EBITDA does not
    look like an error: it looks like a more leveraged, less covered
    business, which is a confidently wrong answer of exactly the kind the
    rest of this pipeline refuses to produce.
    """
    for missing in ("profit_before_tax", "interest_expense", "depreciation"):
        fields = {
            "profit_before_tax": 400.0,
            "interest_expense": 300.0,
            "depreciation": 200.0,
        }
        del fields[missing]
        year = YearData(fiscal_year="FY24", **fields)
        assert year.effective_ebitda() is None, f"derived despite missing {missing}"
        assert year.ebitda_basis() is None, missing

        ratios = compute_all(Financials(company_name="X", currency="INR", years=[year]))
        panel = ratios["by_year"]["FY24"]
        for name in EBITDA_DEPENDENT_RATIOS:
            assert panel[name] is None, f"{name} computed without {missing}"

    print("\nrefuses-partial-derivation check passed.")


def check_unlocks_ratios_on_schedule_iii_fixture():
    """End to end on a P&L with no EBITDA line, through the real parser."""
    sheets = extract_raw(FIXTURES_DIR / "synthetic_schedule_iii_no_ebitda.csv")
    mapped = map_raw(sheets)

    # The premise: nothing on this statement maps to ebitda directly.
    mapped_fields = {
        item.schema_field for sheet in mapped.values() for item in sheet.mapped_items
    }
    assert "ebitda" not in mapped_fields, "fixture is supposed to have no EBITDA line"
    assert "profit_before_tax" in mapped_fields, "profit before tax must map for this to work"

    combined = assign_years_multi_sheet(mapped, sheets, "Fixture Co", "INR lakh")
    summary = generate_screening_summary(compute_all(combined.financials))
    panel = summary["ratio_panel"]

    print("\n=== Schedule III fixture, no EBITDA line ===")
    for name in EBITDA_DEPENDENT_RATIOS:
        print(f"  {name:<20} {panel[name]['value']} {panel[name]['status']} {panel[name].get('basis', '')}")

    # PBT 400 + finance costs 300 + depreciation 200 = 900
    assert abs(panel["ebitda_margin"]["value"] - 900.0 / 6000.0) < 1e-9, panel["ebitda_margin"]
    assert abs(panel["debt_to_ebitda"]["value"] - 1800.0 / 900.0) < 1e-9, panel["debt_to_ebitda"]
    assert abs(panel["interest_coverage"]["value"] - 900.0 / 300.0) < 1e-9, panel["interest_coverage"]

    # Every EBITDA reader whose other inputs are present is unlocked, and
    # marked as resting on a derivation.
    for name in ("debt_to_ebitda", "interest_coverage", "ebitda_margin"):
        assert panel[name]["value"] is not None, f"{name} still blank"
        assert panel[name]["status"] != "value_missing", name
        assert panel[name].get("basis") == "derived", panel[name]

    # DSCR is the exception, and correctly so. A Schedule III P&L carries no
    # scheduled principal repayment (that comes from the cash flow statement
    # or the term sheet), and debt service needs it. Deriving EBITDA does not
    # conjure the missing half of the denominator, so this stays blank rather
    # than silently reporting interest coverage again under another name.
    assert panel["dscr"]["value"] is None, panel["dscr"]
    assert panel["dscr"]["status"] == "value_missing", panel["dscr"]

    assert summary["ebitda_basis"] == "derived"
    assert summary["ebitda_basis_note"], "a derived result must carry its caveat"

    print("\nunlocks-ratios-on-schedule-iii-fixture check passed.")


def check_profit_before_tax_does_not_collide_with_profit_after_tax():
    """The two differ by one word that inverts the meaning.

    "profit before tax" scores 0.79 against the profit-after-tax alias,
    under the fuzzy threshold but not by much. Mapping one onto the other
    would feed the derivation a post-tax figure and understate EBITDA by the
    whole tax charge, so both are pinned explicitly.
    """
    before = map_label("Profit before Tax")
    assert before.schema_field == "profit_before_tax", before
    assert before.method == "exact_alias", before

    after = map_label("Profit for the year")
    assert after.schema_field == "profit_after_tax", after

    for label in ("Profit Before Taxation", "PBT"):
        assert map_label(label).schema_field == "profit_before_tax", label

    print("\npbt-vs-pat check passed.")


def check_derived_ebitda_not_reported_as_missing_input():
    """A derivable EBITDA must not be listed among a trend's missing inputs.

    The trend coverage report reads schema fields directly, so a
    reconstructed EBITDA would otherwise be named as missing and send an
    analyst hunting for a line the parser never needed.
    """
    prior = YearData(fiscal_year="FY23", revenue=5000.0, profit_before_tax=300.0,
                     interest_expense=250.0, depreciation=150.0)
    latest = YearData(fiscal_year="FY24", revenue=6000.0, profit_before_tax=400.0,
                      interest_expense=300.0, depreciation=200.0)
    computed = compute_all(Financials(company_name="X", currency="INR", years=[prior, latest]))

    unavailable = {u["trend"]: u["missing_inputs"] for u in computed["trend_coverage"]["unavailable"]}
    # CFO is genuinely absent, so this trend is unavailable, but the reason
    # must name cash_from_operations only, never ebitda.
    conversion = unavailable.get("ebitda_to_cfo_conversion", [])
    assert any("cash_from_operations" in m for m in conversion), conversion
    assert not any("ebitda" in m for m in conversion), conversion

    print("\nderived-ebitda-not-missing-input check passed.")


def check_dscr_requires_both_debt_service_components():
    """DSCR needs interest and scheduled principal, not whichever was mapped.

    Surfaced by the derivation above. Falling back to interest alone made
    DSCR come out identical to interest coverage, so a statement with no
    principal repayment produced two findings restating one fact, and the
    duplicate looked like independent corroboration. The mirror case is
    worse than cosmetic: principal alone understates debt service and so
    overstates coverage, reporting a business as safer than it is.

    No data is the right report rather than not scored, since the input was
    genuinely absent from the statement, which is a parsing gap to chase,
    not a considered decision to leave the ratio unjudged.
    """
    base = dict(profit_before_tax=400.0, interest_expense=300.0, depreciation=200.0)

    # Interest known, principal not: previously 900/300 = 3.0, same as
    # interest coverage. Must now be absent.
    interest_only = YearData(fiscal_year="FY24", **base)
    ratios = compute_all(Financials(company_name="X", currency="INR", years=[interest_only]))
    panel = ratios["by_year"]["FY24"]
    assert panel["interest_coverage"] == 3.0, panel["interest_coverage"]
    assert panel["dscr"] is None, f"DSCR reproduced interest coverage: {panel['dscr']}"

    summary = generate_screening_summary(ratios)
    assert summary["ratio_panel"]["dscr"]["status"] == "value_missing", summary["ratio_panel"]["dscr"]
    # And it must not appear as a finding, since there is nothing to report.
    assert all(r["ratio"] != "dscr" for r in summary["primary_risks"]), summary["primary_risks"]

    # Principal known, interest not: must not compute off principal alone,
    # which would overstate coverage.
    principal_only = YearData(
        fiscal_year="FY24", ebitda=900.0, scheduled_principal_repayment=150.0
    )
    assert compute_all(
        Financials(company_name="X", currency="INR", years=[principal_only])
    )["by_year"]["FY24"]["dscr"] is None

    # Both known: DSCR still computes normally, and is distinct from
    # interest coverage rather than a copy of it.
    full = YearData(fiscal_year="FY24", scheduled_principal_repayment=150.0, **base)
    both = compute_all(Financials(company_name="X", currency="INR", years=[full]))["by_year"]["FY24"]
    assert abs(both["dscr"] - 900.0 / 450.0) < 1e-9, both["dscr"]
    assert both["interest_coverage"] == 3.0
    assert both["dscr"] != both["interest_coverage"]

    print("\ndscr-requires-both-components check passed.")


def main():
    check_derives_when_all_inputs_present()
    check_reported_ebitda_wins_and_is_marked_reported()
    check_refuses_partial_derivation()
    check_unlocks_ratios_on_schedule_iii_fixture()
    check_profit_before_tax_does_not_collide_with_profit_after_tax()
    check_derived_ebitda_not_reported_as_missing_input()
    check_dscr_requires_both_debt_service_components()
    print("\nAll EBITDA derivation checks passed.")


if __name__ == "__main__":
    main()
