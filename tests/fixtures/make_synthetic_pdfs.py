"""
Builds synthetic PDF test fixtures for the PDF extraction layer.

All labels are typical Indian SME/mid-market financial statement wording;
all numbers, company names, and auditor-report boilerplate are invented.
Nothing here is real Nandan deal data. Run this script directly to
(re)generate the fixture files checked into tests/fixtures.

Four fixtures, each exercising one real-world structural pattern called
out in the PDF parsing spec:

- synthetic_combined_statements.pdf: Balance Sheet, P&L, and Cash Flow in
  one file, in sequence, each with a "Consolidated"/"Standalone"/
  "Provisional" prefix (case varied on purpose) to exercise prefix
  handling and the header-to-next-header page ranging.
- synthetic_separate_balance_sheet.pdf / synthetic_separate_profit_and_loss.pdf:
  one statement per file, uploaded together, to exercise the
  assign_years_multi_sheet merge path already proven for Excel/CSV.
- synthetic_audited_with_front_matter.pdf: several pages of generic
  auditor's-report boilerplate before the real statement pages, then a
  trailing "Notes forming part of the financial statements" page, to
  exercise both front-matter skipping and the notes-section boundary that
  keeps a trailing notes section out of the last statement's range.
- synthetic_unruled_balance_sheet.pdf: a Balance Sheet with no table
  borders at all, drawn with absolute-positioned text (reportlab's raw
  canvas API, not the Table flowable), Particulars left-aligned and every
  numeric column right-aligned, with a blank note on two rows (a missing
  cell, not just a missing ruling line). pdfplumber's ruled-line table
  detection finds no structure at all on this layout; its own whitespace-
  based detection was observed (against an actual Nandan target's
  financials, used for local validation only) producing rows with
  truncated labels and a silently dropped value column on a similarly
  unruled real page. tests/test_pdf_extraction.py exercises
  src/parsing/pdf_extract.py's coordinate-based fallback (extract page
  words by position, cluster into rows, then into columns by their
  recurring x-position) directly against this fixture.

The first three tables use reportlab's grid line style so pdfplumber's
default ruled-line table strategy finds them reliably, matching how
signed/audited statement PDFs are typically laid out. The fourth
deliberately has no lines at all, see above.
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FIXTURES_DIR = Path(__file__).parent
STYLES = getSampleStyleSheet()

_TABLE_STYLE = TableStyle([
    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
    ("FONTSIZE", (0, 0), (-1, -1), 9),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
])


def _heading(text: str) -> Paragraph:
    return Paragraph(text, STYLES["Heading3"])


def _subtitle(text: str) -> Paragraph:
    return Paragraph(text, STYLES["Normal"])


def _body(text: str) -> Paragraph:
    return Paragraph(text, STYLES["Normal"])


def _statement_flowables(header: str, subtitle: str, rows: list[list[str]]) -> list:
    return [
        _heading(header),
        _subtitle(subtitle),
        Spacer(1, 8),
        Table(rows, style=_TABLE_STYLE, hAlign="LEFT"),
    ]


# --- Fixture 1: combined statements, one file, in sequence -----------------

_COMBINED_BS_ROWS = [
    ["Particulars", "Note No.", "As at 31 Mar 2024", "As at 31 Mar 2023"],
    ["Share Capital", "2", "60,00,000", "60,00,000"],
    ["Reserves and Surplus", "", "2,50,00,000", "2,10,00,000"],
    ["Long Term Borrowings", "10", "1,90,00,000", "1,50,00,000"],
    ["Short Term Borrowings", "11", "1,05,00,000", "85,00,000"],
    ["Trade Payables", "12", "1,20,00,000", "1,00,00,000"],
    ["Fixed Assets", "14", "2,80,00,000", "2,40,00,000"],
    ["Inventories", "15", "1,70,00,000", "1,20,00,000"],
    ["Trade Receivables", "16", "1,25,00,000", "90,00,000"],
    ["Cash and Cash Equivalents", "17", "28,00,000", "9,00,000"],
    ["Total Assets", "", "7,50,00,000", "6,20,00,000"],
]

_COMBINED_PNL_ROWS = [
    ["Particulars", "Note No.", "FY 2023-24", "FY 2022-23"],
    ["Revenue from Operations", "3", "15,00,00,000", "12,50,00,000"],
    ["Cost of Materials Consumed", "5", "9,00,00,000", "7,50,00,000"],
    ["Employee Benefit Expense", "6", "1,80,00,000", "1,60,00,000"],
    ["Other Expenses", "7", "1,10,00,000", "95,00,000"],
    ["EBITDA", "", "2,10,00,000", "1,80,00,000"],
    ["Depreciation and Amortisation Expense", "8", "40,00,000", "35,00,000"],
    ["Finance Costs", "9", "55,00,000", "48,00,000"],
    ["Profit Before Tax", "", "1,15,00,000", "97,00,000"],
    ["Tax Expense", "", "30,00,000", "25,00,000"],
    ["Profit for the Year", "", "85,00,000", "72,00,000"],
]

_COMBINED_CF_ROWS = [
    ["Particulars", "FY 2023-24"],
    ["Cash from Operations", "65,00,000"],
    ["Cash from Investing Activities", "(80,00,000)"],
    ["Cash from Financing Activities", "50,00,000"],
    ["Scheduled Principal Repayment", "20,00,000"],
    ["Net Increase in Cash", "35,00,000"],
]


def build_combined_statements():
    path = FIXTURES_DIR / "synthetic_combined_statements.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    story = []
    story += _statement_flowables(
        "Consolidated Balance Sheet", "as at 31 March 2024", _COMBINED_BS_ROWS
    )
    story.append(PageBreak())
    story += _statement_flowables(
        "Standalone Statement of Profit and Loss", "for the year ended 31 March 2024", _COMBINED_PNL_ROWS
    )
    story.append(PageBreak())
    story += _statement_flowables(
        "Provisional Cash Flow Statement", "for the year ended 31 March 2024", _COMBINED_CF_ROWS
    )
    doc.build(story)
    print(f"Wrote {path}")


# --- Fixture 2: separate files per statement --------------------------------

_SEPARATE_BS_ROWS = [
    ["Particulars", "Note No.", "As at 31 Mar 2024", "As at 31 Mar 2023"],
    ["Trade Receivables", "6", "45,00,000", "38,00,000"],
    ["Inventories", "7", "60,00,000", "50,00,000"],
    ["Cash and Cash Equivalents", "8", "12,00,000", "8,00,000"],
    ["Trade Payables", "9", "40,00,000", "34,00,000"],
    ["Long Term Borrowings", "10", "70,00,000", "60,00,000"],
    ["Short Term Borrowings", "11", "25,00,000", "20,00,000"],
    ["Fixed Assets", "12", "95,00,000", "85,00,000"],
    ["Total Assets", "", "2,25,00,000", "1,90,00,000"],
]

_SEPARATE_PNL_ROWS = [
    ["Particulars", "Note No.", "FY 2023-24", "FY 2022-23"],
    ["Revenue from Operations", "2", "3,20,00,000", "2,80,00,000"],
    ["Cost of Materials Consumed", "3", "1,90,00,000", "1,65,00,000"],
    ["EBITDA", "", "45,00,000", "38,00,000"],
    ["Depreciation and Amortisation Expense", "4", "12,00,000", "10,00,000"],
    ["Finance Costs", "5", "14,00,000", "12,00,000"],
    ["Profit for the Year", "", "15,00,000", "12,00,000"],
]


def build_separate_statements():
    bs_path = FIXTURES_DIR / "synthetic_separate_balance_sheet.pdf"
    doc = SimpleDocTemplate(str(bs_path), pagesize=A4)
    doc.build(_statement_flowables("Balance Sheet", "as at 31 March 2024", _SEPARATE_BS_ROWS))
    print(f"Wrote {bs_path}")

    pnl_path = FIXTURES_DIR / "synthetic_separate_profit_and_loss.pdf"
    doc = SimpleDocTemplate(str(pnl_path), pagesize=A4)
    doc.build(_statement_flowables(
        "Statement of Profit and Loss", "for the year ended 31 March 2024", _SEPARATE_PNL_ROWS
    ))
    print(f"Wrote {pnl_path}")


# --- Fixture 3: audited financials with front matter + trailing notes ------

_AUDIT_REPORT_BOILERPLATE = [
    ("Independent Auditor's Report", (
        "To the Members of Test Manufacturing Co. Report on the Audit of the "
        "Standalone Financial Statements. We have audited the accompanying "
        "standalone financial statements of the Company, which comprise the "
        "balance sheet as at 31 March 2024, the statement of profit and loss, "
        "and the cash flow statement for the year then ended, and notes to "
        "the financial statements, including a summary of significant "
        "accounting policies and other explanatory information."
    )),
    ("Opinion", (
        "In our opinion and to the best of our information and according to "
        "the explanations given to us, the aforesaid financial statements "
        "give a true and fair view in conformity with the accounting "
        "principles generally accepted in India."
    )),
]

_DIRECTORS_STATEMENT_BOILERPLATE = [
    ("Basis for Opinion", (
        "We conducted our audit in accordance with the Standards on Auditing "
        "specified under the Act. Our responsibilities under those standards "
        "are further described in the Auditor's Responsibilities section of "
        "our report. We are independent of the Company in accordance with "
        "the Code of Ethics."
    )),
    ("Management's Responsibility for the Financial Statements", (
        "The Company's Board of Directors is responsible for the matters "
        "stated in Section 134(5) of the Act with respect to the preparation "
        "of these financial statements that give a true and fair view of the "
        "financial position, financial performance, and cash flows of the "
        "Company."
    )),
]

_FRONT_MATTER_BS_ROWS = [
    ["Particulars", "Note No.", "As at 31 Mar 2024", "As at 31 Mar 2023"],
    ["Share Capital", "2", "40,00,000", "40,00,000"],
    ["Reserves and Surplus", "", "1,60,00,000", "1,35,00,000"],
    ["Long Term Borrowings", "8", "1,10,00,000", "95,00,000"],
    ["Trade Payables", "9", "75,00,000", "62,00,000"],
    ["Fixed Assets", "11", "1,90,00,000", "1,65,00,000"],
    ["Inventories", "12", "95,00,000", "78,00,000"],
    ["Trade Receivables", "13", "70,00,000", "55,00,000"],
    ["Cash and Cash Equivalents", "14", "15,00,000", "6,00,000"],
    ["Total Assets", "", "4,15,00,000", "3,50,00,000"],
]

_FRONT_MATTER_PNL_ROWS = [
    ["Particulars", "Note No.", "FY 2023-24", "FY 2022-23"],
    ["Revenue from Operations", "3", "8,60,00,000", "7,20,00,000"],
    ["Cost of Materials Consumed", "5", "5,10,00,000", "4,30,00,000"],
    ["EBITDA", "", "1,05,00,000", "88,00,000"],
    ["Depreciation and Amortisation Expense", "6", "22,00,000", "19,00,000"],
    ["Finance Costs", "7", "28,00,000", "24,00,000"],
    ["Profit for the Year", "", "38,00,000", "30,00,000"],
]

# A fixed-asset schedule, the kind of table that lives in the notes
# section. Deliberately includes a "Total" row with a large comma-grouped
# number so a bug that let this page bleed into the P&L range would be
# caught by an assertion, not just silently pass.
_NOTES_SCHEDULE_ROWS = [
    ["Particulars", "Gross Block", "Depreciation", "Net Block"],
    ["Plant and Machinery", "1,20,00,000", "35,00,000", "85,00,000"],
    ["Office Equipment", "18,00,000", "9,00,000", "9,00,000"],
    ["Total", "1,38,00,000", "44,00,000", "94,00,000"],
]


def build_audited_with_front_matter():
    path = FIXTURES_DIR / "synthetic_audited_with_front_matter.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4)
    story = []

    for title, paragraph in _AUDIT_REPORT_BOILERPLATE:
        story.append(_heading(title))
        story.append(_body(paragraph))
        story.append(Spacer(1, 12))
    story.append(PageBreak())

    for title, paragraph in _DIRECTORS_STATEMENT_BOILERPLATE:
        story.append(_heading(title))
        story.append(_body(paragraph))
        story.append(Spacer(1, 12))
    story.append(PageBreak())

    story += _statement_flowables("Balance Sheet", "as at 31 March 2024", _FRONT_MATTER_BS_ROWS)
    story.append(PageBreak())

    story += _statement_flowables(
        "Statement of Profit and Loss", "for the year ended 31 March 2024", _FRONT_MATTER_PNL_ROWS
    )
    story.append(PageBreak())

    story.append(_heading("Notes forming part of the financial statements"))
    story.append(_subtitle("Note 11: Fixed Assets"))
    story.append(Spacer(1, 8))
    story.append(Table(_NOTES_SCHEDULE_ROWS, style=_TABLE_STYLE, hAlign="LEFT"))

    doc.build(story)
    print(f"Wrote {path}")


# --- Fixture 4: unruled table, no lines at all --------------------------

# (label, note, value FY24, value FY23). A blank note on "Reserves and
# Surplus"/both "Total" rows exercises a row missing a cell: the
# coordinate fallback has to still line the remaining values up under the
# right column by position, not by ordinal count. "Total Equity and
# Liabilities" and "Total Assets" carry the widest numbers on the page,
# on purpose, the same kind of long right-aligned figure that crowded a
# column gutter on a real fixture during development.
_UNRULED_BS_ROWS = [
    ("Share Capital", "2", "50,00,000", "50,00,000"),
    ("Reserves and Surplus", "", "3,10,00,000", "2,60,00,000"),
    ("Long-Term Borrowings", "8", "1,75,00,000", "1,40,00,000"),
    ("Short-Term Borrowings", "9", "95,00,000", "80,00,000"),
    ("Trade Payables", "10", "1,15,00,000", "95,00,000"),
    ("Other Current Liabilities", "11", "28,00,000", "-"),
    ("Total Equity and Liabilities", "", "7,73,00,000", "6,25,00,000"),
    ("Fixed Assets", "13", "3,05,00,000", "2,65,00,000"),
    ("Non-Current Investments", "14", "42,00,000", "35,00,000"),
    ("Inventories", "15", "1,68,00,000", "1,20,00,000"),
    ("Trade Receivables", "16", "1,35,00,000", "98,00,000"),
    ("Cash and Cash Equivalents", "17", "23,00,000", "7,00,000"),
    ("Total Assets", "", "7,73,00,000", "6,25,00,000"),
]

# Deliberately tight rather than generously spaced. A first attempt at
# this fixture used wide gutters (300/430/510) and pdfplumber's own
# whitespace-based table detection handled it correctly without any real
# ambiguity, meaning the fixture never exercised the coordinate fallback
# specifically, only the fact that *some* strategy resolves an unruled
# table. Narrowing the gutters closer to what actually broke on a real
# document during development (a long right-aligned figure crowding the
# column before it) at least ties whitespace-based detection rather than
# clearly beating it. tests/test_pdf_extraction.py calls the coordinate
# fallback directly against this fixture rather than only through the
# strategy chain, since which of the two tied strategies the chain picks
# isn't itself meaningful, correctness of the fallback's own output is
# what this fixture is for.
_LABEL_X = 72
_NOTE_X = 250
_VALUE1_RIGHT_X = 340
_VALUE2_RIGHT_X = 410


def build_unruled_balance_sheet():
    path = FIXTURES_DIR / "synthetic_unruled_balance_sheet.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    _, height = A4
    y = height - 72

    c.setFont("Helvetica-Bold", 12)
    c.drawString(_LABEL_X, y, "Balance Sheet")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(_LABEL_X, y, "as at 31 March 2024")
    y -= 24

    c.setFont("Helvetica-Bold", 9)
    c.drawString(_LABEL_X, y, "Particulars")
    c.drawString(_NOTE_X, y, "Notes")
    c.drawRightString(_VALUE1_RIGHT_X, y, "As at 31 Mar 2024")
    c.drawRightString(_VALUE2_RIGHT_X, y, "As at 31 Mar 2023")
    y -= 18

    c.setFont("Helvetica", 9)
    for label, note, value1, value2 in _UNRULED_BS_ROWS:
        bold = label.startswith("Total")
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
        c.drawString(_LABEL_X, y, label)
        if note:
            c.drawString(_NOTE_X, y, note)
        c.drawRightString(_VALUE1_RIGHT_X, y, value1)
        c.drawRightString(_VALUE2_RIGHT_X, y, value2)
        y -= 16

    c.save()
    print(f"Wrote {path}")


# --- Fixture 5: unruled P&L with a SPARSE notes column ---------------------

# (label, note, value FY24, value FY23). Same unruled layout as fixture 4,
# but the notes column is deliberately sparse: a note reference sits only
# on the real line items and never on a subtotal, total or per-share row.
# That is how Schedule III statements actually behave, and a P&L is mostly
# totals, so the notes column here appears on roughly a third of the rows
# rather than nearly all of them.
#
# That sparsity is the whole point. Column anchors are only recognized when
# they recur across a minimum fraction of rows, and a notes column this
# sparse falls under that fraction, so it is not recognized as a column at
# all. Its references then bucket into whichever recognized column is
# nearest, which is the first fiscal year's, and because notes sit to the
# LEFT of the figures the reference reaches the cell first and the year's
# real figure is the value that gets dropped. Revenue then reads as the
# integer 18 rather than 12,50,00,000, which is still a perfectly parseable
# number by the time it reaches the ratio panel: receivables/revenue days
# comes out in the hundreds of thousands instead of ~40.
#
# Geometry matters as much as the data here: the note column has to be
# nearer the first value column than the label column for the references to
# land on a fiscal year rather than harmlessly back on the label, which is
# what the shared _NOTE_X/_VALUE1_RIGHT_X spacing from fixture 4 gives.
_UNRULED_PL_ROWS = [
    ("Revenue from Operations", "18", "12,50,00,000", "9,80,00,000"),
    ("Other Income", "19", "18,00,000", "12,00,000"),
    ("Total Income", "", "12,68,00,000", "9,92,00,000"),
    ("Cost of Materials Consumed", "20", "8,75,00,000", "6,90,00,000"),
    ("Changes in Inventories", "21", "(48,00,000)", "(31,00,000)"),
    ("Employee Benefits Expense", "22", "1,42,00,000", "1,15,00,000"),
    ("Finance Costs", "23", "62,00,000", "51,00,000"),
    ("Depreciation and Amortisation", "24", "38,00,000", "29,00,000"),
    ("Other Expenses", "25", "1,05,00,000", "88,00,000"),
    ("Total Expenses", "", "11,74,00,000", "9,42,00,000"),
    ("Profit Before Exceptional Items", "", "94,00,000", "50,00,000"),
    ("Exceptional Items", "", "-", "-"),
    ("Profit Before Tax", "", "94,00,000", "50,00,000"),
    ("Current Tax", "", "26,00,000", "14,00,000"),
    ("Deferred Tax", "", "(2,00,000)", "(1,00,000)"),
    ("Total Tax Expense", "", "24,00,000", "13,00,000"),
    ("Profit for the Year", "", "70,00,000", "37,00,000"),
    ("Earnings Per Share (Basic)", "", "14.00", "7.40"),
    ("Earnings Per Share (Diluted)", "", "13.85", "7.32"),
]


def build_unruled_profit_and_loss():
    path = FIXTURES_DIR / "synthetic_unruled_profit_and_loss.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    _, height = A4
    y = height - 72

    c.setFont("Helvetica-Bold", 12)
    c.drawString(_LABEL_X, y, "Statement of Profit and Loss")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(_LABEL_X, y, "for the year ended 31 March 2024")
    y -= 24

    c.setFont("Helvetica-Bold", 9)
    c.drawString(_LABEL_X, y, "Particulars")
    c.drawString(_NOTE_X, y, "Notes")
    # Kept short on purpose. A longer right-aligned header at _VALUE1_RIGHT_X
    # would physically overlap the "Notes" heading at _NOTE_X and the two
    # would extract as one run of interleaved characters, which is a
    # different (and purely cosmetic) fixture defect that would obscure the
    # sparse-note collision this fixture exists to pin down. Parses to the
    # same FY24/FY23 labels as the balance sheet fixture, so the two merge
    # into one Financials when extracted together.
    c.drawRightString(_VALUE1_RIGHT_X, y, "31 Mar 2024")
    c.drawRightString(_VALUE2_RIGHT_X, y, "31 Mar 2023")
    y -= 18

    c.setFont("Helvetica", 9)
    for label, note, value1, value2 in _UNRULED_PL_ROWS:
        bold = label.startswith("Total")
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
        c.drawString(_LABEL_X, y, label)
        if note:
            c.drawString(_NOTE_X, y, note)
        c.drawRightString(_VALUE1_RIGHT_X, y, value1)
        c.drawRightString(_VALUE2_RIGHT_X, y, value2)
        y -= 16

    c.save()
    print(f"Wrote {path}")


# --- Fixture 6: subtitle variants that a narrow grammar rejected ---------

# Both statement titles here were rejected outright by the original
# subtitle grammar, so neither statement was found on a real target's
# provisional financials and the whole document produced nothing.
#
# The balance sheet carries an ordinal with punctuation inside it,
# "31'st March 2026", which is how the real document was typed. The
# profit and loss title states a span rather than a closing date, "for the
# period 1st April 2025 to 31st March 2026", with no "ended" anywhere.
# Both are ordinary phrasings; the grammar simply had not met them.
#
# The address line is deliberate too. On the real document extraction split
# the PIN code so a fragment parsed as a value, which made the address look
# like the first line item and capped the year header search above every
# real header. Keeping a numeric PIN in the address here exercises that
# path rather than assuming it away.
_SUBTITLE_VARIANT_BS_ROWS = [
    ("Share Capital", "1", "1,00,000", "1,00,000"),
    ("Reserves and Surplus", "2", "3,14,55,424", "2,79,80,698"),
    ("Long-term borrowings", "3", "51,39,014", "6,52,268"),
    ("Trade payables", "4", "6,23,45,600", "7,23,73,000"),
    ("Inventories", "5", "4,98,80,525", "4,60,18,276"),
    ("Trade Receivables", "6", "3,24,64,559", "2,40,95,803"),
    ("Total", "", "13,00,00,000", "12,00,00,000"),
]

_SUBTITLE_VARIANT_PL_ROWS = [
    ("Revenue from operations", "15", "12,33,41,546", "12,75,01,741"),
    ("Other Income", "16", "84,67,486", "1,39,06,616"),
    ("Total Income", "", "13,18,09,032", "14,14,08,357"),
    ("Cost of materials consumed", "17", "8,58,16,153", "9,02,96,967"),
    ("Finance costs", "21", "1,62,17,921", "71,09,445"),
    ("Depreciation and amortisation expense", "", "67,50,000", "65,18,798"),
    ("Profit before Tax", "", "4,87,66,302", "4,83,92,072"),
]


def _draw_variant_statement(canvas_obj, title, subtitle, col1_head, col2_head, rows):
    """One page: company block with a numeric PIN, then title, then table."""
    _, height = A4
    y = height - 60

    canvas_obj.setFont("Helvetica-Bold", 11)
    canvas_obj.drawString(_LABEL_X, y, "SAMPLE CONTRACTS PVT LTD")
    y -= 14
    canvas_obj.setFont("Helvetica", 8)
    canvas_obj.drawString(_LABEL_X, y, "PLOT NO 56, POCKET-1, SOMEPLACE , NEW CITY , 110025")
    y -= 20

    canvas_obj.setFont("Helvetica-Bold", 10)
    canvas_obj.drawString(_LABEL_X, y, f"{title} {subtitle}")
    y -= 24

    canvas_obj.setFont("Helvetica-Bold", 8)
    canvas_obj.drawString(_LABEL_X, y, "Particulars")
    canvas_obj.drawString(_NOTE_X, y, "Note No")
    canvas_obj.drawRightString(_VALUE1_RIGHT_X, y, col1_head)
    canvas_obj.drawRightString(_VALUE2_RIGHT_X, y, col2_head)
    y -= 16

    canvas_obj.setFont("Helvetica", 8)
    for label, note, value1, value2 in rows:
        canvas_obj.drawString(_LABEL_X, y, label)
        if note:
            canvas_obj.drawString(_NOTE_X, y, note)
        canvas_obj.drawRightString(_VALUE1_RIGHT_X, y, value1)
        canvas_obj.drawRightString(_VALUE2_RIGHT_X, y, value2)
        y -= 14


def build_subtitle_variant_statements():
    path = FIXTURES_DIR / "synthetic_subtitle_variants.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)

    _draw_variant_statement(
        c,
        "Balance Sheet",
        "as at 31'st March 2026",
        "March 2026",
        "March 2025",
        _SUBTITLE_VARIANT_BS_ROWS,
    )
    c.showPage()

    _draw_variant_statement(
        c,
        "Provisional Profit and Loss statement",
        "for the period 1st April 2025 to 31st March 2026",
        "March 2026",
        "March 2025",
        _SUBTITLE_VARIANT_PL_ROWS,
    )
    c.save()
    print(f"Wrote {path}")


def build_scanned_no_text_layer():
    """A PDF with pages but no selectable text, standing in for a scan.

    Drawn as vector strokes rather than glyphs, so pdfplumber finds pages
    and shapes but nothing to read. That is what a scanned statement looks
    like to this pipeline: not a parsing failure with a cause worth
    hunting, just an image of a statement.
    """
    path = FIXTURES_DIR / "synthetic_scanned_no_text.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    for _ in range(3):
        c.setStrokeColor(colors.grey)
        for row in range(14):
            y = height - 120 - row * 22
            c.line(70, y, width - 70, y)
            c.line(70, y, 70, y + 12)
        c.showPage()
    c.save()
    print(f"Wrote {path}")


if __name__ == "__main__":
    build_combined_statements()
    build_separate_statements()
    build_audited_with_front_matter()
    build_unruled_balance_sheet()
    build_unruled_profit_and_loss()
    build_subtitle_variant_statements()
    build_scanned_no_text_layer()
