import { useRef, useState } from "react";
import AppHeader from "./AppHeader.jsx";

// Shown only when the backend's Basic auth gate rejects an unauthenticated
// request (see api.js). The frontend's own auth gate (server.js) is a
// separate check the browser's native prompt already handled to get this
// far; this form collects the same shared credential again so it can be
// attached explicitly to backend calls, since the two origins don't share
// the browser's cached auth state.
//
// The fields are deliberately uncontrolled and read from refs at submit.
// Controlled inputs looked cleaner but broke against password managers:
// Chrome fills the DOM without reliably firing React's onChange, so both
// fields rendered full while state stayed empty and the button that gated
// on that state stayed disabled. The user saw a filled form, a dead
// button, and no explanation, which is a lockout from a service that was
// working fine. Reading the DOM at submit removes the state that could
// disagree with what is on screen, rather than trying to keep the two in
// sync against an event the browser may never send.
export default function LoginGate({ onSubmit, error }) {
  const usernameRef = useRef(null);
  const passwordRef = useRef(null);
  const [missingFields, setMissingFields] = useState(false);

  function handleSubmit(e) {
    e.preventDefault();
    const username = usernameRef.current?.value ?? "";
    const password = passwordRef.current?.value ?? "";
    if (!username || !password) {
      setMissingFields(true);
      return;
    }
    setMissingFields(false);
    onSubmit(username, password);
  }

  return (
    <div className="page">
      <AppHeader />

      <form className="analyze-form" onSubmit={handleSubmit}>
        <p className="meta">Enter the shared team credential to reach the Ledger API.</p>
        {error && <div className="banner banner-error">{error}</div>}
        {missingFields && (
          <div className="banner banner-error">Enter both a username and a password.</div>
        )}
        <label className="field">
          <span className="field-label">Username</span>
          <input
            type="text"
            name="username"
            autoComplete="username"
            ref={usernameRef}
            autoFocus
          />
        </label>
        <label className="field">
          <span className="field-label">Password</span>
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            ref={passwordRef}
          />
        </label>
        <button type="submit">Continue</button>
      </form>
    </div>
  );
}
