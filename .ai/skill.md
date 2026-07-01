# SKILL: High-Performance Python ETL and Excel Pipeline

## Purpose
Enforce maximum execution speed, zero-loop math processing, and strict memory optimization for Python pipelines handling mid-sized datasets (up to 1,000,000 rows). 

## 1. Stack Requirements
* Data Processing: pandas and numpy
* Excel Engine: xlsxwriter

## 2. In-Memory DataFrame Efficiency (Memory Optimization)
To minimize RAM overhead and maximize execution speed:
* Selective Loading: Only load the specific columns required for processing using the usecols parameter at ingestion (e.g., pd.read_csv(..., usecols=[...])).
* Downcast Numerics: Automatically downcast integer and float columns to their smallest usable byte size using pd.to_numeric(..., downcast='infer').
* Category Type for Strings: Convert repeating string columns (e.g., status, categories, regions) to the category data type. Never leave them as heavy object types.
* Boolean Conversion: Convert text indicators (like 'Y'/'N' or 'Yes'/'No') directly into true Python booleans (True/False).
* Avoid Intermediate Copies: Chain operations or overwrite the original dataframe variable (df = df.operation()). Do not create redundant copies (e.g., avoid df2 = df1.copy()).

## 3. ETL & Vectorized Math Constraints
* Zero Loops: Absolutely no for loops, .iterrows(), .apply(), or .itertuples() for arithmetic operations.
* Vectorized Operators: Use direct Pandas/NumPy vectorized array operations for all basic arithmetic (addition, subtraction, multiplication, division). Example: df['Result'] = (df['A'] * df['B']) / df['C'].
* In-place Operations: Use inplace=True or direct column overwrites where possible to alter data structures without duplicating memory footprint.

## 4. High-Speed Excel Generation
* Constant Memory Mode: Always initialize the workbook with constant memory enabled to stream rows directly to disk instead of buffering the entire spreadsheet in RAM:
  writer = pd.ExcelWriter('output.xlsx', engine='xlsxwriter', engine_kwargs={'options': {'constant_memory': True}})
* Global Styles Only: Define formatting styles (fonts, borders, colors) once globally. Never call workbook.add_format() inside a loop.
* Direct Value Injection: Write pre-calculated numerical values directly to Excel cells. Do not write Excel cell formulas (like =A1+B1) to handle the math, offloading calculation strain from the end-user.

## Code Output Verification Checklist
Before outputting code, verify:
1. Are all math calculations done completely via vectorized Pandas operations prior to Excel export?
2. Are string columns with low cardinality explicitly cast to category?
3. Is numeric downcasting implemented right after data loading?
4. Is constant_memory=True passed to the XlsxWriter engine?
5. Are there 0 loops processing data?
