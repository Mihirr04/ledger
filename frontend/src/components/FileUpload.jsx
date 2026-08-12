export default function FileUpload({ files, onChange, disabled }) {
  function handleFileInput(e) {
    onChange(Array.from(e.target.files));
  }

  function removeFile(index) {
    onChange(files.filter((_, i) => i !== index));
  }

  return (
    <div className="field">
      <span className="field-label">
        Financial statements (.xlsx, .xls, .csv, .pdf). Upload multiple files if the
        P&amp;L, balance sheet and cash flow are split across separate files or pages.
      </span>
      <input
        type="file"
        accept=".xlsx,.xls,.csv,.pdf"
        multiple
        onChange={handleFileInput}
        disabled={disabled}
      />
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((file, i) => (
            <li key={`${file.name}-${i}`}>
              {file.name}
              <button
                type="button"
                className="link-button"
                onClick={() => removeFile(i)}
                disabled={disabled}
              >
                remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
