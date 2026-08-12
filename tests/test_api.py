"""
Smoke test for the FastAPI wrapper.

Hits /profiles and /analyze with the TestClient (in-process, no server
needed) using the same synthetic fixtures test_pipeline_end_to_end.py
already proved work through the pipeline directly. This test is about the
HTTP surface, not the pipeline logic: response shape, status codes, and
that needs_review actually gets populated rather than silently dropped.

No real deal data is used. Fixture labels and numbers are invented.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient

from src.api.main import app

FIXTURES_DIR = Path(__file__).parent / "fixtures"
client = TestClient(app)


def _upload_tuple(path: Path, content_type: str):
    return ("files", (path.name, path.read_bytes(), content_type))


def check_list_profiles():
    resp = client.get("/profiles")
    assert resp.status_code == 200, resp.text
    profiles = resp.json()
    assert {"id": "sample_co", "company_name": "Sample Textiles Co"} in profiles
    print("GET /profiles checks passed.")


def check_analyze_full_pipeline():
    files = [
        _upload_tuple(
            FIXTURES_DIR / "synthetic_sme_statements.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        _upload_tuple(FIXTURES_DIR / "synthetic_cash_flow.csv", "text/csv"),
    ]
    resp = client.post("/analyze", files=files, data={"profile_id": "sample_co"})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["profile_id"] == "sample_co"
    # These fixtures state no reporting unit, and the response says so
    # rather than repeating the old unconditional "INR crore" default,
    # which labelled every analysis regardless of what the document said.
    assert body["currency"] is None, body["currency"]
    assert body["currency_basis"] == "undeclared", body["currency_basis"]
    assert body["currency_note"], "an unconfirmed unit must explain itself"

    risk_summary = body["risk_summary"]
    assert risk_summary is not None
    assert risk_summary["latest_year"] == "FY24"
    assert risk_summary["years_analyzed"] == ["FY23", "FY24"]
    assert len(risk_summary["primary_risks"]) > 0
    assert len(risk_summary["diligence_checklist"]) > 0
    assert "ratio_panel" in risk_summary

    needs_review = body["needs_review"]
    for key in ("unmapped_labels", "flagged_note_columns",
                "sheets_needing_manual_year_assignment", "cross_sheet_conflicts"):
        assert key in needs_review

    # These fixtures are known to have unmapped labels (Share Capital, etc.)
    # per test_field_mapping.py, must surface here rather than be dropped.
    unmapped = {item["label"] for item in needs_review["unmapped_labels"]}
    assert "Share Capital" in unmapped
    assert "Other Current Liabilities" in unmapped

    assert needs_review["sheets_needing_manual_year_assignment"] == []
    assert needs_review["cross_sheet_conflicts"] == []

    print("POST /analyze full pipeline checks passed.")


def check_analyze_no_year_header_does_not_fail():
    files = [_upload_tuple(FIXTURES_DIR / "synthetic_no_year_header_statement.csv", "text/csv")]
    resp = client.post("/analyze", files=files, data={"profile_id": "sample_co"})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # No sheet had a parseable year, so no Financials could be built, but
    # the request must still succeed with the gap reported, not a 500/400.
    assert body["risk_summary"] is None
    assert "synthetic_no_year_header_statement" in body["needs_review"]["sheets_needing_manual_year_assignment"]

    print("POST /analyze no-year-header-does-not-fail check passed.")


def check_analyze_pdf_upload():
    files = [_upload_tuple(FIXTURES_DIR / "synthetic_combined_statements.pdf", "application/pdf")]
    resp = client.post("/analyze", files=files, data={"profile_id": "sample_co"})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    risk_summary = body["risk_summary"]
    assert risk_summary is not None
    assert risk_summary["latest_year"] == "FY24"
    assert risk_summary["years_analyzed"] == ["FY23", "FY24"]
    assert len(risk_summary["primary_risks"]) > 0

    needs_review = body["needs_review"]
    for key in ("pdf_statements_not_found", "pdf_unresolved_pages"):
        assert key in needs_review
    # All three statement types are in this one combined PDF.
    assert needs_review["pdf_statements_not_found"] == []
    assert needs_review["pdf_unresolved_pages"] == []

    print("POST /analyze PDF upload full pipeline check passed.")


def check_analyze_pdf_multi_file_merge_and_missing_statement():
    files = [
        _upload_tuple(FIXTURES_DIR / "synthetic_separate_balance_sheet.pdf", "application/pdf"),
        _upload_tuple(FIXTURES_DIR / "synthetic_separate_profit_and_loss.pdf", "application/pdf"),
    ]
    resp = client.post("/analyze", files=files, data={"profile_id": "sample_co"})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["risk_summary"] is not None
    # No Cash Flow Statement in either file, must be noted, not a 500/400.
    assert body["needs_review"]["pdf_statements_not_found"] == ["cash_flow"]

    print("POST /analyze PDF multi-file merge + missing-statement check passed.")


def check_unknown_profile_404():
    files = [_upload_tuple(FIXTURES_DIR / "synthetic_cash_flow.csv", "text/csv")]
    resp = client.post("/analyze", files=files, data={"profile_id": "does_not_exist"})
    assert resp.status_code == 404, resp.text
    print("POST /analyze unknown-profile 404 check passed.")


def check_unsupported_file_type_400():
    files = [("files", ("statement.txt", b"not a spreadsheet", "text/plain"))]
    resp = client.post("/analyze", files=files, data={"profile_id": "sample_co"})
    assert resp.status_code == 400, resp.text
    print("POST /analyze unsupported-file-type 400 check passed.")


def check_duplicate_sheet_name_names_both_files():
    """A sheet-name collision must say which files collided and what to rename.

    This is the expected failure when statements arrive as separate
    workbooks, because spreadsheet exports routinely default to "Sheet1".
    Refusing is correct, since sheet names are how a statement is
    identified once it is out of its file and nothing downstream could say
    which figures came from which workbook. But an analyst holding several
    files needs to be told which two are fighting, and "rename the sheet"
    reads just as easily as "rename the file", so both are asserted here.
    """
    import io

    import pandas as pd

    def workbook(rows, sheet_name):
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            pd.DataFrame(rows).to_excel(writer, sheet_name=sheet_name, index=False, header=False)
        return buffer.getvalue()

    xl = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    balance_sheet = [["Particulars", "FY24"], ["Inventories", 100], ["Trade receivables", 200]]
    profit_and_loss = [
        ["Particulars", "FY24"],
        ["Revenue from operations", 1000],
        ["Cost of materials consumed", 600],
    ]

    response = client.post(
        "/analyze",
        files=[
            ("files", ("target_balance_sheet.xlsx", workbook(balance_sheet, "Sheet1"), xl)),
            ("files", ("target_profit_and_loss.xlsx", workbook(profit_and_loss, "Sheet1"), xl)),
        ],
        data={},
    )
    assert response.status_code == 400, response.status_code
    detail = response.json()["detail"]
    print(f"\ncollision detail: {detail}")

    assert "Sheet1" in detail
    # Both culprits named, not just the name they fought over.
    assert "target_balance_sheet.xlsx" in detail, detail
    assert "target_profit_and_loss.xlsx" in detail, detail
    # Says which thing to rename, since file and sheet are easily confused.
    assert "sheet tab" in detail and "not the file itself" in detail, detail

    # The same two statements with distinct sheet names must still merge:
    # receivable days needs receivables from the first file and revenue from
    # the second, so a value here proves both were read, not just the last.
    ok = client.post(
        "/analyze",
        files=[
            ("files", ("target_balance_sheet.xlsx", workbook(balance_sheet, "Balance Sheet"), xl)),
            ("files", ("target_profit_and_loss.xlsx", workbook(profit_and_loss, "P and L"), xl)),
        ],
        data={},
    )
    assert ok.status_code == 200, ok.status_code
    panel = ok.json()["risk_summary"]["ratio_panel"]
    assert panel["receivable_days"]["value"] is not None, panel["receivable_days"]

    print("\nduplicate-sheet-name checks passed.")


def main():
    check_list_profiles()
    check_analyze_full_pipeline()
    check_analyze_no_year_header_does_not_fail()
    check_analyze_pdf_upload()
    check_analyze_pdf_multi_file_merge_and_missing_statement()
    check_unknown_profile_404()
    check_unsupported_file_type_400()
    check_duplicate_sheet_name_names_both_files()
    print("\nAll API checks passed.")


if __name__ == "__main__":
    main()
