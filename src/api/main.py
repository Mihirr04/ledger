"""
Minimal FastAPI wrapper around the existing pipeline.

This module is intentionally thin: it adapts HTTP multipart uploads into
the file paths src/parsing already expects (extract_raw for xlsx/xls/csv,
extract_pdfs for pdf), then calls the same functions the pipeline end-to-
end tests call (map_raw, assign_years_multi_sheet, compute_all,
generate_risk_summary) in the same order. No thresholds, no ratio math, no
mapping decisions live here, that would duplicate judgment that already
lives in src/parsing, src/ratios, and src/flagging.

Anything the pipeline couldn't resolve with confidence (unmapped labels,
ambiguous note columns, sheets with no parseable year header, conflicting
values for the same field/year across sheets, PDF statement types not
found in any uploaded file, PDF pages with no detectable table structure)
is returned in the response under needs_review rather than failing the
request. The analyst still gets whatever the pipeline could work out; a v2
manual-review UI is what acts on needs_review, not this endpoint.
"""

import os
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from profiles import PROFILES, get_profile
from src.api.auth import require_auth
from src.flagging import generate_risk_summary, generate_screening_summary
from src.parsing.field_mapping import MappedSheet, map_raw
from src.parsing.currency import resolve_currency
from src.parsing.pdf_extract import extract_pdfs
from src.parsing.raw_extract import RawSheet, extract_raw
from src.parsing.year_assignment import CombinedAssignmentResult, assign_years_multi_sheet
from src.ratios import compute_all, ratios_unlocked_by
from src.schema import FIELD_STATEMENT, financials_from_dict, financials_to_dict

# Every route requires the shared credential when one is configured (see
# src/api/auth.py); this list keeps that a single declaration rather than
# a per-route decorator that's easy to forget on a new endpoint.
app = FastAPI(title="Ledger API", dependencies=[Depends(require_auth)])

# The frontend runs as a separate origin (Vite dev server locally, a
# separate Railway service in production), so CORS has to be explicit.
# Comma-separated so one env var covers both a local and a deployed
# frontend origin at once.
_allowed_origins = os.environ.get(
    "LEDGER_ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:4173"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/profiles")
def list_profiles():
    return [
        {"id": profile_id, "company_name": profile["company_name"]}
        for profile_id, profile in PROFILES.items()
    ]


_SUPPORTED_SUFFIXES = (".xlsx", ".xls", ".csv", ".pdf")


def _add_sheets(
    raw_sheets: dict[str, RawSheet],
    sheets: dict[str, RawSheet],
    origins: dict[str, str],
    source_label: str,
) -> None:
    """Merge one file's sheets in, refusing a name already taken.

    Sheet names are how a statement is identified once it is out of its
    file, so two sheets claiming one name is genuinely ambiguous rather
    than merely awkward: nothing downstream could say which figures came
    from which workbook. Refusing is right, but the message has to be
    actionable, because the common cause is two exports that both defaulted
    to "Sheet1" and the analyst is looking at several files at once. It
    therefore names both offending files and says which thing to rename,
    since "rename the sheet" reads just as easily as "rename the file".
    """
    for sheet_name, sheet in sheets.items():
        if sheet_name in raw_sheets:
            first = origins.get(sheet_name, "an earlier file")
            raise HTTPException(
                400,
                f"Two uploaded files both contain a sheet named '{sheet_name}': "
                f"{first} and {source_label}. Ledger identifies each statement by "
                f"its sheet name, so it cannot tell which figures belong to which. "
                f"Open one of those two files, rename the sheet tab inside the "
                f"workbook (not the file itself) to something specific like "
                f"'Balance Sheet' or 'P&L', and upload again. Spreadsheet exports "
                f"often default to names like 'Sheet1', so this is common when "
                f"statements arrive as separate files.",
            )
        raw_sheets[sheet_name] = sheet
        origins[sheet_name] = source_label


def _extract_uploaded_files(
    file_payloads: list[tuple[str, bytes]],
) -> tuple[dict[str, RawSheet], dict]:
    """Adapt uploaded file bytes to extract_raw/extract_pdfs, which read from
    filesystem paths. Each upload is spooled to a temp path carrying its
    original extension, since both parsers pick their handling by suffix.
    This is upload plumbing, not parsing logic, so it lives here rather
    than in src/parsing.

    PDFs are collected and handed to extract_pdfs() together rather than
    one at a time, since the "separate file per statement" upload pattern
    (one PDF for the Balance Sheet, another for the P&L) needs to see all
    of them at once to merge statement pages found in different files.

    Returns (raw_sheets, pdf_notes), where pdf_notes carries the two things
    a plain file-type dispatch doesn't need to report: PDF statement types
    that weren't found in any uploaded file, and PDF pages that were in a
    statement's range but couldn't be turned into rows. Both flow into
    needs_review rather than failing the request, same as everything else
    the pipeline can't resolve with confidence.
    """
    raw_sheets: dict[str, RawSheet] = {}
    # Which uploaded file each sheet name came from, so a collision can name
    # both culprits rather than just the name they fought over.
    sheet_origins: dict[str, str] = {}
    pdf_tmp_paths: list[tuple[Path, str]] = []
    pdf_notes = {"statement_not_found": [], "unresolved_pages": [], "scanned_files": [],
                 "currency_declarations": []}

    try:
        for filename, content in file_payloads:
            suffix = Path(filename or "").suffix.lower()
            if suffix not in _SUPPORTED_SUFFIXES:
                raise HTTPException(400, f"Unsupported file type '{suffix}' for '{filename}'")

            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(content)
                tmp_path = Path(tmp.name)

            if suffix == ".pdf":
                pdf_tmp_paths.append((tmp_path, filename))
                continue

            try:
                sheets = extract_raw(tmp_path)
            finally:
                tmp_path.unlink(missing_ok=True)

            if suffix == ".csv":
                # extract_raw names a CSV's single sheet after the file's
                # stem, which here is the temp file's random name, not the
                # upload's. Rekey to the original filename so needs_review
                # references something the analyst actually recognizes.
                original_stem = Path(filename).stem
                (_, only_sheet), = sheets.items()
                only_sheet.sheet_name = original_stem
                sheets = {original_stem: only_sheet}

            _add_sheets(raw_sheets, sheets, sheet_origins, f"'{filename}'")

        if pdf_tmp_paths:
            pdf_result = extract_pdfs([path for path, _ in pdf_tmp_paths])
            # Everything the PDF layer reports names the file it came from,
            # but it only ever saw the temp path this module spooled the
            # upload to. Rekey to the original filename so the analyst is
            # told which of their files is at issue, not a random temp name.
            original_names = {path.name: name for path, name in pdf_tmp_paths}
            for record in (
                pdf_result.unresolved_pages
                + pdf_result.scanned_files
                + pdf_result.currency_declarations
            ):
                record["file"] = original_names.get(record.get("file"), record.get("file"))
            pdf_label = ", ".join(f"'{name}'" for _, name in pdf_tmp_paths)
            _add_sheets(raw_sheets, pdf_result.sheets, sheet_origins, f"the uploaded PDF(s) {pdf_label}")
            pdf_notes["statement_not_found"] = pdf_result.statement_not_found
            pdf_notes["unresolved_pages"] = pdf_result.unresolved_pages
            pdf_notes["scanned_files"] = pdf_result.scanned_files
            pdf_notes["currency_declarations"] = pdf_result.currency_declarations
    finally:
        for tmp_path, _ in pdf_tmp_paths:
            tmp_path.unlink(missing_ok=True)

    return raw_sheets, pdf_notes


def _build_needs_review(
    mapped_sheets: dict[str, MappedSheet],
    raw_sheets: dict[str, RawSheet],
    combined: CombinedAssignmentResult,
    pdf_notes: dict,
) -> dict:
    unmapped_labels = [
        {
            "sheet": sheet_name,
            "row_index": item.row_index,
            "label": item.raw_label,
            "confidence": item.confidence,
            "reason": item.review_reason,
        }
        for sheet_name, mapped_sheet in mapped_sheets.items()
        for item in mapped_sheet.needs_review
    ]

    flagged_note_columns = [
        {
            "sheet": sheet_name,
            "column_index": candidate["column_index"],
            "confidence": candidate["confidence"],
            "sample_values": [str(v) for v in candidate["sample_values"]],
            "reason": candidate["reason"],
        }
        for sheet_name, raw_sheet in raw_sheets.items()
        for candidate in raw_sheet.flagged_columns
    ]

    # Year headers that were moved onto their own value column, and headers
    # that could not be trusted onto one at all. Both were previously
    # invisible: a discarded header silently removes a fiscal year from
    # every ratio built on that sheet, which is exactly the kind of thing
    # the analyst has to be told rather than left to infer from a gap.
    realigned_year_headers = [
        {"sheet": sheet_name, **record}
        for sheet_name, result in combined.per_sheet.items()
        for record in result.realigned_year_headers
    ]

    discarded_year_headers = [
        {"sheet": sheet_name, **record}
        for sheet_name, result in combined.per_sheet.items()
        for record in result.discarded_year_headers
    ]

    unassigned_value_columns = [
        {
            "sheet": sheet_name,
            "column_index": column_index,
            "reason": (
                "This column holds values but no fiscal year could be matched to it, "
                "so its figures were left out of the analysis rather than guessed into "
                "a year. Check the statement's column headers."
            ),
        }
        for sheet_name, result in combined.per_sheet.items()
        for column_index in result.unassigned_columns
    ]

    return {
        "unmapped_labels": unmapped_labels,
        "flagged_note_columns": flagged_note_columns,
        "sheets_needing_manual_year_assignment": combined.sheets_needing_manual_year_assignment,
        "cross_sheet_conflicts": combined.conflicts,
        "realigned_year_headers": realigned_year_headers,
        "discarded_year_headers": discarded_year_headers,
        "unassigned_value_columns": unassigned_value_columns,
        "pdf_statements_not_found": pdf_notes["statement_not_found"],
        "pdf_unresolved_pages": pdf_notes["unresolved_pages"],
        "pdf_scanned_files": pdf_notes["scanned_files"],
        "currency_declarations": pdf_notes["currency_declarations"],
    }


@app.post("/analyze")
async def analyze(
    files: list[UploadFile] = File(...),
    profile_id: Optional[str] = Form(None),
    company_name: Optional[str] = Form(None),
    currency: Optional[str] = Form(None),
):
    """Analyze uploaded statements.

    With no profile_id this runs first pass screening against general credit
    convention, which is the default because it is what happens first: a
    business arrives for consideration long before any terms are negotiated.
    Passing a profile_id switches to checking against that company's
    finalized covenants, which only means anything once those covenants
    exist.
    """
    if not files:
        raise HTTPException(400, "At least one file is required")

    profile = None
    if profile_id:
        try:
            profile = get_profile(profile_id)
        except KeyError:
            raise HTTPException(404, f"Unknown profile_id '{profile_id}'. Available: {list(PROFILES)}")

    file_payloads = [(upload.filename, await upload.read()) for upload in files]
    raw_sheets, pdf_notes = _extract_uploaded_files(file_payloads)
    mapped_sheets = map_raw(raw_sheets)

    currency_result = resolve_currency(pdf_notes["currency_declarations"], currency)
    resolved_currency = currency_result["currency"]

    if profile is not None:
        resolved_company_name = company_name or profile["company_name"]
    else:
        # Screening deliberately has no profile to take a name from, and the
        # statements are not a reliable source for one either.
        resolved_company_name = company_name or "Target company"
    combined = assign_years_multi_sheet(
        mapped_sheets, raw_sheets, resolved_company_name, resolved_currency or "unconfirmed"
    )

    risk_summary = None
    if combined.financials is not None:
        computed = compute_all(combined.financials)
        if profile is not None:
            risk_summary = generate_risk_summary(computed, profile)
        else:
            risk_summary = generate_screening_summary(computed, resolved_company_name)

    return {
        "profile_id": profile_id,
        "mode": "covenant" if profile is not None else "screening",
        "company_name": resolved_company_name,
        "currency": resolved_currency,
        "currency_basis": currency_result["currency_basis"],
        "currency_note": currency_result["currency_note"],
        "currency_declarations": pdf_notes["currency_declarations"],
        "risk_summary": risk_summary,
        # The parsed object itself, so manual entries can be merged into it
        # and recomputed without re-uploading or re-parsing the document.
        "financials": financials_to_dict(combined.financials) if combined.financials else None,
        "missing_fields": _missing_fields(combined.financials),
        "manual_fields_applied": {},
        "needs_review": _build_needs_review(mapped_sheets, raw_sheets, combined, pdf_notes),
    }


def _missing_fields(financials) -> list[dict]:
    """Schema fields with no value, that some ratio would actually use.

    Drives the manual entry list. Fields no ratio reads are left out: the
    point is to offer the analyst work that changes the answer, not to ask
    them to transcribe a statement.
    """
    if financials is None:
        return []

    years = [y.fiscal_year for y in financials.years]
    missing = []
    for field_name, statement in FIELD_STATEMENT.items():
        unlocks = ratios_unlocked_by(field_name)
        if not unlocks:
            continue
        present = {y.fiscal_year: getattr(y, field_name) for y in financials.years}
        if all(v is not None for v in present.values()):
            continue
        missing.append({
            "field": field_name,
            "statement": statement,
            "unlocks": unlocks,
            # Existing values are sent back so the UI can pre-fill the year
            # that did parse and leave only the genuine gap to be typed.
            "existing": {fy: present.get(fy) for fy in years},
        })
    return missing


def _apply_manual_values(financials, manual_values: dict) -> dict:
    """Overlay typed-in figures onto the parsed years.

    Returns which fields were actually applied per year, so the flagging
    layer can mark the ratios that read them. Unknown field names and
    unknown fiscal years are ignored rather than raising: this crosses an
    HTTP boundary, and a stale client should not be able to fail a
    recomputation outright.
    """
    applied: dict[str, list[str]] = {}
    by_year = {y.fiscal_year: y for y in financials.years}
    for fiscal_year, fields in (manual_values or {}).items():
        year = by_year.get(fiscal_year)
        if year is None or not isinstance(fields, dict):
            continue
        for field_name, raw in fields.items():
            if field_name not in FIELD_STATEMENT or raw is None or raw == "":
                continue
            try:
                value = float(raw)
            except (TypeError, ValueError):
                continue
            setattr(year, field_name, value)
            applied.setdefault(fiscal_year, []).append(field_name)
    return applied


@app.post("/recompute")
def recompute(payload: dict = Body(...)):
    """Recompute a screening from an already parsed Financials plus manual values.

    Deliberately reuses compute_all and the same summary generators the
    upload path calls, rather than recomputing anything client side. The
    manual entry feature exists because extraction is incomplete, so its
    results have to be exactly as trustworthy as extraction's, which means
    one computation path and not two.
    """
    raw_financials = payload.get("financials")
    if not raw_financials or not raw_financials.get("years"):
        raise HTTPException(400, "No parsed financials were supplied to recompute from.")

    financials = financials_from_dict(raw_financials)
    applied = _apply_manual_values(financials, payload.get("manual_values"))

    profile_id = payload.get("profile_id")
    computed = compute_all(financials)
    if profile_id:
        try:
            profile = get_profile(profile_id)
        except KeyError:
            raise HTTPException(404, f"Unknown profile_id '{profile_id}'. Available: {list(PROFILES)}")
        risk_summary = generate_risk_summary(computed, profile, manual_fields_by_year=applied)
    else:
        risk_summary = generate_screening_summary(
            computed, financials.company_name, manual_fields_by_year=applied
        )

    return {
        "mode": "covenant" if profile_id else "screening",
        "company_name": financials.company_name,
        "currency": payload.get("currency"),
        "currency_basis": payload.get("currency_basis"),
        "currency_note": payload.get("currency_note"),
        "risk_summary": risk_summary,
        "financials": financials_to_dict(financials),
        "missing_fields": _missing_fields(financials),
        "manual_fields_applied": applied,
    }
