// Single source of the page header. LoginGate and the main app both render
// it, because carrying two copies is what let the login screen keep
// describing the tool as "First-pass credit diligence" after everything
// else had been refocused on screening. A user meets the login screen
// first, so that copy was the one line most likely to be read and least
// likely to be updated.
export default function AppHeader() {
  return (
    <header>
      <h1>Ledger</h1>
      <p className="subtitle">First pass credit screening on target company financials.</p>
    </header>
  );
}
