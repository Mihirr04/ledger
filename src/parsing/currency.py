"""
Reading the reporting unit off the statement itself.

Statements say what scale their figures are in, usually in one line under
the title: "(All amount are in INR Lakhs except share data, unless
otherwise stated)" or "(All amounts are in Indian Rupees)". Until now that
line was ignored and every analysis was labelled "INR crore" because that
was the API default, regardless of what the document said. A figure of
5,13,90,142 rupees labelled as crore is off by seven orders of magnitude,
and the label is what an analyst reads to sanity check a number.

Scope is deliberate. This reads and reports the unit, it does not convert
between units. Conversion would mean rescaling parsed figures, and doing
that on a wrong reading is far worse than showing an honest label, so the
unit is either read from the document, taken from the analyst, or reported
as unconfirmed. Mixing two files in different units is detected and
reported rather than silently combined, since that would corrupt every
ratio built across them.
"""

import re
from typing import Optional

# Normalized unit labels. The bare "INR" case means figures are in whole
# rupees with no scaling applied.
INR = "INR"
INR_THOUSAND = "INR thousand"
INR_LAKH = "INR lakh"
INR_CRORE = "INR crore"
INR_MILLION = "INR million"

# Order matters: "lakh" must be tested before the bare rupee fallback, or a
# line reading "in INR Lakhs" would resolve to whole rupees on the strength
# of the word "INR" alone.
_UNIT_KEYWORDS = [
    (re.compile(r"\bcrore?s?\b", re.IGNORECASE), INR_CRORE),
    (re.compile(r"\blacs?\b|\blakh?s?\b", re.IGNORECASE), INR_LAKH),
    (re.compile(r"\bmillions?\b|\bmn\b", re.IGNORECASE), INR_MILLION),
    (re.compile(r"\bthousands?\b|\b000s?\b|\bhundreds\b", re.IGNORECASE), INR_THOUSAND),
    (re.compile(r"\brupees?\b|\binr\b|\brs\.?\b|₹", re.IGNORECASE), INR),
]

# The declaration line. Anchored on an amount/figure word followed by "in",
# rather than on any mention of a currency, so ordinary line items such as
# "Interest paid in cash" cannot be read as a unit declaration.
_DECLARATION = re.compile(
    r"\b(?:all\s+)?(?:amounts?|figures?|values?|sums?)\s+(?:are\s+|is\s+|stated\s+|expressed\s+)*in\b"
    r"(?P<tail>[^)\n]{0,60})",
    re.IGNORECASE,
)


def parse_currency_declaration(text: str) -> Optional[str]:
    """Normalized unit from one block of page text, or None if not declared.

    Only the words immediately after the "amounts in" lead-in are searched,
    so a statement that says "in INR Lakhs except share data" resolves on
    "INR Lakhs" and is not confused by whatever follows the exception.
    """
    if not text:
        return None
    for match in _DECLARATION.finditer(text):
        tail = match.group("tail")
        for pattern, unit in _UNIT_KEYWORDS:
            if pattern.search(tail):
                return unit
    return None


def resolve_currency(declarations: list[dict], user_supplied: Optional[str]) -> dict:
    """Decide which unit label to report, and how much to trust it.

    An explicit choice by the analyst always wins: they can see the
    document. Otherwise a single agreed declaration is used. Disagreement
    between files is never resolved by picking one, because combining
    statements measured in different units is exactly the silent corruption
    this is meant to prevent.

    Returns basis of "user_supplied", "declared_in_document",
    "conflicting_declarations" or "undeclared".
    """
    units = {d["unit"] for d in declarations}

    if user_supplied:
        return {
            "currency": user_supplied,
            "currency_basis": "user_supplied",
            "currency_note": (
                f"Using the unit you selected. The uploaded documents declare "
                f"{', '.join(sorted(units))}."
                if units and units != {user_supplied}
                else None
            ),
        }

    if len(units) == 1:
        return {
            "currency": next(iter(units)),
            "currency_basis": "declared_in_document",
            "currency_note": None,
        }

    if len(units) > 1:
        return {
            "currency": None,
            "currency_basis": "conflicting_declarations",
            "currency_note": (
                "The uploaded files disagree about their reporting unit ("
                + ", ".join(sorted(units))
                + "). Figures have not been rescaled, so any ratio combining these "
                "files may be meaningless. Confirm the unit and upload statements "
                "reported on the same basis."
            ),
        }

    return {
        "currency": None,
        "currency_basis": "undeclared",
        "currency_note": (
            "No reporting unit was stated in the uploaded documents, so figures are "
            "shown as parsed and unlabelled. Confirm whether they are in rupees, "
            "lakhs or crore before relying on any absolute figure. Ratios are "
            "unaffected, since the unit cancels within a single year."
        ),
    }
