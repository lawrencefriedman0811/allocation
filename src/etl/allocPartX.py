"""Join the rAndb (rounding & booking) results with the k2PartX results.

Join keys:
  rAndb.k3Code              == k2PartX.K3_CODE_ID
  rAndb.activityNumber      == k2PartX.Activity Number
  rAndb.allocMethod_partner == k2PartX.ACTIVITY_ALLOCATION_ID

The result expands the rAndb rows: every rAndb row is retained (left join) and
repeated once per matching k2PartX row.
"""
import pandas as pd
from pathlib import Path

from split_balancer import balance_k2_split


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "data" / "output"
RANDB_CSV = OUTPUT_DIR / "rAndb.csv"
K2PARTX_CSV = OUTPUT_DIR / "k2PartX_transformed.csv"
OUTPUT_CSV = OUTPUT_DIR / "allocPartX_output.csv"


def _num(series):
    """Coerce a join-key column to numeric so int/float text variants match."""
    return pd.to_numeric(series, errors="coerce")


def join_partx(
    r_and_b_df: pd.DataFrame | None = None,
    k2_df: pd.DataFrame | None = None,
    *,
    output_csv: Path | str = OUTPUT_CSV,
):
    r_and_b = r_and_b_df.copy() if r_and_b_df is not None else pd.read_csv(RANDB_CSV)
    k2 = k2_df.copy() if k2_df is not None else pd.read_csv(K2PARTX_CSV)
    k2.insert(0, "_k2_row_id", range(1, len(k2) + 1))

    # Unique identifier for each rAndb row (each "join" that gets expanded by
    # the k2PartX percentage breakdown).
    r_and_b.insert(0, "joinID", range(1, len(r_and_b) + 1))

    # Normalized numeric join keys (handles 30470.0 vs 30470 style mismatches).
    r_and_b["_k3_key"] = _num(r_and_b["k3Code"])
    r_and_b["_activity_key"] = _num(r_and_b["activityNumber"])
    r_and_b["_alloc_key"] = _num(r_and_b["allocMethod_partner"])

    k2["_k3_key"] = _num(k2["K3_CODE_ID"])
    k2["_activity_key"] = _num(k2["Activity Number"])
    k2["_alloc_key"] = _num(k2["ACTIVITY_ALLOCATION_ID"])

    merged = r_and_b.merge(
        k2,
        on=["_k3_key", "_activity_key", "_alloc_key"],
        how="left",
        suffixes=("", "_k2partx"),
    )

    # rPartX: split each partner's rAllocation across the k2PartX percentages,
    # rounded to whole numbers and balanced both by partner and K-2 row.
    merged["rPartX"] = balance_k2_split(
        merged,
        ["k3Code", "activityNumber", "allocMethod_partner"],
        "rPartX",
    )

    # Drop helper columns.
    helper_cols = [c for c in merged.columns if c.startswith("_")]
    merged = merged.drop(columns=helper_cols)

    output_csv = Path(output_csv)
    merged.to_csv(output_csv, index=False)
    print(f"Saved {len(merged)} rows to {output_csv}")
    print(f"  rAndb rows={len(r_and_b)}  k2PartX rows={len(k2)}")
    print("Preview:")
    print(merged.head(10).to_string(index=False))

    return merged


if __name__ == "__main__":
    join_partx()