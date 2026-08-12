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
data ever leaving the local machine or deployment. A real profile reaches a
*deployed* instance (Render has no persistent disk, so a gitignored file
never gets there) via a `LEDGER_PROFILE_<ID>` env var holding the profile
as JSON, set directly in Render's dashboard, never committed. This is an
interim mechanism, see item 7 in the build plan below.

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
  follow the same shape but stay local and gitignored (see `profiles/__init__.py`),
  or, for a deployed instance, live only in a `LEDGER_PROFILE_<ID>` env var.
- `src/parsing/` — raw extraction (xlsx/csv/text-based pdf -> label/value
  pairs; `grid_extract.py` holds the numeric parsing and note-column
  detection shared by the xlsx/csv path (`raw_extract.py`) and the pdf path
  (`pdf_extract.py`), so neither duplicates the other), label -> schema
  field mapping (exact alias table + confidence-scored fuzzy fallback,
  manual review below threshold), and fiscal-year assignment from parsed
  header text, feeding straight into `Financials`/`YearData`.
- `src/api/` — thin FastAPI wrapper (`POST /analyze`, `GET /profiles`) plus
  a shared-credential HTTP Basic auth gate, no-op unless configured.
- `frontend/` — minimal React app (company picker, multi-file upload,
  color-coded ratio table, risk list, diligence checklist, read-only
  needs-review section). All state in-memory, no persistence.
- `tests/` — full pipeline verified end-to-end on synthetic fixtures only,
  from raw file bytes through to the risk summary, plus the HTTP and auth
  surfaces. Note these are plain scripts (`check_*` functions called from
  `main()`), not pytest tests: `python -m pytest tests/` collects zero
  items and passes without running anything. Run each file directly.

## Reporting what the parse could not resolve

The pipeline is allowed to decline, and everything it declines has to reach
the analyst. Three things make that concrete, and new parsing work is
expected to extend rather than bypass them:

- `needs_review` in the `/analyze` response carries unmapped labels,
  flagged note columns, sheets needing manual year assignment, cross-sheet
  conflicts, realigned and discarded year headers, value columns with no
  fiscal year, and unresolved PDF pages. The frontend renders all of it.
- `trend_status` is `none`/`partial`/`full` computed from which trends
  actually produced a number, with the missing input fields named per
  trend. It is deliberately not derived from year count: two fiscal years
  being assigned says nothing about whether those years hold the fields a
  trend reads, and reporting "available" off the year count told the
  analyst the growth-quality signals were trustworthy when every one of
  them was blank.
- A guessed number is worse than an absent one. Where the evidence does not
  identify a column, a year or a field, the pipeline drops it and reports
  the drop rather than picking the most likely option.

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
   PDF statement pages (Balance Sheet, P&L, Cash Flow, with optional
   "Consolidated"/"Standalone"/"Provisional" prefixes) are found by header
   text, not assumed page position, so combined statement packs, statements
   split across separate files, and signed audit reports with several pages
   of front matter before the real statements all work the same way. A
   statement page with no per-row ruling lines (confirmed to be the common
   case on Nandan's real incoming financials, not an edge case) goes
   through a coordinate-based fallback that rebuilds the grid from word
   positions rather than pdfplumber's own table-structure inference; only
   if that also can't confidently split a row is the page flagged under
   `needs_review` instead of guessed at. See Known gaps for where this
   still falls short.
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
6. **Text-based PDF parsing** — DONE. pdfplumber for tables: ruled-line
   strategy, whitespace-alignment fallback, then a coordinate-based
   fallback (cluster words into rows by y-position, then into columns by
   x-position clusters that recur across most rows) for the common case of
   a statement with no ruling lines at all. All three strategies are tried
   per page and the one that recovers the most real data wins. Statement
   pages found by header text; front-matter and trailing notes sections
   excluded from statement page ranges rather than assumed away by page
   position. Shares numeric parsing and note-column detection with the
   Excel/CSV path via `grid_extract.py`. Validated against real target
   financials during development (never committed); see Known gaps for
   where the coordinate fallback still underperforms on one statement type.
7. **PostgreSQL persistence** — store parsed financials, computed ratios, and
   analyst overrides per company. Enables historical view without extra work.
   Not started. Will also retire the current file- and env-var-based profile
   loading (`profiles/__init__.py`'s `_discover_local_profiles`/
   `_discover_env_profiles`): both exist only because there's no database
   yet to hold a real profile server-side, and the `LEDGER_PROFILE_<ID>` env
   var path in particular is a stopgap for getting a profile onto a
   deployed instance with no persistent disk, not a mechanism worth keeping
   once profiles are database-backed.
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
- The PDF coordinate-based fallback (`_extract_rows_by_coordinates` in
  `src/parsing/pdf_extract.py`) is a heuristic calibrated against exactly
  two documents: one synthetic fixture and one real Nandan target's
  financials, used for local validation only, never committed. It's not
  guaranteed to generalize to every unruled layout, only validated against
  those two so far. If a statement genuinely can't be split into rows at
  all by any of the three strategies, it's flagged under `needs_review`
  (`pdf_unresolved_pages`) rather than guessed at, same as before.
- The previously recorded Cash Flow gap on that real document (coordinate
  fallback losing the pick to the whitespace-aligned strategy, which then
  produced truncated labels and front-matter bleed) is closed, but as a
  side effect rather than by being chased directly. It was downstream of
  the sparse-note-column collision bug below: collisions were destroying
  enough of the coordinate strategy's output that it scored lower and lost
  the pick. With collisions resolved it wins the page, and the labels come
  out complete with no front-matter bleed. Column completeness on that
  statement is still imperfect (several rows recover only one of the two
  fiscal years), so this is narrowed, not fully solved.
- The Cash Flow statement on the real target still yields no fiscal year at
  all. Its grid is genuinely ragged rather than merely shifted: the same
  statement puts a row's second figure in column 4 on some rows and column
  5 on others, and `Profit before tax` recovers only the comparative year.
  `_realign_year_headers` deliberately refuses to pair headers to columns
  here (header count does not match value-column count, and the headers sit
  over near-empty columns), so the sheet is reported under
  `sheets_needing_manual_year_assignment` instead of having figures filed
  under a year that cannot be confirmed. Consequence: `cash_from_operations`
  parses correctly but lands in no year, so the CFO trends stay dormant.
  Fixing this means making the two-page Cash Flow merge produce a
  consistent grid, not further loosening year matching.
- `ebitda` is not mapped for a target whose P&L has no EBITDA or operating
  profit line, which is the common Schedule III case: the statement runs
  Total Income, expense lines, then Profit before Tax. Every ratio drawing
  on EBITDA (Debt/EBITDA, interest coverage, DSCR, EBITDA margin,
  EBITDA-to-CFO conversion) is therefore `n/a` on such a document, and no
  alias table entry can fix it. It needs deriving EBITDA from the lines
  that are present (PBT + finance costs + depreciation, or Total Income
  minus operating expenses), which is a computation-layer change and a
  decision about which definition Nandan wants, not a parsing change.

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
