# Allocations ETL

This project turns two tax workpaper Excel files into normalized CSV outputs and a consolidated Excel workbook. It is designed for a tax/accounting subject-matter expert to run locally without needing to understand every line of Python, while still giving a future developer enough context to maintain or extend the process.

The pipeline reads cached values from Excel `.xlsm` files, reshapes selected tabs and named ranges into long-form tables, applies natural signs to amounts, joins partner allocation percentages, calculates rounded partner allocations, and creates Part II / Part X allocation setup outputs.

## What This Project Does

At a high level, the workflow answers this business question:

> Given activity-level amounts, partner allocation methods, partner percentages, and K-2 Part II / Part X percentage breakdowns, how should amounts be allocated to partners and then split across the relevant K-2 detail rows?

The result is a set of intermediate CSV files plus `data/output/allocations.xlsx`, which contains each pipeline output on its own worksheet.

The main flow is:

1. Read activity setup and amounts from the Federal Workpaper.
2. Read partner allocation percentages from the Partner Information and Capital workbook.
3. Read K-2 Part II and K-2 Part X named ranges from the Federal Workpaper.
4. Join activity amounts to partner percentages.
5. Calculate rounded partner allocations and rounding plugs.
6. Split rounded partner allocations across K-2 Part II and K-2 Part X percentages.
7. Write all outputs to CSV and combine them into one Excel workbook.

## Input Files

Put the Excel files in `data/input/`.

The file prefix can change. The code only cares about the filename ending.

Required Federal workpaper file ending:

```text
_Federal Workpaper.xlsm
```

Required Partner Information and Capital file ending:

```text
_Partner Information and Capital.xlsm
```

The code also accepts the current ampersand version:

```text
_Partner Information & Capital.xlsm
```

Examples of valid file names:

```text
Client A_2025_Actual Filing_Federal Workpaper.xlsm
Client A_2025_Actual Filing_Partner Information & Capital.xlsm
Fund XYZ_Final_Federal Workpaper.xlsm
Fund XYZ_Final_Partner Information and Capital.xlsm
```

Important rules:

- There must be exactly one Federal Workpaper file in `data/input/` matching the required ending.
- There must be exactly one Partner Information and Capital file in `data/input/` matching one of the required endings.
- If no matching file exists, the pipeline stops with a clear `FileNotFoundError`.
- If more than one matching file exists, the pipeline stops with a clear `FileExistsError`; remove or archive the extra copy.
- Do not keep old versions of these same workbooks in `data/input/` unless their names no longer end with the required suffix.

## Required Workbook Structure

The pipeline assumes the workbook templates keep the same tab names, named ranges, rows, and columns currently used in the source files.

Federal Workpaper workbook:

- `(C.00) Activity Info`
- `(A.02) Partner Percentages`
- Named range `k2Part2`
- Named range `k2PartX`

Partner Information and Capital workbook:

- `(A.02) Partner Percentages`

If the Excel template changes sheet names, row numbers, column numbers, or named range names, the related script constants will need to be updated.

## How To Run

From the repository root:

```powershell
python src/run_all.py
```

That is the normal command. It runs the independent extraction scripts first, then runs the dependent join/calculation scripts in order.

If `allocations.xlsx` is open in Excel, close it before running. Excel locks open files, and the final workbook creation step cannot overwrite a locked workbook.

## Outputs

All outputs are written to `data/output/`.

| Output file | Created by | Purpose |
| --- | --- | --- |
| `activity_info_output.csv` | `allocItems.py` | Normalized activity items from `(C.00) Activity Info` |
| `partner_percentages_transformed.csv` | `partnerPercentages.py` | Partner percentages reshaped to long format |
| `k2Part2_transformed.csv` | `k2Part2.py` | K-2 Part II rows reshaped to long format with signed amounts and percentages |
| `k2PartX_transformed.csv` | `k2PartX.py` | K-2 Part X rows reshaped to long format with signed amounts and percentages |
| `allocation_output.csv` | `allocation.py` | Activity amounts joined to partner percentages |
| `allocation_difference_summary.csv` | `allocation.py` | Rounding differences grouped by K-3 code, activity, and dynamic allocation column |
| `rAndb.csv` | `allocation.py` | Rounded and booked partner allocation result |
| `allocPart2_output.csv` | `allocPart2.py` | `rAndb` split across K-2 Part II percentage rows |
| `allocPartX_output.csv` | `allocPartX.py` | `rAndb` split across K-2 Part X percentage rows |
| `allocations.xlsx` | `make_workbook.py` | Consolidated workbook containing each CSV on its own sheet |

The workbook sheets currently are:

| Sheet | Source CSV |
| --- | --- |
| `allocItems` | `activity_info_output.csv` |
| `partnerPercentages` | `partner_percentages_transformed.csv` |
| `k2Part2` | `k2Part2_transformed.csv` |
| `k2PartX` | `k2PartX_transformed.csv` |
| `allocation` | `allocation_output.csv` |
| `differenceSummary` | `allocation_difference_summary.csv` |
| `rAndb` | `rAndb.csv` |
| `part2Setup` | `allocPart2_output.csv` |
| `partXSetup` | `allocPartX_output.csv` |

## Pipeline Order

`src/run_all.py` controls the run order.

The first four scripts run in parallel because they do not depend on each other:

```text
allocItems.py
k2PartX.py
k2Part2.py
partnerPercentages.py
```

Then the dependent scripts run sequentially:

```text
allocation.py
allocPart2.py
allocPartX.py
make_workbook.py
```

The dependent scripts must run in that order because:

- `allocation.py` needs `activity_info_output.csv` and `partner_percentages_transformed.csv`.
- `allocPart2.py` needs `rAndb.csv` and `k2Part2_transformed.csv`.
- `allocPartX.py` needs `rAndb.csv` and `k2PartX_transformed.csv`.
- `make_workbook.py` needs all CSV outputs.

## Business Logic By Step

### `allocItems.py`

Purpose: Normalize the Federal Workpaper `(C.00) Activity Info` tab into one row per activity amount.

Important source locations:

- Data rows: rows `86:1784`
- Activity amount columns: `AI:ADD`
- Active activity columns are identified by row `12` not being blank.
- Natural sign is read from column `B` on the same row as the amount.
- Activity allocation lookup is read from `(A.02) Partner Percentages!B7:C500` in the Federal Workpaper.

Key output fields:

- `rowKey`: row identifier from column `A`
- `k3Code`: K-3 code from column `C`
- `k1Code`: K-1 code from column `E`
- `sign`: natural sign from column `B`
- `k1Line`: combined from columns `G` and `H`
- `allocMethod`: allocation method from column `Y`, with blanks treated as `Default`
- `allocMethodID`: ID resolved from `(A.02) Partner Percentages!B:C`
- `saMethod`: special allocation method from column `Z`
- `defaultAllocation`: default allocation method from row `81` of the activity column
- `amount`: the source amount multiplied by the natural sign from column `B`

Natural sign rule:

```text
signed amount = activity amount * column B sign
```

This is why expenses become negative when column `B` is `-1`.

### `partnerPercentages.py`

Purpose: Normalize the Partner Information and Capital workbook `(A.02) Partner Percentages` tab.

Important source locations:

- Fixed partner columns: `A:C`
- Dynamic allocation columns start at column `HX` (`232`)
- Row `12`: active column flag (`X` means keep the column)
- Row `10`: rounding partner
- Row `11`: allocation method ID
- Row `13`: headers
- Data starts on row `14`

Output shape:

```text
Partner Number | Investor ID | Partner Name, Line 1 | DynamicColumn | Amount | Rounding Partner | allocMethod
```

Each active dynamic allocation column becomes multiple rows, one for each partner with a nonblank amount.

### `k2Part2.py`

Purpose: Read the Federal Workpaper named range `k2Part2`, reshape it to long format, and calculate signed K-2 Part II percentages.

Key behavior:

- Keeps `REF_CODE` as an ID column.
- Unpivots amount columns into `Attribute` / value rows.
- Converts `REF_CODE` and values to numeric.
- Calculates `naturalSignAmount`.
- Groups by `K3_CODE_ID`, `ACTIVITY_ALLOCATION_ID`, and `Activity Number`.
- Calculates `sum_sum` and `percentage`.

Formula:

```text
naturalSignAmount = REF_CODE * Value
percentage = naturalSignAmount / sum_sum
```

Because `REF_CODE` can be `1` or `-1`, percentages can be negative or greater than `1` depending on the sign mix within the group.

### `k2PartX.py`

Purpose: Same concept as `k2Part2.py`, but using the Federal Workpaper named range `k2PartX`.

Key behavior:

- Keeps `REF_CODE` as an ID column.
- Unpivots source columns into `Attribute` / amount rows.
- Drops blank and zero amount rows.
- Calculates `naturalSignAmount`.
- Groups by `K3_CODE_ID`, `ACTIVITY_ALLOCATION_ID`, and `Activity Number`.
- Calculates `sum_sum` and `percentage`.

Formula:

```text
naturalSignAmount = REF_CODE * Amount
percentage = naturalSignAmount / sum_sum
```

### `allocation.py`

Purpose: Join activity-level amounts to partner allocation percentages.

Join logic:

- If `allocItems.saMethod` is present, match it to `partnerPercentages.allocMethod`.
- If `allocItems.saMethod` is blank, match `allocItems.defaultAllocation` to `partnerPercentages.DynamicColumn` after removing `%`.
- The result is a full-style join where unmatched partner rows are retained, although the current data has no partner-only rows.

Partner amount calculations:

```text
unroundedPartnerAmount = activity amount * partner percentage Amount
roundedPartnerAmount = round(unroundedPartnerAmount, 0)
difference = unroundedPartnerAmount - roundedPartnerAmount
```

Rounding difference logic:

1. Differences are grouped by `k3Code`, `activityName`, and `DynamicColumn`.
2. The grouped difference is rounded.
3. Only the rounding partner receives the grouped rounding difference.
4. `rAllocation` is calculated as:

```text
rAllocation = roundedPartnerAmount + summedDifference
```

### `allocPart2.py`

Purpose: Split each partner's rounded allocation across the matching K-2 Part II percentage rows.

Join keys:

```text
rAndb.k3Code              = k2Part2.K3_CODE_ID
rAndb.activityNumber      = k2Part2.Activity Number
rAndb.allocMethod_partner = k2Part2.ACTIVITY_ALLOCATION_ID
```

Calculation:

```text
rPart2 = round(rAllocation * k2Part2.percentage)
```

Rounding plug logic:

- For each `joinID`, the rounded `rPart2` values must sum back to `rAllocation`.
- If they do not, the residual is added to the row with the largest absolute `rPart2` amount in that `joinID` group.

### `allocPartX.py`

Purpose: Same concept as `allocPart2.py`, but using K-2 Part X percentages.

Join keys:

```text
rAndb.k3Code              = k2PartX.K3_CODE_ID
rAndb.activityNumber      = k2PartX.Activity Number
rAndb.allocMethod_partner = k2PartX.ACTIVITY_ALLOCATION_ID
```

Calculation:

```text
rPartX = round(rAllocation * k2PartX.percentage)
```

Rounding plug logic is the same as Part II.

### `make_workbook.py`

Purpose: Combine all CSV outputs into one Excel workbook.

This is the only active step that writes an Excel file. It uses `openpyxl` through pandas for output generation.

If this step fails with `PermissionError`, close `data/output/allocations.xlsx` in Excel and rerun the pipeline.

## Excel Reading Approach

Most ingestion uses `src/etl/excel_xml.py`, a lightweight XML reader for `.xlsm` / `.xlsx` files.

Why this exists:

- Excel `.xlsm` files are ZIP packages containing XML files.
- Reading the XML directly is faster than loading the full workbook object model through `openpyxl`.
- The pipeline only needs cached cell values, not formulas, formatting, VBA, charts, or workbook editing.

Important limitation:

- The XML reader reads cached values stored in the workbook.
- If formulas changed but the workbook was not recalculated/saved in Excel, cached values may be stale.
- Before running the pipeline on new data, open the workbooks in Excel, let formulas calculate, save, and close them.

## How To Inspect Results

For normal review, open:

```text
data/output/allocations.xlsx
```

For troubleshooting, inspect the individual CSVs in `data/output/`. CSVs are easier to compare, filter, and regenerate.

Recommended first checks:

1. Confirm `activity_info_output.csv` has signed amounts, with expenses negative.
2. Confirm `partner_percentages_transformed.csv` has expected active allocation methods.
3. Confirm `k2Part2_transformed.csv` and `k2PartX_transformed.csv` have `naturalSignAmount`, `sum_sum`, and `percentage` populated.
4. Confirm `rAndb.csv` has expected `rAllocation` by partner.
5. Confirm `allocPart2_output.csv` and `allocPartX_output.csv` split `rAllocation` correctly.

## Troubleshooting

### `FileNotFoundError` for input workbook

Check `data/input/` and make sure the files end with the required suffixes:

```text
_Federal Workpaper.xlsm
_Partner Information and Capital.xlsm
```

The ampersand version is also accepted:

```text
_Partner Information & Capital.xlsm
```

### `FileExistsError` for input workbook

More than one matching workbook is present. Move old copies to `data/archive/` or rename them so they do not end with the required suffix.

### `PermissionError` for `allocations.xlsx`

The output workbook is open in Excel. Close it and rerun:

```powershell
python src/run_all.py
```

### Output looks stale

The XML reader uses cached Excel values. Open the source workbooks in Excel, recalculate, save, close, and rerun.

### A sheet or named range is not found

The workbook template likely changed. Check these names:

```text
(C.00) Activity Info
(A.02) Partner Percentages
k2Part2
k2PartX
```

### Percentages are negative or greater than 100%

This can be expected when signed components within a group offset each other. The scripts calculate percentages from signed amounts:

```text
percentage = naturalSignAmount / group signed total
```

If a group total is negative and a row amount is positive, the percentage will be negative. If positive and negative rows offset heavily, percentages can be greater than `1` in magnitude.

## Developer Notes

The project is intentionally simple:

- No database.
- No web app.
- No hidden service.
- Inputs are Excel workbooks.
- Intermediates are CSVs.
- Final output is one Excel workbook.

Important files:

| File | Role |
| --- | --- |
| `src/run_all.py` | Main orchestrator |
| `src/etl/input_files.py` | Finds input workbooks by suffix |
| `src/etl/excel_xml.py` | Shared XML reader for workbook cached values |
| `src/etl/allocItems.py` | Activity info extraction |
| `src/etl/partnerPercentages.py` | Partner percentage extraction |
| `src/etl/k2Part2.py` | K-2 Part II transformation |
| `src/etl/k2PartX.py` | K-2 Part X transformation |
| `src/etl/allocation.py` | Partner allocation join and rounding |
| `src/etl/allocPart2.py` | Part II split |
| `src/etl/allocPartX.py` | Part X split |
| `src/etl/make_workbook.py` | Final workbook creation |

When changing business rules, prefer changing one ETL script at a time and rerunning `python src/run_all.py` after each change.

## Current Performance Notes

The first-stage ETL scripts run as separate subprocesses in parallel:

```text
allocItems.py
k2PartX.py
k2Part2.py
partnerPercentages.py
```

This is useful because the workbook parsing steps are independent. The later steps are sequential because they depend on prior outputs.

The XML reader avoids the expensive full `openpyxl.load_workbook(...)` object model for ingestion. This makes the process noticeably faster on large `.xlsm` workbooks while keeping the logic transparent.

## Safe Operating Procedure

Use this checklist for a normal run:

1. Put the latest Federal Workpaper and Partner Information and Capital workbooks in `data/input/`.
2. Confirm there is only one matching file for each required suffix.
3. Open each source workbook in Excel, allow formulas to calculate, save, and close.
4. Close `data/output/allocations.xlsx` if it is open.
5. Run:

```powershell
python src/run_all.py
```

1. Open `data/output/allocations.xlsx` and review the output tabs.

## What Not To Change Casually

Avoid changing these unless the workbook template has changed and you know the new locations:

- Row/column constants in `allocItems.py`
- Row/column constants in `partnerPercentages.py`
- Named range names `k2Part2` and `k2PartX`
- Join keys in `allocation.py`, `allocPart2.py`, and `allocPartX.py`
- Sheet names in `make_workbook.py`

These values encode the workbook layout and business mapping assumptions.

## Quick Commands

Run the whole process:

```powershell
python src/run_all.py
```

Run activity extraction test only:

```powershell
python src/etl/allocItems.py --test
```

Run one ETL step directly:

```powershell
python src/etl/k2Part2.py
python src/etl/k2PartX.py
python src/etl/partnerPercentages.py
python src/etl/allocation.py
python src/etl/allocPart2.py
python src/etl/allocPartX.py
```

List workbook sheets after a successful run:

```powershell
python -c "from openpyxl import load_workbook; wb=load_workbook('data/output/allocations.xlsx', read_only=True); print(wb.sheetnames); wb.close()"
```
