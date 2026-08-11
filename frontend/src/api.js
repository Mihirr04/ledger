// Thin fetch wrapper around the Ledger API. No caching, no client-side
// persistence: every call goes straight to the backend, and results live
// only in React state for the lifetime of the page.

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function parseErrorMessage(response) {
  try {
    const body = await response.json();
    return body.detail || response.statusText;
  } catch {
    return response.statusText;
  }
}

export async function fetchProfiles() {
  const response = await fetch(`${API_BASE_URL}/profiles`);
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
  formData.append("profile_id", profileId);
  if (companyName) formData.append("company_name", companyName);
  if (currency) formData.append("currency", currency);

  const response = await fetch(`${API_BASE_URL}/analyze`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    throw new Error(`Analysis failed: ${await parseErrorMessage(response)}`);
  }
  return response.json();
}
