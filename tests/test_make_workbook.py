from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "etl"))

import make_workbook


def test_build_workbook_accepts_dataframe_mapping(tmp_path):
    output_path = tmp_path / "allocations.xlsx"
    frames = {"sample": pd.DataFrame({"value": [1, 2, 3]})}

    make_workbook.build_workbook(dataframes=frames, output_path=output_path)

    assert output_path.exists()
    with pd.ExcelFile(output_path) as workbook:
        assert "sample" in workbook.sheet_names
