"""
Normalize the (C.00) Activity Info tab from the Federal Workpaper into a long table
and add allocMethodID from (A.02) Partner Percentages!B7:C500.

Key behavior:
- Transposes C.00 activity amount columns AI:ADD.
- Keeps only activity columns where C.00 row 12 is not blank.
- Keeps only nonblank / nonzero activity amounts.
- Uses C.00 column B as the natural sign and applies it to numeric amounts.
- Adds allocMethodID by looking up A.02 column C description to column B ID.
- If C.00 column Y allocMethod is blank or "Default", the ID is looked up using
  the activity's defaultAllocation from C.00 row 81 for that activity column.
- Uses only Python standard library; no Excel or openpyxl dependency required.

Example:
    python src/etl/allocItems.py --test
"""

from __future__ import annotations

import argparse
import csv
import tempfile
from pathlib import Path

import pandas as pd

from excel_xml import cell_value, clean, col_to_num, load_workbook_values, to_number_if_possible
from input_files import find_federal_workpaper


SHEET_C00 = "(C.00) Activity Info"
SHEET_A02 = "(A.02) Partner Percentages"

ROOT = Path(__file__).resolve().parents[2]
INPUT_DIR = ROOT / "data" / "input"
OUTPUT_DIR = ROOT / "data" / "output"

DEFAULT_WORKBOOK = find_federal_workpaper(INPUT_DIR)
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "activity_info_output.csv"

C00_START_DATA_ROW = 86
C00_END_DATA_ROW = 1784
C00_ACTIVITY_START_COL = "AI"
C00_ACTIVITY_END_COL = "ADD"
C00_ACTIVITY_FILTER_ROW = 12

A02_LOOKUP_START_ROW = 7
A02_LOOKUP_END_ROW = 500
A02_ID_COL = "B"
A02_DESCRIPTION_COL = "C"


def is_blank(value) -> bool:
    return clean(value) is None


def is_end_marker(value) -> bool:
    value = clean(value)
    return isinstance(value, str) and value.casefold() == "[end]"


def normalize_key(value) -> str | None:
    """Case-insensitive, whitespace-normalized key for lookups."""
    value = clean(value)
    if value is None:
        return None
    return " ".join(str(value).split()).casefold()


def join_k1_line(line, description) -> str | None:
    """Create the requested K1 Line as column G + ' - ' + column H."""
    line = clean(line)
    description = clean(description)
    if line is None and description is None:
        return None
    if line is None:
        return str(description)
    if description is None:
        return str(line)
    return f"{line} - {description}"


def build_alloc_method_map(a02_values: dict[tuple[int, int], object]) -> dict[str, object]:
    """
    Build description -> ID mapping from (A.02) Partner Percentages!B7:C500.

    Blank rows are filtered out. The header row is ignored if present.
    """
    id_col = col_to_num(A02_ID_COL)
    desc_col = col_to_num(A02_DESCRIPTION_COL)
    lookup: dict[str, object] = {}

    for row_idx in range(A02_LOOKUP_START_ROW, A02_LOOKUP_END_ROW + 1):
        alloc_id = clean(cell_value(a02_values, row_idx, id_col))
        alloc_desc = clean(cell_value(a02_values, row_idx, desc_col))

        if alloc_id is None or alloc_desc is None:
            continue

        # Skip header row if B7:C7 is included.
        if normalize_key(alloc_id) == "activity allocation id":
            continue
        if normalize_key(alloc_desc) == "activity allocation description":
            continue

        lookup_key = normalize_key(alloc_desc)
        if lookup_key is not None:
            lookup[lookup_key] = alloc_id

    return lookup


def resolve_alloc_method_id(alloc_method, default_allocation, alloc_method_map: dict[str, object]):
    """
    Resolve allocMethodID.

    If allocMethod is 'Default', the actual allocation description is the column's
    defaultAllocation from C.00 row 81. Otherwise, allocMethod itself is looked up.
    """
    method_key = normalize_key(alloc_method)

    # Business rule: blank allocMethod should be treated as Default.
    # Default resolves using the activity column defaultAllocation from C.00 row 81.
    if method_key is None or method_key == "default":
        lookup_key = normalize_key(default_allocation)
    else:
        lookup_key = method_key

    if lookup_key is None:
        return None

    return alloc_method_map.get(lookup_key)


def active_activity_cols(c00_values: dict[tuple[int, int], object]) -> list[int]:
    start_col = col_to_num(C00_ACTIVITY_START_COL)
    end_col = col_to_num(C00_ACTIVITY_END_COL)
    return [
        col_idx
        for col_idx in range(start_col, end_col + 1)
        if not is_blank(cell_value(c00_values, C00_ACTIVITY_FILTER_ROW, col_idx))
        and not is_end_marker(cell_value(c00_values, C00_ACTIVITY_FILTER_ROW, col_idx))
    ]


def activity_base(c00_values: dict[tuple[int, int], object], row_idx: int, row_key) -> dict[str, object]:
    return {
        "rowKey": row_key,
        "k3Code": cell_value(c00_values, row_idx, 3),      # C
        "k1Code": cell_value(c00_values, row_idx, 5),      # E
        "sign": cell_value(c00_values, row_idx, 2),        # B
        "k1Line": join_k1_line(
            cell_value(c00_values, row_idx, 7),             # G
            cell_value(c00_values, row_idx, 8),             # H
        ),
        "footnoteID": cell_value(c00_values, row_idx, 14), # N
        "groupID": cell_value(c00_values, row_idx, 16),    # P
        "allocMethod": cell_value(c00_values, row_idx, 25),# Y
        "saMethod": cell_value(c00_values, row_idx, 26),   # Z
    }


def signed_amount(amount_num, sign_num):
    if isinstance(amount_num, (int, float)) and isinstance(sign_num, (int, float)):
        return amount_num * sign_num
    return amount_num


def activity_record(
    c00_values: dict[tuple[int, int], object],
    row_idx: int,
    col_idx: int,
    base: dict[str, object],
    sign_num,
    alloc_method_map: dict[str, object],
    missing_alloc_method_ids: list[dict[str, object]],
) -> list[object] | None:
    amount = cell_value(c00_values, row_idx, col_idx)
    if is_blank(amount):
        return None

    amount_num = to_number_if_possible(amount)
    if amount_num == 0:
        return None

    default_allocation = cell_value(c00_values, 81, col_idx)
    effective_alloc_method = base["allocMethod"] if not is_blank(base["allocMethod"]) else "Default"
    alloc_method_id = resolve_alloc_method_id(effective_alloc_method, default_allocation, alloc_method_map)

    if clean(effective_alloc_method) is not None and alloc_method_id is None:
        missing_alloc_method_ids.append({
            "row": row_idx,
            "col": col_idx,
            "rowKey": base["rowKey"],
            "allocMethod": effective_alloc_method,
            "defaultAllocation": default_allocation,
        })

    return [
        base["rowKey"],
        base["k3Code"],
        base["k1Code"],
        base["sign"],
        base["k1Line"],
        base["footnoteID"],
        base["groupID"],
        effective_alloc_method,
        alloc_method_id,
        base["saMethod"],
        cell_value(c00_values, 22, col_idx),  # investmentSourceID
        cell_value(c00_values, 23, col_idx),  # activityNumber
        cell_value(c00_values, 24, col_idx),  # activityName
        default_allocation,
        signed_amount(amount_num, sign_num),
    ]


def normalize_c00_activity_info(workbook_path: Path, output_path: Path) -> dict[str, object]:
    """Normalize C.00 and write the output CSV."""
    workbook_path = Path(workbook_path)
    output_path = Path(output_path)

    sheets = load_workbook_values(workbook_path, [SHEET_C00, SHEET_A02])
    c00_values = sheets[SHEET_C00]
    a02_values = sheets[SHEET_A02]

    alloc_method_map = build_alloc_method_map(a02_values)

    activity_cols = active_activity_cols(c00_values)

    headers = [
        "rowKey",
        "k3Code",
        "k1Code",
        "sign",
        "k1Line",
        "footnoteID",
        "groupID",
        "allocMethod",
        "allocMethodID",
        "saMethod",
        "investmentSourceID",
        "activityNumber",
        "activityName",
        "defaultAllocation",
        "amount",
    ]

    records: list[list[object]] = []
    missing_alloc_method_ids: list[dict[str, object]] = []

    for row_idx in range(C00_START_DATA_ROW, C00_END_DATA_ROW + 1):
        row_key = cell_value(c00_values, row_idx, 1)  # A
        if is_blank(row_key) or is_end_marker(row_key):
            continue

        base = activity_base(c00_values, row_idx, row_key)
        sign_num = to_number_if_possible(base["sign"])
        for col_idx in activity_cols:
            record = activity_record(c00_values, row_idx, col_idx, base, sign_num, alloc_method_map, missing_alloc_method_ids)
            if record is not None:
                records.append(record)

    dataframe = pd.DataFrame(records, columns=headers)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(records)

    return {
        "headers": headers,
        "records": records,
        "dataframe": dataframe,
        "output_path": output_path,
        "alloc_method_map": alloc_method_map,
        "active_activity_column_count": len(activity_cols),
        "missing_alloc_method_ids": missing_alloc_method_ids,
    }


def run_tests(workbook_path: Path) -> None:
    """Run validation checks against the provided workbook."""
    workbook_path = Path(workbook_path)

    with tempfile.TemporaryDirectory() as temp_dir:
        test_output = Path(temp_dir) / "test_c00_activity_info_normalized.csv"
        result = normalize_c00_activity_info(workbook_path, test_output)

        headers = result["headers"]
        records = result["records"]
        alloc_map = result["alloc_method_map"]
        missing = result["missing_alloc_method_ids"]

        assert "allocMethodID" in headers, "allocMethodID column was not created."
        assert "saMethod" in headers, "saMethod column required by allocation.py was not created."
        assert test_output.exists(), "Output CSV was not written."
        assert len(records) > 0, "No normalized records were produced."
        assert alloc_map, "A.02 allocation-method lookup is empty."
        assert "management fee" in alloc_map, "A.02 lookup missing Management Fee."
        assert not missing, f"Rows with allocMethod had no allocMethodID: {missing[:10]}"
        assert not any(
            isinstance(value, str) and value.casefold() == "[end]"
            for record in records
            for value in record
        ), "[END] marker leaked into normalized output."

        alloc_method_idx = headers.index("allocMethod")
        assert all(record[alloc_method_idx] not in (None, "") for record in records), "Blank allocMethod values were not converted to Default."

        alloc_method_id_idx = headers.index("allocMethodID")
        distinct_ids = sorted({record[alloc_method_id_idx] for record in records if record[alloc_method_id_idx] is not None})
        assert distinct_ids, "No allocMethodID values were assigned."
        assert set(distinct_ids).issubset(set(alloc_map.values())), f"Unexpected allocMethodID values: {distinct_ids}"

        print("Tests passed")
        print(f"Test rows written: {len(records)}")
        print(f"Active activity columns: {result['active_activity_column_count']}")
        print(f"Allocation map entries: {len(alloc_map)}")
        print(f"Distinct allocMethodID values: {distinct_ids}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normalize (C.00) Activity Info and add allocMethodID from (A.02) Partner Percentages."
    )
    parser.add_argument(
        "workbook_path",
        type=Path,
        nargs="?",
        default=DEFAULT_WORKBOOK,
        help="Path to the .xlsm/.xlsx workbook (defaults to the Federal Workpaper).",
    )
    parser.add_argument(
        "output_csv",
        type=Path,
        nargs="?",
        default=DEFAULT_OUTPUT_CSV,
        help="Path where the normalized CSV should be written.",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run validation tests before writing the final output.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.test:
        run_tests(args.workbook_path)

    result = normalize_c00_activity_info(args.workbook_path, args.output_csv)

    print(f"Output: {result['output_path']}")
    print(f"Rows written: {len(result['records'])}")
    print(f"Active activity columns: {result['active_activity_column_count']}")
    print(f"Allocation map entries: {len(result['alloc_method_map'])}")

    missing = result["missing_alloc_method_ids"]
    if missing:
        print(f"WARNING: {len(missing)} rows had allocMethod values that did not resolve to allocMethodID.")
        print("First 10 unresolved rows:")
        for item in missing[:10]:
            print(item)


if __name__ == "__main__":
    main()
