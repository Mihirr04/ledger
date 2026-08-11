import { formatRatioName, formatValue } from "../labels.js";
import StatusBadge from "./StatusBadge.jsx";

// primary_risks arrives pre-sorted by severity (most severe first) from
// flagging.generate_risk_summary; this component does not re-sort.
export default function PrimaryRisks({ risks }) {
  if (risks.length === 0) {
    return <p className="empty-note">No amber, red, or covenant-breach items in the latest year.</p>;
  }

  return (
    <ol className="risk-list">
      {risks.map((risk, i) => (
        <li key={`${risk.ratio}-${i}`}>
          <div className="risk-heading">
            <StatusBadge status={risk.status} />
            <span className="risk-name">{formatRatioName(risk.ratio)}</span>
            <span className="risk-value">= {formatValue(risk.value)}</span>
            <span className="risk-source">({risk.threshold_source})</span>
          </div>
          {risk.pointer && <p className="risk-pointer">{risk.pointer}</p>}
        </li>
      ))}
    </ol>
  );
}
