"""
Raw extraction layer: Excel/CSV.

Reads an Excel or CSV file and pulls out (label, values) pairs, one per row
that looks like a financial statement line item. This layer does no semantic
interpretation: no mapping to schema fields, no assigning value columns to
fiscal years. It only answers "what text labels and numbers are on this
sheet, structurally." Normalization against the schema is a later layer that
consumes this output.

The actual grid-walking logic (numeric parsing, note-column detection, row
classification) lives in grid_extract.py and is shared with pdf_extract.py,
this module's only job is turning an xlsx/xls/csv file on disk into the
pandas DataFrame grid that layer expects.
"""

from pathlib import Path
from typing import Union

import pandas as pd

from .grid_extract import RawLineItem, RawSheet, extract_sheet, extract_sheet_with_note_detection

__all__ = ["RawLineItem", "RawSheet", "extract_sheet", "extract_raw"]


def extract_raw(path: Union[str, Path]) -> dict[str, RawSheet]:
    """Top-level entry point. Returns one RawSheet per sheet in the file.

    CSVs are treated as a single sheet named after the file stem.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix in (".xlsx", ".xls"):
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=object)
        return {name: extract_sheet_with_note_detection(df, name) for name, df in sheets.items()}

    if suffix == ".csv":
        df = pd.read_csv(path, header=None, dtype=object)
        return {path.stem: extract_sheet_with_note_detection(df, path.stem)}

    raise ValueError(f"Unsupported file type: {suffix}")
