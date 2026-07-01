"""Fast cached-value readers for .xlsx/.xlsm workbook packages."""

from __future__ import annotations

import re
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

import pandas as pd


NS_MAIN = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
CELL_REF_RE = re.compile(r"([A-Z]+)(\d+)")

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_C_TAG = f"{{{_NS}}}c"
_V_TAG = f"{{{_NS}}}v"
_ROW_TAG = f"{{{_NS}}}row"
_T_TAG = f"{{{_NS}}}t"


def col_to_num(col_letters: str) -> int:
    """Convert Excel column letters to a 1-based column number."""
    n = 0
    for ch in col_letters.strip().upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def num_to_col(col_idx: int) -> str:
    """Convert a 1-based column number to Excel column letters."""
    letters = []
    while col_idx:
        col_idx, rem = divmod(col_idx - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def cell_to_rc(cell_ref: str) -> tuple[int, int]:
    """Convert an Excel cell reference like 'AI12' to (row, col)."""
    col = 0
    idx = 0
    for ch in cell_ref:
        o = ord(ch)
        if 65 <= o <= 90:        # A-Z
            col = col * 26 + (o - 64)
            idx += 1
        elif 97 <= o <= 122:     # a-z (defensive)
            col = col * 26 + (o - 96)
            idx += 1
        else:
            break
    if idx == 0:
        raise ValueError(f"Invalid cell reference: {cell_ref}")
    return int(cell_ref[idx:]), col


def range_boundaries(ref: str) -> tuple[int, int, int, int]:
    """Return (min_col, min_row, max_col, max_row) for an A1 reference."""
    clean_ref = ref.replace("$", "")
    start_ref, _, end_ref = clean_ref.partition(":")
    if not end_ref:
        end_ref = start_ref
    min_row, min_col = cell_to_rc(start_ref)
    max_row, max_col = cell_to_rc(end_ref)
    return min_col, min_row, max_col, max_row


def clean(value):
    """Normalize blank strings to None and strip surrounding whitespace."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value if value else None
    return value


def to_number_if_possible(value):
    """Convert numeric-looking values to int/float; otherwise return the original value."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
            return int(number) if number.is_integer() else number
        except ValueError:
            return value
    return value


def load_shared_strings(zf: ZipFile) -> list[str]:
    """Load shared strings from the workbook package."""
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []

    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    shared_strings: list[str] = []

    for si in root.findall("m:si", NS_MAIN):
        parts = [
            text_node.text or ""
            for text_node in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
        ]
        shared_strings.append("".join(parts))

    return shared_strings


def get_sheet_path(zf: ZipFile, sheet_name: str) -> str:
    """Return the internal XML path for a worksheet by display name."""
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))

    rid_to_target = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels}
    sheets = workbook.find("m:sheets", NS_MAIN)
    if sheets is None:
        raise KeyError("Workbook contains no sheets")

    for sheet in sheets:
        if sheet.attrib["name"] == sheet_name:
            rid = sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = rid_to_target[rid]
            return target if target.startswith("xl/") else f"xl/{target}"

    raise KeyError(f"Sheet not found: {sheet_name}")


def _cell_value(cell, shared_strings: list[str]):
    cell_type = cell.get("t")

    if cell_type == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(_T_TAG))

    # The value node <v> is a direct child of <c> (a formula cell also has an
    # <f> child first). Iterating children is far faster than a namespaced find.
    value_node = None
    for child in cell:
        if child.tag == _V_TAG:
            value_node = child
            break
    if value_node is None:
        return None

    text = value_node.text
    if cell_type == "s":
        shared_string_index = int(text)
        if 0 <= shared_string_index < len(shared_strings):
            return shared_strings[shared_string_index]
        return None
    if cell_type == "b":
        return bool(int(text))
    return to_number_if_possible(text)


def _inside_bounds(
    row_idx: int,
    col_idx: int,
    *,
    min_row: int | None,
    max_row: int | None,
    min_col: int | None,
    max_col: int | None,
) -> bool:
    if min_row is not None and row_idx < min_row:
        return False
    if max_row is not None and row_idx > max_row:
        return False
    if min_col is not None and col_idx < min_col:
        return False
    if max_col is not None and col_idx > max_col:
        return False
    return True


def _store_streamed_cell(
    element,
    shared_strings: list[str],
    values: dict[tuple[int, int], object],
    *,
    min_row: int | None,
    max_row: int | None,
    min_col: int | None,
    max_col: int | None,
) -> None:
    ref = element.get("r")
    if not ref:
        return
    row_idx, col_idx = cell_to_rc(ref)
    if not _inside_bounds(
        row_idx,
        col_idx,
        min_row=min_row,
        max_row=max_row,
        min_col=min_col,
        max_col=max_col,
    ):
        return
    value = _cell_value(element, shared_strings)
    if value is None:
        return
    if type(value) is str:
        value = value.strip()
        if not value:
            return
    values[(row_idx, col_idx)] = value


def _read_sheet_values_streaming(
    zf: ZipFile,
    sheet_path: str,
    shared_strings: list[str],
    *,
    min_row: int | None,
    max_row: int | None,
    min_col: int | None,
    max_col: int | None,
) -> dict[tuple[int, int], object]:
    """Stream worksheet XML, stopping once ``max_row`` is passed.

    Worksheets store rows in ascending order, so once a ``<row>`` begins beyond
    ``max_row`` we can stop parsing entirely instead of materializing the whole
    DOM. This is a large win for sheets with big trailing empty/styled regions.
    """
    values: dict[tuple[int, int], object] = {}

    with zf.open(sheet_path) as stream:
        for event, element in ET.iterparse(stream, events=("start", "end")):
            if event == "start":
                if element.tag == _ROW_TAG and max_row is not None:
                    ref = element.get("r")
                    if ref is not None and int(ref) > max_row:
                        break
                continue

            if element.tag == _C_TAG:
                _store_streamed_cell(
                    element,
                    shared_strings,
                    values,
                    min_row=min_row,
                    max_row=max_row,
                    min_col=min_col,
                    max_col=max_col,
                )
                element.clear()
            elif element.tag == _ROW_TAG:
                element.clear()

    return values


def read_sheet_values(
    zf: ZipFile,
    sheet_path: str,
    shared_strings: list[str],
    *,
    min_row: int | None = None,
    max_row: int | None = None,
    min_col: int | None = None,
    max_col: int | None = None,
) -> dict[tuple[int, int], object]:
    """Read cached cell values from worksheet XML into {(row, col): value}."""
    if max_row is not None:
        return _read_sheet_values_streaming(
            zf,
            sheet_path,
            shared_strings,
            min_row=min_row,
            max_row=max_row,
            min_col=min_col,
            max_col=max_col,
        )

    root = ET.fromstring(zf.read(sheet_path))
    values: dict[tuple[int, int], object] = {}

    no_bounds = (
        min_row is None and max_row is None and min_col is None and max_col is None
    )

    for cell in root.iter(_C_TAG):
        ref = cell.get("r")
        if not ref:
            continue

        row_idx, col_idx = cell_to_rc(ref)
        if not no_bounds and not _inside_bounds(
            row_idx,
            col_idx,
            min_row=min_row,
            max_row=max_row,
            min_col=min_col,
            max_col=max_col,
        ):
            continue

        value = _cell_value(cell, shared_strings)
        if value is None:
            continue
        if type(value) is str:
            value = value.strip()
            if not value:
                continue
        values[(row_idx, col_idx)] = value

    return values


def load_workbook_values(workbook_path: Path, sheet_names: list[str]) -> dict[str, dict[tuple[int, int], object]]:
    """Load cached values for the requested sheets from an .xlsx/.xlsm package."""
    workbook_path = Path(workbook_path)
    output = {}

    with ZipFile(workbook_path) as zf:
        shared_strings = load_shared_strings(zf)
        for sheet_name in sheet_names:
            sheet_path = get_sheet_path(zf, sheet_name)
            output[sheet_name] = read_sheet_values(zf, sheet_path, shared_strings)

    return output


def cell_value(values: dict[tuple[int, int], object], row: int, col: int):
    return values.get((row, col))


def _split_defined_destinations(text: str) -> list[str]:
    destinations = []
    current = []
    in_quote = False

    for ch in text:
        if ch == "'":
            in_quote = not in_quote
        if ch == "," and not in_quote:
            destinations.append("".join(current).strip())
            current = []
        else:
            current.append(ch)

    if current:
        destinations.append("".join(current).strip())
    return destinations


def _parse_defined_destination(destination: str) -> tuple[str, str] | None:
    if "!" not in destination:
        return None
    sheet_part, ref = destination.rsplit("!", 1)
    sheet_name = sheet_part.strip()
    if sheet_name.startswith("'") and sheet_name.endswith("'"):
        sheet_name = sheet_name[1:-1].replace("''", "'")
    return sheet_name, ref.replace("$", "")


def get_defined_name_destinations(zf: ZipFile, range_name: str) -> list[tuple[str, str]]:
    """Return worksheet/range destinations for a workbook defined name."""
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    defined_names = workbook.find("m:definedNames", NS_MAIN)
    if defined_names is None:
        return []

    destinations: list[tuple[str, str]] = []
    for defined_name in defined_names.findall("m:definedName", NS_MAIN):
        if defined_name.attrib.get("name") != range_name or not defined_name.text:
            continue
        for destination in _split_defined_destinations(defined_name.text):
            parsed = _parse_defined_destination(destination)
            if parsed is not None:
                destinations.append(parsed)

    return destinations


def read_named_range_values(workbook_path: Path, range_name: str) -> tuple[str, str, list[list[object]]]:
    """Read a named range and return (sheet_name, ref, rectangular values)."""
    workbook_path = Path(workbook_path)

    with ZipFile(workbook_path) as zf:
        shared_strings = load_shared_strings(zf)
        destinations = get_defined_name_destinations(zf, range_name)
        if not destinations:
            raise ValueError(f"Named range '{range_name}' not found in workbook: {workbook_path}")

        sheet_name, ref = destinations[0]
        min_col, min_row, max_col, max_row = range_boundaries(ref)
        sheet_path = get_sheet_path(zf, sheet_name)
        values = read_sheet_values(
            zf,
            sheet_path,
            shared_strings,
            min_row=min_row,
            max_row=max_row,
            min_col=min_col,
            max_col=max_col,
        )

    rows = [
        [values.get((row_idx, col_idx)) for col_idx in range(min_col, max_col + 1)]
        for row_idx in range(min_row, max_row + 1)
    ]
    return sheet_name, ref, rows


def read_named_range_dataframe(workbook_path: Path, range_name: str) -> pd.DataFrame:
    """Read a named range whose first row contains headers into a DataFrame."""
    _, _, values = read_named_range_values(workbook_path, range_name)
    if not values:
        return pd.DataFrame()

    headers = values[0]
    rows = values[1:]
    return pd.DataFrame(rows, columns=headers).dropna(how="all")