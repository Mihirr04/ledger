"""
Checks for reading the reporting unit off the statement.

Every analysis used to be labelled "INR crore" because that was the API
default, whatever the document said. A figure of 5,13,90,142 rupees
labelled crore is wrong by seven orders of magnitude, and the label is what
an analyst reads to sanity check a number before trusting it.

Scope is deliberately narrow and the checks pin that too: the unit is read
and reported, never used to rescale figures. Two files disagreeing is
reported rather than resolved, because silently combining statements
measured on different bases is the corruption this exists to prevent.

No real deal data. Declaration strings below are the ordinary wording such
lines use; figures are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.parsing.currency import parse_currency_declaration, resolve_currency


def check_declaration_parsing():
    accepted = {
        "(All amount are in INR Lakhs except share data, unless otherwise stated)": "INR lakh",
        "(All amounts are in Indian Rupees)": "INR",
        "All figures in Rs. Crores": "INR crore",
        "Amounts are stated in Rs. 000": "INR thousand",
        "All amounts in millions": "INR million",
    }
    for text, expected in accepted.items():
        assert parse_currency_declaration(text) == expected, f"{text!r} -> {parse_currency_declaration(text)}"

    # Ordinary statement prose must not be read as a unit declaration. The
    # word "in" next to a currency word is common in real line items.
    for text in [
        "Interest paid in cash during the year",
        "Revenue from operations 15 1,23,34,15,467 1,27,50,17,416",
        "Provision for doubtful debts in respect of trade receivables",
        "Loans repayable in Indian Rupees to scheduled banks",
    ]:
        assert parse_currency_declaration(text) is None, f"false positive on {text!r}"

    # "in INR Lakhs" must resolve on lakhs, not on the bare currency word
    # that sits right next to it.
    assert parse_currency_declaration("All amounts in INR Lakhs") == "INR lakh"

    print("\ndeclaration-parsing checks passed.")


def check_resolution_rules():
    lakh = [{"file": "a.pdf", "page": 1, "unit": "INR lakh"}]
    rupees = [{"file": "b.pdf", "page": 1, "unit": "INR"}]

    agreed = resolve_currency(lakh + [{"file": "c.pdf", "page": 1, "unit": "INR lakh"}], None)
    assert agreed["currency"] == "INR lakh"
    assert agreed["currency_basis"] == "declared_in_document"

    # Nothing stated: reported as unconfirmed rather than assumed.
    undeclared = resolve_currency([], None)
    assert undeclared["currency"] is None
    assert undeclared["currency_basis"] == "undeclared"
    assert undeclared["currency_note"]

    # Disagreement is never resolved by picking one of them.
    conflict = resolve_currency(lakh + rupees, None)
    assert conflict["currency"] is None, conflict
    assert conflict["currency_basis"] == "conflicting_declarations"
    assert "INR lakh" in conflict["currency_note"] and "INR" in conflict["currency_note"]

    # An explicit choice wins, and the disagreement is still mentioned so
    # the analyst knows the document said something else.
    chosen = resolve_currency(lakh, "INR crore")
    assert chosen["currency"] == "INR crore"
    assert chosen["currency_basis"] == "user_supplied"
    assert "INR lakh" in (chosen["currency_note"] or "")

    print("\nresolution-rule checks passed.")


def check_figures_are_never_rescaled():
    """Reading a unit must not change any parsed number.

    Guards the boundary this feature deliberately stops at. Rescaling on a
    misread unit would be far worse than an honest label, so the label is
    the only thing that moves.
    """
    from src.parsing.raw_extract import extract_raw
    from src.parsing.field_mapping import map_raw
    from src.parsing.year_assignment import assign_years_multi_sheet

    fixture = Path(__file__).parent / "fixtures" / "synthetic_schedule_iii_no_ebitda.csv"
    sheets = extract_raw(fixture)
    combined = assign_years_multi_sheet(map_raw(sheets), sheets, "Fixture Co", "INR lakh")
    as_lakh = combined.financials.latest().revenue

    sheets = extract_raw(fixture)
    combined = assign_years_multi_sheet(map_raw(sheets), sheets, "Fixture Co", "INR")
    as_rupees = combined.financials.latest().revenue

    assert as_lakh == as_rupees == 6000.0, (as_lakh, as_rupees)

    print("\nno-rescaling checks passed.")


def main():
    check_declaration_parsing()
    check_resolution_rules()
    check_figures_are_never_rescaled()
    print("\nAll currency checks passed.")


if __name__ == "__main__":
    main()
