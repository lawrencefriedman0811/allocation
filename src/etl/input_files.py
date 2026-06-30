"""Input workbook discovery helpers."""

from pathlib import Path


FEDERAL_WORKPAPER_SUFFIX = "_Federal Workpaper.xlsm"
PARTNER_INFO_CAPITAL_SUFFIXES = (
    "_Partner Information and Capital.xlsm",
    "_Partner Information & Capital.xlsm",
)


def find_input_file(input_dir: Path, suffix: str | tuple[str, ...]) -> Path:
    """Find exactly one input workbook by required filename suffix."""
    input_dir = Path(input_dir)
    suffixes = (suffix,) if isinstance(suffix, str) else suffix
    matches = sorted(
        path
        for path in input_dir.glob("*.xlsm")
        if any(path.name.endswith(item) for item in suffixes)
    )

    if not matches:
        expected = " or ".join(suffixes)
        raise FileNotFoundError(f"No input workbook found in {input_dir} ending with {expected}")
    if len(matches) > 1:
        names = ", ".join(path.name for path in matches)
        raise FileExistsError(f"Expected one workbook ending with {suffixes}, found {len(matches)}: {names}")

    return matches[0]


def find_federal_workpaper(input_dir: Path) -> Path:
    return find_input_file(input_dir, FEDERAL_WORKPAPER_SUFFIX)


def find_partner_info_capital(input_dir: Path) -> Path:
    return find_input_file(input_dir, PARTNER_INFO_CAPITAL_SUFFIXES)