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

export const STATUS_LABELS = {
  green: "Green",
  amber: "Amber",
  red: "Red",
  covenant_breach: "Covenant Breach",
  no_data: "No Data",
};
