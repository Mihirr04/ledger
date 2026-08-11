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
# open http://localhost:5173 — talks to the API at http://localhost:8000
# (frontend/.env.development), pick a profile, upload files, Analyze
```

## Project layout

```
Ledger/
├── CLAUDE.md                       # Full project context for Claude Code
├── README.md                       # This file
├── requirements.txt                 # pandas, openpyxl, fastapi, uvicorn, python-multipart, httpx
├── src/
│   ├── schema.py                   # Financials + YearData dataclasses
│   ├── ratios.py                   # Pure ratio computation
│   ├── flagging.py                 # Threshold classification + risk summary
│   ├── parsing/
│   │   ├── raw_extract.py          # xlsx/csv -> (label, values) pairs, no mapping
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
│   ├── test_field_mapping.py       # Field mapping layer, synthetic fixtures
│   ├── test_year_assignment.py     # Year header parsing + Financials assembly
│   ├── test_pipeline_end_to_end.py # Full pipeline: files on disk -> risk summary
│   ├── test_api.py                 # FastAPI wrapper, TestClient against fixtures
│   ├── test_auth.py                # Auth gate: no-op by default, enforced when configured
│   └── fixtures/                   # Synthetic statements (invented numbers, safe to commit)
├── frontend/
│   ├── src/
│   │   ├── App.jsx                 # Picker, upload, results — all state is in-memory only
│   │   ├── api.js                  # fetch wrapper for GET /profiles, POST /analyze
│   │   ├── labels.js                # snake_case -> display label formatting
│   │   └── components/             # CompanyPicker, FileUpload, RatioTable, PrimaryRisks,
│   │                                # DiligenceChecklist, NeedsReview, StatusBadge
│   ├── server.js                   # prod static server + HTTP Basic auth gate (Railway)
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

## Deployment (Railway)

Two services from this one repo: the FastAPI backend (repo root) and the
static frontend build (`frontend/`). Railway over Render here mainly
because Render's free web services spin down on idle and cold-start on the
next request, which is a bad experience for an internal tool a few analysts
check a handful of times a day; Railway's usage-based pricing doesn't have
that penalty. Either would work architecturally.

**Backend service**
1. Railway dashboard -> New Project -> Deploy from GitHub repo -> this repo.
2. Service settings -> Root Directory: `/` (repo root, where `requirements.txt`
   lives so Nixpacks detects it as a Python service).
3. Start command: `uvicorn src.api.main:app --host 0.0.0.0 --port $PORT`
4. Variables: `LEDGER_USERNAME`, `LEDGER_PASSWORD` (pick values now, reuse
   them for the frontend service below). Leave `LEDGER_ALLOWED_ORIGINS`
   unset for the moment, come back to it after step 10.
5. Deploy. Note the generated URL, e.g. `https://ledger-api-xxxx.up.railway.app`.

**Frontend service**
6. Same Railway project -> New Service -> Deploy from GitHub repo -> this repo again.
7. Service settings -> Root Directory: `/frontend` (so Nixpacks finds
   `package.json` and detects Node instead of Python).
8. Build command: `npm install && npm run build`
9. Start command: `npm run start` (runs `server.js`, which serves the
   build and enforces the auth gate).
10. Variables: `LEDGER_USERNAME`, `LEDGER_PASSWORD` (same values as the
    backend), and `VITE_API_BASE_URL` set to the backend URL from step 5.
    This one has to be set before/at build time, Vite bakes it into the
    built JS, setting it later without rebuilding won't work.
11. Deploy. Note this URL too, e.g. `https://ledger-xxxx.up.railway.app`.

**Close the loop**
12. Back on the backend service, set `LEDGER_ALLOWED_ORIGINS` to the
    frontend URL from step 11 (comma-separate if you also want local dev
    to keep working against the deployed backend) and redeploy. Without
    this the browser's CORS check blocks the deployed frontend from
    calling the deployed backend, even though both are up.

**Before any of this touches a repo the team can see:** confirmed
`.gitignore` excludes `data/` and all spreadsheet/PDF extensions (real deal
data), `.env`/`.env.local`/`.env.production`/`.env*.local` (secrets), and
`node_modules/`/`frontend/dist/` (build artifacts) — see the `.gitignore`
check-ignore output from this session. `frontend/.env.development` is the
one tracked exception, it only holds the local API base URL, never a
credential.

## Where to pick up

Read `CLAUDE.md` first. It has the full architecture context, sequenced build
plan, and known gaps.

The pipeline (raw extraction -> field mapping -> year assignment -> ratios ->
flagging) now runs end-to-end on synthetic data through a direct Python call
(`test_pipeline_end_to_end.py`), a thin FastAPI wrapper (`src/api/main.py`,
`test_api.py`), and a minimal React frontend (`frontend/`) exercised against
that API locally. `POST /analyze` takes one or more uploaded xlsx/csv files
plus a `profile_id` and returns the risk summary as JSON, with anything the
pipeline couldn't resolve (unmapped labels, ambiguous note columns, sheets
with no parseable year header, cross-sheet field conflicts) returned under
`needs_review` instead of failing the request. `GET /profiles` lists
available profiles for the picker. Both services sit behind a shared HTTP
Basic auth gate (see Auth above), off by default locally, on when
`LEDGER_USERNAME`/`LEDGER_PASSWORD` are set.

Next up: a manual-override UI that acts on `needs_review` (v1 shipped it
read-only, fixes happen by correcting the source file and re-uploading),
then text-based PDF parsing.
