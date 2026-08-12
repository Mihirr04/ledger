import { TREND_LABELS } from "../labels";

// The header line used to read "Trend data available: yes" whenever two
// fiscal years had been assigned, regardless of whether any trend actually
// computed. That is the one place an analyst glances to decide whether the
// growth-quality signals are trustworthy, so a bare "yes" over a panel of
// blanks was actively misleading. This reports what was actually computed
// and names the inputs missing for the rest.
export default function TrendCoverage({ status, coverage }) {
  if (!coverage) {
    return <span>{status === "full" ? "complete" : "unavailable"}</span>;
  }

  const computed = coverage.computed || [];
  const unavailable = coverage.unavailable || [];
  const total = computed.length + unavailable.length;

  if (status === "none" || computed.length === 0) {
    return (
      <span className="trend-status trend-none">
        none{coverage.reason ? ` — ${coverage.reason}` : ""}
      </span>
    );
  }

  if (status === "full") {
    return <span className="trend-status trend-full">complete ({total} of {total})</span>;
  }

  return (
    <span className="trend-status trend-partial">
      partial ({computed.length} of {total})
      <span className="trend-detail">
        {" "}
        &mdash; not computed:{" "}
        {unavailable
          .map((item) => {
            const name = TREND_LABELS[item.trend] || item.trend;
            const missing = (item.missing_inputs || []).join(", ");
            return missing ? `${name} (missing ${missing})` : name;
          })
          .join("; ")}
      </span>
    </span>
  );
}
