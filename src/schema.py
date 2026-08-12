"""
Normalized financial schema.

Every uploaded file gets mapped to this structure before any ratio computation.
The parser's job is to produce a Financials object; the ratio engine only reads
from this schema.

All amounts in the reporting currency of the target company (typically INR crore
or lakh for Nandan's targets). Unit handling is the parser's problem, not the
ratio engine's.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class YearData:
    """
    Single fiscal year's line items.

    Every field is Optional because target companies rarely provide the full
    set. The ratio engine will skip ratios it cannot compute rather than fail.
    """
    fiscal_year: str  # e.g. "FY24", "FY25"

    # Income statement
    revenue: Optional[float] = None
    cogs: Optional[float] = None
    gross_profit: Optional[float] = None
    operating_expenses: Optional[float] = None
    ebitda: Optional[float] = None
    depreciation: Optional[float] = None
    ebit: Optional[float] = None
    interest_expense: Optional[float] = None
    profit_before_tax: Optional[float] = None
    profit_after_tax: Optional[float] = None

    # Balance sheet: assets
    cash_and_equivalents: Optional[float] = None
    receivables: Optional[float] = None
    inventory: Optional[float] = None
    current_assets: Optional[float] = None
    fixed_assets: Optional[float] = None
    intangible_assets: Optional[float] = None
    goodwill: Optional[float] = None
    total_assets: Optional[float] = None

    # Balance sheet: liabilities
    payables: Optional[float] = None
    short_term_debt: Optional[float] = None
    long_term_debt: Optional[float] = None
    current_liabilities: Optional[float] = None
    total_debt: Optional[float] = None
    shareholders_equity: Optional[float] = None
    total_liabilities: Optional[float] = None

    # Cash flow
    cash_from_operations: Optional[float] = None
    scheduled_principal_repayment: Optional[float] = None

    def tangible_net_worth(self) -> Optional[float]:
        """TNW = Equity - Intangibles - Goodwill. Falls back gracefully."""
        if self.shareholders_equity is None:
            return None
        tnw = self.shareholders_equity
        if self.intangible_assets is not None:
            tnw -= self.intangible_assets
        if self.goodwill is not None:
            tnw -= self.goodwill
        return tnw

    def effective_ebitda(self) -> Optional[float]:
        """EBITDA as reported, else derived from PBT + finance costs + depreciation.

        Schedule III P&Ls commonly carry no EBITDA or operating profit line
        at all: they run Total Income, then expense lines, then Profit
        before Tax. Nothing is mappable to ebitda on such a statement, which
        left every EBITDA-based ratio blank even though the figures needed
        to reconstruct it were all sitting there parsed.

        Derived only when all three inputs are actually present. A partial
        derivation would be worse than no answer, since a missing finance
        cost or depreciation line silently understates EBITDA rather than
        failing, and understated EBITDA reads as worse leverage and thinner
        coverage, which is exactly the kind of confidently wrong number the
        rest of this pipeline refuses to produce.

        Callers that show the result to an analyst should also read
        ebitda_basis(), since a derived figure assumes no other
        non-operating items are buried in the expense lines.
        """
        if self.ebitda is not None:
            return self.ebitda
        if (
            self.profit_before_tax is not None
            and self.interest_expense is not None
            and self.depreciation is not None
        ):
            return self.profit_before_tax + self.interest_expense + self.depreciation
        return None

    def ebitda_basis(self) -> Optional[str]:
        """"reported", "derived", or None when EBITDA is unavailable either way."""
        if self.ebitda is not None:
            return "reported"
        if self.effective_ebitda() is not None:
            return "derived"
        return None

    def compute_total_debt(self) -> Optional[float]:
        """If total_debt not given, sum short + long term."""
        if self.total_debt is not None:
            return self.total_debt
        if self.short_term_debt is not None and self.long_term_debt is not None:
            return self.short_term_debt + self.long_term_debt
        return None


@dataclass
class Financials:
    """
    A target company's financials across one or more fiscal years.

    Years are ordered oldest to newest so trend analysis reads left to right.
    """
    company_name: str
    currency: str  # e.g. "INR crore", "INR lakh"
    years: list[YearData] = field(default_factory=list)

    def latest(self) -> Optional[YearData]:
        return self.years[-1] if self.years else None

    def prior(self) -> Optional[YearData]:
        return self.years[-2] if len(self.years) >= 2 else None

    def has_trend_data(self) -> bool:
        return len(self.years) >= 2
