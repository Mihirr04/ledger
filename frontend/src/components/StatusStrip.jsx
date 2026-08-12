import { STATUS_LABELS } from "../labels";

// The shape of the answer before any individual number is read: how many
// ratios landed in each bucket. "not scored" and "no data" are kept apart
// on purpose, since one is a decision not to judge a ratio and the other is
// a figure the parser never recovered, and only the second is a problem to
// chase.
const ORDER = ["covenant_breach", "bad", "red", "neutral", "amber", "good", "green", "unclassified", "value_missing"];

export default function StatusStrip({ counts }) {
  if (!counts) return null;

  const entries = ORDER.filter((status) => counts[status]).map((status) => [status, counts[status]]);
  if (entries.length === 0) return null;

  return (
    <div className="status-strip">
      {entries.map(([status, count]) => (
        <div key={status} className={`status-cell status-${status}`}>
          <span className="status-count">{count}</span>
          <span className="status-name">{STATUS_LABELS[status] || status}</span>
        </div>
      ))}
    </div>
  );
}
