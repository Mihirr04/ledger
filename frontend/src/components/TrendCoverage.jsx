// Short status only. The header line used to read "Trend data available:
// yes" whenever two fiscal years had been assigned, regardless of whether
// any trend actually computed, which was misleading over a panel of blanks.
// It now reports what was computed, but the per trend detail lives in a
// collapsed section below rather than inline here, where three lines of
// missing input names outweighed the ranked findings underneath.
export default function TrendCoverage({ status, coverage }) {
  if (!coverage) {
    return <span>{status === "full" ? "complete" : "unavailable"}</span>;
  }

  const computed = coverage.computed || [];
  const unavailable = coverage.unavailable || [];
  const total = computed.length + unavailable.length;

  if (status === "none" || computed.length === 0) {
    return <span className="trend-status trend-none">none</span>;
  }

  if (status === "full") {
    return (
      <span className="trend-status trend-full">
        complete ({total} of {total})
      </span>
    );
  }

  return (
    <span className="trend-status trend-partial">
      partial ({computed.length} of {total})
    </span>
  );
}
