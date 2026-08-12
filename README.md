# Ledger

Internal tool that automates first-pass credit analysis on target companies.
Analyst uploads financials, picks a company profile, gets back a ratio panel
with color-coded flags and a diligence checklist ranked by severity.

## Quick start

```bash
cd Ledger
pip install -r requirements.txt
python3 tests/test_end_to_end.py
python3 tests/test_raw_extraction.py
python3 tests/test_field_mapping.py
python3 tests/test_year_assignment.py
python3 tests/test_pipeline_end_to_end.py
python3 tests/test_pdf_extraction.py
python3 tests/test_pdf_pipeline_end_to_end.py
python3 tests/test_api.py
python3 tests/test_auth.py

# run the API (no auth locally unless LEDGER_USERNAME/LEDGER_PASSWORD are set, see Auth below)
uvicorn src.api.main:app --reload
```

```bash
# in a second terminal: run the frontend
cd Ledger/frontend
npm install
npm run dev
# open http://localhost:5173, which talks to the API at http://localhost:8000
# (frontend/.env.development), pick a profile, upload files, Analyze
```

## Project layout

```
Ledger/
├── CLAUDE.md                       # Full project context for Claude Code
├── README.md                       # This file
├── render.yaml                     # Render Blueprint: both services in one file
├── requirements.txt                 # pandas, openpyxl, pdfplumber, fastapi, uvicorn, python-multipart, httpx, reportlab
├── src/
│   ├── schema.py                   # Financials + YearData dataclasses
│   ├── ratios.py                   # Pure ratio computation
│   ├── flagging.py                 # Threshold classification + risk summary
│   ├── parsing/
│   │   ├── grid_extract.py         # Shared grid logic: numeric parsing, note-column detection, row classification
│   │   ├── raw_extract.py          # xlsx/csv -> grid -> (label, values) pairs, no mapping
│   │   ├── pdf_extract.py          # text-based pdf -> statement pages -> grid -> (label, values) pairs
│   │   ├── field_mapping.py        # label -> schema field, alias + fuzzy fallback
│   │   └── year_assignment.py      # value column -> fiscal year -> Financials/YearData
│   └── api/
│       ├── main.py                 # FastAPI wrapper: POST /analyze, GET /profiles
│       └── auth.py                 # Shared-credential HTTP Basic auth gate
├── profiles/
│   ├── __init__.py                 # PROFILES registry, get_profile(profile_id)
│   └── sample_co.py                # Synthetic placeholder profile (invented thresholds)
├── tests/
│   ├── test_end_to_end.py          # Ratio engine + flagging, hand-built Financials
│   ├── test_raw_extraction.py      # Raw extraction layer, synthetic fixtures
│   ├── test_pdf_extraction.py      # PDF extraction layer, synthetic fixtures
│   ├── test_field_mapping.py       # Field mapping layer, synthetic fixtures
│   ├── test_year_assignment.py     # Year header parsing + Financials assembly
│   ├── test_pipeline_end_to_end.py # Full pipeline: xlsx/csv files on disk -> risk summary
│   ├── test_pdf_pipeline_end_to_end.py # Full pipeline: pdf files on disk -> risk summary
│   ├── test_api.py                 # FastAPI wrapper, TestClient against fixtures
│   ├── test_auth.py                # Auth gate: no-op by default, enforced when configured
│   └── fixtures/                   # Synthetic statements (invented numbers, safe to commit)
├── frontend/
│   ├── src/
│   │   ├── App.jsx                 # Picker, upload, results. All state is in-memory only
│   │   ├── api.js                  # fetch wrapper for GET /profiles, POST /analyze
│   │   ├── labels.js                # snake_case -> display label formatting
│   │   └── components/             # CompanyPicker, FileUpload, RatioTable, PrimaryRisks,
│   │                                # DiligenceChecklist, NeedsReview, StatusBadge
│   ├── server.js                   # prod static server + HTTP Basic auth gate (Render)
│   └── .env.development            # VITE_API_BASE_URL for local dev (not a secret, tracked)
└── data/                           # Uploaded financials (gitignored)
```

Real company profiles (actual covenant thresholds from an actual term sheet)
are never committed. Each one lives locally as `profiles/<name>.py` and is
added to `.gitignore` by filename; `sample_co.py` is the only profile in
this repo, and every number in it is invented. `profiles/__init__.py`'s
registry loads a real profile module if present on disk but doesn't
require one, so this repo is fully runnable (tests, API, frontend picker)
with nothing but the synthetic profile.

## Auth

Both services share one HTTP Basic auth gate, not a login system, just a
credential the whole team uses. It's controlled by two env vars,
`LEDGER_USERNAME` and `LEDGER_PASSWORD`:

- **Neither set:** no auth. This is the default for local dev and is what
  the test suite runs under (`tests/test_auth.py` checks both states).
- **Both set:** every backend route requires HTTP Basic auth
  (`src/api/auth.py`), and the frontend's static server requires the same
  (`frontend/server.js`).

Set the *same* values for both services in any deployment, since it's one
shared credential gating both, not two independent logins. Never commit
these values; they're env vars, not a `.env` file.

## Deployment (Render)

Two services from this one repo: the FastAPI backend (repo root, Python web
service) and the frontend (`frontend/`, Node web service running
`server.js`, not Render's native static-site hosting, since `server.js` is
what enforces the shared auth gate. A plain static site has no hook to
check credentials before serving files). Both run on Render's **free**
tier: free web services spin down after 15 minutes idle, and the next
request cold-starts (the dyno has to boot again, tens of seconds before it
responds). That's expected behavior for a tool a few analysts check a
handful of times a day, not a bug, and it's why free tier is fine here.

There are two ways to set this up. `render.yaml` in the repo root
(a Render "Blueprint") proposes both services at once and is faster; the
manual dashboard steps below are the same thing done by hand and are worth
knowing regardless, since the two cross-referencing env vars need a manual
follow-up either way.

### Option A: Blueprint (`render.yaml`)

1. Render dashboard -> **New +** -> **Blueprint**.
2. Connect the `Mihirr04/ledger` GitHub repo (Render will ask for GitHub
   access the first time; authorize only this repo if given the choice).
3. Render detects `render.yaml` and shows both services (`ledger-api`,
   `ledger-frontend`) with their build/start commands already filled in.
   It'll prompt for the env vars marked `sync: false`: `LEDGER_USERNAME`,
   `LEDGER_PASSWORD` on both, plus `LEDGER_ALLOWED_ORIGINS` (backend) and
   `VITE_API_BASE_URL` (frontend). Leave those last two blank for now,
   you don't have either URL until both services exist.
4. Click **Apply**. Both services build and deploy. Note their URLs from
   the dashboard, each is `https://<service-name>-<random>.onrender.com`.
5. Go to **Close the loop** below.

### Option B: Manual setup

**Backend service**
1. Render dashboard -> **New +** -> **Web Service** -> connect the
   `Mihirr04/ledger` GitHub repo.
2. Root Directory: leave blank (repo root, where `requirements.txt` lives).
3. Runtime: **Python 3**.
4. Build Command: `pip install -r requirements.txt`
5. Start Command: `uvicorn src.api.main:app --host 0.0.0.0 --port $PORT`
6. Instance Type: **Free**.
7. Environment -> add `LEDGER_USERNAME`, `LEDGER_PASSWORD` (pick values
   now, reuse them for the frontend service below). Leave
   `LEDGER_ALLOWED_ORIGINS` unset for the moment.
8. Create Web Service. Wait for the first deploy, then note the URL Render
   assigns, e.g. `https://ledger-api-xxxx.onrender.com`.

**Frontend service**
9. Render dashboard -> **New +** -> **Web Service** -> same GitHub repo again.
10. Root Directory: `frontend`
11. Runtime: **Node**.
12. Build Command: `npm install && npm run build`
13. Start Command: `npm run start` (runs `server.js`, which serves the
    build and enforces the auth gate).
14. Instance Type: **Free**.
15. Environment -> add `LEDGER_USERNAME`, `LEDGER_PASSWORD` (same values as
    the backend), and `VITE_API_BASE_URL` set to the backend URL from step
    8. This one has to be set before the build runs, Vite bakes it into
    the built JS; changing it later requires a rebuild, not just a restart.
16. Create Web Service. Note this URL too, e.g. `https://ledger-frontend-xxxx.onrender.com`.

### Close the loop

However you got here, one step is unavoidable: go back to the **backend**
service's Environment tab and set `LEDGER_ALLOWED_ORIGINS` to the frontend
URL you now have (comma-separate additional origins, e.g. `http://localhost:5173`,
if you also want local dev to reach the deployed backend). Saving triggers
a redeploy automatically. Without this the browser's CORS check blocks the
deployed frontend from calling the deployed backend, even though both are
individually up and healthy.

**Before any of this touches a repo the team can see:** confirmed
`.gitignore` excludes `data/` and all spreadsheet/PDF extensions (real deal
data), `.env`/`.env.local`/`.env.production`/`.env*.local` (secrets), and
`node_modules/`/`frontend/dist/` (build artifacts). See the `.gitignore`
check-ignore output from this session. `frontend/.env.development` is the
one tracked exception, it only holds the local API base URL, never a
credential. Real company profiles follow the same rule: every
`profiles/*.py` is gitignored except `sample_co.py`, so no deal-specific
covenant data is in the repo Render (or anyone else) can see.

## Where to pick up

Read `CLAUDE.md` first. It has the full architecture context, sequenced build
plan, and known gaps.

The pipeline (raw extraction -> field mapping -> year assignment -> ratios ->
flagging) now runs end-to-end on synthetic data through a direct Python call
(`test_pipeline_end_to_end.py`, `test_pdf_pipeline_end_to_end.py`), a thin
FastAPI wrapper (`src/api/main.py`, `test_api.py`), and a minimal React
frontend (`frontend/`) exercised against that API locally. `POST /analyze`
takes one or more uploaded xlsx/csv/pdf files plus a `profile_id` and
returns the risk summary as JSON, with anything the pipeline couldn't
resolve (unmapped labels, ambiguous note columns, sheets with no parseable
year header, cross-sheet field conflicts, PDF statement types not found in
any uploaded file, PDF pages whose table structure couldn't be parsed into
rows) returned under `needs_review` instead of failing the request.
`GET /profiles` lists available profiles for the picker. Both services sit
behind a shared HTTP Basic auth gate (see Auth above), off by default
locally, on when `LEDGER_USERNAME`/`LEDGER_PASSWORD` are set.

PDF parsing (`src/parsing/pdf_extract.py`) handles text-based PDFs only, no
OCR/scanned support: statement pages (Balance Sheet, P&L, Cash Flow, with
optional "Consolidated"/"Standalone"/"Provisional" prefixes) are found by
header text rather than assumed page position, so combined statement packs,
statements split across separate files, and signed audit reports with
several pages of front matter before the real statements all work the same
way. It shares its numeric parsing and note-column detection with the
Excel/CSV path (`src/parsing/grid_extract.py`) rather than duplicating it.

Next up: a manual-override UI that acts on `needs_review` (v1 shipped it
read-only, fixes happen by correcting the source file and re-uploading),
and a PyMuPDF-based fallback for PDFs whose statement tables have no
per-row ruling lines (currently flagged under `needs_review` rather than
guessed at).
