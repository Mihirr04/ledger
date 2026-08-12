import { formatFieldName, formatRatioName } from "../labels";

// Fills the gap extraction leaves. Where a figure could not be read off the
// document, the analyst can read it themselves and type it in, and the
// panel recomputes through the same backend path automatic extraction uses.
// Nothing here computes a ratio: the values go back to the server and the
// same compute_all and screening logic produces the answer, so a typed
// figure is exactly as trustworthy as a parsed one and no more.
//
// Grouped by statement rather than listed flat, because the analyst works
// from one document at a time and a flat list of fifteen field names is a
// worse version of the same information.
const STATEMENT_ORDER = [
  "Statement of Profit and Loss",
  "Balance Sheet",
  "Cash Flow Statement",
];

export default function ManualEntry({
  missingFields,
  years,
  values,
  onChange,
  onRecompute,
  onClear,
  busy,
}) {
  if (!missingFields || missingFields.length === 0) {
    return (
      <p className="empty-note">
        Every figure the ratios need was read from the document. Nothing to fill in.
      </p>
    );
  }

  const groups = STATEMENT_ORDER.map((statement) => ({
    statement,
    fields: missingFields.filter((f) => f.statement === statement),
  })).filter((g) => g.fields.length > 0);

  const entryCount = Object.values(values || {}).reduce(
    (total, byField) =>
      total + Object.values(byField || {}).filter((v) => v !== "" && v !== undefined).length,
    0
  );

  return (
    <div className="manual-entry">
      <p className="needs-review-note">
        Extraction could not read these from the document. Type any you can read yourself
        and the ratios recompute. Enter figures in the same units the document uses.
        Values are not saved and are lost if you reload the page.
      </p>

      {groups.map((group) => (
        <div className="review-section" key={group.statement}>
          <h4>{group.statement}</h4>
          <table className="manual-table">
            <thead>
              <tr>
                <th>Figure</th>
                {years.map((fy) => (
                  <th key={fy}>{fy}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {group.fields.map((field) => (
                <tr key={field.field}>
                  <td>
                    {formatFieldName(field.field)}
                    <span className="manual-unlocks">
                      unlocks: {field.unlocks.map(formatRatioName).join(", ")}
                    </span>
                  </td>
                  {years.map((fy) => {
                    const parsed = field.existing?.[fy];
                    // A figure that parsed for one year but not the other is
                    // common and easy to miss, so the year that is already
                    // known is shown rather than left as an empty box that
                    // invites re-typing what the document already gave.
                    if (parsed !== null && parsed !== undefined) {
                      return (
                        <td key={fy} className="numeric manual-known">
                          {parsed.toLocaleString()}
                          <span className="manual-known-tag">from document</span>
                        </td>
                      );
                    }
                    return (
                      <td key={fy} className="numeric">
                        <input
                          type="number"
                          step="any"
                          className="manual-input"
                          value={values?.[fy]?.[field.field] ?? ""}
                          onChange={(e) => onChange(fy, field.field, e.target.value)}
                          disabled={busy}
                          aria-label={`${field.field} ${fy}`}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}

      <div className="manual-actions">
        <button type="button" onClick={onRecompute} disabled={busy || entryCount === 0}>
          {busy ? "Recomputing..." : `Recompute with ${entryCount} value${entryCount === 1 ? "" : "s"}`}
        </button>
        {entryCount > 0 && (
          <button type="button" className="toggle-button" onClick={onClear} disabled={busy}>
            clear all entries
          </button>
        )}
      </div>
    </div>
  );
}
