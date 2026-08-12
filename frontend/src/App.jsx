import { useEffect, useState } from "react";
import { AuthError, analyze, clearCredentials, fetchProfiles, recompute, setCredentials } from "./api.js";
import CompanyPicker from "./components/CompanyPicker.jsx";
import FileUpload from "./components/FileUpload.jsx";
import RatioTable from "./components/RatioTable.jsx";
import FocusList from "./components/FocusList.jsx";
import NeedsReview from "./components/NeedsReview.jsx";
import TrendCoverage from "./components/TrendCoverage.jsx";
import TrendDetail from "./components/TrendDetail.jsx";
import StatusStrip from "./components/StatusStrip.jsx";
import LoginGate from "./components/LoginGate.jsx";
import AppHeader from "./components/AppHeader.jsx";
import ManualEntry from "./components/ManualEntry.jsx";

export default function App() {
  // Everything below lives only in React state for the life of the page.
  // No localStorage/sessionStorage: refreshing the page starts over,
  // including the backend credential entered via LoginGate below.
  const [needsAuth, setNeedsAuth] = useState(false);
  const [authError, setAuthError] = useState(null);
  const [profiles, setProfiles] = useState([]);
  const [profilesError, setProfilesError] = useState(null);
  // Empty means screening, which is the default path. A profile is only
  // chosen once covenants have actually been negotiated for that company.
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [covenantMode, setCovenantMode] = useState(false);
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(false);
  const [analyzeError, setAnalyzeError] = useState(null);
  const [result, setResult] = useState(null);
  const [showAllRatios, setShowAllRatios] = useState(false);
  const [showTrendDetail, setShowTrendDetail] = useState(false);
  const [showNeedsReview, setShowNeedsReview] = useState(false);
  const [showManualEntry, setShowManualEntry] = useState(false);
  // Typed-in figures, keyed by fiscal year then schema field. In memory
  // only, like everything else here.
  const [manualValues, setManualValues] = useState({});
  const [recomputing, setRecomputing] = useState(false);

  // afterLogin distinguishes the 401 on first page load, when no credential
  // has been entered yet and none is expected, from a 401 following an
  // actual attempt. Reporting the first one as "Invalid credentials" told
  // the user they had got something wrong before they had typed anything.
  function loadProfiles(afterLogin = false) {
    fetchProfiles()
      .then((data) => {
        setNeedsAuth(false);
        setAuthError(null);
        setProfiles(data);
      })
      .catch((err) => {
        if (err instanceof AuthError) {
          clearCredentials();
          setNeedsAuth(true);
          setAuthError(afterLogin ? err.message : null);
        } else {
          setProfilesError(err.message);
        }
      });
  }

  useEffect(() => {
    loadProfiles();
  }, []);

  function handleLogin(username, password) {
    setCredentials(username, password);
    loadProfiles(true);
  }

  async function handleAnalyze(e) {
    e.preventDefault();
    if (files.length === 0) return;
    if (covenantMode && !selectedProfileId) return;

    setLoading(true);
    setAnalyzeError(null);
    setResult(null);

    try {
      const data = await analyze({
        files,
        profileId: covenantMode ? selectedProfileId : null,
      });
      setResult(data);
      setManualValues({});
      setShowManualEntry(false);
      setShowAllRatios(false);
      setShowTrendDetail(false);
      setShowNeedsReview(false);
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

  const manualEntryCount = Object.values(manualValues).reduce(
    (total, byField) =>
      total + Object.values(byField || {}).filter((v) => v !== "" && v !== undefined).length,
    0
  );

  // Nothing persists, so leaving the page loses typed figures. Warn only
  // once there is something to lose.
  useEffect(() => {
    if (manualEntryCount === 0) return undefined;
    function warn(event) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [manualEntryCount]);

  function handleManualChange(fiscalYear, field, value) {
    setManualValues((prev) => ({
      ...prev,
      [fiscalYear]: { ...(prev[fiscalYear] || {}), [field]: value },
    }));
  }

  async function handleRecompute() {
    if (!result?.financials) return;
    setRecomputing(true);
    setAnalyzeError(null);
    try {
      const data = await recompute({
        financials: result.financials,
        manualValues,
        profileId: covenantMode ? selectedProfileId : null,
        currency: result.currency,
        currencyBasis: result.currency_basis,
        currencyNote: result.currency_note,
      });
      // needs_review comes from parsing and is unchanged by typing a figure
      // in, so it is carried across rather than dropped from the view.
      setResult((prev) => ({ ...prev, ...data, needs_review: prev.needs_review }));
      setShowAllRatios(true);
    } catch (err) {
      if (err instanceof AuthError) {
        clearCredentials();
        setNeedsAuth(true);
        setAuthError(err.message);
      } else {
        setAnalyzeError(err.message);
      }
    } finally {
      setRecomputing(false);
    }
  }

  if (needsAuth) {
    return <LoginGate onSubmit={handleLogin} error={authError} />;
  }

  const summary = result?.risk_summary;
  const reviewCount = result ? countReviewItems(result.needs_review) : 0;

  return (
    <div className="page">
      <AppHeader />

      {profilesError && <div className="banner banner-error">{profilesError}</div>}

      <form className="analyze-form" onSubmit={handleAnalyze}>
        <FileUpload files={files} onChange={setFiles} disabled={loading} />

        <button
          type="submit"
          disabled={loading || files.length === 0 || (covenantMode && !selectedProfileId)}
        >
          {loading ? "Screening..." : covenantMode ? "Check covenants" : "Screen"}
        </button>

        <div className="covenant-mode">
          <label className="covenant-toggle">
            <input
              type="checkbox"
              checked={covenantMode}
              onChange={(e) => setCovenantMode(e.target.checked)}
              disabled={loading}
            />
            Check against finalized covenant terms
          </label>
          <p className="covenant-hint">
            Only for a company whose covenants Nandan has already negotiated. Leave this off
            to screen a new target against general credit convention.
          </p>
          {covenantMode && (
            <CompanyPicker
              profiles={profiles}
              selectedProfileId={selectedProfileId}
              onChange={setSelectedProfileId}
              disabled={loading}
            />
          )}
        </div>
      </form>

      {analyzeError && <div className="banner banner-error">{analyzeError}</div>}

      {result && (
        <div className="results">
          {summary && !summary.error ? (
            <section className="result-main">
              <h2>{summary.mode === "covenant" ? "Covenant check" : "Screening result"}</h2>

              <p className="meta">
                {summary.years_analyzed.join(" to ")} &nbsp;|&nbsp; Units:{" "}
                <strong>{result.currency || "not stated"}</strong> &nbsp;|&nbsp; Trend data:{" "}
                <TrendCoverage
                  status={summary.trend_status}
                  coverage={summary.trend_coverage}
                />
              </p>

              {summary.provisional_note && (
                <p className="provisional-note">{summary.provisional_note}</p>
              )}

              {summary.ebitda_basis_note && (
                <p className="provisional-note">{summary.ebitda_basis_note}</p>
              )}

              {result.currency_note && (
                <p className="provisional-note">{result.currency_note}</p>
              )}

              <StatusStrip counts={summary.status_counts} />

              <div className="ratios-header trend-detail-header">
                <h3>Trend detail</h3>
                <button
                  type="button"
                  className="toggle-button"
                  onClick={() => setShowTrendDetail((v) => !v)}
                >
                  {showTrendDetail ? "hide" : "show"}
                </button>
              </div>
              {showTrendDetail && <TrendDetail coverage={summary.trend_coverage} />}

              <h3>What to look at first</h3>
              <FocusList
                risks={summary.primary_risks}
                emptyNote="Nothing scored worse than good on the ratios that could be computed. Check the needs review section below before treating that as a clean result."
              />

              <div className="ratios-header">
                <h3>Fill in missing figures ({result.missing_fields?.length ?? 0})</h3>
                <button
                  type="button"
                  className="toggle-button"
                  onClick={() => setShowManualEntry((v) => !v)}
                >
                  {showManualEntry ? "hide" : "show"}
                </button>
              </div>
              {showManualEntry && (
                <ManualEntry
                  missingFields={result.missing_fields}
                  years={summary.years_analyzed}
                  values={manualValues}
                  onChange={handleManualChange}
                  onRecompute={handleRecompute}
                  onClear={() => setManualValues({})}
                  busy={recomputing}
                />
              )}

              <div className="ratios-header">
                <h3>All ratios</h3>
                <button
                  type="button"
                  className="toggle-button"
                  onClick={() => setShowAllRatios((v) => !v)}
                >
                  {showAllRatios ? "hide" : "show"}
                </button>
              </div>
              {showAllRatios && (
                <RatioTable
                  ratioPanel={summary.ratio_panel}
                  unclassifiedReasons={summary.unclassified_reasons}
                />
              )}
            </section>
          ) : (
            <section className="result-main">
              <h2>No result</h2>
              <p className="empty-note">
                No ratio panel could be produced. None of the uploaded sheets had a fiscal
                year that could be matched to its figures. See needs review below.
              </p>
            </section>
          )}

          <section className="result-secondary">
            <div className="ratios-header">
              <h3>Needs review ({reviewCount})</h3>
              <button
                type="button"
                className="toggle-button"
                onClick={() => setShowNeedsReview((v) => !v)}
              >
                {showNeedsReview ? "hide" : "show"}
              </button>
            </div>
            {showNeedsReview && <NeedsReview needsReview={result.needs_review} />}
          </section>
        </div>
      )}
    </div>
  );
}

function countReviewItems(needsReview) {
  if (!needsReview) return 0;
  return Object.values(needsReview).reduce(
    (total, value) => total + (Array.isArray(value) ? value.length : 0),
    0
  );
}
