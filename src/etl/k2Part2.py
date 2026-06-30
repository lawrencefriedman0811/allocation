import pandas as pd
import numpy as np
from pathlib import Path

from excel_xml import read_named_range_dataframe
from input_files import find_federal_workpaper


ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR = ROOT / "data" / "input"
OUTPUT_DIR = ROOT / "data" / "output"


def read_named_range(path: str, range_name: str) -> pd.DataFrame:
    """
    Read an Excel Named Range (e.g., 'k2Part2') into a pandas DataFrame.
    Assumes the named range includes a header row in the first row.
    Works for workbook-scoped names and sheet-scoped names.
    """
    return read_named_range_dataframe(Path(path), range_name)


def transform_k2part2(df: pd.DataFrame) -> pd.DataFrame:
    # 1) Drop columns like your M code
    drop_cols = [
        "Schedule K Equivelant", "USER_ID",
        "SOURCE_FILENAME", "Activity Allocation"
    ]
    df = df.drop(columns=drop_cols, errors="ignore")

    # 2) ID columns (kept columns when unpivoting)
    id_cols = [
        "K3_CODE_ID", "REF_CODE", "INSERT_TS", "ACTIVITY_ALLOCATION_ID", "Activity Number",
        "Name of Activity", "Actual vs. Estimate", "PY True-Up (Yes/No)",
        "Section", "Line", "Country Code (See Note)", "Detail"
    ]
    id_cols = [c for c in id_cols if c in df.columns]

    # 3) Unpivot 
    value_cols = [c for c in df.columns if c not in id_cols]
    long = df.melt(
        id_vars=id_cols,
        value_vars=value_cols,
        var_name="Attribute",
        value_name="Value"
    )
    # Remove rows where Attribute or Value are blank
    long = long.dropna(subset=["Attribute", "Value"])
    long = long[long["Attribute"].astype(str).str.strip() != ""]
    long = long[long["Value"].astype(str).str.strip() != ""]
    # 4) Numeric coercion (Power Query types become pandas dtypes)
    long["REF_CODE"] = pd.to_numeric(long.get("REF_CODE"), errors="coerce") 
    long["INSERT_TS"] = pd.to_numeric(long.get("INSERT_TS"), errors="coerce")
    long["Value"] = pd.to_numeric(long["Value"], errors="coerce")

    # Optional: drop rows where Value is null/0 if you want leaner output
    # long = long.dropna(subset=["Value"])
    # long = long[long["Value"] != 0]

    # 5) Amount
    long["naturalSignAmount"] = long["REF_CODE"] * long["Value"]
    long = long.drop(columns=["Value"])

    # 6) sum_sum (efficient: transform instead of group+merge)
    grp_keys = ["K3_CODE_ID", "ACTIVITY_ALLOCATION_ID", "Activity Number"]
    grp_keys = [c for c in grp_keys if c in long.columns]

    long["sum_sum"] = long.groupby(grp_keys, dropna=False)["naturalSignAmount"].transform("sum")

    # 7) percentage
    long["percentage"] = np.where(long["sum_sum"] != 0, long["naturalSignAmount"] / long["sum_sum"], np.nan)

    # 8) Put sum_sum to the far right (then percentage last)
    cols = [c for c in long.columns if c not in ("sum_sum", "percentage")] + ["sum_sum", "percentage"]
    long = long[cols]

    return long


if __name__ == "__main__":
    path = str(find_federal_workpaper(INPUT_DIR))
    df0 = read_named_range(path, "k2Part2")
    out = transform_k2part2(df0)

    # Save outputs
    out.to_csv(OUTPUT_DIR / "k2Part2_transformed.csv", index=False)
    # out.to_excel("k2Part2_transformed.xlsx", index=False, engine="openpyxl")

    print(out.head(10))
