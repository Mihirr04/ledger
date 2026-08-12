import { useEffect, useState } from "react";
import { AuthError, analyze, clearCredentials, fetchProfiles, setCredentials } from "./api.js";
import CompanyPicker from "./components/CompanyPicker.jsx";
import FileUpload from "./components/FileUpload.jsx";
import RatioTable from "./components/RatioTable.jsx";
import PrimaryRisks from "./components/PrimaryRisks.jsx";
import DiligenceChecklist from "./components/DiligenceChecklist.jsx";
import NeedsReview from "./components/NeedsReview.jsx";
import TrendCoverage from "./components/TrendCoverage.jsx";
import LoginGate from "./components/LoginGate.jsx";

export default function App() {
  // Everything below lives only in React state for the life of the page.
  // No localStorage/sessionStorage: refreshing the page starts over,
  // including the backend credential entered via LoginGate below.
  const [needsAuth, setNeedsAuth] = useState(false);
  const [authError, setAuthError] = useState(null);
  const [profiles, setProfiles] = useState([]);
  const [profilesError, setProfilesError] = useState(null);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [analyzeError, setAnalyzeError] = useState(null);
  const [result, setResult] = useState(null);

  function loadProfiles() {
    fetchProfiles()
      .then((data) => {
        setNeedsAuth(false);
        setAuthError(null);
        setProfiles(data);
        if (data.length > 0) setSelectedProfileId(data[0].id);
      })
      .catch((err) => {
        if (err instanceof AuthError) {
          clearCredentials();
          setNeedsAuth(true);
          setAuthError(err.message);
        } else {
          setProfilesError(err.message);
        }
      });
  }

  useEffect(loadProfiles, []);

  function handleLogin(username, password) {
    setCredentials(username, password);
    loadProfiles();
  }

  async function handleAnalyze(e) {
    e.preventDefault();
    if (files.length === 0 || !selectedProfileId) return;

    setLoading(true);
    setAnalyzeError(null);
    setResult(null);

    try {
      const data = await analyze({ files, profileId: selectedProfileId });
      setResult(data);
    } catch (err) {
      if (err instanceof AuthError) {
        clearCredentials();
        setNeedsAuth(true);
        setAuthError(err.message);
      } else {
        setAnalyzeError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }

  if (needsAuth) {
    return <LoginGate onSubmit={handleLogin} error={authError} />;
  }

  return (
    <div className="page">
      <header>
        <h1>Ledger</h1>
        <p className="subtitle">First-pass credit diligence on target company financials.</p>
      </header>

      {profilesError && <div className="banner banner-error">{profilesError}</div>}

      <form className="analyze-form" onSubmit={handleAnalyze}>
        <CompanyPicker
          profiles={profiles}
          selectedProfileId={selectedProfileId}
          onChange={setSelectedProfileId}
          disabled={loading}
        />
        <FileUpload files={files} onChange={setFiles} disabled={loading} />
        <button type="submit" disabled={loading || files.length === 0 || !selectedProfileId}>
          {loading ? "Analyzing..." : "Analyze"}
        </button>
      </form>

      {analyzeError && <div className="banner banner-error">{analyzeError}</div>}

      {result && (
        <div className="results">
          <section>
            <h2>
              Risk Summary &mdash; {result.risk_summary?.company_name || result.company_name}
            </h2>
            {result.risk_summary ? (
              <>
                <p className="meta">
                  Latest FY: <strong>{result.risk_summary.latest_year}</strong> &nbsp;|&nbsp;
                  Years analyzed: {result.risk_summary.years_analyzed.join(", ")} &nbsp;|&nbsp;
                  Trend data:{" "}
                  <TrendCoverage
                    status={result.risk_summary.trend_status}
                    coverage={result.risk_summary.trend_coverage}
                  />
                </p>

                <h3>Ratio Panel</h3>
                <RatioTable ratioPanel={result.risk_summary.ratio_panel} />

                <h3>Primary Risks</h3>
                <PrimaryRisks risks={result.risk_summary.primary_risks} />

                <h3>Diligence Checklist</h3>
                <DiligenceChecklist items={result.risk_summary.diligence_checklist} />
              </>
            ) : (
              <p className="empty-note">
                No ratio panel could be produced &mdash; none of the uploaded sheets had a
                parseable fiscal year header. See Needs Review below.
              </p>
            )}
          </section>

          <section>
            <h2>Needs Review</h2>
            <NeedsReview needsReview={result.needs_review} />
          </section>
        </div>
      )}
    </div>
  );
}
