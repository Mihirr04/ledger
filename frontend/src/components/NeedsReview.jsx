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
    realigned_year_headers: realignedYearHeaders = [],
    discarded_year_headers: discardedYearHeaders = [],
    unassigned_value_columns: unassignedValueColumns = [],
    pdf_statements_not_found: pdfStatementsNotFound = [],
    pdf_unresolved_pages: pdfUnresolvedPages = [],
    pdf_scanned_files: pdfScannedFiles = [],
  } = needsReview;

  const totalItems =
    unmappedLabels.length + flaggedNoteColumns.length + sheetsNeedingYears.length +
    crossSheetConflicts.length + realignedYearHeaders.length + discardedYearHeaders.length +
    unassignedValueColumns.length + pdfStatementsNotFound.length + pdfUnresolvedPages.length +
    pdfScannedFiles.length;

  const statementLabels = {
    balance_sheet: "Balance Sheet",
    profit_and_loss: "Statement of Profit and Loss",
    cash_flow: "Cash Flow Statement",
  };

  return (
    <div className="needs-review">
      <p className="needs-review-note">
        Read only. To fix any of the below, correct the source file and re-upload.
        There is no in-app editing yet.
      </p>

      {totalItems === 0 && <p className="empty-note">Nothing needs review.</p>}

      {pdfScannedFiles.length > 0 && (
        <div className="review-section">
          <h3>Scanned PDFs, not readable ({pdfScannedFiles.length})</h3>
          <p className="needs-review-note">
            These files are images of statements rather than text, so nothing could be
            read from them. This is the reason a result may look empty or thin. Reading
            them needs OCR, which this version does not do.
          </p>
          <table>
            <thead>
              <tr>
                <th>File</th>
                <th>Pages</th>
                <th>Text found</th>
                <th>What to do</th>
              </tr>
            </thead>
            <tbody>
              {pdfScannedFiles.map((item, i) => (
                <tr key={i}>
                  <td>{item.file}</td>
                  <td>{item.pages}</td>
                  <td>{item.extractable_characters} characters</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {discardedYearHeaders.length > 0 && (
        <div className="review-section">
          <h3>Fiscal years dropped ({discardedYearHeaders.length})</h3>
          <p className="needs-review-note">
            A year header that couldn't be tied to a column of figures. Any statement
            listed here contributed nothing to that fiscal year, so ratios drawing on it
            may be blank even though the year appears elsewhere.
          </p>
          <table>
            <thead>
              <tr>
                <th>Sheet</th>
                <th>Fiscal Year</th>
                <th>Column</th>
                <th>Header text</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {discardedYearHeaders.map((item, i) => (
                <tr key={i}>
                  <td>{item.sheet}</td>
                  <td>{item.fiscal_year}</td>
                  <td>{item.column_index}</td>
                  <td>{item.raw_header}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {realignedYearHeaders.length > 0 && (
        <div className="review-section">
          <h3>Fiscal years re-matched to a column ({realignedYearHeaders.length})</h3>
          <p className="needs-review-note">
            The header sat beside its own figures rather than above them, so it was
            matched to the adjacent column. Worth a glance to confirm the year lines up
            with the numbers you'd expect.
          </p>
          <table>
            <thead>
              <tr>
                <th>Sheet</th>
                <th>Fiscal Year</th>
                <th>From</th>
                <th>To</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {realignedYearHeaders.map((item, i) => (
                <tr key={i}>
                  <td>{item.sheet}</td>
                  <td>{item.fiscal_year}</td>
                  <td>{item.from_column}</td>
                  <td>{item.to_column}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {unassignedValueColumns.length > 0 && (
        <div className="review-section">
          <h3>Value columns with no fiscal year ({unassignedValueColumns.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Sheet</th>
                <th>Column</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {unassignedValueColumns.map((item, i) => (
                <tr key={i}>
                  <td>{item.sheet}</td>
                  <td>{item.column_index}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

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

      {pdfStatementsNotFound.length > 0 && (
        <div className="review-section">
          <h3>PDF statements not found ({pdfStatementsNotFound.length})</h3>
          <p>
            None of the uploaded PDFs had a page matching these statement types, so they
            weren't included in the analysis:
          </p>
          <ul>
            {pdfStatementsNotFound.map((statementType, i) => (
              <li key={i}>{statementLabels[statementType] || statementType}</li>
            ))}
          </ul>
        </div>
      )}

      {pdfUnresolvedPages.length > 0 && (
        <div className="review-section">
          <h3>PDF pages needing manual review ({pdfUnresolvedPages.length})</h3>
          <table>
            <thead>
              <tr>
                <th>File</th>
                <th>Page</th>
                <th>Statement</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {pdfUnresolvedPages.map((item, i) => (
                <tr key={i}>
                  <td>{item.file}</td>
                  <td>{item.page}</td>
                  <td>{statementLabels[item.statement_type] || item.statement_type}</td>
                  <td>{item.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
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
