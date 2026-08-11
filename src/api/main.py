"""
Minimal FastAPI wrapper around the existing pipeline.

This module is intentionally thin: it adapts HTTP multipart uploads into
the file paths src/parsing already expects, then calls the same four
functions test_pipeline_end_to_end.py calls (extract_raw, map_raw,
assign_years_multi_sheet, compute_all, generate_risk_summary) in the same
order. No thresholds, no ratio math, no mapping decisions live here, that
would duplicate judgment that already lives in src/parsing, src/ratios,
and src/flagging.

Anything the pipeline couldn't resolve with confidence (unmapped labels,
ambiguous note columns, sheets with no parseable year header, conflicting
values for the same field/year across sheets) is returned in the response
under needs_review rather than failing the request. The analyst still gets
whatever the pipeline could work out; a v2 manual-review UI is what acts
on needs_review, not this endpoint.
"""

import os
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from profiles import PROFILES, get_profile
from src.api.auth import require_auth
from src.flagging import generate_risk_summary
from src.parsing.field_mapping import MappedSheet, map_raw
from src.parsing.raw_extract import RawSheet, extract_raw
from src.parsing.year_assignment import CombinedAssignmentResult, assign_years_multi_sheet
from src.ratios import compute_all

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


def _extract_uploaded_files(file_payloads: list[tuple[str, bytes]]) -> dict[str, RawSheet]:
    """Adapt uploaded file bytes to extract_raw, which reads from a filesystem path.

    Each upload is spooled to a temp path carrying its original extension,
    since extract_raw picks xlsx/xls/csv handling by suffix. This is upload
    plumbing, not parsing logic, so it lives here rather than in
    src/parsing.
    """
    raw_sheets: dict[str, RawSheet] = {}

    for filename, content in file_payloads:
        suffix = Path(filename or "").suffix.lower()
        if suffix not in (".xlsx", ".xls", ".csv"):
            raise HTTPException(400, f"Unsupported file type '{suffix}' for '{filename}'")

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(content)
            tmp_path = Path(tmp.name)

        try:
            sheets = extract_raw(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

        if suffix == ".csv":
            # extract_raw names a CSV's single sheet after the file's stem,
            # which here is the temp file's random name, not the upload's.
            # Rekey to the original filename so needs_review references
            # something the analyst actually recognizes.
            original_stem = Path(filename).stem
            (_, only_sheet), = sheets.items()
            only_sheet.sheet_name = original_stem
            sheets = {original_stem: only_sheet}

        for sheet_name, sheet in sheets.items():
            if sheet_name in raw_sheets:
                raise HTTPException(
                    400,
                    f"Duplicate sheet name '{sheet_name}' across uploaded files, "
                    "rename one of the sheets before uploading.",
                )
            raw_sheets[sheet_name] = sheet

    return raw_sheets


def _build_needs_review(
    mapped_sheets: dict[str, MappedSheet],
    raw_sheets: dict[str, RawSheet],
    combined: CombinedAssignmentResult,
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

    return {
        "unmapped_labels": unmapped_labels,
        "flagged_note_columns": flagged_note_columns,
        "sheets_needing_manual_year_assignment": combined.sheets_needing_manual_year_assignment,
        "cross_sheet_conflicts": combined.conflicts,
    }


@app.post("/analyze")
async def analyze(
    files: list[UploadFile] = File(...),
    profile_id: str = Form(...),
    company_name: Optional[str] = Form(None),
    currency: str = Form("INR crore"),
):
    if not files:
        raise HTTPException(400, "At least one file is required")

    try:
        profile = get_profile(profile_id)
    except KeyError:
        raise HTTPException(404, f"Unknown profile_id '{profile_id}'. Available: {list(PROFILES)}")

    file_payloads = [(upload.filename, await upload.read()) for upload in files]
    raw_sheets = _extract_uploaded_files(file_payloads)
    mapped_sheets = map_raw(raw_sheets)

    resolved_company_name = company_name or profile["company_name"]
    combined = assign_years_multi_sheet(mapped_sheets, raw_sheets, resolved_company_name, currency)

    risk_summary = None
    if combined.financials is not None:
        computed = compute_all(combined.financials)
        risk_summary = generate_risk_summary(computed, profile)

    return {
        "profile_id": profile_id,
        "company_name": resolved_company_name,
        "currency": currency,
        "risk_summary": risk_summary,
        "needs_review": _build_needs_review(mapped_sheets, raw_sheets, combined),
    }
