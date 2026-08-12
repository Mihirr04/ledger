"""
Label -> schema field mapping layer.

Takes the RawLineItems produced by raw_extract.py and maps each row's label
onto a field name on schema.YearData. Exact alias lookup first, against a
hand-maintained table of common Indian SME/mid-market statement wording.
Fuzzy matching is a fallback only, used when no alias hits, and every fuzzy
match carries the similarity score it was accepted or rejected on. Anything
that doesn't clear the confidence threshold is left unmapped and reported
for manual review rather than guessed at.

This module is still parsing, not judgment. It has no opinion about whether
a receivables balance is healthy, that's flagging.py and the profiles. Its
only two outputs are a schema field name, or a manual-review flag.
"""

import difflib
from dataclasses import dataclass, field
from typing import Optional

from .grid_extract import RawLineItem, RawSheet

# Below this similarity score, a fuzzy candidate is not trusted enough to
# auto-map. Chosen empirically: near-miss spellings/pluralization of a real
# alias score well above this; genuinely different line items score well
# below it. See tests/test_field_mapping.py for the fixture that pins this.
FUZZY_CONFIDENCE_THRESHOLD = 0.85

_PUNCTUATION_TO_SPACE = str.maketrans({c: " " for c in ".,:;()/_-'’"})


def _normalize_label(text: str) -> str:
    text = text.lower().strip().replace("&", " and ")
    text = text.translate(_PUNCTUATION_TO_SPACE)
    return " ".join(text.split())


# Alias dictionary: normalized label variant -> schema.YearData field name.
# Sourced from Schedule III (Companies Act) wording and the looser phrasing
# common in Indian SME/MSME statements. Extend this table before reaching
# for fuzzy matching, an exact alias is always more trustworthy than a
# similarity score.
ALIAS_MAP: dict[str, str] = {
    # Revenue
    "revenue from operations": "revenue",
    "revenue": "revenue",
    "net sales": "revenue",
    "total revenue": "revenue",
    "sales": "revenue",
    "turnover": "revenue",
    "gross turnover": "revenue",
    "net turnover": "revenue",
    "total revenue from operations": "revenue",

    # Cost of goods sold
    "cost of materials consumed": "cogs",
    "cost of goods sold": "cogs",
    "cost of sales": "cogs",
    "purchase of stock in trade": "cogs",
    "raw material consumed": "cogs",

    # Gross profit
    "gross profit": "gross_profit",

    # Operating expenses
    "other expenses": "operating_expenses",
    "total operating expenses": "operating_expenses",
    "operating expenses": "operating_expenses",
    "administrative expenses": "operating_expenses",
    "selling and distribution expenses": "operating_expenses",

    # EBITDA
    "ebitda": "ebitda",
    "earnings before interest tax depreciation and amortisation": "ebitda",
    "earnings before interest tax depreciation and amortization": "ebitda",
    "operating profit": "ebitda",
    "profit before depreciation interest and tax": "ebitda",

    # Depreciation
    "depreciation and amortisation expense": "depreciation",
    "depreciation and amortization expense": "depreciation",
    "depreciation": "depreciation",
    "depreciation and amortisation": "depreciation",

    # EBIT
    "ebit": "ebit",
    "profit before interest and tax": "ebit",
    "operating profit before interest and tax": "ebit",

    # Interest expense
    "finance costs": "interest_expense",
    "interest expense": "interest_expense",
    "interest and finance charges": "interest_expense",
    "interest cost": "interest_expense",

    # Profit before tax. Needed in its own right so EBITDA can be derived on
    # a Schedule III P&L with no EBITDA line (see schema.effective_ebitda).
    # Note how close these are to the profit-after-tax wording below: "profit
    # before tax" scores 0.79 against "profit after tax", under the fuzzy
    # threshold but not by much, and the two differ by one word that inverts
    # the meaning. Both sets are listed exactly for that reason rather than
    # left to similarity scoring.
    "profit before tax": "profit_before_tax",
    "profit before taxation": "profit_before_tax",
    "profit loss before tax": "profit_before_tax",
    "profit before tax for the year": "profit_before_tax",
    "pbt": "profit_before_tax",
    "profit before exceptional items and tax": "profit_before_tax",

    # Profit after tax
    "profit for the year": "profit_after_tax",
    "profit after tax": "profit_after_tax",
    "net profit": "profit_after_tax",
    "net profit after tax": "profit_after_tax",
    "pat": "profit_after_tax",
    "profit loss for the year": "profit_after_tax",

    # Cash and equivalents
    "cash and cash equivalents": "cash_and_equivalents",
    "cash and bank balances": "cash_and_equivalents",
    "cash in hand and at bank": "cash_and_equivalents",
    "cash and bank balance": "cash_and_equivalents",

    # Receivables
    "trade receivables": "receivables",
    "sundry debtors": "receivables",
    "debtors": "receivables",
    "receivables": "receivables",
    "accounts receivable": "receivables",

    # Inventory
    "inventories": "inventory",
    "inventory": "inventory",
    "stock in trade": "inventory",
    "closing stock": "inventory",
    "stock in hand": "inventory",

    # Current assets
    "total current assets": "current_assets",
    "current assets": "current_assets",

    # Fixed assets
    "fixed assets": "fixed_assets",
    "property plant and equipment": "fixed_assets",
    "net block": "fixed_assets",
    "tangible assets": "fixed_assets",
    "property plant and equipment net": "fixed_assets",

    # Intangible assets
    "intangible assets": "intangible_assets",
    "other intangible assets": "intangible_assets",

    # Goodwill
    "goodwill": "goodwill",
    "goodwill on consolidation": "goodwill",

    # Total assets
    "total assets": "total_assets",

    # Payables
    "trade payables": "payables",
    "sundry creditors": "payables",
    "creditors": "payables",
    "accounts payable": "payables",

    # Short term debt
    "short term borrowings": "short_term_debt",
    "current borrowings": "short_term_debt",
    "working capital loan": "short_term_debt",
    "cash credit": "short_term_debt",

    # Long term debt
    "long term borrowings": "long_term_debt",
    "term loans": "long_term_debt",
    "non current borrowings": "long_term_debt",

    # Current liabilities
    "total current liabilities": "current_liabilities",
    "current liabilities": "current_liabilities",

    # Total debt
    "total borrowings": "total_debt",
    "total debt": "total_debt",
    "debt long and short term": "total_debt",
    "gross debt": "total_debt",

    # Shareholders equity
    "shareholders funds": "shareholders_equity",
    "shareholders equity": "shareholders_equity",
    "total equity": "shareholders_equity",
    "net worth": "shareholders_equity",
    "total shareholders funds": "shareholders_equity",

    # Total liabilities
    "total liabilities": "total_liabilities",

    # Cash from operations
    "cash from operations": "cash_from_operations",
    "cash generated from operations": "cash_from_operations",
    "net cash from operating activities": "cash_from_operations",
    "cash flow from operating activities": "cash_from_operations",
    "net cash generated from operating activities": "cash_from_operations",
    # Real cash flow statements label the three sections (A)/(B)/(C) and
    # carry the bracketed sign convention in the label itself. The suffix
    # letter survives normalization as a bare "a", so it has to be part of
    # the alias. Only the "net" lines are mapped: an unprefixed "Cash (used
    # in) Operating Activities" is the pre-tax subtotal sitting a few rows
    # above, and mapping both would have the later row silently overwrite
    # the earlier one on the same YearData.
    "net cash used in operating activities a": "cash_from_operations",
    "net cash generated from used in operating activities a": "cash_from_operations",
    "net cash generated from operating activities a": "cash_from_operations",

    # Scheduled principal repayment
    "scheduled principal repayment": "scheduled_principal_repayment",
    "repayment of long term borrowings": "scheduled_principal_repayment",
    "repayment of borrowings": "scheduled_principal_repayment",
    "repayment of term loan": "scheduled_principal_repayment",
}

# "Debt (Long + Short Term)" normalizes with "+" left as a literal character
# since it isn't in the punctuation strip set; register it explicitly rather
# than widen normalization and risk collapsing distinct labels together.
ALIAS_MAP["debt long + short term"] = "total_debt"


@dataclass
class MappedLineItem:
    """One raw line item after mapping, with the evidence for the decision."""
    row_index: int
    raw_label: str
    values: list[float]
    value_columns: list[int]
    schema_field: Optional[str]
    method: str  # "exact_alias" | "fuzzy" | "manual_review"
    confidence: float
    review_reason: Optional[str] = None


@dataclass
class MappedSheet:
    sheet_name: str
    mapped_items: list[MappedLineItem] = field(default_factory=list)

    @property
    def needs_review(self) -> list[MappedLineItem]:
        return [item for item in self.mapped_items if item.method == "manual_review"]


def _is_aggregate_mismatch(normalized_label: str, best_alias: str) -> bool:
    """True when a fuzzy candidate is a total/aggregate line the label doesn't claim to be.

    Character-similarity scoring is fooled by containment: "Other Current
    Liabilities" scores 0.88 against "total current liabilities" purely
    because the alias text sits entirely inside the label. But "other X" is
    a component of X, not X itself, and mapping it onto the aggregate field
    would silently corrupt any ratio built on that total. Schedule III
    statements are consistent about prefixing aggregate lines with "total",
    so refusing the match whenever that prefix isn't mirrored on both sides
    is a targeted fix for this specific failure mode, not a blanket
    threshold change that would also reject genuine near-misses.
    """
    return best_alias.startswith("total ") and not normalized_label.startswith("total ")


# The three cash flow sections. A statement names exactly one per line, and
# which one it names is the entire meaning of the line.
_CASH_FLOW_SECTIONS = ("operating", "investing", "financing")


def _is_section_mismatch(normalized_label: str, best_alias: str) -> bool:
    """True when a fuzzy candidate names a different cash flow section than the label.

    "Net cash generated from / (used in) Investing activities (B)" scores
    0.91 against the operating-activities alias, and the financing line
    scores 0.87, because the three section lines on a cash flow statement
    are near-identical strings that differ in one word. Character
    similarity cannot see that the one differing word carries the whole
    meaning: mapping financing cash flow onto cash_from_operations would
    feed DSCR and the CFO trends a number from the wrong section entirely,
    and it would look completely reasonable in the output.

    Cheap to state and hard to get wrong, so it is a guard rather than a
    threshold change: a threshold high enough to separate these would also
    reject genuine near-miss spellings elsewhere in the table.
    """
    label_sections = {s for s in _CASH_FLOW_SECTIONS if s in normalized_label}
    alias_sections = {s for s in _CASH_FLOW_SECTIONS if s in best_alias}
    if not label_sections or not alias_sections:
        return False
    return label_sections != alias_sections


def _best_fuzzy_match(normalized_label: str) -> tuple[Optional[str], float]:
    """Best alias key by character similarity, and its score.

    Returns (None, 0.0) if the alias table is empty. difflib is used over a
    third-party fuzzy-match library on purpose: it's stdlib, and label
    variants here are near-miss spellings/pluralization of known aliases
    rather than reordered phrases, which is exactly what SequenceMatcher's
    character-overlap ratio is good at.
    """
    candidates = difflib.get_close_matches(normalized_label, ALIAS_MAP.keys(), n=1, cutoff=0.0)
    if not candidates:
        return None, 0.0
    best = candidates[0]
    score = difflib.SequenceMatcher(None, normalized_label, best).ratio()
    return best, score


def map_label(label: str) -> MappedLineItem:
    """Map a single raw label to a schema field, or flag it for review.

    Placeholder row_index/values are filled in by map_sheet; this function
    only decides schema_field/method/confidence/review_reason.
    """
    normalized = _normalize_label(label)

    if normalized in ALIAS_MAP:
        return MappedLineItem(
            row_index=-1, raw_label=label, values=[], value_columns=[],
            schema_field=ALIAS_MAP[normalized], method="exact_alias", confidence=1.0,
        )

    best_alias, score = _best_fuzzy_match(normalized)
    aggregate_mismatch = best_alias is not None and _is_aggregate_mismatch(normalized, best_alias)
    section_mismatch = best_alias is not None and _is_section_mismatch(normalized, best_alias)

    if (
        best_alias is not None
        and score >= FUZZY_CONFIDENCE_THRESHOLD
        and not aggregate_mismatch
        and not section_mismatch
    ):
        return MappedLineItem(
            row_index=-1, raw_label=label, values=[], value_columns=[],
            schema_field=ALIAS_MAP[best_alias], method="fuzzy", confidence=round(score, 3),
        )

    if section_mismatch:
        reason = (
            f"Closest match {best_alias!r} (confidence {score:.2f}) names a different cash "
            f"flow section than this label does. The operating, investing and financing "
            f"lines are near-identical strings, so a high similarity score here means very "
            f"little. Refusing to auto-map across sections. Map manually."
        )
    elif aggregate_mismatch:
        reason = (
            f"Closest match {best_alias!r} (confidence {score:.2f}) is a total/aggregate line "
            f"but this label doesn't claim to be one, likely a component (e.g. 'Other X'), not "
            f"the total. Refusing to auto-map onto an aggregate field. Map manually."
        )
    else:
        reason = (
            f"No exact alias, closest match {'is ' + repr(best_alias) if best_alias else 'was none'} "
            f"(confidence {score:.2f}, below {FUZZY_CONFIDENCE_THRESHOLD} threshold). Map manually."
        )
    return MappedLineItem(
        row_index=-1, raw_label=label, values=[], value_columns=[],
        schema_field=None, method="manual_review", confidence=round(score, 3), review_reason=reason,
    )


def map_sheet(raw_sheet: RawSheet) -> MappedSheet:
    """Map every line item on a RawSheet. Pure pass-through of values."""
    mapped_items = []
    for item in raw_sheet.line_items:
        result = map_label(item.label)
        result.row_index = item.row_index
        result.values = item.values
        result.value_columns = item.value_columns
        mapped_items.append(result)
    return MappedSheet(sheet_name=raw_sheet.sheet_name, mapped_items=mapped_items)


def map_raw(raw_sheets: dict[str, RawSheet]) -> dict[str, MappedSheet]:
    """Top-level entry point, mirrors extract_raw's shape."""
    return {name: map_sheet(sheet) for name, sheet in raw_sheets.items()}
