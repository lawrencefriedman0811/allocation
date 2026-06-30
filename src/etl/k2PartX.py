import pandas as pd
import numpy as np
from pathlib import Path

from excel_xml import read_named_range_dataframe, read_named_range_values, range_boundaries
from input_files import find_federal_workpaper


ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR = ROOT / "data" / "input"
OUTPUT_DIR = ROOT / "data" / "output"


def read_named_range(
    path: str,
    range_name: str,
    *,
    data_only: bool = True,
    verbose: bool = False
) -> pd.DataFrame:
    """
    Read an Excel Named Range (e.g., 'k2PartX') into a pandas DataFrame.
    Assumes the named range includes a header row in the first row.
    Works for workbook-scoped names and sheet-scoped names.
    """
    if verbose:
        print(f"[1/6] Opening workbook: {path}")
        print(f"      data_only={data_only}")

    if verbose:
        sheet_name, ref, values = read_named_range_values(Path(path), range_name)
        print(f"[2/6] Located named range '{range_name}'")
        print(f"[3/6] Using first destination -> sheet='{sheet_name}', range='{ref}'")

        min_col, min_row, max_col, max_row = range_boundaries(ref)
        print(
            f"      Bounds -> min_col={min_col}, min_row={min_row}, "
            f"max_col={max_col}, max_row={max_row}"
        )
        if not values:
            return pd.DataFrame()
        df = pd.DataFrame(values[1:], columns=values[0]).dropna(how="all")
        before_drop = len(values) - 1
        print(f"[4/6] Read {len(values)} raw row(s) including header")
        print(f"      Data rows before dropping all-blank rows: {before_drop}")
        print(f"      Data rows after dropping all-blank rows:  {len(df)}")
        return df

    return read_named_range_dataframe(Path(path), range_name)


def transform_k2partx(df: pd.DataFrame) -> pd.DataFrame:
    print(f"[5/6] Starting transform on {len(df)} input row(s)")

    # Drop columns not needed in output
    drop_cols = [
        "Schedule K Equivelant", "INSERT_TS", "USER_ID",
        "SOURCE_FILENAME", "Activity Allocation",
        "Actual vs. Estimate", "PY True-Up (Yes/No)",
    ]
    df = df.drop(columns=drop_cols, errors="ignore")

    # ID columns — kept fixed when melting (P:U columns become rows)
    id_cols = [
        "REF_CODE", "K3_CODE_ID", "ACTIVITY_ALLOCATION_ID", "Activity Number",
        "Name of Activity", "Section", "Line", "Details",
    ]
    id_cols = [c for c in id_cols if c in df.columns]

    # Value columns: everything not in id_cols (i.e. the (b)–(g) source columns)
    value_cols = [c for c in df.columns if c not in id_cols]

    long = df.melt(
        id_vars=id_cols,
        value_vars=value_cols,
        var_name="Attribute",
        value_name="Amount",
    )

    # Drop blank / zero amounts
    long = long.dropna(subset=["Amount"])
    long = long[long["Amount"].astype(str).str.strip() != ""]
    long["Amount"] = pd.to_numeric(long["Amount"], errors="coerce")
    long = long.dropna(subset=["Amount"])
    long = long[long["Amount"] != 0]

    # Apply sign from REF_CODE before aggregating
    long["REF_CODE"] = pd.to_numeric(long["REF_CODE"], errors="coerce")
    long["naturalSignAmount"] = long["Amount"] * long["REF_CODE"]
    long = long.drop(columns=["Amount"])

    # sum_sum — total naturalSignAmount per K3 code / allocation / activity
    grp_keys = ["K3_CODE_ID", "ACTIVITY_ALLOCATION_ID", "Activity Number"]
    grp_keys = [c for c in grp_keys if c in long.columns]
    long["sum_sum"] = long.groupby(grp_keys, dropna=False)["naturalSignAmount"].transform("sum")

    # percentage
    long["percentage"] = np.where(long["sum_sum"] != 0, long["naturalSignAmount"] / long["sum_sum"], np.nan)

    # sum_sum and percentage at the far right
    cols = [c for c in long.columns if c not in ("sum_sum", "percentage")] + ["sum_sum", "percentage"]
    long = long[cols]

    print(f"      Transform complete. Output row(s): {len(long)}")
    return long


if __name__ == "__main__":
    path = str(find_federal_workpaper(INPUT_DIR))
    range_name = "k2PartX"

    print("=== k2PartX pipeline ===")
    print(f"Workbook: {path}")
    print(f"Named range requested: {range_name}")

    df0 = read_named_range(path, range_name, verbose=True)
    out = transform_k2partx(df0)

    output_file = OUTPUT_DIR / "k2PartX_transformed.csv"
    out.to_csv(output_file, index=False)

    print(f"[6/6] Wrote output: {output_file}")
    print("=== done ===")
    print(out.head(10))
    