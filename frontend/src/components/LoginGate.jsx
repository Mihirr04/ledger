import { useState } from "react";

// Shown only when the backend's Basic auth gate rejects an unauthenticated
// request (see api.js). The frontend's own auth gate (server.js) is a
// separate check the browser's native prompt already handled to get this
// far; this form collects the same shared credential again so it can be
// attached explicitly to backend calls, since the two origins don't share
// the browser's cached auth state.
export default function LoginGate({ onSubmit, error }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    onSubmit(username, password);
  }

  return (
    <div className="page">
      <header>
        <h1>Ledger</h1>
        <p className="subtitle">First-pass credit diligence on target company financials.</p>
      </header>

      <form className="analyze-form" onSubmit={handleSubmit}>
        <p className="meta">Enter the shared team credential to reach the Ledger API.</p>
        {error && <div className="banner banner-error">{error}</div>}
        <label className="field">
          <span className="field-label">Username</span>
          <input
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoFocus
          />
        </label>
        <label className="field">
          <span className="field-label">Password</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" disabled={!username || !password}>
          Continue
        </button>
      </form>
    </div>
  );
}
