// Thin fetch wrapper around the Ledger API. No caching, no client-side
// persistence: every call goes straight to the backend, and results live
// only in React state for the lifetime of the page.
//
// The frontend and backend are separate origins in production (two Render
// services), each behind its own HTTP Basic auth check for the *same*
// shared credential (see src/api/auth.py and frontend/server.js). The
// browser's native login prompt authenticates the page load against the
// frontend origin only; it does not carry over to fetch() calls against
// the backend origin. So the backend credential has to be attached
// explicitly, as an Authorization header on every request, rather than
// relied on implicitly. Held in memory only (see setCredentials), same
// no-persistence rule as the rest of the app's state.

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

let credentials = null; // { username, password } | null

export function setCredentials(username, password) {
  credentials = { username, password };
}

export function clearCredentials() {
  credentials = null;
}

function authHeaders() {
  if (!credentials) return {};
  const encoded = btoa(`${credentials.username}:${credentials.password}`);
  return { Authorization: `Basic ${encoded}` };
}

export class AuthError extends Error {}

async function parseErrorMessage(response) {
  try {
    const body = await response.json();
    return body.detail || response.statusText;
  } catch {
    return response.statusText;
  }
}

export async function fetchProfiles() {
  const response = await fetch(`${API_BASE_URL}/profiles`, {
    headers: authHeaders(),
  });
  if (response.status === 401) {
    throw new AuthError(await parseErrorMessage(response));
  }
  if (!response.ok) {
    throw new Error(`Failed to load profiles: ${await parseErrorMessage(response)}`);
  }
  return response.json();
}

export async function analyze({ files, profileId, companyName, currency }) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  // Omitted entirely for screening. Sending an empty string would reach the
  // backend as a falsy profile id rather than as no profile at all.
  if (profileId) formData.append("profile_id", profileId);
  if (companyName) formData.append("company_name", companyName);
  if (currency) formData.append("currency", currency);

  const response = await fetch(`${API_BASE_URL}/analyze`, {
    method: "POST",
    headers: authHeaders(),
    body: formData,
  });

  if (response.status === 401) {
    throw new AuthError(await parseErrorMessage(response));
  }
  if (!response.ok) {
    throw new Error(`Analysis failed: ${await parseErrorMessage(response)}`);
  }
  return response.json();
}

export async function recompute({ financials, manualValues, profileId, currency, currencyBasis, currencyNote }) {
  const response = await fetch(`${API_BASE_URL}/recompute`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({
      financials,
      manual_values: manualValues,
      profile_id: profileId || null,
      currency: currency ?? null,
      currency_basis: currencyBasis ?? null,
      currency_note: currencyNote ?? null,
    }),
  });

  if (response.status === 401) {
    throw new AuthError(await parseErrorMessage(response));
  }
  if (!response.ok) {
    throw new Error(`Recompute failed: ${await parseErrorMessage(response)}`);
  }
  return response.json();
}
