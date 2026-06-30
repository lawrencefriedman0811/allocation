"""Combine all pipeline CSV outputs into a single Excel workbook (allocations.xlsx).

Each process gets its own sheet, named after the process that produced it.
"""
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "data" / "output"
OUTPUT_XLSX = OUTPUT_DIR / "allocations.xlsx"

# Sheet name (process) -> source CSV (canonical run_all output locations).
SHEETS = {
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


def build_workbook():
    with pd.ExcelWriter(OUTPUT_XLSX, engine="openpyxl") as writer:
        for sheet_name, csv_path in SHEETS.items():
            if not csv_path.exists():
                print(f"  [skip] {sheet_name}: {csv_path.name} not found")
                continue
            df = pd.read_csv(csv_path)
            # Excel sheet names are limited to 31 characters.
            df.to_excel(writer, sheet_name=sheet_name[:31], index=False)
            print(f"  [ok]   {sheet_name}: {len(df)} rows from {csv_path.name}")

    print(f"\nSaved workbook: {OUTPUT_XLSX}")


if __name__ == "__main__":
    build_workbook()
