import { TREND_LABELS } from "../labels";

// Which trends computed and which could not, with the schema fields each
// missing one needed. Shown on request rather than inline in the summary
// line: it is the evidence behind the partial status, which matters when
// an analyst is deciding whether to trust a blank trend, but it should not
// crowd out the ranked findings on first read.
export default function TrendDetail({ coverage }) {
  if (!coverage) {
    return <p className="empty-note">No trend coverage was reported.</p>;
  }

  const computed = coverage.computed || [];
  const unavailable = coverage.unavailable || [];

  if (coverage.reason && computed.length === 0 && unavailable.length === 0) {
    return <p className="empty-note">{coverage.reason}</p>;
  }

  return (
    <div className="trend-detail-body">
      {computed.length > 0 && (
        <div className="review-section">
          <h4>Computed ({computed.length})</h4>
          <ul className="trend-list">
            {computed.map((name) => (
              <li key={name}>{TREND_LABELS[name] || name}</li>
            ))}
          </ul>
        </div>
      )}

      {unavailable.length > 0 && (
        <div className="review-section">
          <h4>Not computed ({unavailable.length})</h4>
          <table>
            <thead>
              <tr>
                <th>Trend</th>
                <th>Missing inputs</th>
              </tr>
            </thead>
            <tbody>
              {unavailable.map((item) => (
                <tr key={item.trend}>
                  <td>{TREND_LABELS[item.trend] || item.trend}</td>
                  <td>{(item.missing_inputs || []).join(", ") || "not reported"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
