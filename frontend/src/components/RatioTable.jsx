import { formatRatioName, formatValue, RATIO_GROUPS } from "../labels.js";
import StatusBadge from "./StatusBadge.jsx";

// Grouped by what each ratio is actually telling you, rather than listed in
// computation order. A flat thirteen row table reads as undifferentiated,
// which is the opposite of what a first pass needs.
export default function RatioTable({ ratioPanel, unclassifiedReasons }) {
  const seen = new Set();
  const groups = RATIO_GROUPS.map(({ label, ratios }) => {
    const rows = ratios.filter((name) => name in ratioPanel);
    rows.forEach((name) => seen.add(name));
    return { label, rows };
  }).filter((group) => group.rows.length > 0);

  const ungrouped = Object.keys(ratioPanel).filter((name) => !seen.has(name));
  if (ungrouped.length > 0) {
    groups.push({ label: "Other", rows: ungrouped });
  }

  return (
    <table className="ratio-table">
      <thead>
        <tr>
          <th>Ratio</th>
          <th>Value</th>
          <th>Status</th>
        </tr>
      </thead>
      {groups.map((group) => (
        <tbody key={group.label}>
          <tr className="ratio-group-row">
            <th colSpan={3}>{group.label}</th>
          </tr>
          {group.rows.map((name) => {
            const { value, status } = ratioPanel[name];
            const reason = unclassifiedReasons?.[name];
            return (
              <tr key={name} className={`status-row-${status}`}>
                <td>
                  {formatRatioName(name)}
                  {reason && <span className="ratio-note">{reason}</span>}
                </td>
                <td className="numeric">{formatValue(value)}</td>
                <td>
                  <StatusBadge status={status} />
                </td>
              </tr>
            );
          })}
        </tbody>
      ))}
    </table>
  );
}
