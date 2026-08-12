import { formatRatioName, formatValue } from "../labels";
import StatusBadge from "./StatusBadge.jsx";

// The primary output of a screening run: what to scrutinise first, ranked
// by severity, each with the question to take back to the target company.
// Replaces the old split between a risk list and a separate diligence
// checklist, which showed the same finding twice, once as a status and once
// as its pointer text, and left the analyst to pair them up by eye.
export default function FocusList({ risks, emptyNote }) {
  if (!risks || risks.length === 0) {
    return <p className="empty-note">{emptyNote}</p>;
  }

  return (
    <ol className="focus-list">
      {risks.map((risk, i) => (
        <li key={i} className={`focus-item focus-${risk.status}`}>
          <div className="focus-head">
            <StatusBadge status={risk.status} />
            <span className="focus-name">{formatRatioName(risk.ratio)}</span>
            <span className="focus-value">
              {typeof risk.value === "number" ? formatValue(risk.value) : risk.value}
            </span>
            {risk.basis === "derived" && <span className="basis-chip">derived</span>}
            {risk.manual_inputs?.length > 0 && (
              <span
                className="basis-chip basis-chip-manual"
                title={`Uses manually entered: ${risk.manual_inputs.join(", ")}`}
              >
                manual
              </span>
            )}
          </div>
          {risk.pointer && <p className="focus-pointer">{risk.pointer}</p>}
        </li>
      ))}
    </ol>
  );
}
