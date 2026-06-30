import pandas as pd
from pathlib import Path

from excel_xml import cell_value, load_workbook_values, num_to_col
from input_files import find_partner_info_capital


ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR = ROOT / "data" / "input"
OUTPUT_DIR = ROOT / "data" / "output"


# Sheet layout (1-based rows / columns) for "(A.02) Partner Percentages"
FIXED_COLS = [1, 2, 3]          # Partner Number, Investor ID, Partner Name Line 1
DYNAMIC_START_COL = 232         # first dynamic partner-activity column (HX)
ROUNDING_PARTNER_ROW = 10
ALLOC_METHOD_ROW = 11           # "Activity Allocation ID" row
FLAG_ROW = 12                   # "X" = active/keep this dynamic column
HEADER_ROW = 13
DATA_START_ROW = 14
ROUNDING_PARTNER_COL = "Rounding Partner"


def _active_dynamic_cols(values: dict[tuple[int, int], object]) -> list[int]:
    return sorted(
        col_idx
        for (row_idx, col_idx), value in values.items()
        if row_idx == FLAG_ROW
        and col_idx >= DYNAMIC_START_COL
        and str(value).strip().upper() == "X"
    )


def _column_meta(values: dict[tuple[int, int], object], active_cols: list[int]) -> dict[int, dict[str, object]]:
    return {
        col_idx: {
            "DynamicColumn": cell_value(values, HEADER_ROW, col_idx),
            ROUNDING_PARTNER_COL: cell_value(values, ROUNDING_PARTNER_ROW, col_idx),
            "allocMethod": cell_value(values, ALLOC_METHOD_ROW, col_idx),
        }
        for col_idx in active_cols
    }


def _max_data_row(values: dict[tuple[int, int], object], active_cols: list[int]) -> int:
    cols_needed = set(FIXED_COLS + active_cols)
    return max(
        (
            row_idx
            for (row_idx, col_idx), _ in values.items()
            if row_idx >= DATA_START_ROW and col_idx in cols_needed
        ),
        default=DATA_START_ROW - 1,
    )


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _build_records(
    values: dict[tuple[int, int], object],
    active_cols: list[int],
    meta: dict[int, dict[str, object]],
) -> list[list[object]]:
    records = []
    for row_idx in range(DATA_START_ROW, _max_data_row(values, active_cols) + 1):
        fixed_vals = [cell_value(values, row_idx, c) for c in FIXED_COLS]
        if _is_blank(fixed_vals[2]):
            continue

        for col_idx in active_cols:
            amount = cell_value(values, row_idx, col_idx)
            if _is_blank(amount):
                continue
            col_meta = meta[col_idx]
            records.append(
                fixed_vals
                + [col_meta["DynamicColumn"], amount, col_meta[ROUNDING_PARTNER_COL], col_meta["allocMethod"]]
            )
    return records


def read_partner_percentages(
    path: str,
    sheet_name: str = "(A.02) Partner Percentages",
    *,
    verbose: bool = False,
) -> pd.DataFrame:
    """
    Read the (A.02) Partner Percentages sheet directly (no named range) and
    reshape it to long format identical to the original M-code output:

        Partner Number | Investor ID | Partner Name, Line 1 |
        DynamicColumn | Amount | Rounding Partner | allocMethod
    """
    if verbose:
        print(f"[1/5] Opening workbook: {path}")

    # --- 1) Find active (X-flagged) dynamic columns -------------------------
    values = load_workbook_values(Path(path), [sheet_name])[sheet_name]
    active_cols = _active_dynamic_cols(values)

    if verbose:
        print(
            f"[2/5] Active dynamic columns: {len(active_cols)} "
            f"-> {[num_to_col(c) for c in active_cols]}"
        )

    if not active_cols:
        return pd.DataFrame()

    # --- 2) Per-column metadata (header name + Rounding Partner + allocMethod)
    meta = _column_meta(values, active_cols)

    # Fixed-column header names (from the header row)
    fixed_headers = [cell_value(values, HEADER_ROW, c) for c in FIXED_COLS]

    # --- 3) Stream data rows, emitting one record per active dynamic cell ----
    records = _build_records(values, active_cols, meta)

    columns = fixed_headers + ["DynamicColumn", "Amount", ROUNDING_PARTNER_COL, "allocMethod"]
    df = pd.DataFrame(records, columns=columns)

    if verbose:
        print(f"[3/5] Built long table: {len(df)} row(s), {len(df.columns)} column(s)")

    return df


if __name__ == "__main__":
    path = str(find_partner_info_capital(INPUT_DIR))

    print("=== Partner Percentages pipeline ===")
    print(f"Workbook: {path}")

    out = read_partner_percentages(path, verbose=True)

    output_file = OUTPUT_DIR / "partner_percentages_transformed.csv"
    out.to_csv(output_file, index=False)

    print(f"[4/5] Wrote output: {output_file}")
    print("[5/5] done")
    print(out.head(10))
