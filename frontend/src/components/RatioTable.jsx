import { formatRatioName, formatValue } from "../labels.js";
import StatusBadge from "./StatusBadge.jsx";

export default function RatioTable({ ratioPanel }) {
  const entries = Object.entries(ratioPanel);

  return (
    <table className="ratio-table">
      <thead>
        <tr>
          <th>Ratio</th>
          <th>Value</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        {entries.map(([name, { value, status }]) => (
          <tr key={name} className={`status-row-${status}`}>
            <td>{formatRatioName(name)}</td>
            <td className="numeric">{formatValue(value)}</td>
            <td>
              <StatusBadge status={status} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
