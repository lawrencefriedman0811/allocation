"""Combine ETL outputs into a single Excel workbook (allocations.xlsx).

Each process gets its own sheet, named after the process that produced it.
The workbook can be built from in-memory DataFrames or by falling back to the
canonical CSV files when DataFrames are not supplied.

Sheets are written row by row with xlsxwriter in constant_memory mode. Writing
in row-major order (rather than pandas' column-major to_excel) keeps memory low
and is roughly twice as fast on the large sheets, while preserving every value.
"""
from pathlib import Path
from typing import Mapping

import pandas as pd
import xlsxwriter

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "data" / "output"
OUTPUT_XLSX = OUTPUT_DIR / "allocations.xlsx"

# Sheet name (process) -> source CSV (canonical run_all output locations).
DEFAULT_SHEETS = {
    "allocItems": OUTPUT_DIR / "activity_info_output.csv",
    "partnerPercentages": OUTPUT_DIR / "partner_percentages_transformed.csv",
    "k2Part2": OUTPUT_DIR / "k2Part2_transformed.csv",
    "k2PartX": OUTPUT_DIR / "k2PartX_transformed.csv",
    "allocation": OUTPUT_DIR / "allocation_output.csv",
    "differenceSummary": OUTPUT_DIR / "allocation_difference_summary.csv",
    "rAndb": OUTPUT_DIR / "rAndb.csv",
    "part2Setup": OUTPUT_DIR / "allocPart2_output.csv",
    "partXSetup": OUTPUT_DIR / "allocPartX_output.csv",
}


def _write_sheet(worksheet, df: pd.DataFrame) -> None:
    """Write a DataFrame to a worksheet in row-major order (constant_memory safe)."""
    worksheet.write_row(0, 0, [str(c) for c in df.columns])
    # Replace every missing value (float NaN, pd.NA, NaT, None) with None in a
    # single vectorized pass so xlsxwriter writes blanks instead of raising.
    clean = df.astype(object).where(df.notna(), None)
    row_idx = 1
    for row in clean.itertuples(index=False, name=None):
        worksheet.write_row(row_idx, 0, row)
        row_idx += 1


def build_workbook(
    *,
    dataframes: Mapping[str, pd.DataFrame] | None = None,
    output_path: Path | str = OUTPUT_XLSX,
    sheet_sources: Mapping[str, Path | str] | None = None,
):
    output_path = Path(output_path)
    sheet_sources = sheet_sources or DEFAULT_SHEETS
    dataframes = dataframes or {}

    sheet_names = list(dataframes.keys()) if dataframes else list(sheet_sources.keys())

    workbook = xlsxwriter.Workbook(str(output_path), {"constant_memory": True})
    try:
        for sheet_name in sheet_names:
            if sheet_name in dataframes:
                df = dataframes[sheet_name]
                source_label = "in-memory dataframe"
            else:
                source = sheet_sources[sheet_name]
                csv_path = Path(source)
                if not csv_path.exists():
                    print(f"  [skip] {sheet_name}: {csv_path.name} not found")
                    continue
                df = pd.read_csv(csv_path, low_memory=False)
                source_label = csv_path.name

            # Excel sheet names are limited to 31 characters.
            worksheet = workbook.add_worksheet(sheet_name[:31])
            _write_sheet(worksheet, df)
            print(f"  [ok]   {sheet_name}: {len(df)} rows from {source_label}")
    finally:
        workbook.close()

    print(f"\nSaved workbook: {output_path}")


if __name__ == "__main__":
    build_workbook()
