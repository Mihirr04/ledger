// Read-only for v1, by design: this section surfaces what the pipeline
// couldn't resolve with confidence, but fixing it means correcting the
// source file and re-uploading, not editing in the app. An inline-edit
// UI is future scope, not this one.
export default function NeedsReview({ needsReview }) {
  const {
    unmapped_labels: unmappedLabels,
    flagged_note_columns: flaggedNoteColumns,
    sheets_needing_manual_year_assignment: sheetsNeedingYears,
    cross_sheet_conflicts: crossSheetConflicts,
  } = needsReview;

  const totalItems =
    unmappedLabels.length + flaggedNoteColumns.length + sheetsNeedingYears.length + crossSheetConflicts.length;

  return (
    <div className="needs-review">
      <p className="needs-review-note">
        Read-only. To fix any of the below, correct the source file and re-upload &mdash;
        there's no in-app editing yet.
      </p>

      {totalItems === 0 && <p className="empty-note">Nothing needs review.</p>}

      {unmappedLabels.length > 0 && (
        <div className="review-section">
          <h3>Unmapped labels ({unmappedLabels.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Sheet</th>
                <th>Row</th>
                <th>Label</th>
                <th>Confidence</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {unmappedLabels.map((item, i) => (
                <tr key={i}>
                  <td>{item.sheet}</td>
                  <td>{item.row_index}</td>
                  <td>{item.label}</td>
                  <td>{item.confidence.toFixed(2)}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {flaggedNoteColumns.length > 0 && (
        <div className="review-section">
          <h3>Flagged note/schedule columns ({flaggedNoteColumns.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Sheet</th>
                <th>Column</th>
                <th>Confidence</th>
                <th>Sample values</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {flaggedNoteColumns.map((item, i) => (
                <tr key={i}>
                  <td>{item.sheet}</td>
                  <td>{item.column_index}</td>
                  <td>{item.confidence.toFixed(2)}</td>
                  <td>{item.sample_values.join(", ")}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {sheetsNeedingYears.length > 0 && (
        <div className="review-section">
          <h3>Sheets needing manual year assignment ({sheetsNeedingYears.length})</h3>
          <p>
            No fiscal year header could be parsed on these sheets, so their data was excluded
            from the analysis entirely:
          </p>
          <ul>
            {sheetsNeedingYears.map((sheet, i) => (
              <li key={i}>{sheet}</li>
            ))}
          </ul>
        </div>
      )}

      {crossSheetConflicts.length > 0 && (
        <div className="review-section">
          <h3>Cross-sheet conflicts ({crossSheetConflicts.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Fiscal Year</th>
                <th>Sheet</th>
                <th>Existing value</th>
                <th>Conflicting value</th>
              </tr>
            </thead>
            <tbody>
              {crossSheetConflicts.map((item, i) => (
                <tr key={i}>
                  <td>{item.field}</td>
                  <td>{item.fiscal_year}</td>
                  <td>{item.sheet}</td>
                  <td>{item.existing_value}</td>
                  <td>{item.new_value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
