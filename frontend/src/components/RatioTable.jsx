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
            const { value, status, basis, manual_inputs: manualInputs } = ratioPanel[name];
            const reason = unclassifiedReasons?.[name];
            return (
              <tr key={name} className={`status-row-${status}`}>
                <td>
                  {formatRatioName(name)}
                  {/* Only "derived" is marked. A reported figure is the
                      normal case and needs no annotation; the point of the
                      marker is that this one rests on an assumption the
                      statement itself did not make. */}
                  {basis === "derived" && <span className="basis-chip">derived</span>}
                  {/* Shown alongside "derived", never instead of it: a ratio
                      can rest on a reconstructed EBITDA whose inputs were
                      typed in, and both facts matter later. */}
                  {manualInputs?.length > 0 && (
                    <span
                      className="basis-chip basis-chip-manual"
                      title={`Uses manually entered: ${manualInputs.join(", ")}`}
                    >
                      manual
                    </span>
                  )}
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
