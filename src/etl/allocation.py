"""Join allocItems (activity items) with partnerPercentages results.

Join logic:
  - Where saMethod is present  -> join allocItems.saMethod == partner.allocMethod
  - Where saMethod is blank     -> join allocItems.defaultAllocation == partner.DynamicColumn
The trailing "%" text is stripped from DynamicColumn before matching.
The result is a FULL (outer) join: every row from both inputs is retained.
"""
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "data" / "output"
ALLOC_CSV = OUTPUT_DIR / "activity_info_output.csv"
PARTNER_CSV = OUTPUT_DIR / "partner_percentages_transformed.csv"
OUTPUT_CSV = OUTPUT_DIR / "allocation_output.csv"
DIFF_SUMMARY_CSV = OUTPUT_DIR / "allocation_difference_summary.csv"
RANDB_CSV = OUTPUT_DIR / "rAndb.csv"

def _norm_id(value):
    """Normalize an id-style join key to a comparable string (None if blank)."""
    if pd.isna(value):
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _strip_pct(value):
    """Remove the '%' text used in DynamicColumn so it can match defaultAllocation."""
    if pd.isna(value):
        return None
    return str(value).replace("%", "").strip()


def join_allocations():
    alloc = pd.read_csv(ALLOC_CSV)
    partners = pd.read_csv(PARTNER_CSV)

    # Drop [END] sentinel rows from the partner data.
    end_mask = partners.astype(str).apply(
        lambda col: col.str.contains(r"\[END\]", regex=True, na=False)
    ).any(axis=1)
    partners = partners[~end_mask].reset_index(drop=True)

    # Tag partner rows so we can detect ones that never match (for the full join).
    partners["_pidx"] = range(len(partners))

    # Build normalized join keys.
    partners["_allocMethod_key"] = partners["allocMethod"].map(_norm_id)
    partners["_dynamic_key"] = partners["DynamicColumn"].map(_strip_pct)
    alloc["_saMethod_key"] = alloc["saMethod"].map(_norm_id)
    alloc["_default_key"] = alloc["defaultAllocation"].map(_strip_pct)

    sa_present = alloc["_saMethod_key"].notna()
    alloc_sa = alloc[sa_present].copy()
    alloc_def = alloc[~sa_present].copy()

    # Group A: saMethod -> allocMethod
    merged_sa = alloc_sa.merge(
        partners,
        how="left",
        left_on="_saMethod_key",
        right_on="_allocMethod_key",
        suffixes=("", "_partner"),
    )

    # Group B: defaultAllocation -> DynamicColumn (with '%' removed)
    merged_def = alloc_def.merge(
        partners,
        how="left",
        left_on="_default_key",
        right_on="_dynamic_key",
        suffixes=("", "_partner"),
    )

    # Partner rows that matched in neither group are added once (full outer join).
    matched_pidx = set()
    for m in (merged_sa, merged_def):
        matched_pidx.update(m["_pidx"].dropna().astype(int).tolist())
    unmatched_partners = partners[~partners["_pidx"].isin(matched_pidx)].copy()

    combined = pd.concat(
        [merged_sa, merged_def, unmatched_partners], ignore_index=True
    )

    # Partner-level allocation amounts.
    combined["unroundedPartnerAmount"] = pd.to_numeric(
        combined["amount"], errors="coerce"
    ) * pd.to_numeric(combined["Amount"], errors="coerce")
    combined["roundedPartnerAmount"] = combined["unroundedPartnerAmount"].round(0)
    combined["difference"] = (
        combined["unroundedPartnerAmount"] - combined["roundedPartnerAmount"]
    ).round(14)

    # Drop helper columns.
    helper_cols = [c for c in combined.columns if c.startswith("_")]
    combined = combined.drop(columns=helper_cols)

    combined.to_csv(OUTPUT_CSV, index=False)
    print(f"Saved {len(combined)} rows to {OUTPUT_CSV}")
    print(
        f"  matched/alloc(saMethod)={len(merged_sa)}  "
        f"alloc(default)={len(merged_def)}  "
        f"partner-only={len(unmatched_partners)}"
    )
    print("Preview:")
    print(combined.head(10).to_string(index=False))

    # Group-sum of the difference by k3Code / activityName / DynamicColumn.
    diff_summary = (
        combined.groupby(
            ["k3Code", "activityName", "DynamicColumn"], dropna=False
        )["difference"]
        .sum()
        .reset_index()
    )
    diff_summary.to_csv(DIFF_SUMMARY_CSV, index=False)
    print(f"\nSaved {len(diff_summary)} grouped rows to {DIFF_SUMMARY_CSV}")
    print(diff_summary.head(10).to_string(index=False))

    # rAndb: every partner row is retained. Only the rounding partner
    # (Partner Number == Rounding Partner) carries the group's summedDifference;
    # all other partners get 0. rAllocation = roundedPartnerAmount + summedDifference.
    diff_for_join = diff_summary.rename(columns={"difference": "summedDifference"})
    diff_for_join["summedDifference"] = diff_for_join["summedDifference"].round()
    r_and_b = combined.merge(
        diff_for_join,
        on=["k3Code", "activityName", "DynamicColumn"],
        how="left",
    )

    is_rounding_partner = (
        pd.to_numeric(r_and_b["Partner Number"], errors="coerce")
        == pd.to_numeric(r_and_b["Rounding Partner"], errors="coerce")
    )
    r_and_b["summedDifference"] = (
        pd.to_numeric(r_and_b["summedDifference"], errors="coerce")
        .where(is_rounding_partner, 0)
        .fillna(0)
    )

    r_and_b["rAllocation"] = (
        pd.to_numeric(r_and_b["roundedPartnerAmount"], errors="coerce").fillna(0)
        + r_and_b["summedDifference"]
    )

    r_and_b.to_csv(RANDB_CSV, index=False)
    print(f"\nSaved {len(r_and_b)} partner rows to {RANDB_CSV}")
    print(r_and_b.head(10).to_string(index=False))

    return combined


if __name__ == "__main__":
    join_allocations()
