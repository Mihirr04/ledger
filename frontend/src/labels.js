// Ratio/flag names come from the API as snake_case identifiers
// (src/ratios.py, src/flagging.py). This is display formatting only, it
// has no bearing on which ratios get computed or how they're classified.

const RATIO_LABELS = {
  debt_to_tnw: "Debt / TNW",
  debt_to_ebitda: "Debt / EBITDA",
  debt_to_assets: "Debt / Assets",
  interest_coverage: "Interest Coverage",
  dscr: "DSCR",
  current_ratio: "Current Ratio",
  quick_ratio: "Quick Ratio",
  inventory_days: "Inventory Days",
  receivable_days: "Receivable Days",
  payable_days: "Payable Days",
  ebitda_margin: "EBITDA Margin",
  roce: "ROCE",
  cash_conversion_cycle: "Cash Conversion Cycle",
  tangible_net_worth: "Tangible Net Worth",
  receivables_outpacing_revenue: "Receivables Outpacing Revenue",
  revenue_up_cfo_down: "Revenue Up, CFO Down",
  poor_ebitda_cfo_conversion: "Poor EBITDA-to-CFO Conversion",
  ccc_lengthening: "Cash Conversion Cycle Lengthening",
};

// Trend identifiers from ratios.compute_trend_ratios(). Separate from
// RATIO_LABELS because the trend panel names the growth-quality signals,
// not the point-in-time ratios, even where the wording overlaps.
export const TREND_LABELS = {
  revenue_growth: "Revenue Growth",
  receivables_growth: "Receivables Growth",
  cfo_growth: "CFO Growth",
  ebitda_to_cfo_conversion: "EBITDA-to-CFO Conversion",
  ccc_change_pct: "Cash Conversion Cycle Change",
};

// Schema field names, for the manual entry list. Separate from the ratio
// labels because these name line items on a statement, and the generic
// title-casing fallback mangles the abbreviations ("Cogs", "Ebitda").
const FIELD_LABELS = {
  revenue: "Revenue",
  cogs: "Cost of goods sold",
  gross_profit: "Gross profit",
  operating_expenses: "Operating expenses",
  ebitda: "EBITDA",
  depreciation: "Depreciation and amortisation",
  ebit: "EBIT",
  interest_expense: "Finance costs",
  profit_before_tax: "Profit before tax",
  profit_after_tax: "Profit after tax",
  cash_and_equivalents: "Cash and equivalents",
  receivables: "Trade receivables",
  inventory: "Inventories",
  current_assets: "Total current assets",
  fixed_assets: "Fixed assets",
  intangible_assets: "Intangible assets",
  goodwill: "Goodwill",
  total_assets: "Total assets",
  payables: "Trade payables",
  short_term_debt: "Short-term borrowings",
  long_term_debt: "Long-term borrowings",
  current_liabilities: "Total current liabilities",
  total_debt: "Total borrowings",
  shareholders_equity: "Shareholders equity",
  total_liabilities: "Total liabilities",
  cash_from_operations: "Net cash from operating activities",
  scheduled_principal_repayment: "Scheduled principal repayment",
};

export function formatFieldName(name) {
  return FIELD_LABELS[name] || formatRatioName(name);
}

export function formatRatioName(name) {
  return RATIO_LABELS[name] || name.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatValue(value) {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "number") {
    return Math.abs(value) < 10 ? value.toFixed(3) : value.toFixed(1);
  }
  return String(value);
}

// Screening uses good/neutral/bad, covenant checking keeps the traffic
// light wording, since a colour there refers to an agreed threshold.
// "Not scored" and "No data" are distinct: the first is a deliberate
// decision not to judge a ratio without sector context, the second is a
// figure the parser never recovered. Collapsing them would hide a parsing
// problem behind what looks like a design choice.
export const STATUS_LABELS = {
  green: "Green",
  amber: "Amber",
  red: "Red",
  covenant_breach: "Covenant Breach",
  good: "Good",
  neutral: "Neutral",
  bad: "Bad",
  unclassified: "Not scored",
  value_missing: "No data",
  no_data: "No data",
};

// Display grouping for the ratio table. Order within a group follows the
// order they are computed in src/ratios.py.
export const RATIO_GROUPS = [
  { label: "Leverage", ratios: ["debt_to_tnw", "debt_to_ebitda", "debt_to_assets"] },
  { label: "Coverage", ratios: ["interest_coverage", "dscr"] },
  { label: "Liquidity", ratios: ["current_ratio", "quick_ratio"] },
  {
    label: "Working capital",
    ratios: ["inventory_days", "receivable_days", "payable_days", "cash_conversion_cycle"],
  },
  { label: "Profitability", ratios: ["ebitda_margin", "roce"] },
];
