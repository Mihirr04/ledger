export default function FileUpload({ files, onChange, disabled }) {
  // Selections accumulate rather than replace. The whole reason this input
  // is multiple is that a target's P&L, balance sheet and cash flow often
  // arrive as separate files, and picking them one at a time is the natural
  // way to do that. Replacing the list on each pick meant the second
  // selection silently dropped the first, which looked like adding a file
  // right up until the screening came back missing a statement.
  function handleFileInput(e) {
    const picked = Array.from(e.target.files);
    // Clearing the input lets the same filename be picked again later, which
    // the browser otherwise suppresses as "no change". The list below is the
    // real record of what will be screened, not the input's own caption.
    e.target.value = "";
    if (picked.length === 0) return;

    // Keyed by name so re-picking a file replaces it in place rather than
    // queueing it twice, which is what you want after correcting a source
    // file and picking it again.
    const byName = new Map(files.map((file) => [file.name, file]));
    picked.forEach((file) => byName.set(file.name, file));
    onChange([...byName.values()]);
  }

  function removeFile(name) {
    onChange(files.filter((file) => file.name !== name));
  }

  return (
    <div className="field">
      <span className="field-label">
        Financial statements (.xlsx, .xls, .csv, .pdf). Add them all at once or a few at a
        time if the P&amp;L, balance sheet and cash flow are split across separate files.
      </span>
      <input
        type="file"
        accept=".xlsx,.xls,.csv,.pdf"
        multiple
        onChange={handleFileInput}
        disabled={disabled}
      />
      {files.length > 0 && (
        <>
          <div className="file-list-header">
            <span>
              {files.length} file{files.length === 1 ? "" : "s"} ready to screen
            </span>
            <button
              type="button"
              className="link-button"
              onClick={() => onChange([])}
              disabled={disabled}
            >
              clear all
            </button>
          </div>
          <ul className="file-list">
            {files.map((file) => (
              <li key={file.name}>
                {file.name}
                <button
                  type="button"
                  className="link-button"
                  onClick={() => removeFile(file.name)}
                  disabled={disabled}
                >
                  remove
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
