# Ledger — Project Context

## What this is

An internal tool for Nandan Growth Fund (Cat II AIF) that automates the first-pass
credit analysis of potential investee companies. The analyst uploads financials
(Excel/CSV or text-based PDF) and picks a company profile from a dropdown. The
tool computes a full ratio panel, flags breaches against company-specific
covenants, and produces a ranked risk summary with a deduplicated diligence
checklist.

The goal is to compress the manual "what ratios do we compute, what looks wrong,
what should we ask the target next" loop that currently happens by hand.

## Current status

**Supervisor sign-off:** Received. Code is pushed to GitHub. No real company
names, financials, deal terms, or screenshots on the resume or in the repo.
Company profile files (real covenant thresholds from real term sheets) stay
in local files that are individually gitignored and never open-sourced; a
synthetic placeholder profile (`profiles/sample_co.py`) ships in the repo
instead, so the project stays runnable end-to-end without any real deal
data ever leaving the local machine or deployment.

**Built and tested end-to-end:**
- `src/schema.py` — normalized financial line-item schema with `Financials` and
  `YearData` dataclasses. Every line item is Optional; ratio engine skips
  ratios it cannot compute rather than failing.
- `src/ratios.py` — pure computation. 13 ratios across leverage, coverage,
  liquidity, working capital cycle, and profitability, plus 5 trend deltas
  (revenue growth, receivables growth, CFO growth, EBITDA-to-CFO conversion,
  CCC change YoY). Auto-detects available years and only computes trends if
  2+ years are present.
- `src/flagging.py` — deterministic classification. Every ratio is labeled
  green / amber / red / covenant_breach / no_data. Templated diligence
  pointers (no LLM), ranked by severity, deduplicated in the final checklist.
- `profiles/sample_co.py` — synthetic profile with invented covenant-style
  thresholds, used for tests, the API, and the frontend demo. Real profiles
  follow the same shape but stay local and gitignored (see `profiles/__init__.py`).
- `src/parsing/` — raw extraction (xlsx/csv -> label/value pairs), label ->
  schema field mapping (exact alias table + confidence-scored fuzzy fallback,
  manual review below threshold), and fiscal-year assignment from parsed
  header text, feeding straight into `Financials`/`YearData`.
- `src/api/` — thin FastAPI wrapper (`POST /analyze`, `GET /profiles`) plus
  a shared-credential HTTP Basic auth gate, no-op unless configured.
- `frontend/` — minimal React app (company picker, multi-file upload,
  color-coded ratio table, risk list, diligence checklist, read-only
  needs-review section). All state in-memory, no persistence.
- `tests/` — full pipeline verified end-to-end on synthetic fixtures only,
  from raw file bytes through to the risk summary, plus the HTTP and auth
  surfaces.

## Architecture decisions locked in

1. **Company-specific profiles, not sector thresholds** (v1). Sector-derived
   thresholds are a v2 problem once 5-6 profiles exist.
2. **Auto-detect fiscal years** — trends activate at 2+, dormant otherwise.
3. **Deterministic templated pointers**, not LLM-generated. Every output line
   traces to a threshold and a template string.
4. **FastAPI backend + React frontend**, built. Streamlit was considered as a
   shortcut but rejected: React makes this the SWE flagship project that fills
   the "no deployed backend service" gap. PostgreSQL for persistence, not yet built.
5. **Scanned PDFs are v2.** v1 handles Excel/CSV and text-based PDFs only.
6. **Real deal data never leaves the deployment.** Resume bullets describe
   what was built, not what data was processed.

## Sequenced build plan

1. **Ratio engine + first company profile** — DONE.
2. **Excel/CSV parsing + normalization** — DONE. Line item names vary wildly
   across target companies; handled with an exact alias table, confidence-scored
   fuzzy fallback, and a manual-review flag for anything under threshold rather
   than a silent guess. Fiscal-year assignment from parsed header text, not
   assumed column order.
3. **FastAPI wrapper** — DONE. Thin routing layer, no business logic.
4. **React frontend** — DONE. Company picker, upload, ratio table with
   color-coded flags, risk summary panel, read-only needs-review section.
5. **Deployment** — DONE. Railway, both services behind a shared HTTP Basic
   auth gate.
6. **Text-based PDF parsing** — pdfplumber for tables, PyMuPDF fallback. Not started.
7. **PostgreSQL persistence** — store parsed financials, computed ratios, and
   analyst overrides per company. Enables historical view without extra work.
   Not started.
8. **Manual-override UI** — needs_review is currently read-only; fixes happen
   by correcting the source file and re-uploading. Inline editing is future scope.

## Known gaps to address next

- `[no_data]` label in flagging output is misleading for ratios without
  thresholds defined. Should split into `[value_missing]` vs `[unclassified]`.
- `ebitda_margin` needs a profile-specific expectation to be useful; the
  sample profile doesn't set one.
- `baseline_ratios_at_close` in a profile is intentionally empty by default.
  Populate from term sheet historical financials when available.
- Convention-based thresholds in a real profile need supervisor sign-off,
  not textbook conventions. `source: "convention"` marks which ones.
- Cross-sheet field conflicts during year assignment are recorded but not
  surfaced anywhere in the frontend yet, only in the API response.

## Style rules for this codebase

- No em dashes in code comments or docstrings.
- Docstrings explain intent and design decisions, not just what the code does.
- Deterministic behavior is preferred over cleverness. No LLM calls in the
  ratio or flagging layers.
- Test with synthetic data. No real deal data in any test file or fixture
  that could end up in the repo.
- Real company profiles (actual covenant thresholds) never leave the local
  machine or the deployment's filesystem. Each one is gitignored by filename
  in `.gitignore`; only the synthetic `sample_co` profile is committed.

## Resume angle

This project checks multiple boxes and is the flagship for the SWE track:

- SWE resume: deployed FastAPI + React + PostgreSQL, real internal users,
  file parsing pipeline. Closes the "no deployed backend service" gap.
- Quant/credit resume: replaces or complements existing Nandan bullets with
  something concrete you built.
- Data/ML: weaker fit in v1. Could grow to a v3 with a modeling layer
  (e.g., logistic regression on covenant breach outcomes) but out of scope now.

Resume bullet must describe what was built and impact metrics you can defend
("cut initial diligence time from X to Y for the analyst team"), never the
underlying data.
